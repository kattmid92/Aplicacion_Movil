"""
Modelo Dixon-Coles del Sistema Probabilístico de Fútbol v3.0.

Implementa el modelo de Dixon & Coles (1997) con extensiones modernas:
- Parámetros de ataque (α) y defensa (β) por equipo con prior regularizante
- Factor de ventaja local (γ) estimado por liga
- Corrección de dependencia para marcadores bajos (ρ) vía función τ
- Decay temporal exponencial con vida media configurable por liga
- Optimización por máxima verosimilitud penalizada (scipy.optimize L-BFGS-B)
- Contracción bayesiana hacia prior de liga (factor k_contraccion)
- Cálculo de matriz de probabilidades conjuntas hasta max_goles_matriz
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd
from loguru import logger
from scipy.optimize import minimize
from scipy.special import gammaln
from scipy.stats import poisson

from motor.base_datos import InstantaneaModelo


def _ahora_utc() -> datetime:
    """Retorna el instante actual en UTC sin información de zona horaria (naive)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ------------------------------------------------------------------
# Funciones auxiliares de módulo
# ------------------------------------------------------------------


def _log_factorial(n: int) -> float:
    """
    Log-factorial para log-verosimilitud Poisson.

    Parámetros:
        n: Entero no negativo.
    Retorna:
        log(n!) calculado con gammaln para precisión numérica.
    """
    return float(gammaln(int(n) + 1))


def _calcular_pesos(df: pd.DataFrame, vida_media_dias: float = 60.0) -> np.ndarray:
    """
    Calcula pesos de decay temporal exponencial para cada partido.

    La ponderación sigue w_t = exp(-log(2) * delta_días / vida_media),
    de forma que el partido más reciente tiene peso 1.0 y un partido
    a ``vida_media_dias`` días de antigüedad tiene peso 0.5.

    Parámetros:
        df: DataFrame con columna ``fecha_utc`` (opcional).
        vida_media_dias: Días hasta que el peso cae a 0.5.

    Retorna:
        Array numpy de pesos, uno por fila. Devuelve unos si no hay
        columna de fecha o si ocurre algún error de parseo.
    """
    n = len(df)
    if "fecha_utc" not in df.columns:
        return np.ones(n)
    try:
        fechas = pd.to_datetime(df["fecha_utc"], errors="coerce", utc=True)
        fecha_max = fechas.max()
        deltas_dias = (fecha_max - fechas).dt.total_seconds() / 86400.0
        deltas_num = pd.to_numeric(deltas_dias, errors="coerce").fillna(0.0).values
        pesos = np.exp(-np.log(2.0) * deltas_num / vida_media_dias)
        pesos = np.where(np.isfinite(pesos), pesos, 1.0)
        return pesos.astype(float)
    except Exception:
        return np.ones(n)


# ------------------------------------------------------------------
# Clase principal
# ------------------------------------------------------------------


