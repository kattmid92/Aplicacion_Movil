"""
Modelo de Poisson Bivariado del Sistema Probabilístico de Fútbol v3.0.

Implementa el modelo de Karlis & Ntzoufras (2003) JRSS-D 52(3) con extensiones:
- Distribución Poisson Bivariada: X_L = X1 + Xc, X_V = X2 + Xc
  donde X1 ~ Poisson(λ1), X2 ~ Poisson(λ2), Xc ~ Poisson(λc)
- PMF exacta mediante la representación de convolución Poisson:
  P(h, a) = Σ_{k=0}^{min(h,a)} P_Poisson(h-k; λ1) · P_Poisson(a-k; λ2) · P_Poisson(k; λc)
- λ1 = exp(α_local + β_visitante + γ)   parámetro de goles independientes local
- λ2 = exp(α_visitante + β_local)        parámetro de goles independientes visitante
- λc ∈ [λc_min, λc_max]                  intensidad de goles correlacionados
- Optimización por MLE penalizada con L-BFGS-B y decay temporal exponencial
- Contracción bayesiana hacia la media de liga (misma que Dixon-Coles)
- Interfaz IDÉNTICA a ModeloDixonColes para uso transparente en el ensamble BMA

Referencia: Karlis D. & Ntzoufras I. (2003). Analysis of sports data by using
bivariate Poisson models. Journal of the Royal Statistical Society: Series D,
52(3), 381-393.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd
from loguru import logger
from scipy.optimize import minimize
from scipy.special import logsumexp
from scipy.stats import poisson

from motor.base_datos import InstantaneaModelo


def _ahora_utc() -> datetime:
    """Retorna el instante actual en UTC sin zona horaria (naive datetime)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ------------------------------------------------------------------
# Funciones auxiliares de módulo
# ------------------------------------------------------------------


def _log_pmf_bvp(h: int, a: int, l1: float, l2: float, lc: float) -> float:
    """
    Log-PMF de la distribución Poisson Bivariada usando la representación de convolución.

    P(h, a) = Σ_{k=0}^{min(h,a)} Poisson(h-k; λ1) · Poisson(a-k; λ2) · Poisson(k; λc)

    Cada término es el producto de tres PMF Poisson, lo que garantiza estabilidad
    numérica gracias a scipy.stats.poisson.logpmf. Se usa logsumexp para sumar
    los términos en espacio logarítmico.

    Parámetros:
        h: Goles del equipo local (entero ≥ 0).
        a: Goles del equipo visitante (entero ≥ 0).
        l1: Parámetro λ1 > 0 (componente independiente local).
        l2: Parámetro λ2 > 0 (componente independiente visitante).
        lc: Parámetro λc > 0 (componente correlacionada).

    Retorna:
        log P(h, a) como float. Devuelve -inf si los parámetros son inválidos.
    """
    l1 = max(float(l1), 1e-10)
    l2 = max(float(l2), 1e-10)
    lc = max(float(lc), 1e-10)

    n_terms = min(int(h), int(a)) + 1
    log_terms = np.array(
        [
            float(poisson.logpmf(h - k, l1))
            + float(poisson.logpmf(a - k, l2))
            + float(poisson.logpmf(k, lc))
            for k in range(n_terms)
        ]
    )
    return float(logsumexp(log_terms))


def _calcular_pesos(df: pd.DataFrame, vida_media_dias: float = 60.0) -> np.ndarray:
    """
    Calcula pesos de decay temporal exponencial para cada partido.

    w_t = exp(-log(2) · delta_días / vida_media)

    El partido más reciente recibe peso 1.0; uno de ``vida_media_dias`` de
    antigüedad recibe peso 0.5. Si no hay columna ``fecha_utc`` retorna unos.

    Parámetros:
        df: DataFrame con columna ``fecha_utc`` (opcional).
        vida_media_dias: Días hasta que el peso cae a 0.5.

    Retorna:
        Array numpy de pesos (uno por fila del DataFrame).
    """
    n = len(df)
    if "fecha_utc" not in df.columns:
        return np.ones(n)
    try:
        fechas = pd.to_datetime(df["fecha_utc"], errors="coerce", utc=True)
        fecha_max = fechas.max()
        deltas = (fecha_max - fechas).dt.total_seconds() / 86400.0
        deltas_num = pd.to_numeric(deltas, errors="coerce").fillna(0.0).values
        pesos = np.exp(-np.log(2.0) * deltas_num / vida_media_dias)
        return np.where(np.isfinite(pesos), pesos, 1.0).astype(float)
    except Exception:
        return np.ones(n)


