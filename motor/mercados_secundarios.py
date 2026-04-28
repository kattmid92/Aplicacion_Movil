"""
Mercados Secundarios — Córners O/U, Tarjetas O/U, Faltas O/U.

Activa los mercados de estadísticas de partido que estaban calculados
en features.py pero no producían predicciones accionables.

Usa distribución Negative Binomial para córners, tarjetas y faltas,
calibrada con los rolling features ya disponibles en el sistema.

Mercados disponibles:
    - Córners Over/Under: 8.5, 9.5, 10.5, 11.5
    - Tarjetas Over/Under: 3.5, 4.5, 5.5
    - Faltas Over/Under: 20.5, 23.5, 26.5
    - Tarjetas locales vs visitantes (handicap de tarjetas)

Referencia:
    Karlis & Ntzoufras (2003) — NegBin para conteos sobredispersos en fútbol.
    Boshnakov et al. (2017) — Bivariate Weibull para córners.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from loguru import logger
from scipy.stats import nbinom


# ─────────────────────────────────────────────────────────────────────────────
# Umbrales de mercados secundarios
# ─────────────────────────────────────────────────────────────────────────────

UMBRALES_CORNERS = [7.5, 8.5, 9.5, 10.5, 11.5]
UMBRALES_TARJETAS = [2.5, 3.5, 4.5, 5.5]
UMBRALES_FALTAS = [18.5, 21.5, 24.5, 27.5]

# Parámetros de dispersión por defecto (calibrados en ligas grandes)
# r = parámetro de dispersión NegBin: mayor r → más parecido a Poisson
_DISPERSION_CORNERS = 8.0     # NegBin r para córners
_DISPERSION_TARJETAS = 6.0    # NegBin r para tarjetas
_DISPERSION_FALTAS = 12.0     # NegBin r para faltas


# ─────────────────────────────────────────────────────────────────────────────
# Funciones de probabilidad NegBin
# ─────────────────────────────────────────────────────────────────────────────

def _prob_over_negbin(mu: float, r: float, umbral: float) -> float:
    """
    Calcula P(X > umbral) para X ~ NegativeBinomial(mu, r).

    La NegBin se parametriza como:
        p = r / (r + mu)   →   P(X=k) = C(k+r-1, k) * p^r * (1-p)^k

    Parámetros:
        mu: Media de la distribución (ej: mu_corners = 5.2).
        r: Parámetro de dispersión (mayor r → menor varianza extra).
        umbral: Umbral del mercado (ej: 9.5 → Over 9.5 córners).

    Retorna:
        Probabilidad P(X > umbral) ∈ [0, 1].
    """
    mu = max(float(mu), 0.1)
    r = max(float(r), 0.5)
    p_nb = r / (r + mu)
    # CDF de NegBin hasta floor(umbral)
    k_max = int(np.floor(umbral))
    p_under = float(nbinom.cdf(k_max, r, p_nb))
    return max(0.0, min(1.0, 1.0 - p_under))


def _prob_over_poisson(mu: float, umbral: float) -> float:
    """
    Calcula P(X > umbral) para X ~ Poisson(mu).

    Fallback cuando no hay suficientes datos para calibrar NegBin.

    Parámetros:
        mu: Media de la distribución.
        umbral: Umbral del mercado.

    Retorna:
        Probabilidad P(X > umbral) ∈ [0, 1].
    """
    from scipy.stats import poisson
    mu = max(float(mu), 0.1)
    k_max = int(np.floor(umbral))
    return max(0.0, min(1.0, 1.0 - float(poisson.cdf(k_max, mu))))


# ─────────────────────────────────────────────────────────────────────────────
# Clase principal
# ─────────────────────────────────────────────────────────────────────────────

class MercadosSecundarios:
    """
    Genera predicciones para mercados de córners, tarjetas y faltas.

    Usa los rolling features ya calculados en features.py como input.
    No requiere entrenamiento adicional — usa directamente las medias
    ponderadas exponencialmente del feature store.

    Uso:
        ms = MercadosSecundarios(config)
        pred = ms.predecir(features_partido)
        # → {
        #     "corners_over_9_5": 0.48,
        #     "corners_under_9_5": 0.52,
        #     "tarjetas_over_3_5": 0.61,
        #     "faltas_over_21_5": 0.55,
        #     "mu_corners_total": 10.2,
        #     "mu_tarjetas_total": 4.1,
        #     ...
        # }
    """

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        """
        Inicializa el motor de mercados secundarios.

        Parámetros:
            config: Diccionario de configuración del sistema.
        """
        cfg = (config or {}).get("mercados_secundarios", config or {})
        self._disp_corners: float = float(
            cfg.get("dispersion_corners", _DISPERSION_CORNERS)
        )
        self._disp_tarjetas: float = float(
            cfg.get("dispersion_tarjetas", _DISPERSION_TARJETAS)
        )
        self._disp_faltas: float = float(
            cfg.get("dispersion_faltas", _DISPERSION_FALTAS)
        )
        # Factor de severidad del árbitro (cuánto peso tiene en la predicción)
        self._peso_arbitro: float = float(cfg.get("peso_arbitro", 0.30))

    # ──────────────────────────────────────────────────────────────────────────
    # Estimación de medias
    # ──────────────────────────────────────────────────────────────────────────

    def _mu_corners(self, features: dict[str, Any]) -> tuple[float, float]:
        """
        Estima la media esperada de córners para local y visitante.

        Combina los rolling features de córners a favor y en contra
        de cada equipo, ponderados para obtener la expectativa del partido.

        Parámetros:
            features: Dict de features calculado por features.py.

        Retorna:
            Tupla (mu_corners_local, mu_corners_visitante).
        """
        # Features de córners del equipo local
        cf_l = float(features.get("corners_favor_local", 5.0))    # córners marcados local
        cc_l = float(features.get("corners_contra_local", 4.5))   # córners recibidos local
        cf_v = float(features.get("corners_favor_visitante", 4.5))
        cc_v = float(features.get("corners_contra_visitante", 5.0))

        # Media del partido = promedio de lo que ataca cada equipo
        # y lo que permite el rival
        # mu_local ≈ (cf_local + cc_visitante) / 2
        mu_l = max((cf_l + cc_v) / 2.0, 0.5)
        mu_v = max((cf_v + cc_l) / 2.0, 0.5)

        return float(mu_l), float(mu_v)

    def _mu_tarjetas(self, features: dict[str, Any]) -> tuple[float, float]:
        """
        Estima la media esperada de tarjetas para local y visitante.

        Incorpora la severidad del árbitro como factor multiplicador.

        Parámetros:
            features: Dict de features calculado por features.py.

        Retorna:
            Tupla (mu_tarjetas_local, mu_tarjetas_visitante).
        """
        tf_l = float(features.get("tarjetas_favor_local", 2.0))
        tc_l = float(features.get("tarjetas_contra_local", 2.0))
        tf_v = float(features.get("tarjetas_favor_visitante", 2.0))
        tc_v = float(features.get("tarjetas_contra_visitante", 2.0))

        # Severidad del árbitro: afecta la predicción de tarjetas
        sev = float(features.get("severidad_arbitro", 4.0))
        n_arb = int(features.get("partidos_arbitro_30", 0))

        # Base sin árbitro
        mu_l_base = max((tf_l + tc_v) / 2.0, 0.2)
        mu_v_base = max((tf_v + tc_l) / 2.0, 0.2)
        total_base = mu_l_base + mu_v_base

        # Ajuste por árbitro (si tiene suficientes datos)
        if n_arb >= 5 and total_base > 0:
            ratio_arbitro = sev / max(total_base, 1e-3)
            factor = (
                self._peso_arbitro * ratio_arbitro +
                (1.0 - self._peso_arbitro)
            )
            mu_l = mu_l_base * factor
            mu_v = mu_v_base * factor
        else:
            mu_l = mu_l_base
            mu_v = mu_v_base

        return float(max(mu_l, 0.1)), float(max(mu_v, 0.1))

    def _mu_faltas(self, features: dict[str, Any]) -> tuple[float, float]:
        """
        Estima la media esperada de faltas para local y visitante.

        Parámetros:
            features: Dict de features calculado por features.py.

        Retorna:
            Tupla (mu_faltas_local, mu_faltas_visitante).
        """
        ff_l = float(features.get("faltas_favor_local", 12.0))
        fc_l = float(features.get("faltas_contra_local", 12.0))
        ff_v = float(features.get("faltas_favor_visitante", 12.0))
        fc_v = float(features.get("faltas_contra_visitante", 12.0))

        mu_l = max((ff_l + fc_v) / 2.0, 3.0)
        mu_v = max((ff_v + fc_l) / 2.0, 3.0)

        return float(mu_l), float(mu_v)

    # ──────────────────────────────────────────────────────────────────────────
    # Predicción principal
    # ──────────────────────────────────────────────────────────────────────────

    def predecir(self, features: dict[str, Any]) -> dict[str, Any]:
        """
        Genera predicciones para todos los mercados secundarios.

        Calcula probabilidades Over/Under para todos los umbrales configurados
        de córners, tarjetas y faltas usando distribución Negative Binomial.

        Parámetros:
            features: Dict de features calculado por motor/features.py.
                      Necesita las claves corners_*, tarjetas_*, faltas_*,
                      severidad_arbitro, partidos_arbitro_30.

        Retorna:
            Diccionario con todas las predicciones de mercados secundarios.
            Claves: corners_over_X_5, corners_under_X_5,
                    tarjetas_over_X_5, tarjetas_under_X_5,
                    faltas_over_X_5, faltas_under_X_5,
                    mu_corners_total, mu_tarjetas_total, mu_faltas_total,
                    info (dict con medias por equipo y árbitro).
        """
        resultado: dict[str, Any] = {}

        # ── Córners ──
        mu_c_l, mu_c_v = self._mu_corners(features)
        mu_c_total = mu_c_l + mu_c_v
        resultado["mu_corners_local"] = round(mu_c_l, 3)
        resultado["mu_corners_visitante"] = round(mu_c_v, 3)
        resultado["mu_corners_total"] = round(mu_c_total, 3)

        for umbral in UMBRALES_CORNERS:
            p_over = _prob_over_negbin(mu_c_total, self._disp_corners, umbral)
            clave = f"corners_over_{str(umbral).replace('.', '_')}"
            clave_u = f"corners_under_{str(umbral).replace('.', '_')}"
            resultado[clave] = round(p_over, 5)
            resultado[clave_u] = round(1.0 - p_over, 5)

        # ── Tarjetas ──
        mu_t_l, mu_t_v = self._mu_tarjetas(features)
        mu_t_total = mu_t_l + mu_t_v
        resultado["mu_tarjetas_local"] = round(mu_t_l, 3)
        resultado["mu_tarjetas_visitante"] = round(mu_t_v, 3)
        resultado["mu_tarjetas_total"] = round(mu_t_total, 3)

        for umbral in UMBRALES_TARJETAS:
            p_over = _prob_over_negbin(mu_t_total, self._disp_tarjetas, umbral)
            clave = f"tarjetas_over_{str(umbral).replace('.', '_')}"
            clave_u = f"tarjetas_under_{str(umbral).replace('.', '_')}"
            resultado[clave] = round(p_over, 5)
            resultado[clave_u] = round(1.0 - p_over, 5)

        # ── Faltas ──
        mu_f_l, mu_f_v = self._mu_faltas(features)
        mu_f_total = mu_f_l + mu_f_v
        resultado["mu_faltas_local"] = round(mu_f_l, 3)
        resultado["mu_faltas_visitante"] = round(mu_f_v, 3)
        resultado["mu_faltas_total"] = round(mu_f_total, 3)

        for umbral in UMBRALES_FALTAS:
            p_over = _prob_over_negbin(mu_f_total, self._disp_faltas, umbral)
            clave = f"faltas_over_{str(umbral).replace('.', '_')}"
            clave_u = f"faltas_under_{str(umbral).replace('.', '_')}"
            resultado[clave] = round(p_over, 5)
            resultado[clave_u] = round(1.0 - p_over, 5)

        # ── Handicap de tarjetas (local vs visitante) ──
        diff_tarjetas = mu_t_l - mu_t_v
        resultado["tarjetas_mas_local"] = round(float(diff_tarjetas > 0.3), 3)
        resultado["tarjetas_mas_visitante"] = round(float(diff_tarjetas < -0.3), 3)
        resultado["tarjetas_igualadas"] = round(float(abs(diff_tarjetas) <= 0.3), 3)

        # ── Resumen árbitro ──
        resultado["severidad_arbitro"] = round(
            float(features.get("severidad_arbitro", 4.0)), 3
        )
        resultado["partidos_arbitro_30"] = int(
            features.get("partidos_arbitro_30", 0)
        )
        resultado["arbitro_datos_disponibles"] = (
            resultado["partidos_arbitro_30"] >= 5
        )

        logger.debug(
            "Mercados secundarios calculados: μ_corners={:.1f} μ_tarjetas={:.1f} μ_faltas={:.1f}",
            mu_c_total, mu_t_total, mu_f_total,
        )

        return resultado

    def predecir_mercado_especifico(
        self, features: dict[str, Any], mercado: str, umbral: float
    ) -> dict[str, float]:
        """
        Calcula probabilidades para un mercado y umbral específicos.

        Parámetros:
            features: Dict de features del partido.
            mercado: 'corners', 'tarjetas' o 'faltas'.
            umbral: Umbral numérico (ej: 9.5 para córners).

        Retorna:
            Dict con 'over', 'under', 'mu_total'.
        """
        if mercado == "corners":
            mu_l, mu_v = self._mu_corners(features)
            mu = mu_l + mu_v
            p_over = _prob_over_negbin(mu, self._disp_corners, umbral)
        elif mercado == "tarjetas":
            mu_l, mu_v = self._mu_tarjetas(features)
            mu = mu_l + mu_v
            p_over = _prob_over_negbin(mu, self._disp_tarjetas, umbral)
        elif mercado == "faltas":
            mu_l, mu_v = self._mu_faltas(features)
            mu = mu_l + mu_v
            p_over = _prob_over_negbin(mu, self._disp_faltas, umbral)
        else:
            raise ValueError(f"Mercado '{mercado}' no reconocido. Usar: corners, tarjetas, faltas")

        return {
            "over": round(p_over, 5),
            "under": round(1.0 - p_over, 5),
            "mu_total": round(mu, 3),
        }

    def resumen_texto(self, pred: dict[str, Any]) -> str:
        """
        Genera un resumen en texto plano de las predicciones secundarias.

        Útil para el asistente IA y para logs.

        Parámetros:
            pred: Resultado de predecir().

        Retorna:
            String con resumen formateado.
        """
        lineas = [
            f"🎯 Córners: esperado {pred['mu_corners_total']:.1f} totales",
            f"   Over 9.5: {pred.get('corners_over_9_5', 0)*100:.0f}%  "
            f"| Under 9.5: {pred.get('corners_under_9_5', 0)*100:.0f}%",
            f"📋 Tarjetas: esperadas {pred['mu_tarjetas_total']:.1f} totales",
            f"   Over 3.5: {pred.get('tarjetas_over_3_5', 0)*100:.0f}%  "
            f"| Under 3.5: {pred.get('tarjetas_under_3_5', 0)*100:.0f}%",
        ]
        if pred.get("arbitro_datos_disponibles"):
            lineas.append(
                f"🟨 Árbitro: {pred['severidad_arbitro']:.1f} tarjetas/partido "
                f"({pred['partidos_arbitro_30']} partidos)"
            )
        else:
            lineas.append("🟨 Árbitro: datos insuficientes")

        return "\n".join(lineas)


# ─────────────────────────────────────────────────────────────────────────────
# CLI de prueba
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    """
    CLI para probar los mercados secundarios con features de ejemplo.

    Uso:
        python -m motor.mercados_secundarios
    """
    print("=== Mercados Secundarios — Prueba ===\n")

    features_ejemplo = {
        "corners_favor_local": 6.2,
        "corners_contra_local": 4.8,
        "corners_favor_visitante": 4.1,
        "corners_contra_visitante": 5.5,
        "tarjetas_favor_local": 2.1,
        "tarjetas_contra_local": 2.3,
        "tarjetas_favor_visitante": 2.8,
        "tarjetas_contra_visitante": 2.0,
        "faltas_favor_local": 13.5,
        "faltas_contra_local": 12.8,
        "faltas_favor_visitante": 14.2,
        "faltas_contra_visitante": 13.1,
        "severidad_arbitro": 4.8,
        "partidos_arbitro_30": 15,
    }

    ms = MercadosSecundarios()
    pred = ms.predecir(features_ejemplo)

    print(ms.resumen_texto(pred))
    print(f"\n--- Detalles córners ---")
    for umbral in UMBRALES_CORNERS:
        clave = f"corners_over_{str(umbral).replace('.', '_')}"
        print(f"  Over {umbral}: {pred.get(clave, 0)*100:.1f}%")

    print(f"\n--- Detalles tarjetas ---")
    for umbral in UMBRALES_TARJETAS:
        clave = f"tarjetas_over_{str(umbral).replace('.', '_')}"
        print(f"  Over {umbral}: {pred.get(clave, 0)*100:.1f}%")