class ModeloDixonColes:
    """
    Modelo Dixon-Coles (1997) con decay temporal y corrección de baja puntuación.

    Es el primer componente del ensemble BMA del sistema. Estima parámetros
    de ataque (α) y defensa (β) por equipo, ventaja local (γ) y correlación
    de marcadores bajos (ρ) mediante máxima verosimilitud penalizada.
    """

    VERSION = "3.0"
    NOMBRE = "dixon_coles"

    def __init__(self, config: dict[str, Any]) -> None:
        """
        Inicializa el modelo con la sección 'dixon_coles' de config.yaml.

        Parámetros:
            config: Diccionario de configuración. Si contiene la clave
                    'dixon_coles', se usa esa sub-sección; si no, se
                    interpreta el dict completo como parámetros del modelo.
        """
        cfg = config.get("dixon_coles", config)
        self._regularizacion: float = float(cfg.get("regularizacion_lambda", 0.001))
        self._k_contraccion: float = float(cfg.get("k_contraccion", 5))
        self._max_goles: int = int(cfg.get("max_goles_matriz", 10))
        limites_rho = cfg.get("limites_rho", [-0.99, 0.99])
        self._rho_min: float = float(limites_rho[0])
        self._rho_max: float = float(limites_rho[1])

        # Estado del modelo (se llena en ajustar / cargar_instantanea)
        self._equipos: list[str] = []
        self._alpha: dict[str, float] = {}          # parámetros de ataque
        self._beta: dict[str, float] = {}           # parámetros de defensa
        self._gamma: float = 0.0                    # ventaja local (log-espacio)
        self._rho: float = 0.0                      # correlación baja puntuación
        self._liga: str = ""
        self._entrenado: bool = False
        self._n_partidos_equipo: dict[str, int] = {}
        self._metricas: dict[str, Any] = {}

    # ------------------------------------------------------------------
    # Función τ — corrección Dixon-Coles para marcadores bajos
    # ------------------------------------------------------------------

    def tau(
        self,
        goles_local: int,
        goles_visitante: int,
        rho: float,
        lambda_l: float | None = None,
        lambda_v: float | None = None,
    ) -> float:
        """
        Factor de corrección de dependencia para marcadores bajos (Dixon & Coles 1997).

        Para marcadores con ≥ 2 goles en total el factor es 1.0 (sin corrección).
        Para (0,0), (1,0), (0,1) y (1,1) aplica un ajuste proporcional a ρ
        y a las tasas esperadas λ_l y λ_v.

        Parámetros:
            goles_local: Goles del equipo local (entero ≥ 0).
            goles_visitante: Goles del equipo visitante (entero ≥ 0).
            rho: Parámetro de correlación ρ ∈ [rho_min, rho_max].
            lambda_l: Tasa esperada local λ_l (necesaria para (0,0) y (0,1)).
            lambda_v: Tasa esperada visitante λ_v (necesaria para (0,0) y (1,0)).

        Retorna:
            Factor τ. Valores < 1 reducen probabilidad; > 1 la aumentan.
        """
        i, j = int(goles_local), int(goles_visitante)
        ll = float(lambda_l) if lambda_l is not None else 1.0
        lv = float(lambda_v) if lambda_v is not None else 1.0

        if i == 0 and j == 0:
            return 1.0 - ll * lv * rho
        if i == 1 and j == 0:
            return 1.0 + lv * rho
        if i == 0 and j == 1:
            return 1.0 + ll * rho
        if i == 1 and j == 1:
            return 1.0 - rho
        return 1.0

    # ------------------------------------------------------------------
    # Log-verosimilitud negativa penalizada
    # ------------------------------------------------------------------

    def log_verosimilitud(
        self,
        params: np.ndarray,
        df: pd.DataFrame,
        equipos: list[str],
        pesos: np.ndarray,
    ) -> float:
        """
        Calcula la log-verosimilitud negativa penalizada del modelo.

        El vector ``params`` tiene la forma:
            [alpha_0, …, alpha_{N-1}, beta_0, …, beta_{N-1}, gamma, rho]

        La penalización L2 actúa sobre todos los parámetros de ataque y defensa.

        Parámetros:
            params: Array numpy de parámetros del modelo (2N + 2 elementos).
            df: DataFrame con columnas equipo_local_id, equipo_visitante_id,
                goles_local, goles_visitante.
            equipos: Lista ordenada de equipos (longitud N).
            pesos: Array de pesos de decay temporal (longitud = len(df)).

        Retorna:
            Escalar float: log-verosimilitud negativa penalizada a minimizar.
        """
        n = len(equipos)
        idx = {e: i for i, e in enumerate(equipos)}
        alpha = params[:n]
        beta = params[n: 2 * n]
        gamma = params[2 * n]
        rho = float(np.clip(params[2 * n + 1], self._rho_min, self._rho_max))

        log_lik = 0.0
        filas = list(df.itertuples(index=False))

        for k, fila in enumerate(filas):
            local = str(getattr(fila, "equipo_local_id"))
            visitante = str(getattr(fila, "equipo_visitante_id"))
            gl = int(getattr(fila, "goles_local"))
            gv = int(getattr(fila, "goles_visitante"))
            w = float(pesos[k])

            if local not in idx or visitante not in idx:
                continue

            i_l = idx[local]
            i_v = idx[visitante]

            lambda_l = float(np.exp(alpha[i_l] + beta[i_v] + gamma))
            lambda_v = float(np.exp(alpha[i_v] + beta[i_l]))

            tau_val = self.tau(gl, gv, rho, lambda_l, lambda_v)
            if tau_val <= 0.0:
                return 1e12   # parámetros inválidos → penalización fuerte

            log_tau = np.log(tau_val)
            log_p_l = gl * np.log(max(lambda_l, 1e-10)) - lambda_l - _log_factorial(gl)
            log_p_v = gv * np.log(max(lambda_v, 1e-10)) - lambda_v - _log_factorial(gv)

            log_lik += w * (log_tau + log_p_l + log_p_v)

        reg = self._regularizacion * (float(np.sum(alpha ** 2)) + float(np.sum(beta ** 2)))
        return -log_lik + reg

    # ------------------------------------------------------------------
    # Entrenamiento
    # ------------------------------------------------------------------

    def ajustar(self, df_partidos: pd.DataFrame, liga: str) -> None:
        """
        Ajusta los parámetros del modelo por MLE con decay temporal.

        El DataFrame debe contener al menos las columnas:
            equipo_local_id, equipo_visitante_id, goles_local, goles_visitante.
        La columna ``fecha_utc`` es opcional pero mejora el ajuste mediante
        la ponderación temporal exponencial.

        Después de la optimización aplica:
        1. Centrado de alpha y beta en 0 (normalización sum-to-zero).
        2. Contracción bayesiana hacia la media de liga según n_partidos y k_contraccion.

        Parámetros:
            df_partidos: DataFrame de historial de partidos.
            liga: Identificador de la liga (para logs e instantáneas).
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

        # Conteo de partidos por equipo (para contracción)
        for e in self._equipos:
            self._n_partidos_equipo[e] = int(
                (df_partidos["equipo_local_id"].astype(str) == e).sum()
                + (df_partidos["equipo_visitante_id"].astype(str) == e).sum()
            )

        # Pesos de decay temporal
        pesos = _calcular_pesos(df_partidos)

        df_trabajo = df_partidos.copy()
        df_trabajo["equipo_local_id"] = df_trabajo["equipo_local_id"].astype(str)
        df_trabajo["equipo_visitante_id"] = df_trabajo["equipo_visitante_id"].astype(str)

        # Parámetros iniciales: todo cero salvo gamma pequeño positivo
        params0 = np.zeros(2 * n + 2)
        params0[2 * n] = 0.1     # gamma inicial: ligera ventaja local

        # Límites: rho acotado en [rho_min, rho_max]; resto sin límites
        bounds = [(None, None)] * (2 * n + 1) + [(self._rho_min, self._rho_max)]

        logger.info(
            "Ajustando Dixon-Coles: liga={} equipos={} partidos={}",
            liga, n, len(df_trabajo),
        )

        resultado = minimize(
            fun=self.log_verosimilitud,
            x0=params0,
            args=(df_trabajo, self._equipos, pesos),
            method="L-BFGS-B",
            bounds=bounds,
            options={"maxiter": 5000, "ftol": 1e-9, "gtol": 1e-6},
        )

        if not resultado.success:
            logger.warning(
                "Optimización DC no convergió completamente (liga={}): {}",
                liga, resultado.message,
            )

        params_opt = resultado.x
        alpha_raw = params_opt[:n]
        beta_raw = params_opt[n: 2 * n]
        gamma_opt = float(params_opt[2 * n])
        rho_opt = float(np.clip(params_opt[2 * n + 1], self._rho_min, self._rho_max))

        # 1. Centrar en 0 (sum-to-zero constraint)
        alpha_opt = alpha_raw - alpha_raw.mean()
        beta_opt = beta_raw - beta_raw.mean()

        # 2. Contracción bayesiana hacia media de liga (0.0 en log-espacio)
        for i, equipo in enumerate(self._equipos):
            n_eq = self._n_partidos_equipo.get(equipo, 0)
            w_contr = n_eq / (n_eq + self._k_contraccion)
            self._alpha[equipo] = float(w_contr * alpha_opt[i])
            self._beta[equipo] = float(w_contr * beta_opt[i])

        self._gamma = gamma_opt
        self._rho = rho_opt
        self._entrenado = True

        # Métricas de calidad del ajuste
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
        }

        logger.info(
            "Dixon-Coles ajustado: liga={} equipos={} NLL={:.4f} AIC={:.2f} convergió={}",
            liga, n, nll_final, aic, bool(resultado.success),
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
            features_df: Sin efecto en Dixon-Coles; se ignora por compatibilidad.
            liga: Identificador de la liga.
        """
        self.ajustar(partidos_df, liga)

    # ------------------------------------------------------------------
    # Predicción
    # ------------------------------------------------------------------

    def obtener_matriz_marcadores(
        self,
        lambda_l: float,
        lambda_v: float,
        rho: float | None = None,
        max_goles: int | None = None,
    ) -> np.ndarray:
        """
        Calcula la matriz de probabilidades conjuntas P(G_L = i, G_V = j).

        Parte del producto de distribuciones Poisson independientes y aplica
        la corrección τ de Dixon-Coles para marcadores i+j ≤ 2.
        La matriz resultante se renormaliza para que su suma sea exactamente 1.

        Parámetros:
            lambda_l: Tasa esperada de goles local (λ_l > 0).
            lambda_v: Tasa esperada de goles visitante (λ_v > 0).
            rho: Parámetro de correlación ρ. Usa self._rho si es None.
            max_goles: Truncado de la matriz. Usa self._max_goles si es None.

        Retorna:
            Matriz numpy de forma (max_goles+1) × (max_goles+1) con probabilidades.
        """
        rho_val = rho if rho is not None else self._rho
        mg = max_goles if max_goles is not None else self._max_goles

        goles = np.arange(mg + 1)
        p_local = poisson.pmf(goles, max(lambda_l, 1e-10))
        p_visit = poisson.pmf(goles, max(lambda_v, 1e-10))

        # Producto exterior: independencia sin corrección
        matriz = np.outer(p_local, p_visit)

        # Corrección τ para (0,0), (1,0), (0,1) y (1,1)
        for i in range(min(2, mg + 1)):
            for j in range(min(2, mg + 1)):
                if i + j <= 2:
                    tau_corr = self.tau(i, j, rho_val, lambda_l, lambda_v)
                    if tau_corr > 0.0:
                        matriz[i, j] *= tau_corr
                    else:
                        matriz[i, j] = 0.0

        # Renormalizar
        total = float(matriz.sum())
        if total > 0.0:
            matriz /= total

        return matriz

    def predecir(self, local: str, visitante: str) -> dict[str, Any]:
        """
        Genera distribución de probabilidades para un partido.

        Si alguno de los equipos es desconocido, usa fallback a media de liga
        (parámetros 0.0 en log-espacio, equivalente a equipo promedio).

        Parámetros:
            local: Nombre normalizado del equipo local.
            visitante: Nombre normalizado del equipo visitante.

        Retorna:
            Diccionario con:
            - lambda_local, lambda_visitante, rho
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

        lambda_l = float(np.exp(alpha_l + beta_v + self._gamma))
        lambda_v = float(np.exp(alpha_v + beta_l))

        matriz = self.obtener_matriz_marcadores(lambda_l, lambda_v, self._rho)
        mg = self._max_goles
        goles_idx = np.arange(mg + 1)

        # --- 1X2 ---
        prob_local = float(np.sum(np.tril(matriz, -1)))    # local gana (i > j)
        prob_visitante = float(np.sum(np.triu(matriz, 1))) # visitante gana (j > i)
        prob_empate = float(np.trace(matriz))              # empate (i == j)

        # --- Over / Under ---
        total_goles_mat = goles_idx[:, None] + goles_idx[None, :]
        over_1_5 = float(np.sum(matriz[total_goles_mat > 1.5]))
        over_2_5 = float(np.sum(matriz[total_goles_mat > 2.5]))
        over_3_5 = float(np.sum(matriz[total_goles_mat > 3.5]))
        under_2_5 = float(np.sum(matriz[total_goles_mat < 2.5]))

        # --- BTTS (ambos equipos marcan) ---
        # btts = 1 - P(goles_local=0) - P(goles_visitante=0) + P(0,0)
        btts = float(
            1.0
            - float(np.sum(matriz[0, :]))  # local no marca
            - float(np.sum(matriz[:, 0]))  # visitante no marca
            + float(matriz[0, 0])          # evitar doble conteo
        )
        btts = max(0.0, min(1.0, btts))

        # --- Marcadores exactos ---
        marcador_exacto: dict[str, float] = {}
        for i in range(mg + 1):
            for j in range(mg + 1):
                prob_ij = float(matriz[i, j])
                if prob_ij >= 1e-6:
                    marcador_exacto[f"{i}-{j}"] = round(prob_ij, 8)

        return {
            "lambda_local": lambda_l,
            "lambda_visitante": lambda_v,
            "rho": self._rho,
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
        - Suma de alphas ≈ 0  (sum-to-zero constraint)
        - Suma de betas ≈ 0
        - Rho dentro del rango configurado
        - Gamma no negativo (ventaja local positiva)
        - La matriz de marcadores de un partido «promedio» suma a 1.0

        Retorna:
            Diccionario con clave 'valido' (bool), 'avisos' (lista de strings)
            y estadísticas de diagnóstico.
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

        if not (self._rho_min <= self._rho <= self._rho_max):
            avisos.append(
                f"rho={self._rho:.4f} fuera de [{self._rho_min}, {self._rho_max}]"
            )

        if self._gamma < -0.5:
            avisos.append(f"gamma={self._gamma:.4f} muy negativo (inusual)")

        # Verificar que la matriz de un partido medio suma a 1
        try:
            lambda_l = float(np.exp(self._gamma))   # equipo promedio vs promedio
            lambda_v = 1.0
            matriz = self.obtener_matriz_marcadores(lambda_l, lambda_v, self._rho)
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
            "rho": self._rho,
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
            ID (entero) del registro creado en la base de datos.
        """
        if not self._entrenado:
            raise RuntimeError("No se puede guardar un modelo no entrenado")

        parametros = {
            "alpha": self._alpha,
            "beta": self._beta,
            "gamma": self._gamma,
            "rho": self._rho,
            "equipos": self._equipos,
            "n_partidos_equipo": self._n_partidos_equipo,
            "config": {
                "regularizacion_lambda": self._regularizacion,
                "k_contraccion": self._k_contraccion,
                "max_goles_matriz": self._max_goles,
                "limites_rho": [self._rho_min, self._rho_max],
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
            "Instantánea guardada: modelo={} liga={} id={}",
            self.NOMBRE, liga_id, snap.id,
        )
        return int(snap.id)

    def cargar_instantanea(self, sesion: Any, liga_id: str) -> "ModeloDixonColes":
        """
        Carga los parámetros de la instantánea más reciente para una liga.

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
        self._rho = float(params["rho"])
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
            "Instantánea cargada: modelo={} liga={} entrenado_en={}",
            self.NOMBRE, liga_id, snap.entrenado_en,
        )
        return self


if __name__ == "__main__":
    """CLI para entrenar Dixon-Coles desde la base de datos."""
    import argparse
    import pandas as pd
    import yaml
    from motor.base_datos import obtener_motor, obtener_sesion, Partido

    parser = argparse.ArgumentParser(description="Entrenar modelo Dixon-Coles")
    parser.add_argument("--liga", default=None, help="Liga a entrenar (ej: ENG_PL). Todas si se omite.")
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
                modelo = ModeloDixonColes(cfg)
                modelo.ajustar(df_liga, liga=liga_id)
                snap_id = modelo.guardar_instantanea(sesion, liga_id)
                logger.info("Modelo {} entrenado y guardado para liga={} (snap_id={})", modelo.NOMBRE, liga_id, snap_id)
            sesion.commit()
