"""
Calibración probabilística del Sistema Probabilístico de Fútbol v3.0.

Calibra las probabilidades del ensemble por liga × mercado seleccionando
automáticamente el método según el tamaño de la muestra disponible:

  n ≥ min_muestras_isotonica (500): Regresión isotónica (sklearn)
  n ≥ min_muestras_sigmoide  (200): Platt scaling / Regresión logística
  n ≥ min_muestras_beta       (50): Calibración Beta (betacal)
  n <  min_respaldo           (100): Fallback al calibrador de la liga
                                     más similar por promedio de goles

Métricas incluidas:
  - Brier Score (error cuadrático medio)
  - Log-loss (entrópica)
  - ECE — Expected Calibration Error
  - Nitidez (varianza de las predicciones)

Referencias:
  - Niculescu-Mizil & Caruana (2005). Predicting Good Probabilities with
    Supervised Learning. ICML 2005.
  - Kull et al. (2017). Beta calibration. AISTATS 2017.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from loguru import logger
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from betacal import BetaCalibration


# ---------------------------------------------------------------------------
# Función de módulo: ECE
# ---------------------------------------------------------------------------


def error_calibracion_esperado(
    probs: "np.ndarray | list[float]",
    outcomes: "np.ndarray | list[float]",
    n_bins: int = 10,
) -> float:
    """
    Calcula el Expected Calibration Error (ECE).

    ECE = Σ_{b=1}^{B} (|bin_b| / N) · |p̄_b - ō_b|

    donde p̄_b es la probabilidad media predicha en el bin b y
    ō_b es la frecuencia real de eventos en ese bin.

    Parámetros:
        probs: Array de probabilidades predichas ∈ [0, 1].
        outcomes: Array binario de resultados reales (1=ocurrió, 0=no).
        n_bins: Número de intervalos de igual anchura (por defecto 10).

    Retorna:
        ECE ∈ [0, 1] — 0 indica calibración perfecta.
    """
    probs = np.asarray(probs, dtype=float).ravel()
    outcomes = np.asarray(outcomes, dtype=float).ravel()
    N = len(probs)
    if N == 0:
        return 0.0

    bordes = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0

    for i in range(n_bins):
        # El último bin incluye el borde superior
        if i < n_bins - 1:
            mascara = (probs >= bordes[i]) & (probs < bordes[i + 1])
        else:
            mascara = (probs >= bordes[i]) & (probs <= bordes[i + 1])

        n_bin = int(mascara.sum())
        if n_bin == 0:
            continue

        p_media = float(probs[mascara].mean())
        freq_real = float(outcomes[mascara].mean())
        ece += (n_bin / N) * abs(p_media - freq_real)

    return float(ece)


# ---------------------------------------------------------------------------
# Clase principal
# ---------------------------------------------------------------------------


class MotorCalibracion:
    """
    Calibrador probabilístico por liga × mercado con selección automática de método.

    Almacena un calibrador independiente por combinación (liga_id, mercado),
    seleccionado según el tamaño de la muestra de entrenamiento.
    """

    def __init__(self, config: dict):
        """
        Inicializa el motor de calibración con los umbrales de la configuración.

        Parámetros:
            config: Diccionario de configuración. Acepta el dict completo (con
                    clave 'calibracion') o directamente la sección.
        """
        cfg = config.get("calibracion", config)
        self._min_isotonica = int(cfg.get("min_muestras_isotonica", 500))
        self._min_sigmoide = int(cfg.get("min_muestras_sigmoide", 200))
        self._min_beta = int(cfg.get("min_muestras_beta", 50))
        self._min_respaldo = int(cfg.get("min_respaldo", 100))

        # Calibradores entrenados: {(liga_id, mercado): objeto fitted}
        self._calibradores: dict[tuple[str, str], Any] = {}
        # Método usado por liga × mercado
        self._metodos: dict[tuple[str, str], str] = {}
        # Promedio de goles por liga (para calcular similaridad en fallback)
        self._medias_goles: dict[str, float] = {}

        logger.debug(
            f"MotorCalibracion: umbrales iso={self._min_isotonica}, "
            f"sig={self._min_sigmoide}, beta={self._min_beta}, "
            f"respaldo={self._min_respaldo}"
        )

    # ------------------------------------------------------------------
    # Entrenamiento
    # ------------------------------------------------------------------

    def entrenar(
        self,
        liga_id: str,
        mercado: str,
        probabilidades: "np.ndarray | list[float]",
        resultados: "np.ndarray | list[float]",
        media_goles_liga: float | None = None,
    ) -> str:
        """
        Entrena el calibrador óptimo para una liga y mercado específicos.

        Selecciona automáticamente el método según el tamaño de la muestra:
          - n ≥ min_isotonica → Regresión isotónica
          - n ≥ min_sigmoide  → Platt scaling (LogisticRegression)
          - n ≥ min_beta      → Calibración Beta
          - n < min_respaldo  → Fallback a liga más similar

        Parámetros:
            liga_id: Identificador de la liga (ej. 'ES1', 'EN1').
            mercado: Mercado a calibrar ('1X2', 'btts', 'over_2_5', etc.).
            probabilidades: Array de probabilidades crudas del ensemble.
            resultados: Array binario de resultados reales (1=ocurrió, 0=no).
            media_goles_liga: Promedio de goles por partido de esta liga.
                              Usado para calcular similaridad en el fallback.

        Retorna:
            Nombre del método seleccionado ('isotonica', 'sigmoide', 'beta',
            'respaldo' o 'identidad').
        """
        probs = np.asarray(probabilidades, dtype=float).ravel()
        outcomes = np.asarray(resultados, dtype=float).ravel()
        n = len(probs)
        clave = (liga_id, mercado)

        if media_goles_liga is not None:
            self._medias_goles[liga_id] = float(media_goles_liga)

        if n >= self._min_isotonica:
            cal = IsotonicRegression(out_of_bounds="clip")
            cal.fit(probs, outcomes)
            metodo = "isotonica"

        elif n >= self._min_sigmoide:
            # Platt scaling: regresión logística sobre las probabilidades crudas
            cal = LogisticRegression(C=1.0, solver="lbfgs", max_iter=1000)
            cal.fit(probs.reshape(-1, 1), outcomes)
            metodo = "sigmoide"

        elif n >= self._min_beta:
            cal = BetaCalibration(parameters="abm")
            cal.fit(probs, outcomes)
            metodo = "beta"

        else:
            # Fallback: usar calibrador de la liga más similar
            cal = self._calibrador_respaldo(liga_id)
            metodo = "respaldo" if cal is not None else "identidad"
            logger.warning(
                f"Calibración '{liga_id}/{mercado}': solo {n} muestras "
                f"(< {self._min_respaldo}). Método: {metodo}."
            )

        self._calibradores[clave] = cal
        self._metodos[clave] = metodo
        logger.debug(f"Calibrador entrenado: liga={liga_id}, mercado={mercado}, "
                     f"n={n}, método={metodo}")
        return metodo

    def _calibrador_respaldo(self, liga_id: str) -> Any | None:
        """
        Retorna el calibrador de la liga entrenada más similar a liga_id.

        Similaridad medida por |media_goles_liga - media_goles_candidata|.
        Si no hay media de goles registrada, usa el primer calibrador disponible.

        Parámetros:
            liga_id: Liga para la que se busca calibrador de respaldo.

        Retorna:
            Objeto calibrador fitted, o None si no hay candidatos.
        """
        # Ligas con al menos un calibrador entrenado (distintas de la actual)
        ligas_con_cal = {l for (l, _) in self._calibradores if l != liga_id}
        if not ligas_con_cal:
            return None

        mg_actual = self._medias_goles.get(liga_id)

        if mg_actual is not None:
            # Ordenar por diferencia absoluta de media_goles
            candidatas = [
                (l, self._medias_goles[l])
                for l in ligas_con_cal
                if l in self._medias_goles
            ]
            if candidatas:
                liga_ref = min(candidatas, key=lambda x: abs(x[1] - mg_actual))[0]
                # Devolver el primer calibrador de esa liga
                for (l, m), cal in self._calibradores.items():
                    if l == liga_ref:
                        return cal

        # Sin info de goles: devolver el primer calibrador disponible
        for (l, m), cal in self._calibradores.items():
            if l != liga_id:
                return cal
        return None

    # ------------------------------------------------------------------
    # Transformación
    # ------------------------------------------------------------------

    def transformar(
        self,
        liga_id: str,
        mercado: str,
        probabilidades: "np.ndarray | list[float]",
    ) -> np.ndarray:
        """
        Aplica la calibración entrenada a un array de probabilidades crudas.

        Si no existe calibrador para (liga_id, mercado), retorna las
        probabilidades sin modificar (identidad con clip a [0, 1]).

        Parámetros:
            liga_id: Identificador de la liga.
            mercado: Mercado objetivo.
            probabilidades: Array de probabilidades crudas a calibrar.

        Retorna:
            Array numpy de probabilidades calibradas ∈ [0, 1].
        """
        probs = np.asarray(probabilidades, dtype=float).ravel()
        clave = (liga_id, mercado)

        if clave not in self._calibradores or self._calibradores[clave] is None:
            return np.clip(probs, 0.0, 1.0)

        cal = self._calibradores[clave]
        metodo = self._metodos.get(clave, "")

        if metodo == "sigmoide":
            resultado = cal.predict_proba(probs.reshape(-1, 1))[:, 1]
        else:
            # IsotonicRegression y BetaCalibration tienen .predict()
            resultado = cal.predict(probs)

        return np.clip(np.asarray(resultado, dtype=float), 0.0, 1.0)

    # ------------------------------------------------------------------
    # Evaluación
    # ------------------------------------------------------------------

    def evaluar(
        self,
        liga_id: str,
        mercado: str,
        probs: "np.ndarray | list[float]",
        outcomes: "np.ndarray | list[float]",
    ) -> dict[str, Any]:
        """
        Calcula métricas de calibración para (liga_id, mercado).

        Parámetros:
            liga_id: Identificador de la liga (informativo, no afecta el cálculo).
            mercado: Mercado objetivo (informativo).
            probs: Array de probabilidades predichas.
            outcomes: Array binario de resultados reales.

        Retorna:
            Dict con claves: brier, log_loss, ece, nitidez, n_muestras.
        """
        probs_arr = np.asarray(probs, dtype=float).ravel()
        out_arr = np.asarray(outcomes, dtype=float).ravel()
        n = len(probs_arr)

        # Brier Score: MSE de las probabilidades
        brier = float(np.mean((probs_arr - out_arr) ** 2))

        # Log-loss con clip para evitar log(0)
        eps = 1e-7
        p_clip = np.clip(probs_arr, eps, 1.0 - eps)
        log_loss = -float(
            np.mean(
                out_arr * np.log(p_clip)
                + (1.0 - out_arr) * np.log(1.0 - p_clip)
            )
        )

        # ECE
        ece = error_calibracion_esperado(probs_arr, out_arr)

        # Nitidez: varianza de las predicciones
        # (mayor nitidez = predicciones más alejadas de 0.5 = más decidido)
        nitidez = float(np.var(probs_arr))

        return {
            "brier": round(brier, 6),
            "log_loss": round(log_loss, 6),
            "ece": round(ece, 6),
            "nitidez": round(nitidez, 6),
            "n_muestras": n,
        }

    def datos_diagrama_fiabilidad(
        self,
        probs: "np.ndarray | list[float]",
        outcomes: "np.ndarray | list[float]",
        n_bins: int = 10,
    ) -> dict[str, Any]:
        """
        Genera los datos necesarios para un diagrama de fiabilidad (Plotly-ready).

        Para cada bin de igual anchura en [0, 1] calcula:
          - Centro del bin
          - Frecuencia real observada (fracción de outcomes=1)
          - Frecuencia predicha media (media de probs en el bin)
          - Conteo de muestras en el bin

        Bins vacíos tienen None en frecuencia real y predicha.

        Parámetros:
            probs: Array de probabilidades predichas.
            outcomes: Array binario de resultados reales.
            n_bins: Número de bins (por defecto 10).

        Retorna:
            Dict con listas: centros_bin, frecuencia_observada,
            frecuencia_predicha, conteos, n_bins.
        """
        probs_arr = np.asarray(probs, dtype=float).ravel()
        out_arr = np.asarray(outcomes, dtype=float).ravel()
        bordes = np.linspace(0.0, 1.0, n_bins + 1)

        centros: list[float] = []
        frecs_obs: list[float | None] = []
        frecs_pred: list[float | None] = []
        conteos: list[int] = []

        for i in range(n_bins):
            centro = float((bordes[i] + bordes[i + 1]) / 2.0)
            if i < n_bins - 1:
                mascara = (probs_arr >= bordes[i]) & (probs_arr < bordes[i + 1])
            else:
                mascara = (probs_arr >= bordes[i]) & (probs_arr <= bordes[i + 1])

            n_bin = int(mascara.sum())
            centros.append(centro)
            conteos.append(n_bin)

            if n_bin > 0:
                frecs_obs.append(float(out_arr[mascara].mean()))
                frecs_pred.append(float(probs_arr[mascara].mean()))
            else:
                frecs_obs.append(None)
                frecs_pred.append(None)

        return {
            "centros_bin": centros,
            "frecuencia_observada": frecs_obs,
            "frecuencia_predicha": frecs_pred,
            "conteos": conteos,
            "n_bins": n_bins,
        }


# Alias para compatibilidad con el placeholder original
Calibracion = MotorCalibracion