# ------------------------------------------------------------------
# Clase principal
# ------------------------------------------------------------------


class ModeloPoissonBivariado:
    """
    Modelo de Poisson Bivariado (Karlis & Ntzoufras 2003).

    Segundo componente del ensemble BMA. Captura explícitamente la correlación
    entre goles de ambos equipos mediante el parámetro λc (intensidad compartida).
    La interfaz es idéntica a ModeloDixonColes para uso transparente en el ensamble.
    """

    VERSION = "3.0"
    NOMBRE = "poisson_bivariado"

    def __init__(self, config: dict[str, Any]) -> None:
        """
        Inicializa el modelo con la sección 'poisson_bivariado' de config.yaml.

        Parámetros:
            config: Diccionario de configuración. Si contiene la clave
                    'poisson_bivariado', se usa esa sub-sección; en caso
                    contrario se interpreta el dict completo.
        """
        cfg = config.get("poisson_bivariado", config)
        # Límites de lambda_corr
        limites_lc = cfg.get("limites_lambda_corr", [0.001, 0.5])
        self._lc_min: float = float(limites_lc[0])
        self._lc_max: float = float(limites_lc[1])

        # Hiperparámetros (toma dixon_coles si no hay sección propia)
        cfg_dc = config.get("dixon_coles", {})
        self._regularizacion: float = float(
            cfg.get("regularizacion_lambda", cfg_dc.get("regularizacion_lambda", 0.001))
        )
        self._k_contraccion: float = float(
            cfg.get("k_contraccion", cfg_dc.get("k_contraccion", 5))
        )
        self._max_goles: int = int(
            cfg.get("max_goles_matriz", cfg_dc.get("max_goles_matriz", 10))
        )

        # Estado interno (se llena en ajustar / cargar_instantanea)
        self._equipos: list[str] = []
        self._alpha: dict[str, float] = {}       # parámetros de ataque
        self._beta: dict[str, float] = {}        # parámetros de defensa
        self._gamma: float = 0.0                 # ventaja local
        self._lambda_corr: float = 0.05          # λc (correlación)
        self._liga: str = ""
        self._entrenado: bool = False
        self._n_partidos_equipo: dict[str, int] = {}
        self._metricas: dict[str, Any] = {}

    # ------------------------------------------------------------------
    # PMF de la distribución Poisson Bivariada
    # ------------------------------------------------------------------

    def pmf_poisson_bivariado(
        self, h: int, a: int, l1: float, l2: float, lc: float
    ) -> float:
        """
        Calcula P(X_local=h, X_visitante=a) para la distribución Poisson Bivariada.

        Utiliza la representación de convolución de tres Poisson independientes,
        numéricamente estable para los rangos de goles habituales en fútbol.

        Parámetros:
            h: Goles del equipo local.
            a: Goles del equipo visitante.
            l1: Parámetro λ1 (intensidad independiente local).
            l2: Parámetro λ2 (intensidad independiente visitante).
            lc: Parámetro λc (intensidad de goles correlacionados).

        Retorna:
            Probabilidad P(h, a) ∈ [0, 1].
        """
        return float(np.exp(_log_pmf_bvp(int(h), int(a), l1, l2, lc)))

    # ------------------------------------------------------------------
    # Log-verosimilitud negativa penalizada
    # ------------------------------------------------------------------

    def _neg_log_verosimilitud(
        self,
        params: np.ndarray,
        df: pd.DataFrame,
        equipos: list[str],
        pesos: np.ndarray,
    ) -> float:
        """
        Log-verosimilitud negativa penalizada del modelo Poisson Bivariado.

        El vector de parámetros tiene la forma:
            [alpha_0, …, alpha_{N-1}, beta_0, …, beta_{N-1}, gamma, lambda_corr]

        Parámetros:
            params: Array numpy de 2N+2 parámetros.
            df: DataFrame con columnas equipo_local_id, equipo_visitante_id,
                goles_local, goles_visitante.
            equipos: Lista ordenada de equipos (longitud N).
            pesos: Pesos de decay temporal (longitud = len(df)).

        Retorna:
            Escalar a minimizar (negativo log-lik + regularización L2).
        """
        n = len(equipos)
        idx = {e: i for i, e in enumerate(equipos)}
        alpha = params[:n]
        beta = params[n: 2 * n]
        gamma = params[2 * n]
        lc = float(np.clip(params[2 * n + 1], self._lc_min, self._lc_max))

        log_lik = 0.0
        for k, fila in enumerate(df.itertuples(index=False)):
            local = str(getattr(fila, "equipo_local_id"))
            visitante = str(getattr(fila, "equipo_visitante_id"))
            h = int(getattr(fila, "goles_local"))
            a = int(getattr(fila, "goles_visitante"))
            w = float(pesos[k])

            if local not in idx or visitante not in idx:
                continue

            i_l = idx[local]
            i_v = idx[visitante]
            l1 = float(np.exp(alpha[i_l] + beta[i_v] + gamma))
            l2 = float(np.exp(alpha[i_v] + beta[i_l]))

            log_p = _log_pmf_bvp(h, a, l1, l2, lc)
            if not np.isfinite(log_p):
                return 1e12
            log_lik += w * log_p

        reg = self._regularizacion * (float(np.sum(alpha ** 2)) + float(np.sum(beta ** 2)))
        return -log_lik + reg

    # ------------------------------------------------------------------
    # Entrenamiento
    # ------------------------------------------------------------------

    def ajustar(self, df_partidos: pd.DataFrame, liga: str) -> None:
        """
        Ajusta los parámetros del modelo por MLE con decay temporal.

        Columnas mínimas requeridas en df_partidos:
            equipo_local_id, equipo_visitante_id, goles_local, goles_visitante.
        La columna ``fecha_utc`` es opcional pero habilita la ponderación temporal.

        Después de la optimización aplica:
        1. Centrado de alpha y beta en 0 (sum-to-zero constraint).
        2. Contracción bayesiana por equipo según n_partidos y k_contraccion.

        Parámetros:
            df_partidos: DataFrame de historial de partidos de la liga.
            liga: Identificador de la liga.
        """
        if df_partidos.empty:
            raise ValueError("df_partidos no puede estar vacío para ajustar el modelo")

        cols_req = {"equipo_local_id", "equipo_visitante_id", "goles_local", "goles_visitante"}
        faltantes = cols_req - set(df_partidos.columns)
        if faltantes:
            raise ValueError(f"Faltan columnas en df_partidos: {sorted(faltantes)}")

        self._liga = str(liga)

        # Equipos únicos ordenados
        equipos_l = df_partidos["equipo_local_id"].astype(str).tolist()
        equipos_v = df_partidos["equipo_visitante_id"].astype(str).tolist()
        self._equipos = sorted(set(equipos_l + equipos_v))
        n = len(self._equipos)

        # Conteo de partidos por equipo (para contracción bayesiana)
        for e in self._equipos:
            self._n_partidos_equipo[e] = int(
                (df_partidos["equipo_local_id"].astype(str) == e).sum()
                + (df_partidos["equipo_visitante_id"].astype(str) == e).sum()
            )

        pesos = _calcular_pesos(df_partidos)
        df_trabajo = df_partidos.copy()
        df_trabajo["equipo_local_id"] = df_trabajo["equipo_local_id"].astype(str)
        df_trabajo["equipo_visitante_id"] = df_trabajo["equipo_visitante_id"].astype(str)

        # Parámetros iniciales: cero salvo gamma pequeño y lc en punto medio del rango
        params0 = np.zeros(2 * n + 2)
        params0[2 * n] = 0.1                            # gamma inicial
        params0[2 * n + 1] = (self._lc_min + self._lc_max) / 2.0   # lambda_corr inicial

        # Límites: lc acotado; alpha, beta y gamma sin límites
        bounds = [(None, None)] * (2 * n + 1) + [(self._lc_min, self._lc_max)]

        logger.info(
            "Ajustando Poisson Bivariado: liga={} equipos={} partidos={}",
            liga, n, len(df_trabajo),
        )

        resultado = minimize(
            fun=self._neg_log_verosimilitud,
            x0=params0,
            args=(df_trabajo, self._equipos, pesos),
            method="L-BFGS-B",
            bounds=bounds,
            options={"maxiter": 5000, "ftol": 1e-9, "gtol": 1e-6},
        )

        if not resultado.success:
            logger.warning(
                "Optimización BVP no convergió completamente (liga={}): {}",
                liga, resultado.message,
            )

        params_opt = resultado.x
        alpha_raw = params_opt[:n]
        beta_raw = params_opt[n: 2 * n]
        gamma_opt = float(params_opt[2 * n])
        lc_opt = float(np.clip(params_opt[2 * n + 1], self._lc_min, self._lc_max))

        # 1. Centrar en 0 (sum-to-zero)
        alpha_opt = alpha_raw - alpha_raw.mean()
        beta_opt = beta_raw - beta_raw.mean()

        # 2. Contracción bayesiana hacia media de liga
        for i, equipo in enumerate(self._equipos):
            n_eq = self._n_partidos_equipo.get(equipo, 0)
            w_contr = n_eq / (n_eq + self._k_contraccion)
            self._alpha[equipo] = float(w_contr * alpha_opt[i])
            self._beta[equipo] = float(w_contr * beta_opt[i])

        self._gamma = gamma_opt
        self._lambda_corr = lc_opt
        self._entrenado = True

        # Métricas de calidad
        nll_final = float(resultado.fun)
        n_params = 2 * n + 2
        n_obs = len(df_trabajo)
        aic = 2 * n_params + 2 * nll_final
        bic = np.log(max(n_obs, 1)) * n_params + 2 * nll_final
        self._metricas = {
            "nll": nll_final,
            "aic": aic,
            "bic": bic,
            "convergencia": bool(resultado.success),
            "n_iteraciones": int(resultado.nit),
            "n_equipos": n,
            "n_partidos": n_obs,
            "lambda_corr": lc_opt,
        }

        logger.info(
            "Poisson Bivariado ajustado: liga={} equipos={} NLL={:.4f} λc={:.4f} convergió={}",
            liga, n, nll_final, lc_opt, bool(resultado.success),
        )

    def entrenar(
        self,
        partidos_df: pd.DataFrame,
        features_df: pd.DataFrame | None = None,
        liga: str = "desconocida",
    ) -> None:
        """
        Entrena el modelo (alias de ajustar para compatibilidad con el pipeline).

        Parámetros:
            partidos_df: DataFrame de partidos.
            features_df: Sin efecto en BVP; se ignora por compatibilidad.
            liga: Identificador de la liga.
        """
        self.ajustar(partidos_df, liga)

    # ------------------------------------------------------------------
    # Predicción
    # ------------------------------------------------------------------

    def obtener_matriz_marcadores(
        self,
        l1: float,
        l2: float,
        lc: float | None = None,
        max_goles: int | None = None,
    ) -> np.ndarray:
        """
        Calcula la matriz de probabilidades conjuntas P(G_L=i, G_V=j).

        Aplica la PMF Poisson Bivariada para cada celda y renormaliza para
        garantizar que la suma sea exactamente 1 (compensando el truncado en max_goles).

        Parámetros:
            l1: Parámetro λ1 (componente independiente local).
            l2: Parámetro λ2 (componente independiente visitante).
            lc: Parámetro λc (componente correlacionada). Usa self._lambda_corr si es None.
            max_goles: Tamaño de la matriz (max_goles+1)². Usa self._max_goles si es None.

        Retorna:
            Matriz numpy de forma (max_goles+1) × (max_goles+1).
        """
        lc_val = lc if lc is not None else self._lambda_corr
        mg = max_goles if max_goles is not None else self._max_goles

        # Precalcular arrays Poisson para eficiencia
        goles = np.arange(mg + 1)
        matriz = np.zeros((mg + 1, mg + 1))

        for i in range(mg + 1):
            for j in range(mg + 1):
                matriz[i, j] = self.pmf_poisson_bivariado(i, j, l1, l2, lc_val)

        # Renormalizar para compensar truncado
        total = float(matriz.sum())
        if total > 0.0:
            matriz /= total

        return matriz

    def predecir(self, local: str, visitante: str) -> dict[str, Any]:
        """
        Genera distribución de probabilidades para un partido.

        Interfaz idéntica a ModeloDixonColes.predecir() para uso transparente
        en el ensamble BMA. Si algún equipo es desconocido, usa fallback a
        la media de liga (parámetros 0.0 en log-espacio).

        Parámetros:
            local: Nombre normalizado del equipo local.
            visitante: Nombre normalizado del equipo visitante.

        Retorna:
            Diccionario con:
            - lambda_local, lambda_visitante, lambda_corr
            - prob_local, prob_empate, prob_visitante  (1X2, suman a 1)
            - over_1_5, over_2_5, over_3_5, under_2_5
            - btts  (ambos equipos marcan ≥ 1 gol)
            - marcador_exacto: dict {"i-j": prob}
            - matriz_marcadores: lista de listas (serializable a JSON)
        """
        if not self._entrenado:
            raise RuntimeError(
                "El modelo debe entrenarse antes de predecir. Llama a ajustar()."
            )

        # Parámetros con fallback a media de liga (0.0 en log-espacio)
        alpha_l = self._alpha.get(str(local), 0.0)
        beta_l = self._beta.get(str(local), 0.0)
        alpha_v = self._alpha.get(str(visitante), 0.0)
        beta_v = self._beta.get(str(visitante), 0.0)

        l1 = float(np.exp(alpha_l + beta_v + self._gamma))
        l2 = float(np.exp(alpha_v + beta_l))
        lc = self._lambda_corr

        matriz = self.obtener_matriz_marcadores(l1, l2, lc)
        mg = self._max_goles
        goles_idx = np.arange(mg + 1)

        # --- 1X2 ---
        prob_local = float(np.sum(np.tril(matriz, -1)))     # i > j
        prob_visitante = float(np.sum(np.triu(matriz, 1)))  # j > i
        prob_empate = float(np.trace(matriz))               # i == j

        # --- Over / Under ---
        total_goles_mat = goles_idx[:, None] + goles_idx[None, :]
        over_1_5 = float(np.sum(matriz[total_goles_mat > 1.5]))
        over_2_5 = float(np.sum(matriz[total_goles_mat > 2.5]))
        over_3_5 = float(np.sum(matriz[total_goles_mat > 3.5]))
        under_2_5 = float(np.sum(matriz[total_goles_mat < 2.5]))

        # --- BTTS (ambos equipos marcan ≥ 1 gol) ---
        # P(local=0) = Σ_j P(0,j); P(visit=0) = Σ_i P(i,0); P(0,0) = P(0,0)
        btts = float(
            1.0
            - float(np.sum(matriz[0, :]))
            - float(np.sum(matriz[:, 0]))
            + float(matriz[0, 0])
        )
        btts = max(0.0, min(1.0, btts))

        # --- Marcadores exactos ---
        marcador_exacto: dict[str, float] = {}
        for i in range(mg + 1):
            for j in range(mg + 1):
                p = float(matriz[i, j])
                if p >= 1e-6:
                    marcador_exacto[f"{i}-{j}"] = round(p, 8)

        return {
            "lambda_local": l1,
            "lambda_visitante": l2,
            "lambda_corr": lc,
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
        }

    # ------------------------------------------------------------------
    # Validación
    # ------------------------------------------------------------------

    def validar_modelo(self) -> dict[str, Any]:
        """
        Verifica propiedades estadísticas del modelo entrenado.

        Comprueba:
        - suma_alpha ≈ 0  (sum-to-zero constraint)
        - suma_beta  ≈ 0
        - lambda_corr dentro del rango configurado
        - La matriz de un partido promedio suma a 1.0

        Retorna:
            Diccionario con 'valido' (bool), 'avisos' (lista) y estadísticas.
        """
        if not self._entrenado:
            return {"valido": False, "motivo": "Modelo no entrenado", "avisos": []}

        avisos: list[str] = []

        suma_alpha = float(sum(self._alpha.values()))
        if abs(suma_alpha) > 0.5:
            avisos.append(f"suma_alpha={suma_alpha:.4f} (esperado ≈ 0)")

        suma_beta = float(sum(self._beta.values()))
        if abs(suma_beta) > 0.5:
            avisos.append(f"suma_beta={suma_beta:.4f} (esperado ≈ 0)")

        if not (self._lc_min <= self._lambda_corr <= self._lc_max):
            avisos.append(
                f"lambda_corr={self._lambda_corr:.4f} "
                f"fuera de [{self._lc_min}, {self._lc_max}]"
            )

        try:
            l1 = float(np.exp(self._gamma))  # equipo promedio vs promedio
            l2 = 1.0
            matriz = self.obtener_matriz_marcadores(l1, l2, self._lambda_corr)
            suma_matriz = float(np.sum(matriz))
            if abs(suma_matriz - 1.0) > 0.01:
                avisos.append(f"suma_matriz={suma_matriz:.6f} (esperado ≈ 1.0)")
        except Exception as exc:
            avisos.append(f"Error generando matriz de prueba: {exc}")

        return {
            "valido": len(avisos) == 0,
            "avisos": avisos,
            "suma_alpha": suma_alpha,
            "suma_beta": suma_beta,
            "lambda_corr": self._lambda_corr,
            "gamma": self._gamma,
            "n_equipos": len(self._equipos),
            "metricas": self._metricas,
        }

    # ------------------------------------------------------------------
    # Persistencia (InstantaneaModelo ORM)
    # ------------------------------------------------------------------

    def guardar_instantanea(self, sesion: Any, liga_id: str) -> int:
        """
        Persiste los parámetros del modelo en la tabla ``instantaneas_modelo``.

        Parámetros:
            sesion: Sesión SQLAlchemy activa con el esquema creado.
            liga_id: Identificador de la liga.

        Retorna:
            ID del registro creado en la base de datos.
        """
        if not self._entrenado:
            raise RuntimeError("No se puede guardar un modelo no entrenado")

        parametros = {
            "alpha": self._alpha,
            "beta": self._beta,
            "gamma": self._gamma,
            "lambda_corr": self._lambda_corr,
            "equipos": self._equipos,
            "n_partidos_equipo": self._n_partidos_equipo,
            "config": {
                "regularizacion_lambda": self._regularizacion,
                "k_contraccion": self._k_contraccion,
                "max_goles_matriz": self._max_goles,
                "limites_lambda_corr": [self._lc_min, self._lc_max],
            },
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
            "Instantánea guardada: modelo={} liga={} id={} λc={:.4f}",
            self.NOMBRE, liga_id, snap.id, self._lambda_corr,
        )
        return int(snap.id)

    def cargar_instantanea(self, sesion: Any, liga_id: str) -> "ModeloPoissonBivariado":
        """
        Carga la instantánea más reciente del modelo para la liga indicada.

        Parámetros:
            sesion: Sesión SQLAlchemy activa con el esquema creado.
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
        self._alpha = params["alpha"]
        self._beta = params["beta"]
        self._gamma = float(params["gamma"])
        self._lambda_corr = float(params["lambda_corr"])
        self._equipos = params["equipos"]
        self._n_partidos_equipo = params.get("n_partidos_equipo", {})
        self._liga = str(liga_id)
        self._entrenado = True

        if snap.metricas_json:
            try:
                self._metricas = json.loads(snap.metricas_json)
            except json.JSONDecodeError:
                self._metricas = {}

        logger.info(
            "Instantánea cargada: modelo={} liga={} λc={:.4f}",
            self.NOMBRE, liga_id, self._lambda_corr,
        )
        return self


if __name__ == "__main__":
    """CLI para entrenar Poisson Bivariado desde la base de datos."""
    import argparse
    import pandas as pd
    import yaml
    from motor.base_datos import obtener_motor, obtener_sesion, Partido

    parser = argparse.ArgumentParser(description="Entrenar modelo Poisson Bivariado")
    parser.add_argument("--liga", default=None, help="Liga a entrenar. Todas si se omite.")
    args = parser.parse_args()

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
                modelo = ModeloPoissonBivariado(cfg)
                modelo.ajustar(df_liga, liga=liga_id)
                snap_id = modelo.guardar_instantanea(sesion, liga_id)
                logger.info("Modelo {} entrenado y guardado para liga={} (snap_id={})", modelo.NOMBRE, liga_id, snap_id)
            sesion.commit()
