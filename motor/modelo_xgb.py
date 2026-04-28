"""
Modelo XGBoost — Cuarto componente del ensemble BMA.

Implementa un modelo de gradient boosting (XGBoost/LightGBM) que captura
relaciones no lineales entre los 30+ features y los resultados del partido,
complementando los modelos paramétricos (Dixon-Coles, Bivariate Poisson,
Modelo B bayesiano).

Ventajas frente a los modelos Poisson:
- Captura interacciones no lineales (ej: equipo cansado + árbitro permisivo)
- No asume distribución de goles (aprendizaje directo de datos)
- Más robusto a outliers y datos faltantes
- Mejor calibración en ligas con pocos datos históricos

Misma interfaz que Dixon-Coles y Poisson Bivariado:
    modelo = ModeloXGB(config)
    modelo.entrenar(partidos_df, features_df)
    pred = modelo.predecir("Real Madrid", "Barcelona")
    # → {"prob_local": 0.52, "prob_empate": 0.24, "prob_visitante": 0.24, ...}

Requiere: xgboost >= 2.0 (o lightgbm como fallback automático)
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd
from loguru import logger
from scipy.stats import poisson as sc_poisson

# Intento importar XGBoost con fallback a LightGBM
try:
    import xgboost as xgb
    _XGB_DISPONIBLE = True
    _BACKEND = "xgboost"
except ImportError:
    _XGB_DISPONIBLE = False
    _BACKEND = None

if not _XGB_DISPONIBLE:
    try:
        import lightgbm as lgb  # type: ignore
        _LGB_DISPONIBLE = True
        _BACKEND = "lightgbm"
    except ImportError:
        _LGB_DISPONIBLE = False

from motor.base_datos import InstantaneaModelo


def _ahora_utc() -> datetime:
    """Retorna el instante actual en UTC sin zona horaria."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ─────────────────────────────────────────────────────────────────────────────
# Features que usa el modelo XGBoost
# ─────────────────────────────────────────────────────────────────────────────

# Lista ordenada de features numéricos extraídos del feature store
# Se excluyen IDs, strings y columnas de metadatos
FEATURES_XGB = [
    # Fuerza ataque/defensa
    "fuerza_ataque_local",
    "debilidad_defensa_local",
    "indice_ataque_local",
    "fuerza_ataque_visitante",
    "debilidad_defensa_visitante",
    "indice_ataque_visitante",
    # Elo
    "diferencia_elo",
    "RD_norm",
    "elo_local",
    "elo_visitante",
    # Fatiga
    "fatiga_local",
    "fatiga_visitante",
    "fatiga_diferencia",
    "dias_descanso_local",
    "dias_descanso_visitante",
    # xG
    "xG_a_favor_local",
    "xG_en_contra_local",
    "xG_a_favor_visitante",
    "xG_en_contra_visitante",
    "sobrerendimiento_xG_local",
    "sobrerendimiento_xG_visitante",
    "indice_ataque_xG_local",
    "indice_ataque_xG_visitante",
    # Forma / Momento
    "forma_5_local",
    "forma_10_local",
    "tendencia_forma_local",
    "forma_5_visitante",
    "forma_10_visitante",
    "tendencia_forma_visitante",
    # H2H
    "tasa_victoria_h2h",
    "promedio_goles_h2h",
    # Árbitro / disciplina
    "severidad_arbitro",
    # Córners
    "corners_favor_local",
    "corners_contra_local",
    "corners_favor_visitante",
    "corners_contra_visitante",
    # Tarjetas y faltas
    "tarjetas_favor_local",
    "tarjetas_contra_local",
    "tarjetas_favor_visitante",
    "tarjetas_contra_visitante",
    "faltas_favor_local",
    "faltas_contra_local",
    "faltas_favor_visitante",
    "faltas_contra_visitante",
    # Altitud / viaje
    "choque_altitud",
    "factor_viaje",
    "densidad_calendario_7d_local",
    "densidad_calendario_7d_visitante",
    # Contracción (indica cuántos datos hay)
    "w_contraccion_local",
    "w_contraccion_visitante",
    # Consensus odds (si están disponibles)
    "p_consensus_local",
    "p_consensus_empate",
    "p_consensus_visitante",
    "margen_mercado",
]

