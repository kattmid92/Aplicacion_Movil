"""
Modelo B — Bayesiano Jerárquico con Factores Latentes (PyMC v5).

Implementa el tercer componente del ensemble BMA usando inferencia bayesiana completa:
- Factor latente Z (intensidad): correlaciona goles con córners por partido
- Factor latente Q (disciplina): correlaciona tarjetas con faltas por partido
- Estructura: alpha (ataque) y beta (defensa) por equipo + gamma (ventaja local)
- Verosimilitud: Poisson para goles; NegativeBinomial para córners/tarjetas/faltas
- Inferencia: ADVI (producción, ~10-30 s) | NUTS (diagnóstico offline, semanal)
- Control de convergencia: R-hat < 1.01, ESS > 400, divergencias < 20
- Mecanismo de congelamiento si diagnósticos superan umbrales críticos

Referencia: PyMC v5 + ArviZ, Karlis & Ntzoufras (2003), Gelman et al. (2013).
"""

from __future__ import annotations

import json
import os
import warnings
from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd
from loguru import logger
from scipy.stats import poisson as sc_poisson

# Suprimir advertencia de PyTensor por ausencia de compilador C++ (esperado en CI/CD)
os.environ.setdefault("PYTENSOR_FLAGS", "cxx=")
warnings.filterwarnings("ignore", category=UserWarning, module="pytensor")

try:
    import pymc as pm
    import arviz as az

    _PYMC_DISPONIBLE = True
except ImportError:
    _PYMC_DISPONIBLE = False

from motor.base_datos import InstantaneaModelo


