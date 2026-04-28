"""
Motor de Riesgo del Sistema Probabilístico de Fútbol v3.0.

Evalúa el riesgo de cada predicción en tres dimensiones:

1. Riesgo de datos  — calidad e incertidumbre de los inputs (features)
2. Riesgo de modelo — desacuerdo entre los 3 modelos del ensemble (en pp)
3. Error final      — combinación euclidiana de los tres componentes

Umbrales de bandera:
  VERDE    ≤ 12.0 pp → confianza alta, cuota sin margen extra
  AMARILLO ≤ 20.0 pp → confianza media, margen + 2.5%
  ROJO     > 20.0 pp → confianza baja, margen + 5.0%

Fórmulas:
  RiesgoDatos   = Σ w_i · c_i         (suma ponderada de componentes ∈ [0,1])
  RiesgoModelo  = 100 · std([p_dc, p_bvp, p_b])   (en pp)
  ErrorFinal    = √(error_mc² + riesgo_modelo² + (k_datos · riesgo_datos)²)
"""

from __future__ import annotations

from typing import Any

import numpy as np
from loguru import logger


class MotorRiesgo:
    """
    Evalúa el riesgo de predicciones y asigna banderas VERDE/AMARILLO/ROJO.

    La puntuación final combina tres fuentes de incertidumbre:
    - Calidad de los datos de entrada (features)
    - Desacuerdo entre los 3 modelos del ensemble
    - Error estadístico residual del simulador Monte Carlo
    """

    BANDERAS = ("VERDE", "AMARILLO", "ROJO")

    # Umbral de probabilidad mínima al calcular riesgo de modelo
    _PROB_EPS = 1e-7

    def __init__(self, config: dict):
        """
        Inicializa el motor de riesgo con pesos y umbrales del config.

        Parámetros:
            config: Diccionario de configuración. Acepta el dict completo (con
                    clave 'motor_riesgo') o directamente la sección.
        """
        cfg = config.get("motor_riesgo", config)

        # Pesos para el cálculo de RiesgoDatos
        pesos_raw = cfg.get("pesos_riesgo_datos", {})
        self._pesos: dict[str, float] = {
            "RD_norm":               float(pesos_raw.get("RD_norm",               0.25)),
            "contraccion":           float(pesos_raw.get("contraccion",           0.25)),
            "incertidumbre_arbitro": float(pesos_raw.get("incertidumbre_arbitro", 0.20)),
            "fatiga":                float(pesos_raw.get("fatiga",                0.20)),
            "altitud":               float(pesos_raw.get("altitud",               0.10)),
        }

        # Factor de escala para RiesgoDatos → pp
        self._k_datos = float(cfg.get("k_datos", 20.0))

        # Umbrales de bandera (en pp)
        umbrales = cfg.get("umbrales_banderas", {})
        self._umbral_verde    = float(umbrales.get("VERDE",    12.0))
        self._umbral_amarillo = float(umbrales.get("AMARILLO", 20.0))

        # Verificar que los pesos suman ~1
        suma_pesos = sum(self._pesos.values())
        if abs(suma_pesos - 1.0) > 0.01:
            logger.warning(
                f"Pesos de riesgo suman {suma_pesos:.4f} (esperado 1.0)"
            )

        logger.debug(
            f"MotorRiesgo: k_datos={self._k_datos}, "
            f"umbrales=[{self._umbral_verde}, {self._umbral_amarillo}]"
        )

    # ------------------------------------------------------------------
    # Cálculo de componentes de riesgo
    # ------------------------------------------------------------------

    def calcular_riesgo_datos(self, features: dict[str, Any]) -> float:
        """
        Calcula el RiesgoDatos como suma ponderada de los componentes de features.

        Fórmula:
            RiesgoDatos = 0.25·RD_norm + 0.25·contraccion
                        + 0.20·incertidumbre_arbitro + 0.20·fatiga
                        + 0.10·altitud

        Cada componente se espera en [0, 1]. Valores fuera de rango se
        recortan con clip antes de ponderar.

        Parámetros:
            features: Dict con claves 'RD_norm', 'contraccion',
                      'incertidumbre_arbitro', 'fatiga', 'altitud'.
                      Claves faltantes se tratan como 0.0.

        Retorna:
            RiesgoDatos ∈ [0.0, 1.0].
        """
        riesgo = 0.0
        for componente, peso in self._pesos.items():
            valor = float(features.get(componente, 0.0))
            valor = float(np.clip(valor, 0.0, 1.0))
            riesgo += peso * valor
        return float(np.clip(riesgo, 0.0, 1.0))

    def calcular_riesgo_modelo(
        self,
        p_dc: float,
        p_bvp: float,
        p_b: float,
    ) -> float:
        """
        Calcula el desacuerdo entre los 3 modelos en puntos porcentuales.

        Fórmula:
            riesgo_modelo_pp = 100 · std([p_dc, p_bvp, p_b])

        Usa desviación estándar poblacional (ddof=0).

        Parámetros:
            p_dc:  Probabilidad del mercado según Dixon-Coles.
            p_bvp: Probabilidad del mercado según Bivariate Poisson.
            p_b:   Probabilidad del mercado según Modelo B.

        Retorna:
            Desacuerdo en puntos porcentuales ≥ 0. Retorna 0.0 si los tres
            modelos están de acuerdo.
        """
        probs = np.array(
            [float(p_dc), float(p_bvp), float(p_b)], dtype=float
        )
        return float(100.0 * np.std(probs, ddof=0))

    def calcular_error_final(
        self,
        error_mc_pp: float,
        riesgo_modelo_pp: float,
        riesgo_datos: float,
    ) -> float:
        """
        Combina los tres componentes de incertidumbre en un error final único.

        Fórmula (combinación euclidiana):
            Error_final = √(error_mc² + riesgo_modelo² + (k_datos · riesgo_datos)²)

        Parámetros:
            error_mc_pp:       Error estándar del simulador MC en pp.
            riesgo_modelo_pp:  Desacuerdo entre modelos en pp.
            riesgo_datos:      RiesgoDatos ∈ [0, 1] (sin escalar).

        Retorna:
            Error final en puntos porcentuales ≥ 0.
        """
        componente_datos = self._k_datos * float(riesgo_datos)
        return float(
            np.sqrt(
                float(error_mc_pp) ** 2
                + float(riesgo_modelo_pp) ** 2
                + componente_datos ** 2
            )
        )

    def asignar_bandera(self, error_final_pp: float) -> str:
        """
        Asigna la bandera de riesgo según el error final en pp.

        Umbrales (configurables):
            VERDE    si error_final_pp ≤ umbral_verde    (default 12.0)
            AMARILLO si error_final_pp ≤ umbral_amarillo (default 20.0)
            ROJO     si error_final_pp > umbral_amarillo

        Parámetros:
            error_final_pp: Error final combinado en puntos porcentuales.

        Retorna:
            'VERDE', 'AMARILLO' o 'ROJO'.
        """
        e = float(error_final_pp)
        if e <= self._umbral_verde:
            return "VERDE"
        if e <= self._umbral_amarillo:
            return "AMARILLO"
        return "ROJO"

    # ------------------------------------------------------------------
    # Evaluación completa de partido
    # ------------------------------------------------------------------

    def evaluar_partido(
        self,
        features: dict[str, Any],
        predicciones: dict[str, dict[str, Any]],
        resultado_mc: dict[str, Any],
    ) -> dict[str, Any]:
        """
        Evalúa el riesgo completo de un partido y retorna el diagnóstico.

        Parámetros:
            features: Dict con las features del partido (RD_norm, contraccion,
                      incertidumbre_arbitro, fatiga, altitud, etc.).
            predicciones: Dict con claves 'dc', 'bvp', 'b' — cada uno es un
                          dict de predicción con clave 'prob_local' (u otras
                          claves de mercado).
            resultado_mc: Dict retornado por MonteCarloAdaptativo.simular(),
                          con clave 'error_mc_pp'.

        Retorna:
            Dict con:
            - riesgo_datos (float):       RiesgoDatos ∈ [0, 1].
            - riesgo_modelo_pp (float):   Desacuerdo de modelos en pp.
            - error_mc_pp (float):        Error MC del resultado_mc.
            - error_final_pp (float):     Error combinado en pp.
            - bandera (str):              'VERDE', 'AMARILLO' o 'ROJO'.
            - detalle_riesgo_datos (dict): Componentes individuales.
            - detalle_modelos (dict):      Probabilidades por modelo.
        """
        # 1. Riesgo de datos
        riesgo_datos = self.calcular_riesgo_datos(features)
        detalle_rd = {
            comp: float(np.clip(float(features.get(comp, 0.0)), 0.0, 1.0))
            for comp in self._pesos
        }

        # 2. Riesgo de modelo (usar prob_local como métrica representativa)
        p_dc  = float(predicciones.get("dc",  {}).get("prob_local", 0.0))
        p_bvp = float(predicciones.get("bvp", {}).get("prob_local", 0.0))
        p_b   = float(predicciones.get("b",   {}).get("prob_local", 0.0))
        riesgo_modelo_pp = self.calcular_riesgo_modelo(p_dc, p_bvp, p_b)

        # 3. Error MC
        error_mc = float(resultado_mc.get("error_mc_pp", 0.0))

        # 4. Error final y bandera
        error_final = self.calcular_error_final(error_mc, riesgo_modelo_pp, riesgo_datos)
        bandera = self.asignar_bandera(error_final)

        logger.debug(
            f"Riesgo partido: datos={riesgo_datos:.3f}, "
            f"modelo={riesgo_modelo_pp:.2f}pp, mc={error_mc:.2f}pp, "
            f"final={error_final:.2f}pp → {bandera}"
        )

        return {
            "riesgo_datos":         round(riesgo_datos, 4),
            "riesgo_modelo_pp":     round(riesgo_modelo_pp, 4),
            "error_mc_pp":          round(error_mc, 4),
            "error_final_pp":       round(error_final, 4),
            "bandera":              bandera,
            "detalle_riesgo_datos": detalle_rd,
            "detalle_modelos": {
                "dc": p_dc, "bvp": p_bvp, "b": p_b,
            },
        }

    # ------------------------------------------------------------------
    # Alias para compatibilidad con el placeholder original
    # ------------------------------------------------------------------

    def evaluar(self, metricas_partido: dict[str, Any]) -> dict[str, Any]:
        """
        Evalúa el riesgo de un partido desde un dict de métricas plano.

        Alias de conveniencia compatible con el placeholder original.
        Internamente llama a calcular_riesgo_datos() y asignar_bandera().

        Parámetros:
            metricas_partido: Dict con componentes de riesgo y opcionalmente
                              'error_mc_pp' y probabilidades de modelos.

        Retorna:
            Dict con 'puntuacion', 'bandera', 'detalle' y 'error_final_pp'.
        """
        riesgo_datos = self.calcular_riesgo_datos(metricas_partido)
        error_mc     = float(metricas_partido.get("error_mc_pp", 0.0))
        riesgo_mod   = float(metricas_partido.get("riesgo_modelo_pp", 0.0))
        error_final  = self.calcular_error_final(error_mc, riesgo_mod, riesgo_datos)
        bandera      = self.asignar_bandera(error_final)

        return {
            "puntuacion":   round(error_final, 4),
            "bandera":      bandera,
            "error_final_pp": round(error_final, 4),
            "detalle": {
                comp: float(np.clip(float(metricas_partido.get(comp, 0.0)), 0.0, 1.0))
                for comp in self._pesos
            },
        }

    def calcular_puntuacion(self, metricas: dict[str, Any]) -> float:
        """
        Calcula la puntuación de riesgo de datos como suma ponderada.

        Alias de calcular_riesgo_datos() para compatibilidad con el placeholder.

        Parámetros:
            metricas: Dict con valores de cada componente de riesgo.

        Retorna:
            RiesgoDatos ∈ [0, 1].
        """
        return self.calcular_riesgo_datos(metricas)