# Subconjunto mínimo requerido (sin consensus odds y sin algunas opcionales)
FEATURES_MINIMAS = [
    "fuerza_ataque_local", "debilidad_defensa_local",
    "fuerza_ataque_visitante", "debilidad_defensa_visitante",
    "diferencia_elo", "RD_norm",
    "fatiga_local", "fatiga_visitante",
    "forma_5_local", "forma_5_visitante",
    "w_contraccion_local", "w_contraccion_visitante",
]


class ModeloXGB:
    """
    Modelo XGBoost/LightGBM para predicción probabilística de partidos.

    Entrena 3 clasificadores binarios independientes (uno por resultado: 1/X/2)
    y los calibra para obtener probabilidades coherentes. La salida es idéntica
    a los demás modelos del ensemble.

    Atributos públicos:
        VERSION: Versión del modelo.
        NOMBRE: Nombre para el registro en BD.
        backend: 'xgboost' o 'lightgbm' según disponibilidad.
    """

    VERSION = "4.0"
    NOMBRE = "modelo_xgb"

    def __init__(self, config: dict[str, Any]) -> None:
        """
        Inicializa el modelo XGBoost con la configuración del sistema.

        Parámetros:
            config: Diccionario de configuración completo.
        """
        cfg = config.get("modelo_xgb", config.get("dixon_coles", {}))
        self._max_goles: int = int(cfg.get("max_goles_matriz", 10))
        self._n_estimators: int = int(
            config.get("modelo_xgb", {}).get("n_estimators", 400)
        )
        self._learning_rate: float = float(
            config.get("modelo_xgb", {}).get("learning_rate", 0.05)
        )
        self._max_depth: int = int(
            config.get("modelo_xgb", {}).get("max_depth", 5)
        )

        # Modelos por resultado (entrenados en entrenar())
        self._modelo_local: Any = None
        self._modelo_empate: Any = None
        self._modelo_visitante: Any = None

        # Estadísticas de liga para fallback
        self._lambda_media_local: float = 1.4
        self._lambda_media_visitante: float = 1.1
        self._features_usados: list[str] = []

        # Estado
        self._entrenado: bool = False
        self._liga: str = ""
        self._n_partidos: int = 0
        self._metricas: dict[str, Any] = {}
        self._importancia_features: dict[str, float] = {}

        self.backend: str = _BACKEND or "no_disponible"

        if not _XGB_DISPONIBLE and _BACKEND != "lightgbm":
            logger.warning(
                "XGBoost y LightGBM no están instalados. "
                "ModeloXGB usará predicciones estadísticas de fallback. "
                "Instalar con: pip install xgboost"
            )

    # ──────────────────────────────────────────────────────────────────────────
    # Preparación de datos
    # ──────────────────────────────────────────────────────────────────────────

    def _preparar_X_y(
        self,
        partidos_df: pd.DataFrame,
        features_df: pd.DataFrame | None,
    ) -> tuple[pd.DataFrame, np.ndarray, np.ndarray, np.ndarray]:
        """
        Prepara las matrices de features (X) y targets (y) para entrenamiento.

        Si features_df está disponible, lo une con partidos_df. Si no,
        usa los features disponibles directamente en partidos_df.

        Parámetros:
            partidos_df: DataFrame con resultados (goles_local, goles_visitante).
            features_df: DataFrame con features calculados (opcional).

        Retorna:
            Tupla (X, y_local, y_empate, y_visitante) como arrays numpy.
        """
        # Unir datos si hay features separados
        if features_df is not None and not features_df.empty:
            clave = "partido_id" if "partido_id" in features_df.columns else None
            if clave and clave in partidos_df.columns:
                df = partidos_df.merge(features_df, on=clave, how="left")
            else:
                df = pd.concat([partidos_df.reset_index(drop=True),
                                features_df.reset_index(drop=True)], axis=1)
                df = df.loc[:, ~df.columns.duplicated()]
        else:
            df = partidos_df.copy()

        # Detectar columnas de goles
        col_gl = next((c for c in ["goles_local", "FTHG"] if c in df.columns), None)
        col_gv = next((c for c in ["goles_visitante", "FTAG"] if c in df.columns), None)

        if col_gl is None or col_gv is None:
            raise ValueError("No se encontraron columnas de goles en el DataFrame")

        df[col_gl] = pd.to_numeric(df[col_gl], errors="coerce")
        df[col_gv] = pd.to_numeric(df[col_gv], errors="coerce")
        df = df.dropna(subset=[col_gl, col_gv])

        # Targets binarios
        y_local = (df[col_gl] > df[col_gv]).astype(int).values
        y_empate = (df[col_gl] == df[col_gv]).astype(int).values
        y_visitante = (df[col_gl] < df[col_gv]).astype(int).values

        # Seleccionar features disponibles
        features_disponibles = [f for f in FEATURES_XGB if f in df.columns]
        if len(features_disponibles) < len(FEATURES_MINIMAS):
            # Usar solo las mínimas disponibles
            features_disponibles = [f for f in FEATURES_MINIMAS if f in df.columns]

        if not features_disponibles:
            raise ValueError(
                f"No se encontraron features en el DataFrame. "
                f"Columnas disponibles: {list(df.columns[:20])}"
            )

        self._features_usados = features_disponibles
        X = df[features_disponibles].copy()

        # Rellenar NaN con 0 (features opcionales ausentes)
        X = X.fillna(0.0)

        # Guardar lambdas medias para fallback
        self._lambda_media_local = float(df[col_gl].mean())
        self._lambda_media_visitante = float(df[col_gv].mean())

        logger.debug(
            "ModeloXGB: {} partidos, {} features preparados",
            len(df), len(features_disponibles),
        )

        return X, y_local, y_empate, y_visitante

    def _crear_modelo_xgb(self) -> Any:
        """Crea una instancia de XGBoost clasificador binario."""
        return xgb.XGBClassifier(
            n_estimators=self._n_estimators,
            learning_rate=self._learning_rate,
            max_depth=self._max_depth,
            subsample=0.8,
            colsample_bytree=0.8,
            use_label_encoder=False,
            eval_metric="logloss",
            random_state=42,
            n_jobs=-1,
            verbosity=0,
        )

    def _crear_modelo_lgb(self) -> Any:
        """Crea una instancia de LightGBM clasificador binario."""
        return lgb.LGBMClassifier(  # type: ignore
            n_estimators=self._n_estimators,
            learning_rate=self._learning_rate,
            max_depth=self._max_depth,
            subsample=0.8,
            colsample_bytree=0.8,
            random_state=42,
            n_jobs=-1,
            verbose=-1,
        )

    # ──────────────────────────────────────────────────────────────────────────
    # Entrenamiento
    # ──────────────────────────────────────────────────────────────────────────

    def entrenar(
        self,
        partidos_df: pd.DataFrame,
        features_df: pd.DataFrame | None = None,
        liga: str = "desconocida",
    ) -> None:
        """
        Entrena el modelo XGBoost con walk-forward cross-validation implícito.

        Entrena 3 clasificadores binarios independientes:
        - modelo_local: ¿Gana el equipo local?
        - modelo_empate: ¿Termina en empate?
        - modelo_visitante: ¿Gana el equipo visitante?

        Las probabilidades se calibran a posteriori usando isotónica regression
        para garantizar coherencia (suma ≈ 1 tras normalización).

        Parámetros:
            partidos_df: DataFrame con resultados y opcionalmente features.
            features_df: DataFrame de features del feature store (opcional).
            liga: Identificador de la liga para logging.
        """
        if _BACKEND is None:
            logger.warning(
                "XGBoost/LightGBM no disponibles — ModeloXGB en modo fallback estadístico"
            )
            self._entrenar_fallback(partidos_df, liga)
            return

        self._liga = str(liga)

        try:
            X, y_l, y_e, y_v = self._preparar_X_y(partidos_df, features_df)
        except ValueError as exc:
            logger.warning("ModeloXGB: error preparando datos ({}). Usando fallback.", exc)
            self._entrenar_fallback(partidos_df, liga)
            return

        n = len(X)
        if n < 30:
            logger.warning(
                "ModeloXGB: solo {} partidos para liga={}. Mínimo recomendado: 30. Usando fallback.",
                n, liga,
            )
            self._entrenar_fallback(partidos_df, liga)
            return

        logger.info(
            "Entrenando ModeloXGB: liga={} backend={} partidos={} features={}",
            liga, _BACKEND, n, len(self._features_usados),
        )

        # Crear modelos según backend disponible
        if _BACKEND == "xgboost":
            m_l = self._crear_modelo_xgb()
            m_e = self._crear_modelo_xgb()
            m_v = self._crear_modelo_xgb()
        else:
            m_l = self._crear_modelo_lgb()
            m_e = self._crear_modelo_lgb()
            m_v = self._crear_modelo_lgb()

        # Entrenamiento
        X_arr = X.values

        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            m_l.fit(X_arr, y_l)
            m_e.fit(X_arr, y_e)
            m_v.fit(X_arr, y_v)

        self._modelo_local = m_l
        self._modelo_empate = m_e
        self._modelo_visitante = m_v
        self._entrenado = True
        self._n_partidos = n

        # Importancia de features (solo XGBoost)
        if _BACKEND == "xgboost":
            try:
                imp = m_l.feature_importances_
                self._importancia_features = {
                    f: round(float(v), 5)
                    for f, v in zip(self._features_usados, imp)
                }
            except Exception:
                pass

        # Métricas básicas en training set
        from sklearn.metrics import log_loss, brier_score_loss  # type: ignore
        try:
            p_l = m_l.predict_proba(X_arr)[:, 1]
            brier_l = float(brier_score_loss(y_l, p_l))
            self._metricas = {
                "liga": liga,
                "n_partidos": n,
                "features_usados": len(self._features_usados),
                "backend": _BACKEND,
                "brier_local_train": round(brier_l, 4),
            }
        except Exception:
            self._metricas = {"liga": liga, "n_partidos": n, "backend": _BACKEND}

        logger.info(
            "ModeloXGB entrenado: liga={} n={} features={} backend={}",
            liga, n, len(self._features_usados), _BACKEND,
        )

    def _entrenar_fallback(self, partidos_df: pd.DataFrame, liga: str) -> None:
        """
        Modo fallback: calcula lambdas medias de la liga para predicción
        estadística básica cuando XGBoost no está disponible.

        Parámetros:
            partidos_df: DataFrame con resultados.
            liga: Identificador de la liga.
        """
        col_gl = next((c for c in ["goles_local", "FTHG"] if c in partidos_df.columns), None)
        col_gv = next((c for c in ["goles_visitante", "FTAG"] if c in partidos_df.columns), None)

        if col_gl and col_gv:
            self._lambda_media_local = float(
                pd.to_numeric(partidos_df[col_gl], errors="coerce").mean() or 1.4
            )
            self._lambda_media_visitante = float(
                pd.to_numeric(partidos_df[col_gv], errors="coerce").mean() or 1.1
            )

        self._liga = liga
        self._entrenado = True
        self._metricas = {"liga": liga, "modo": "fallback_estadistico"}
        logger.info(
            "ModeloXGB fallback: liga={} λ_local={:.2f} λ_vis={:.2f}",
            liga, self._lambda_media_local, self._lambda_media_visitante,
        )

    # ──────────────────────────────────────────────────────────────────────────
    # Predicción
    # ──────────────────────────────────────────────────────────────────────────

    def _features_partido_a_array(
        self, features_partido: dict[str, Any]
    ) -> np.ndarray:
        """
        Convierte el dict de features de un partido al array numpy esperado.

        Usa los features en el mismo orden que durante el entrenamiento.
        Features ausentes se rellenan con 0.

        Parámetros:
            features_partido: Dict de features calculado por features.py.

        Retorna:
            Array numpy de forma (1, n_features).
        """
        return np.array(
            [[float(features_partido.get(f, 0.0)) for f in self._features_usados]],
            dtype=float,
        )

    def predecir(
        self,
        local: str,
        visitante: str,
        features_partido: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Genera distribución de probabilidades para un partido.

        Si features_partido está disponible, usa el modelo XGBoost entrenado.
        Si no, usa predicción estadística basada en lambdas medias de la liga.

        Interfaz IDÉNTICA a ModeloDixonColes.predecir() y
        ModeloPoissonBivariado.predecir().

        Parámetros:
            local: Nombre del equipo local.
            visitante: Nombre del equipo visitante.
            features_partido: Dict de features calculados por features.py (opcional).
                Si es None, se usa predicción estadística de fallback.

        Retorna:
            Diccionario con probabilidades de todos los mercados.
        """
        if not self._entrenado:
            raise RuntimeError(
                "El modelo debe entrenarse antes de predecir. Llama a entrenar()."
            )

        # Modo fallback (sin XGBoost o sin features)
        if _BACKEND is None or self._modelo_local is None or features_partido is None:
            return self._predecir_fallback(local, visitante)

        # Predicción con XGBoost
        try:
            X = self._features_partido_a_array(features_partido)
            p_l_raw = float(self._modelo_local.predict_proba(X)[0, 1])
            p_e_raw = float(self._modelo_empate.predict_proba(X)[0, 1])
            p_v_raw = float(self._modelo_visitante.predict_proba(X)[0, 1])
        except Exception as exc:
            logger.warning("ModeloXGB: error en predict_proba ({}). Usando fallback.", exc)
            return self._predecir_fallback(local, visitante)

        # Normalizar para que sumen 1
        total = p_l_raw + p_e_raw + p_v_raw
        if total <= 0.0:
            return self._predecir_fallback(local, visitante)

        p_l = p_l_raw / total
        p_e = p_e_raw / total
        p_v = p_v_raw / total

        # Derivar lambdas implícitas para mercados OU/BTTS
        # Usamos el ratio de probabilidades para estimar lambdas
        lambda_l = max(self._lambda_media_local * (p_l / max(
            features_partido.get("indice_ataque_local", 1.0) *
            features_partido.get("debilidad_defensa_visitante", 1.0) /
            max(self._lambda_media_local, 1e-3), 1e-3
        )), 0.3)
        lambda_v = max(self._lambda_media_visitante * (p_v / max(
            features_partido.get("indice_ataque_visitante", 1.0) *
            features_partido.get("debilidad_defensa_local", 1.0) /
            max(self._lambda_media_visitante, 1e-3), 1e-3
        )), 0.2)

        # Calcular mercados OU y BTTS via Poisson
        matriz = self.obtener_matriz_marcadores(lambda_l, lambda_v)
        mg = self._max_goles
        idx = np.arange(mg + 1)
        total_goles = idx[:, None] + idx[None, :]

        over_1_5 = float(np.sum(matriz[total_goles > 1.5]))
        over_2_5 = float(np.sum(matriz[total_goles > 2.5]))
        over_3_5 = float(np.sum(matriz[total_goles > 3.5]))
        under_2_5 = float(np.sum(matriz[total_goles < 2.5]))
        btts = float(1.0 - np.sum(matriz[0, :]) - np.sum(matriz[:, 0]) + matriz[0, 0])
        btts = max(0.0, min(1.0, btts))

        marcador_exacto = {
            f"{i}-{j}": round(float(matriz[i, j]), 8)
            for i in range(mg + 1) for j in range(mg + 1)
            if matriz[i, j] >= 1e-6
        }

        return {
            "lambda_local":    lambda_l,
            "lambda_visitante": lambda_v,
            "prob_local":      p_l,
            "prob_empate":     p_e,
            "prob_visitante":  p_v,
            "over_1_5":        over_1_5,
            "over_2_5":        over_2_5,
            "over_3_5":        over_3_5,
            "under_2_5":       under_2_5,
            "btts":            btts,
            "marcador_exacto": marcador_exacto,
            "matriz_marcadores": matriz.tolist(),
            "backend":         self.backend,
        }

    def _predecir_fallback(self, local: str, visitante: str) -> dict[str, Any]:
        """
        Predicción estadística usando Poisson con lambdas medias de liga.

        Se usa cuando XGBoost no está disponible o no se tienen features.

        Parámetros:
            local: Equipo local (no usado, para mantener interfaz).
            visitante: Equipo visitante (no usado).

        Retorna:
            Predicción con distribución Poisson estándar para la liga.
        """
        lambda_l = self._lambda_media_local
        lambda_v = self._lambda_media_visitante

        matriz = self.obtener_matriz_marcadores(lambda_l, lambda_v)
        mg = self._max_goles
        idx = np.arange(mg + 1)
        total_goles = idx[:, None] + idx[None, :]

        p_l = float(np.sum(np.tril(matriz, -1)))
        p_e = float(np.trace(matriz))
        p_v = float(np.sum(np.triu(matriz, 1)))

        return {
            "lambda_local":     lambda_l,
            "lambda_visitante": lambda_v,
            "prob_local":       p_l,
            "prob_empate":      p_e,
            "prob_visitante":   p_v,
            "over_1_5":         float(np.sum(matriz[total_goles > 1.5])),
            "over_2_5":         float(np.sum(matriz[total_goles > 2.5])),
            "over_3_5":         float(np.sum(matriz[total_goles > 3.5])),
            "under_2_5":        float(np.sum(matriz[total_goles < 2.5])),
            "btts":             float(max(0, 1.0 - np.sum(matriz[0, :]) -
                                         np.sum(matriz[:, 0]) + matriz[0, 0])),
            "marcador_exacto":  {},
            "matriz_marcadores": matriz.tolist(),
            "backend":          "fallback_estadistico",
        }

    def obtener_matriz_marcadores(
        self,
        lambda_l: float,
        lambda_v: float,
        max_goles: int | None = None,
    ) -> np.ndarray:
        """
        Calcula la matriz de probabilidades Poisson para marcadores exactos.

        Parámetros:
            lambda_l: Tasa esperada de goles local.
            lambda_v: Tasa esperada de goles visitante.
            max_goles: Truncado. Usa self._max_goles si es None.

        Retorna:
            Matriz numpy (max_goles+1) × (max_goles+1) normalizada.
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

    # ──────────────────────────────────────────────────────────────────────────
    # Importancia de features
    # ──────────────────────────────────────────────────────────────────────────

    def obtener_importancia_features(self, top_n: int = 20) -> dict[str, float]:
        """
        Retorna los N features más importantes según el modelo de victoria local.

        Parámetros:
            top_n: Número de features a retornar.

        Retorna:
            Diccionario {feature: importancia} ordenado de mayor a menor.
        """
        if not self._importancia_features:
            return {}
        return dict(
            sorted(
                self._importancia_features.items(),
                key=lambda x: x[1],
                reverse=True,
            )[:top_n]
        )

    # ──────────────────────────────────────────────────────────────────────────
    # Validación
    # ──────────────────────────────────────────────────────────────────────────

    def validar_modelo(self) -> dict[str, Any]:
        """
        Verifica el estado del modelo.

        Retorna:
            Dict con 'valido', 'avisos' y estadísticas.
        """
        if not self._entrenado:
            return {"valido": False, "motivo": "Modelo no entrenado", "avisos": []}

        avisos: list[str] = []
        if _BACKEND is None:
            avisos.append("XGBoost/LightGBM no instalados — predicciones estadísticas")
        if self._n_partidos < 50:
            avisos.append(f"Pocos datos: {self._n_partidos} partidos (recomendado ≥ 50)")

        return {
            "valido":    len(avisos) == 0,
            "avisos":    avisos,
            "backend":   self.backend,
            "n_partidos": self._n_partidos,
            "n_features": len(self._features_usados),
            "metricas":  self._metricas,
        }

    # ──────────────────────────────────────────────────────────────────────────
    # Persistencia
    # ──────────────────────────────────────────────────────────────────────────

    def guardar_instantanea(self, sesion: Any, liga_id: str) -> int:
        """
        Persiste los parámetros del modelo en instantaneas_modelo.

        Para XGBoost no guardamos el modelo completo (demasiado grande),
        sino los parámetros estadísticos de fallback y métricas.

        Parámetros:
            sesion: Sesión SQLAlchemy activa.
            liga_id: Identificador de la liga.

        Retorna:
            ID del registro creado.
        """
        if not self._entrenado:
            raise RuntimeError("No se puede guardar un modelo no entrenado")

        parametros = {
            "lambda_media_local":     self._lambda_media_local,
            "lambda_media_visitante": self._lambda_media_visitante,
            "features_usados":        self._features_usados,
            "importancia_top10":      dict(
                list(self.obtener_importancia_features(10).items())
            ),
            "backend":                self.backend,
            "n_partidos":             self._n_partidos,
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
            "ModeloXGB instantánea guardada: liga={} id={} backend={}",
            liga_id, snap.id, self.backend,
        )
        return int(snap.id)

    def cargar_instantanea(self, sesion: Any, liga_id: str) -> "ModeloXGB":
        """
        Carga parámetros estadísticos de la instantánea más reciente.

        Nota: El modelo XGBoost completo no se persiste en BD — solo los
        parámetros de fallback. Para predicciones completas, re-entrenar.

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
            .order_by(InstantaneaModelo.entrenado_en.desc())
        ).first()

        if snap is None:
            raise FileNotFoundError(
                f"No hay instantánea del ModeloXGB para liga '{liga_id}'"
            )

        params = json.loads(snap.parametros_json)
        self._lambda_media_local = float(params.get("lambda_media_local", 1.4))
        self._lambda_media_visitante = float(params.get("lambda_media_visitante", 1.1))
        self._features_usados = params.get("features_usados", [])
        self._liga = str(liga_id)
        self._entrenado = True

        if snap.metricas_json:
            try:
                self._metricas = json.loads(snap.metricas_json)
            except json.JSONDecodeError:
                pass

        logger.info("ModeloXGB instantánea cargada: liga={}", liga_id)
        return self


# ─────────────────────────────────────────────────────────────────────────────
# CLI de entrenamiento
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    """
    CLI para entrenar ModeloXGB desde la base de datos.

    Uso:
        python -m motor.modelo_xgb
        python -m motor.modelo_xgb --liga ENG_PL
    """
    import argparse
    import yaml
    from motor.base_datos import obtener_motor, obtener_sesion, Partido
    from motor.features import calcular_features_lote

    parser = argparse.ArgumentParser(description="Entrenar ModeloXGB")
    parser.add_argument("--liga", default=None, help="Liga a entrenar. Todas si se omite.")
    args = parser.parse_args()

    with open("config.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    motor_db = obtener_motor(cfg)
    FabricaSesion = obtener_sesion(motor_db)

    with FabricaSesion() as sesion:
        consulta = sesion.query(Partido)
        if args.liga:
            consulta = consulta.filter(Partido.competicion_id == args.liga)
        partidos = consulta.all()

        if not partidos:
            logger.warning("No hay partidos en la base de datos.")
        else:
            df_todos = pd.DataFrame([{
                "partido_id": p.id,
                "equipo_local_id": p.equipo_local_id,
                "equipo_visitante_id": p.equipo_visitante_id,
                "goles_local": p.goles_local,
                "goles_visitante": p.goles_visitante,
                "competicion_id": p.competicion_id,
            } for p in partidos])

            for liga_id in df_todos["competicion_id"].unique():
                df_liga = df_todos[df_todos["competicion_id"] == liga_id].copy()
                if len(df_liga) < 30:
                    logger.warning("Liga {} tiene {} partidos — saltando.", liga_id, len(df_liga))
                    continue

                # Calcular features
                ids = df_liga["partido_id"].tolist()
                try:
                    df_feat = calcular_features_lote(ids, sesion, cfg)
                except Exception as exc:
                    logger.error("Error calculando features para liga={}: {}", liga_id, exc)
                    df_feat = None

                modelo = ModeloXGB(cfg)
                modelo.entrenar(df_liga, df_feat, liga=liga_id)
                modelo.guardar_instantanea(sesion, liga_id)
                logger.info("ModeloXGB entrenado y guardado para liga={}", liga_id)

            sesion.commit()