def _ahora_utc() -> datetime:
    """Retorna el instante actual en UTC sin zona horaria (naive datetime)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _requiere_pymc() -> None:
    """Lanza ImportError si PyMC v5 no está disponible."""
    if not _PYMC_DISPONIBLE:
        raise ImportError(
            "PyMC v5 no está instalado. Ejecuta: pip install pymc arviz"
        )


def _nombre_col(df: pd.DataFrame, candidatos: list[str]) -> str | None:
    """Retorna el primer nombre de columna de ``candidatos`` presente en el DataFrame."""
    for c in candidatos:
        if c in df.columns:
            return c
    return None


class ModeloB:
    """
    Modelo bayesiano jerárquico con factores latentes Z (intensidad) y Q (disciplina).

    Tercer componente del ensemble BMA. Captura la correlación entre estadísticas
    dentro del mismo partido mediante factores latentes por partido.
    La interfaz de predecir() es idéntica a ModeloDixonColes y ModeloPoissonBivariado.
    """

    VERSION = "3.0"
    NOMBRE = "modelo_b"

    def __init__(self, config: dict[str, Any]) -> None:
        """
        Inicializa el Modelo B con la sección 'modelo_b' de config.yaml.

        Parámetros:
            config: Diccionario de configuración completo. Se usa la sub-sección
                    'modelo_b' si existe; en caso contrario el dict completo.
        """
        cfg = config.get("modelo_b", config)
        self._sigma_Z_tope: float = float(cfg.get("sigma_Z_tope", 0.35))
        self._sigma_Q_tope: float = float(cfg.get("sigma_Q_tope", 0.40))
        self._iteraciones_advi: int = int(cfg.get("iteraciones_advi", 50000))
        self._muestras_mcmc: int = int(cfg.get("muestras_mcmc", 2000))
        self._ajuste_mcmc: int = int(cfg.get("ajuste_mcmc", 1000))

        conv = cfg.get("convergencia", {})
        self._rhat_max: float = float(conv.get("rhat_maximo", 1.01))
        self._ess_min: int = int(conv.get("ess_minimo", 400))
        self._div_max: int = int(conv.get("divergencias_maximas", 20))
        self._vi_mcmc_diff_alerta: float = float(conv.get("vi_mcmc_diff_alerta", 0.15))
        self._vi_mcmc_diff_congelar: float = float(conv.get("vi_mcmc_diff_congelar", 0.30))

        # Parámetros posteriores (se llenan en entrenar_vi / entrenar_mcmc)
        self._equipos: list[str] = []
        self._alpha_media: dict[str, float] = {}
        self._beta_media: dict[str, float] = {}
        self._gamma_media: float = 0.0
        self._max_goles: int = int(
            config.get("dixon_coles", config).get("max_goles_matriz", 10)
        )

        # Trazas de inferencia (ArviZ InferenceData)
        self._idata_vi: Any = None
        self._idata_mcmc: Any = None

        # Estado y métricas
        self._entrenado: bool = False
        self._metodo: str = ""          # 'advi' | 'mcmc' | ''
        self._estado: str = "OK"        # 'OK' | 'ALERTA' | 'CONGELAR'
        self._liga: str = ""
        self._metricas: dict[str, Any] = {}
        self._n_partidos_equipo: dict[str, int] = {}

    # ------------------------------------------------------------------
    # Preparación de datos
    # ------------------------------------------------------------------

    def _preparar_datos(
        self,
        resultados_df: pd.DataFrame,
        features_df: pd.DataFrame | None = None,
    ) -> dict[str, Any]:
        """
        Prepara los arrays numpy necesarios para el modelo PyMC.

        Detecta automáticamente los nombres de columna de equipos y estadísticas.
        Las columnas de córners/tarjetas/faltas son opcionales.

        Parámetros:
            resultados_df: DataFrame con resultados de partidos.
            features_df: Features adicionales (ignorado en esta versión).

        Retorna:
            Diccionario con arrays numpy indexados y metadatos del dataset.
        """
        df = resultados_df.copy()

        # Mapeo flexible de nombres de columna
        col_local = _nombre_col(df, ["equipo_local_id", "local"])
        col_visit = _nombre_col(df, ["equipo_visitante_id", "visitante"])
        col_gl = _nombre_col(df, ["goles_local"])
        col_gv = _nombre_col(df, ["goles_visitante"])

        if not all([col_local, col_visit, col_gl, col_gv]):
            raise ValueError(
                "resultados_df requiere columnas de equipos y goles. "
                f"Presentes: {list(df.columns)}"
            )

        # Equipos únicos ordenados
        df[col_local] = df[col_local].astype(str)
        df[col_visit] = df[col_visit].astype(str)
        equipos = sorted(set(df[col_local].tolist() + df[col_visit].tolist()))
        idx_eq = {e: i for i, e in enumerate(equipos)}

        n_eq = len(equipos)
        n_m = len(df)

        idx_local = np.array([idx_eq[e] for e in df[col_local]], dtype=int)
        idx_visitante = np.array([idx_eq[e] for e in df[col_visit]], dtype=int)
        goles_local = df[col_gl].astype(int).values
        goles_visitante = df[col_gv].astype(int).values

        # Conteo de partidos por equipo
        n_partidos_eq: dict[str, int] = {}
        for e in equipos:
            n_partidos_eq[e] = int(
                (df[col_local] == e).sum() + (df[col_visit] == e).sum()
            )

        # Estadísticas opcionales
        col_corners = _nombre_col(df, ["corners_local", "HC"])
        col_tarjetas = _nombre_col(df, ["tarjetas_local", "HY"])
        col_faltas = _nombre_col(df, ["faltas_local"])

        corners = df[col_corners].astype(float).values if col_corners else None
        tarjetas = df[col_tarjetas].astype(float).values if col_tarjetas else None
        faltas = df[col_faltas].astype(float).values if col_faltas else None

        return {
            "equipos": equipos,
            "n_eq": n_eq,
            "n_m": n_m,
            "idx_local": idx_local,
            "idx_visitante": idx_visitante,
            "goles_local": goles_local,
            "goles_visitante": goles_visitante,
            "corners": corners,
            "tarjetas": tarjetas,
            "faltas": faltas,
            "n_partidos_equipo": n_partidos_eq,
        }

    # ------------------------------------------------------------------
    # Construcción del modelo PyMC
    # ------------------------------------------------------------------

    def _construir_modelo(self, datos: dict[str, Any]) -> "pm.Model":
        """
        Construye y retorna el modelo PyMC v5 con factores latentes Z y Q.

        Formulación:
          - alpha[equipo] ~ Normal(0, 1)    parámetro de ataque
          - beta[equipo]  ~ Normal(0, 1)    parámetro de defensa
          - gamma         ~ Normal(0.3, 0.3) ventaja local
          - sigma_Z       ~ HalfNormal(sigma_Z_tope)
          - a_Z           ~ Normal(0.3, 0.2) carga de goles en Z
          - Z_m           ~ Normal(0, sigma_Z) por partido
          - goles_local_m ~ Poisson(exp(alpha[L] + beta[V] + gamma + a_Z*Z_m))
          - goles_visit_m ~ Poisson(exp(alpha[V] + beta[L] + a_Z*Z_m))
          - (si hay corners) b_Z, mu_corners ~ NegBin
          - (si hay tarjetas/faltas) sigma_Q, c_Q, d_Q, Q_m ~ Normal, NegBin

        Parámetros:
            datos: Diccionario retornado por _preparar_datos().

        Retorna:
            Objeto pm.Model (gestor de contexto).
        """
        n_eq = datos["n_eq"]
        n_m = datos["n_m"]
        idx_l = datos["idx_local"]
        idx_v = datos["idx_visitante"]
        gl = datos["goles_local"]
        gv = datos["goles_visitante"]
        corners = datos["corners"]
        tarjetas = datos["tarjetas"]
        faltas = datos["faltas"]
        tiene_corners = corners is not None
        tiene_tarjetas = tarjetas is not None
        tiene_faltas = faltas is not None
        tiene_Q = tiene_tarjetas or tiene_faltas

        with pm.Model() as modelo:
            # ---- Parámetros de equipo ----
            sigma_alpha = pm.HalfNormal("sigma_alpha", sigma=1.0)
            sigma_beta = pm.HalfNormal("sigma_beta", sigma=1.0)
            alpha = pm.Normal("alpha", mu=0.0, sigma=sigma_alpha, shape=n_eq)
            beta = pm.Normal("beta", mu=0.0, sigma=sigma_beta, shape=n_eq)
            gamma = pm.Normal("gamma", mu=0.3, sigma=0.3)

            # ---- Factor latente Z (intensidad) ----
            sigma_Z = pm.HalfNormal("sigma_Z", sigma=self._sigma_Z_tope)
            a_Z = pm.Normal("a_Z", mu=0.3, sigma=0.2)
            Z = pm.Normal("Z", mu=0.0, sigma=sigma_Z, shape=n_m)

            # ---- Tasas de goles ----
            log_mu_l = alpha[idx_l] + beta[idx_v] + gamma + a_Z * Z
            log_mu_v = alpha[idx_v] + beta[idx_l] + a_Z * Z
            mu_gl = pm.math.exp(log_mu_l)
            mu_gv = pm.math.exp(log_mu_v)

            _goles_l = pm.Poisson("goles_local", mu=mu_gl, observed=gl)
            _goles_v = pm.Poisson("goles_visitante", mu=mu_gv, observed=gv)

            # ---- Córners (opcional) — también cargan en Z ----
            if tiene_corners:
                b_Z = pm.Normal("b_Z", mu=0.5, sigma=0.3)
                base_c = pm.Normal("base_corners", mu=2.0, sigma=0.5)
                mu_corners = pm.math.exp(base_c + b_Z * Z)
                alpha_nb_c = pm.Exponential("alpha_nb_corners", lam=1.0)
                _corners = pm.NegativeBinomial(
                    "corners", mu=mu_corners, alpha=alpha_nb_c,
                    observed=corners.astype(int),
                )

            # ---- Factor latente Q (disciplina) ----
            if tiene_Q:
                sigma_Q = pm.HalfNormal("sigma_Q", sigma=self._sigma_Q_tope)
                Q = pm.Normal("Q", mu=0.0, sigma=sigma_Q, shape=n_m)

                if tiene_tarjetas:
                    c_Q = pm.Normal("c_Q", mu=0.4, sigma=0.3)
                    base_t = pm.Normal("base_tarjetas", mu=1.5, sigma=0.5)
                    mu_t = pm.math.exp(base_t + c_Q * Q)
                    alpha_nb_t = pm.Exponential("alpha_nb_tarjetas", lam=1.0)
                    _tarjetas = pm.NegativeBinomial(
                        "tarjetas", mu=mu_t, alpha=alpha_nb_t,
                        observed=tarjetas.astype(int),
                    )

                if tiene_faltas:
                    d_Q = pm.Normal("d_Q", mu=0.5, sigma=0.3)
                    base_f = pm.Normal("base_faltas", mu=3.0, sigma=0.5)
                    mu_f = pm.math.exp(base_f + d_Q * Q)
                    alpha_nb_f = pm.Exponential("alpha_nb_faltas", lam=1.0)
                    _faltas = pm.NegativeBinomial(
                        "faltas", mu=mu_f, alpha=alpha_nb_f,
                        observed=faltas.astype(int),
                    )

        return modelo

    def _extraer_medias_posteriores(
        self, idata: Any, equipos: list[str]
    ) -> tuple[dict[str, float], dict[str, float], float]:
        """
        Extrae las medias posteriores de alpha, beta y gamma del InferenceData.

        Parámetros:
            idata: ArviZ InferenceData con muestras posteriores.
            equipos: Lista ordenada de equipos.

        Retorna:
            Tupla (alpha_media, beta_media, gamma_media).
        """
        post = idata.posterior
        alpha_vals = post["alpha"].mean(dim=["chain", "draw"]).values
        beta_vals = post["beta"].mean(dim=["chain", "draw"]).values
        gamma_val = float(post["gamma"].mean(dim=["chain", "draw"]).values)

        alpha_media = {e: float(alpha_vals[i]) for i, e in enumerate(equipos)}
        beta_media = {e: float(beta_vals[i]) for i, e in enumerate(equipos)}
        return alpha_media, beta_media, gamma_val

    # ------------------------------------------------------------------
    # Entrenamiento — ADVI (producción)
    # ------------------------------------------------------------------

    def entrenar_vi(
        self,
        features_df: pd.DataFrame,
        resultados_df: pd.DataFrame | None = None,
        liga: str = "desconocida",
    ) -> None:
        """
        Entrena el modelo mediante Inferencia Variacional Automática (ADVI).

        ADVI es la modalidad de producción: ~10-30 segundos para ligas reales.
        Tras el ajuste extrae las medias posteriores y habilita predecir().

        Si resultados_df es None, se usa features_df como resultados (compatibilidad
        con el pipeline que pasa un único DataFrame).

        Parámetros:
            features_df: DataFrame de partidos (resultados + features opcionales).
            resultados_df: DataFrame de resultados (si None, se usa features_df).
            liga: Identificador de la liga.
        """
        _requiere_pymc()

        df_res = resultados_df if resultados_df is not None else features_df
        if df_res is None or df_res.empty:
            raise ValueError("Se requiere al menos un DataFrame no vacío para entrenar")

        self._liga = str(liga)
        datos = self._preparar_datos(df_res, features_df)
        self._equipos = datos["equipos"]
        self._n_partidos_equipo = datos["n_partidos_equipo"]

        logger.info(
            "Entrenando Modelo B (ADVI): liga={} equipos={} partidos={} iteraciones={}",
            liga, datos["n_eq"], datos["n_m"], self._iteraciones_advi,
        )

        modelo = self._construir_modelo(datos)
        with modelo:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                approx = pm.fit(
                    n=self._iteraciones_advi,
                    method="advi",
                    progressbar=False,
                    random_seed=42,
                )
            self._idata_vi = approx.sample(500, random_seed=42)

        self._alpha_media, self._beta_media, self._gamma_media = (
            self._extraer_medias_posteriores(self._idata_vi, self._equipos)
        )
        self._entrenado = True
        self._metodo = "advi"
        self._metricas["metodo"] = "advi"
        self._metricas["iteraciones_advi"] = self._iteraciones_advi
        self._metricas["n_equipos"] = datos["n_eq"]
        self._metricas["n_partidos"] = datos["n_m"]

        logger.info("Modelo B (ADVI) entrenado: liga={} equipos={}", liga, datos["n_eq"])

    def entrenar(
        self,
        partidos_df: pd.DataFrame,
        features_df: pd.DataFrame | None = None,
        liga: str = "desconocida",
    ) -> None:
        """
        Alias de entrenar_vi para compatibilidad con el pipeline.

        Parámetros:
            partidos_df: DataFrame de partidos con resultados.
            features_df: Features adicionales (ignorado en esta versión).
            liga: Identificador de la liga.
        """
        self.entrenar_vi(partidos_df, resultados_df=None, liga=liga)

    # ------------------------------------------------------------------
    # Entrenamiento — MCMC / NUTS (diagnóstico offline)
    # ------------------------------------------------------------------

    def entrenar_mcmc(
        self,
        features_df: pd.DataFrame,
        resultados_df: pd.DataFrame | None = None,
        liga: str = "desconocida",
    ) -> None:
        """
        Entrena el modelo mediante muestreo MCMC (NUTS).

        Modalidad de DIAGNÓSTICO OFFLINE: solo se ejecuta semanalmente para
        verificar que las medias VI son consistentes con la distribución posterior
        exacta. Después de entrenar_mcmc(), llama a diagnosticar_convergencia()
        y comparar_vi_mcmc() para actualizar el estado del modelo.

        Parámetros:
            features_df: DataFrame de partidos.
            resultados_df: DataFrame de resultados (si None, usa features_df).
            liga: Identificador de la liga.
        """
        _requiere_pymc()

        df_res = resultados_df if resultados_df is not None else features_df
        if df_res is None or df_res.empty:
            raise ValueError("Se requiere al menos un DataFrame no vacío para entrenar")

        self._liga = str(liga)
        datos = self._preparar_datos(df_res, features_df)
        self._equipos = datos["equipos"]
        self._n_partidos_equipo = datos["n_partidos_equipo"]

        logger.info(
            "Entrenando Modelo B (MCMC/NUTS): liga={} draws={} tune={}",
            liga, self._muestras_mcmc, self._ajuste_mcmc,
        )

        modelo = self._construir_modelo(datos)
        with modelo:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                self._idata_mcmc = pm.sample(
                    draws=self._muestras_mcmc,
                    tune=self._ajuste_mcmc,
                    chains=1,
                    progressbar=False,
                    random_seed=42,
                )

        self._alpha_media, self._beta_media, self._gamma_media = (
            self._extraer_medias_posteriores(self._idata_mcmc, self._equipos)
        )
        self._entrenado = True
        self._metodo = "mcmc"
        self._metricas["metodo"] = "mcmc"
        self._metricas["n_equipos"] = datos["n_eq"]
        self._metricas["n_partidos"] = datos["n_m"]

        logger.info("Modelo B (MCMC) entrenado: liga={}", liga)

    # ------------------------------------------------------------------
    # Diagnósticos de convergencia
    # ------------------------------------------------------------------

    def diagnosticar_convergencia(self) -> dict[str, Any]:
        """
        Verifica la convergencia del modelo usando criterios bayesianos estándar.

        Para MCMC: usa az.summary para calcular R-hat y ESS por parámetro.
        Para ADVI (sin traza MCMC): retorna estado OK con nota explicativa.

        Criterios de congelamiento (estado='CONGELAR'):
        - R-hat máximo > rhat_maximo (por defecto 1.01)
        - ESS mínimo   < ess_minimo  (por defecto 400)
        - Divergencias > divergencias_maximas (por defecto 20)

        Retorna:
            Diccionario con:
            - estado: 'OK' | 'ALERTA' | 'CONGELAR'
            - rhat_maximo: float | None
            - ess_minimo: int | None
            - divergencias: int
            - avisos: lista de strings
        """
        if not self._entrenado:
            return {
                "estado": "CONGELAR",
                "rhat_maximo": None,
                "ess_minimo": None,
                "divergencias": 0,
                "avisos": ["Modelo no entrenado"],
            }

        if self._idata_mcmc is None:
            # ADVI no genera R-hat ni ESS — reportar OK con nota
            return {
                "estado": "OK",
                "rhat_maximo": None,
                "ess_minimo": None,
                "divergencias": 0,
                "avisos": ["Diagnósticos completos disponibles solo tras entrenar_mcmc()"],
                "nota": "Modelo entrenado con ADVI; sin diagnósticos MCMC",
            }

        avisos: list[str] = []

        # R-hat y ESS via ArviZ
        try:
            resumen = az.summary(
                self._idata_mcmc,
                var_names=["alpha", "beta", "gamma"],
                round_to=4,
            )
            rhat_max = float(resumen["r_hat"].max())
            ess_min = int(resumen["ess_bulk"].min())
        except Exception as exc:
            logger.warning("Error al calcular summary ArviZ: {}", exc)
            rhat_max = float("nan")
            ess_min = 0
            avisos.append(f"Error en az.summary: {exc}")

        # Divergencias
        try:
            divergencias = int(
                self._idata_mcmc.sample_stats["diverging"].values.sum()
            )
        except Exception:
            divergencias = 0

        # Evaluar criterios
        if np.isfinite(rhat_max) and rhat_max > self._rhat_max:
            avisos.append(
                f"R-hat máximo={rhat_max:.4f} > {self._rhat_max} (umbral)"
            )
        if ess_min < self._ess_min:
            avisos.append(
                f"ESS mínimo={ess_min} < {self._ess_min} (umbral)"
            )
        if divergencias > self._div_max:
            avisos.append(
                f"Divergencias={divergencias} > {self._div_max} (umbral)"
            )

        # Determinar estado
        congelar = len(avisos) > 0
        estado = "CONGELAR" if congelar else "OK"

        if congelar:
            self._estado = "CONGELAR"
            self._aplicar_congelamiento(
                motivo="; ".join(avisos),
                rhat=rhat_max,
                divergencias=divergencias,
            )
        else:
            self._estado = "OK"

        diag = {
            "estado": estado,
            "rhat_maximo": rhat_max if np.isfinite(rhat_max) else None,
            "ess_minimo": ess_min,
            "divergencias": divergencias,
            "avisos": avisos,
        }
        self._metricas["diagnostico"] = diag
        return diag

    def _aplicar_congelamiento(
        self,
        motivo: str,
        rhat: float = float("nan"),
        divergencias: int = 0,
    ) -> None:
        """
        Aplica el protocolo de congelamiento del modelo.

        1. Registra WARNING en logs.
        2. Intenta enviar alerta push (no falla si alertas_push no está disponible).
        3. El ensamble BMA leerá self._estado == 'CONGELAR' y pondrá peso 0.

        Parámetros:
            motivo: Descripción del problema de convergencia.
            rhat: R-hat máximo observado.
            divergencias: Número de divergencias MCMC.
        """
        logger.warning(
            "Modelo B CONGELADO (liga={}): {} | R-hat={:.4f} | divergencias={}",
            self._liga, motivo, rhat if np.isfinite(rhat) else -1.0, divergencias,
        )
        # Intentar alerta push (placeholder puede fallar → no crítico)
        try:
            from motor.alertas_push import AlertasPush  # type: ignore

            alertas = AlertasPush.__new__(AlertasPush)
            alertas.enviar_alerta_deriva(
                nivel="ALTO",
                detalle={"modelo": self.NOMBRE, "motivo": motivo, "liga": self._liga},
            )
        except Exception:
            pass  # Alertas son opcionales; no interrumpir el flujo

    # ------------------------------------------------------------------
    # Comparación VI vs MCMC
    # ------------------------------------------------------------------

    def comparar_vi_mcmc(self) -> dict[str, Any]:
        """
        Compara las medias posteriores de ADVI versus MCMC por parámetro.

        Si la diferencia relativa en algún parámetro supera:
        - vi_mcmc_diff_congelar (30 %): estado → 'CONGELAR'
        - vi_mcmc_diff_alerta   (15 %): estado → 'ALERTA'

        Retorna:
            Diccionario con:
            - estado: 'OK' | 'ALERTA' | 'CONGELAR'
            - diff_max: diferencia relativa máxima
            - parametro_critico: nombre del parámetro con mayor diferencia
            - detalles: dict con diferencias por parámetro
        """
        if self._idata_vi is None or self._idata_mcmc is None:
            return {
                "estado": "OK",
                "diff_max": 0.0,
                "parametro_critico": None,
                "detalles": {},
                "nota": "Requiere ambas trazas (ADVI y MCMC) para comparar",
            }

        vi_post = self._idata_vi.posterior
        mc_post = self._idata_mcmc.posterior

        detalles: dict[str, float] = {}
        try:
            for var in ["alpha", "beta", "gamma"]:
                vi_mean = float(vi_post[var].mean())
                mc_mean = float(mc_post[var].mean())
                denom = max(abs(vi_mean), 1e-6)
                detalles[var] = abs(vi_mean - mc_mean) / denom
        except Exception as exc:
            return {
                "estado": "OK",
                "diff_max": 0.0,
                "parametro_critico": None,
                "detalles": {},
                "nota": f"Error al comparar: {exc}",
            }

        diff_max = max(detalles.values()) if detalles else 0.0
        param_critico = max(detalles, key=detalles.get) if detalles else None

        if diff_max > self._vi_mcmc_diff_congelar:
            estado = "CONGELAR"
            self._estado = "CONGELAR"
            self._aplicar_congelamiento(
                motivo=f"VI vs MCMC diff={diff_max:.2%} en '{param_critico}'"
            )
        elif diff_max > self._vi_mcmc_diff_alerta:
            estado = "ALERTA"
            self._estado = "ALERTA"
            logger.warning(
                "Modelo B ALERTA VI-MCMC: diff={:.2%} en parámetro '{}'",
                diff_max, param_critico,
            )
        else:
            estado = "OK"

        return {
            "estado": estado,
            "diff_max": diff_max,
            "parametro_critico": param_critico,
            "detalles": detalles,
        }

    # ------------------------------------------------------------------
    # Predicción (interfaz idéntica a Dixon-Coles)
    # ------------------------------------------------------------------

    def obtener_matriz_marcadores(
        self,
        lambda_l: float,
        lambda_v: float,
        max_goles: int | None = None,
    ) -> np.ndarray:
        """
        Calcula la matriz de probabilidades conjuntas Poisson independiente.

        Para el Modelo B, la predicción marginal (Z=0, Q=0) reduce la distribución
        conjunta de goles al producto de dos Poisson independientes.

        Parámetros:
            lambda_l: Tasa esperada de goles local.
            lambda_v: Tasa esperada de goles visitante.
            max_goles: Truncado de la matriz. Usa self._max_goles si es None.

        Retorna:
            Matriz numpy normalizada de forma (max_goles+1) × (max_goles+1).
        """
        mg = max_goles if max_goles is not None else self._max_goles
        goles = np.arange(mg + 1)
        p_l = sc_poisson.pmf(goles, max(lambda_l, 1e-10))
        p_v = sc_poisson.pmf(goles, max(lambda_v, 1e-10))
        matriz = np.outer(p_l, p_v)
        total = float(matriz.sum())
        if total > 0.0:
            matriz /= total
        return matriz

    def predecir(self, local: str, visitante: str) -> dict[str, Any]:
        """
        Genera distribución de probabilidades para un partido.

        Usa las medias posteriores de alpha, beta y gamma con Z=0 (expectativa
        marginal sobre la distribución prior del factor de intensidad), lo que
        equivale a la predicción marginal del modelo bayesiano.

        Interfaz IDÉNTICA a ModeloDixonColes.predecir() y ModeloPoissonBivariado.predecir().

        Parámetros:
            local: Nombre normalizado del equipo local.
            visitante: Nombre normalizado del equipo visitante.

        Retorna:
            Diccionario con prob_local, prob_empate, prob_visitante, over/under,
            btts, marcador_exacto y matriz_marcadores.
        """
        if not self._entrenado:
            raise RuntimeError(
                "El modelo debe entrenarse antes de predecir. Llama a entrenar_vi()."
            )

        # Fallback a media de liga (0.0) para equipos desconocidos
        alpha_l = self._alpha_media.get(str(local), 0.0)
        beta_l = self._beta_media.get(str(local), 0.0)
        alpha_v = self._alpha_media.get(str(visitante), 0.0)
        beta_v = self._beta_media.get(str(visitante), 0.0)

        # Z = 0 (expectativa marginal del factor latente para partido nuevo)
        lambda_l = float(np.exp(alpha_l + beta_v + self._gamma_media))
        lambda_v = float(np.exp(alpha_v + beta_l))

        matriz = self.obtener_matriz_marcadores(lambda_l, lambda_v)
        mg = self._max_goles
        goles_idx = np.arange(mg + 1)

        # 1X2
        prob_local = float(np.sum(np.tril(matriz, -1)))
        prob_visitante = float(np.sum(np.triu(matriz, 1)))
        prob_empate = float(np.trace(matriz))

        # Over / Under
        total_goles_mat = goles_idx[:, None] + goles_idx[None, :]
        over_1_5 = float(np.sum(matriz[total_goles_mat > 1.5]))
        over_2_5 = float(np.sum(matriz[total_goles_mat > 2.5]))
        over_3_5 = float(np.sum(matriz[total_goles_mat > 3.5]))
        under_2_5 = float(np.sum(matriz[total_goles_mat < 2.5]))

        # BTTS
        btts = float(
            1.0
            - float(np.sum(matriz[0, :]))
            - float(np.sum(matriz[:, 0]))
            + float(matriz[0, 0])
        )
        btts = max(0.0, min(1.0, btts))

        # Marcadores exactos
        marcador_exacto: dict[str, float] = {}
        for i in range(mg + 1):
            for j in range(mg + 1):
                p = float(matriz[i, j])
                if p >= 1e-6:
                    marcador_exacto[f"{i}-{j}"] = round(p, 8)

        return {
            "lambda_local": lambda_l,
            "lambda_visitante": lambda_v,
            "prob_local": prob_local,
            "prob_empate": prob_empate,
            "prob_visitante": prob_visitante,
            "over_1_5": over_1_5,
            "over_2_5": over_2_5,
            "over_3_5": over_3_5,
            "under_2_5": under_2_5,
            "btts": btts,
            "marcador_exacto": marcador_exacto,
            "matriz_marcadores": matriz.tolist(),
            "estado_modelo": self._estado,
        }

    # ------------------------------------------------------------------
    # Validación
    # ------------------------------------------------------------------

    def validar_modelo(self) -> dict[str, Any]:
        """
        Verifica propiedades básicas del modelo entrenado.

        Retorna:
            Diccionario con 'valido' (bool), 'avisos' y estadísticas.
        """
        if not self._entrenado:
            return {"valido": False, "motivo": "Modelo no entrenado", "avisos": []}

        avisos: list[str] = []
        suma_alpha = float(sum(self._alpha_media.values()))
        if abs(suma_alpha) > 1.0:
            avisos.append(f"suma_alpha={suma_alpha:.4f} (esperado ≈ 0)")

        if self._estado == "CONGELAR":
            avisos.append("Modelo congelado por fallos de convergencia")

        return {
            "valido": len(avisos) == 0 and self._estado != "CONGELAR",
            "avisos": avisos,
            "estado": self._estado,
            "metodo": self._metodo,
            "n_equipos": len(self._equipos),
            "metricas": self._metricas,
        }

    # ------------------------------------------------------------------
    # Persistencia (InstantaneaModelo ORM)
    # ------------------------------------------------------------------

    def guardar_instantanea(self, sesion: Any, liga_id: str) -> int:
        """
        Persiste las medias posteriores del modelo en ``instantaneas_modelo``.

        Parámetros:
            sesion: Sesión SQLAlchemy activa.
            liga_id: Identificador de la liga.

        Retorna:
            ID del registro creado.
        """
        if not self._entrenado:
            raise RuntimeError("No se puede guardar un modelo no entrenado")

        parametros = {
            "alpha": self._alpha_media,
            "beta": self._beta_media,
            "gamma": self._gamma_media,
            "equipos": self._equipos,
            "n_partidos_equipo": self._n_partidos_equipo,
            "estado": self._estado,
            "metodo": self._metodo,
        }

        snap = InstantaneaModelo(
            nombre_modelo=self.NOMBRE,
            version_modelo=self.VERSION,
            liga_id=str(liga_id),
            entrenado_en=_ahora_utc(),
            parametros_json=json.dumps(parametros, ensure_ascii=False),
            metricas_json=json.dumps(self._metricas, ensure_ascii=False),
        )
        sesion.add(snap)
        sesion.flush()

        logger.info(
            "Instantánea guardada: modelo={} liga={} id={} estado={}",
            self.NOMBRE, liga_id, snap.id, self._estado,
        )
        return int(snap.id)

    def cargar_instantanea(self, sesion: Any, liga_id: str) -> "ModeloB":
        """
        Carga la instantánea más reciente del modelo para la liga indicada.

        Parámetros:
            sesion: Sesión SQLAlchemy activa.
            liga_id: Identificador de la liga.

        Retorna:
            self (para encadenamiento fluido).
        """
        from sqlalchemy import select

        snap = sesion.scalars(
            select(InstantaneaModelo)
            .where(
                InstantaneaModelo.nombre_modelo == self.NOMBRE,
                InstantaneaModelo.liga_id == str(liga_id),
            )
            .order_by(InstantaneaModelo.entrenado_en.desc(), InstantaneaModelo.id.desc())
        ).first()

        if snap is None:
            raise FileNotFoundError(
                f"No hay instantánea del modelo '{self.NOMBRE}' para liga '{liga_id}'"
            )

        params = json.loads(snap.parametros_json)
        self._alpha_media = params["alpha"]
        self._beta_media = params["beta"]
        self._gamma_media = float(params["gamma"])
        self._equipos = params["equipos"]
        self._n_partidos_equipo = params.get("n_partidos_equipo", {})
        self._estado = params.get("estado", "OK")
        self._metodo = params.get("metodo", "")
        self._liga = str(liga_id)
        self._entrenado = True

        if snap.metricas_json:
            try:
                self._metricas = json.loads(snap.metricas_json)
            except json.JSONDecodeError:
                self._metricas = {}

        logger.info(
            "Instantánea cargada: modelo={} liga={} estado={}",
            self.NOMBRE, liga_id, self._estado,
        )
        return self


if __name__ == "__main__":
    """CLI para entrenar Modelo Bayesiano desde la base de datos (requiere PyMC v5)."""
    import argparse
    import pandas as pd
    import yaml
    from motor.base_datos import obtener_motor, obtener_sesion, Partido

    try:
        import pymc  # noqa: F401
        _pymc_ok = True
    except ImportError:
        _pymc_ok = False

    parser = argparse.ArgumentParser(description="Entrenar Modelo Bayesiano (PyMC v5)")
    parser.add_argument("--liga", default=None, help="Liga a entrenar. Todas si se omite.")
    parser.add_argument("--metodo", default="vi", choices=["vi", "mcmc"], help="Método de inferencia (vi=ADVI, mcmc=NUTS)")
    args = parser.parse_args()

    if not _pymc_ok:
        logger.warning("PyMC no está instalado. Saltando entrenamiento de ModeloB.")
        raise SystemExit(0)

    with open("config.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    motor_db = obtener_motor(cfg)
    crear_todas = __import__("motor.base_datos", fromlist=["crear_todas_tablas"]).crear_todas_tablas
    crear_todas(motor_db)
    FabricaSesion = obtener_sesion(motor_db)

    with FabricaSesion() as sesion:
        consulta = sesion.query(Partido)
        if args.liga:
            consulta = consulta.filter(Partido.competicion_id == args.liga)
        partidos = consulta.all()

        if not partidos:
            logger.warning("No hay partidos en la base de datos.")
        else:
            filas = [
                {
                    "equipo_local_id": p.equipo_local_id,
                    "equipo_visitante_id": p.equipo_visitante_id,
                    "goles_local": p.goles_local,
                    "goles_visitante": p.goles_visitante,
                    "fecha_utc": p.fecha_utc,
                    "liga": p.competicion_id,
                }
                for p in partidos
            ]
            df = pd.DataFrame(filas)
            for liga_id in df["liga"].unique():
                df_liga = df[df["liga"] == liga_id].copy()
                if len(df_liga) < 5:
                    logger.warning("Liga {} tiene solo {} partidos, saltando.", liga_id, len(df_liga))
                    continue
                modelo = ModeloB(cfg)
                if args.metodo == "mcmc":
                    modelo.entrenar_mcmc(df_liga, liga=liga_id)
                else:
                    modelo.entrenar_vi(df_liga, liga=liga_id)
                snap_id = modelo.guardar_instantanea(sesion, liga_id)
                logger.info("ModeloB entrenado ({}) y guardado para liga={} (snap_id={})", args.metodo, liga_id, snap_id)
            sesion.commit()
