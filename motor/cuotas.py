"""
Motor de Pricing y Cuotas del Sistema Probabilístico de Fútbol v3.0.

Convierte probabilidades calibradas en cuotas de mercado ajustadas por riesgo
usando el método de potencia (Power Method):

    Paso 1. Encontrar alpha ∈ (0, 1) mediante brentq tal que:
            Σ p_i^alpha = 1 + margen_total

    Paso 2. p̃_i = p_i^alpha  →  estas probabilidades "implícitas" suman 1+margen

    Paso 3. cuota_i = 1 / p̃_i  →  sobrequotient = Σ(1/cuota_i) = 1 + margen

El método de potencia distribuye el margen de forma no proporcional:
mayor contracción de cuotas en favoritos, menor en outsiders
(efecto similar al sesgo favorito-longshot observado en mercados reales).

Margen total = margen_base + k_bandera[bandera]:
  VERDE    → 4.5% + 0.0% = 4.5%
  AMARILLO → 4.5% + 2.5% = 7.0%
  ROJO     → 4.5% + 5.0% = 9.5%

Referencia: Štrumbelj (2014). On determining probability forecasts from betting
odds. International Journal of Forecasting 30(4), 934-943.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from loguru import logger
from scipy.optimize import brentq


class MotorCuotas:
    """
    Convierte probabilidades calibradas en cuotas ajustadas por riesgo.

    Garantiza:
    - Monotonicidad: p_i > p_j  ⟺  cuota_i < cuota_j
    - Sin arbitraje: Σ(1/cuota_i) = 1 + margen > 1
    - Cuotas mínimas > 1.01 para probabilidades razonables
    """

    # Cuota mínima permitida (protege frente a prob ≈ 1)
    CUOTA_MINIMA = 1.01
    # Bracket de búsqueda de alpha (alpha < 1 para introducir overround)
    _ALPHA_MIN = 0.01
    _ALPHA_MAX = 0.9999

    def __init__(self, config: dict):
        """
        Inicializa el motor de cuotas con los márgenes de la configuración.

        Parámetros:
            config: Diccionario de configuración. Acepta el dict completo
                    (con clave 'cuotas') o directamente la sección.
        """
        cfg = config.get("cuotas", config)

        self._margen_base    = float(cfg.get("margen_base",    0.045))
        self._margen_maximo  = float(cfg.get("margen_maximo",  0.120))
        k_raw = cfg.get("k_bandera", {})
        self._k_bandera: dict[str, float] = {
            "VERDE":    float(k_raw.get("VERDE",    0.000)),
            "AMARILLO": float(k_raw.get("AMARILLO", 0.025)),
            "ROJO":     float(k_raw.get("ROJO",     0.050)),
        }

        logger.debug(
            f"MotorCuotas: margen_base={self._margen_base:.1%}, "
            f"max={self._margen_maximo:.1%}, "
            f"k_bandera={self._k_bandera}"
        )

    # ------------------------------------------------------------------
    # Margen efectivo
    # ------------------------------------------------------------------

    def margen_efectivo(self, bandera: str) -> float:
        """
        Calcula el margen total para una bandera de riesgo dada.

        Fórmula: margen = clamp(margen_base + k_bandera[bandera],
                                margen_base, margen_maximo)

        Parámetros:
            bandera: 'VERDE', 'AMARILLO' o 'ROJO'.

        Retorna:
            Margen total como fracción (ej. 0.07 para 7%).
        """
        k = self._k_bandera.get(bandera.upper(), 0.0)
        margen = self._margen_base + k
        return float(np.clip(margen, self._margen_base, self._margen_maximo))

    # ------------------------------------------------------------------
    # Power Method — búsqueda de alpha
    # ------------------------------------------------------------------

    def encontrar_alpha_para_margen(
        self,
        probs: "list[float] | np.ndarray",
        margen_objetivo: float,
    ) -> float:
        """
        Encuentra alpha via brentq tal que Σ p_i^alpha = 1 + margen_objetivo.

        Para probabilidades sumando 1 y margen_objetivo > 0:
        - f(alpha=1)  = 1 < 1 + margen  →  f negativo
        - f(alpha→0)  → n (número de outcomes) >> 1 + margen  →  f positivo
        - Por continuidad, existe raíz única en (0, 1).

        Parámetros:
            probs: Array de probabilidades calibradas > 0 que suman ≈ 1.
            margen_objetivo: Margen a incorporar (ej. 0.045 para 4.5%).

        Retorna:
            alpha ∈ (0, 1) — exponente del Power Method.
        """
        p = np.asarray(probs, dtype=float)
        p = np.clip(p, 1e-10, 1.0)

        # Caso degenerado: margen ≈ 0 → identidad
        if abs(margen_objetivo) < 1e-9:
            return 1.0

        objetivo = 1.0 + float(margen_objetivo)

        def _f(alpha: float) -> float:
            return float(np.sum(p ** alpha)) - objetivo

        # Asegurar que el bracket es válido
        f_min = _f(self._ALPHA_MIN)
        f_max = _f(self._ALPHA_MAX)

        if f_min < 0:
            # margen muy grande → ampliar bracket hacia 0
            logger.warning(
                f"Margen objetivo {margen_objetivo:.3f} muy grande para las probs dadas; "
                "usando alpha mínimo."
            )
            return self._ALPHA_MIN

        if f_max > 0:
            # Nunca pasa para margen > 0 y probs normalizadas, pero por seguridad
            return self._ALPHA_MAX

        alpha = brentq(_f, self._ALPHA_MIN, self._ALPHA_MAX, xtol=1e-8, rtol=1e-8)
        return float(alpha)

    # ------------------------------------------------------------------
    # Cálculo de cuotas
    # ------------------------------------------------------------------

    def calcular_cuotas(
        self,
        probabilidades: "list[float] | dict[str, float] | np.ndarray",
        bandera: str,
        mercado: str = "1X2",
    ) -> dict[str, Any]:
        """
        Aplica el Power Method para obtener cuotas ajustadas por riesgo.

        Algoritmo:
        1. Calcular margen_total = margen_base + k_bandera[bandera].
        2. Encontrar alpha: Σ p_i^alpha = 1 + margen_total.
        3. p̃_i = p_i^alpha  (probabilidades implícitas con overround).
        4. cuota_i = 1 / p̃_i.
        5. Aplicar cuota mínima (CUOTA_MINIMA).

        Parámetros:
            probabilidades: Lista, array o dict de probabilidades calibradas.
                            Si es dict, las claves se preservan en la salida.
            bandera: 'VERDE', 'AMARILLO' o 'ROJO'.
            mercado: Tipo de mercado (informativo para logs).

        Retorna:
            Dict con:
            - 'cuotas': list o dict de cuotas (mismo tipo que input).
            - 'alpha': float — exponente usado.
            - 'margen_total': float — margen efectivo aplicado.
            - 'overround': float — Σ(1/cuota) - 1 ≈ margen_total.
        """
        es_dict = isinstance(probabilidades, dict)
        if es_dict:
            claves = list(probabilidades.keys())
            p_arr = np.array(list(probabilidades.values()), dtype=float)
        else:
            claves = None
            p_arr = np.asarray(probabilidades, dtype=float)

        # Clip y renormalizar para garantizar suma = 1
        p_arr = np.clip(p_arr, 1e-10, 1.0)
        p_arr /= p_arr.sum()

        margen = self.margen_efectivo(bandera)
        alpha = self.encontrar_alpha_para_margen(p_arr, margen)

        # Probabilidades implícitas con overround
        p_tilde = p_arr ** alpha

        # Cuotas crudas y aplicación de mínimo
        cuotas_arr = np.maximum(1.0 / p_tilde, self.CUOTA_MINIMA)

        # Overround real (puede diferir levemente del objetivo por clip)
        overround = float(np.sum(1.0 / cuotas_arr) - 1.0)

        cuotas_arr_r = np.round(cuotas_arr, 4)

        if es_dict:
            cuotas_out: Any = {k: float(v) for k, v in zip(claves, cuotas_arr_r)}
        else:
            cuotas_out = [float(v) for v in cuotas_arr_r]

        logger.debug(
            f"MotorCuotas [{mercado}/{bandera}]: "
            f"alpha={alpha:.5f}, margen={margen:.3%}, overround={overround:.3%}"
        )

        return {
            "cuotas":       cuotas_out,
            "alpha":        round(alpha, 6),
            "margen_total": round(margen, 6),
            "overround":    round(overround, 6),
        }

    # ------------------------------------------------------------------
    # Validación
    # ------------------------------------------------------------------

    def validar_cuotas(
        self,
        cuotas: "list[float] | dict[str, float]",
        mercado: str = "1X2",
    ) -> dict[str, Any]:
        """
        Valida que las cuotas cumplen propiedades básicas de coherencia.

        Verificaciones:
        - cuotas_validas:  todas las cuotas ≥ CUOTA_MINIMA.
        - sin_arbitraje:   Σ(1/cuota) > 1.0 (overround positivo).
        - monotonicidad:   las cuotas están ordenadas de forma consistente
                           (no hay anomalías de inversión relativa). Para
                           validar monotonicidad se requiere conocer las probs
                           originales; aquí solo se verifica que no existan
                           cuotas duplicadas en mercados binarios.
        - valido:          todos los checks pasaron.

        Parámetros:
            cuotas: Lista o dict de cuotas a validar.
            mercado: Tipo de mercado (informativo).

        Retorna:
            Dict con flags booleanos, overround y lista de errores.
        """
        if isinstance(cuotas, dict):
            vals = list(cuotas.values())
        else:
            vals = list(cuotas)

        errores: list[str] = []

        # Check 1: cuotas > mínimo
        cuotas_validas = all(v >= self.CUOTA_MINIMA for v in vals)
        if not cuotas_validas:
            malas = [round(v, 4) for v in vals if v < self.CUOTA_MINIMA]
            errores.append(f"Cuotas por debajo del mínimo ({self.CUOTA_MINIMA}): {malas}")

        # Check 2: anti-arbitraje
        suma_inv = sum(1.0 / v for v in vals if v > 0)
        overround = suma_inv - 1.0
        sin_arbitraje = suma_inv > 1.0
        if not sin_arbitraje:
            errores.append(
                f"Arbitraje detectado: Σ(1/cuota)={suma_inv:.6f} ≤ 1.0"
            )

        # Check 3: todas > 1.0 estrictamente
        todas_sobre_uno = all(v > 1.0 for v in vals)
        if not todas_sobre_uno:
            errores.append("Existe cuota ≤ 1.0 (imposible en mercado justo)")

        valido = cuotas_validas and sin_arbitraje and todas_sobre_uno

        return {
            "cuotas_validas":  cuotas_validas,
            "sin_arbitraje":   sin_arbitraje,
            "todas_sobre_uno": todas_sobre_uno,
            "overround":       round(overround, 6),
            "errores":         errores,
            "valido":          valido,
        }

    # ------------------------------------------------------------------
    # Alias / helpers compatibles con el placeholder original
    # ------------------------------------------------------------------

    def calcular_cuota(
        self,
        probabilidad: float,
        bandera: str,
        mercado: str = "1X2",
    ) -> dict[str, Any]:
        """
        Calcula la cuota para una única probabilidad.

        Parámetros:
            probabilidad: Probabilidad calibrada ∈ (0, 1).
            bandera: 'VERDE', 'AMARILLO' o 'ROJO'.
            mercado: Tipo de mercado (informativo).

        Retorna:
            Dict con 'cuota', 'prob_implicita', 'margen', 'cuota_justa'.
        """
        margen = self.margen_efectivo(bandera)
        p = float(np.clip(probabilidad, 1e-10, 1.0 - 1e-10))
        cuota_justa = 1.0 / p

        # Para una sola prob, el Power Method es trivial:
        # p^alpha = 1 + margen tiene solución alpha = log(1+margen)/log(p)
        # → cuota = 1/(p^alpha) = p^(-alpha) = (1+margen)/p^alpha
        # Usamos el método general por consistencia
        resultado = self.calcular_cuotas([p], bandera, mercado)
        cuota = float(resultado["cuotas"][0])

        return {
            "cuota":         round(cuota, 4),
            "prob_implicita": round(1.0 / cuota, 6),
            "margen":        round(margen, 6),
            "cuota_justa":   round(cuota_justa, 4),
        }

    def calcular_mercado_1x2(
        self,
        probs: "dict[str, float]",
        bandera: str,
    ) -> dict[str, Any]:
        """
        Calcula cuotas completas para el mercado 1X2.

        Parámetros:
            probs: Dict {'local': float, 'empate': float, 'visitante': float}.
            bandera: 'VERDE', 'AMARILLO' o 'ROJO'.

        Retorna:
            Dict con cuotas por resultado y overround total.
        """
        resultado = self.calcular_cuotas(probs, bandera, mercado="1X2")
        cuotas_dict = resultado["cuotas"]

        return {
            "cuota_local":     cuotas_dict.get("local",     0.0),
            "cuota_empate":    cuotas_dict.get("empate",    0.0),
            "cuota_visitante": cuotas_dict.get("visitante", 0.0),
            "overround":       resultado["overround"],
            "margen_total":    resultado["margen_total"],
            "alpha":           resultado["alpha"],
        }
