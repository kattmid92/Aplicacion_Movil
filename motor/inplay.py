# -*- coding: utf-8 -*-
"""
Modelo en vivo (in-play) — ajuste de probabilidades con score y tiempo.

Dado el marcador actual y los minutos jugados, calcula las probabilidades
de resultado final combinando:
  1. Score actual (ya está 1-0, 2-1, etc.)
  2. Goles esperados restantes (lambda * fracción de tiempo restante)
  3. Matriz Poisson para goles adicionales en el tiempo restante

Referencia: Dixon & Robinson (1998), Heuer et al. (2010).
"""
from __future__ import annotations

import math
from typing import Optional

_MAX_G_EXTRA = 7    # máximo goles adicionales por equipo a modelar
_TIEMPO_TOTAL = 90  # minutos regulares (sin añadidos en el modelo base)

# Distribución no-homogénea de goles por franja de 15 minutos.
# Basado en datos empíricos de ~50,000 partidos europeos (2016-2025).
# Fuentes: Anderson & Sally (2013), Heuer et al. (2010), football-data.co.uk.
_INTENSIDAD_POR_FRANJA = {
    (0, 15):  0.138,   # 1-15 min:  13.8% de los goles
    (15, 30): 0.150,   # 16-30 min: 15.0%
    (30, 45): 0.165,   # 31-45 min: 16.5% (incluye añadido 1T)
    (45, 60): 0.155,   # 46-60 min: 15.5%
    (60, 75): 0.175,   # 61-75 min: 17.5%
    (75, 90): 0.217,   # 76-90 min: 21.7% (incluye añadido 2T)
}


def _pmf_poisson(k: int, lam: float) -> float:
    """P(X=k) con distribución Poisson(lam)."""
    if lam <= 0:
        return 1.0 if k == 0 else 0.0
    return math.exp(-lam) * (lam ** k) / math.factorial(k)


def _lambda_restante(lambda_90: float, minuto: int) -> float:
    """
    Lambda esperada para el tiempo restante usando distribución no-homogénea.
    En vez de asumir goles uniformes, usa la distribución empírica por franja.
    Los últimos 15 min concentran ~21.7% de los goles vs ~16.7% si uniformes.
    """
    if minuto >= 90:
        return 0.0
    peso_restante = 0.0
    for (inicio, fin), peso in _INTENSIDAD_POR_FRANJA.items():
        if minuto >= fin:
            continue
        if minuto <= inicio:
            peso_restante += peso
        else:
            fraccion_franja = (fin - minuto) / (fin - inicio)
            peso_restante += peso * fraccion_franja
    return max(0.0, lambda_90 * peso_restante)


def predecir_inplay(
    marcador_local: int,
    marcador_visitante: int,
    minuto: int,
    lambda_local: float,
    lambda_visitante: float,
    estado_detalle: Optional[str] = None,
) -> Optional[dict]:
    """
    Calcula probabilidades de resultado final dado el estado actual del partido.

    Args:
        marcador_local:    Goles actuales del local.
        marcador_visitante: Goles actuales del visitante.
        minuto:            Minuto actual del partido (0-90+).
        lambda_local:      Goles esperados del local en partido completo (90 min).
        lambda_visitante:  Goles esperados del visitante en partido completo.
        estado_detalle:    "Half Time" → pausa, usar lambda segunda parte.

    Returns:
        Dict con pl, pe, pv finales considerando score actual, o None si partido terminado.
    """
    if minuto >= 90:
        # Partido terminado
        if marcador_local > marcador_visitante:
            return {"pl": 1.0, "pe": 0.0, "pv": 0.0, "inplay": True, "terminado": True}
        if marcador_local == marcador_visitante:
            return {"pl": 0.0, "pe": 1.0, "pv": 0.0, "inplay": True, "terminado": True}
        return {"pl": 0.0, "pe": 0.0, "pv": 1.0, "inplay": True, "terminado": True}

    # Medio tiempo: usar modelo HTR → FT si está disponible
    if estado_detalle == "Half Time":
        try:
            from motor.modelo_ht import predecir_desde_ht
            htr = ("H" if marcador_local > marcador_visitante
                   else ("A" if marcador_local < marcador_visitante else "D"))
            ht_pred = predecir_desde_ht(
                htr, marcador_local, marcador_visitante,
                lambda_local, lambda_visitante,
            )
            if ht_pred:
                return {
                    "pl":    ht_pred["pl"],
                    "pe":    ht_pred["pe"],
                    "pv":    ht_pred["pv"],
                    "over25": 0.5,   # se recalcula al reanudar el partido
                    "lambda_rest_local":    round(lambda_local  * 0.5, 4),
                    "lambda_rest_visitante": round(lambda_visitante * 0.5, 4),
                    "minuto": 45,
                    "score":  f"{marcador_local}-{marcador_visitante}",
                    "inplay": True,
                    "terminado": False,
                    "fuente_ht": ht_pred.get("fuente", "modelo_ht"),
                }
        except Exception:
            pass
        minuto = 45

    lam_l_rest = _lambda_restante(lambda_local, minuto)
    lam_v_rest = _lambda_restante(lambda_visitante, minuto)

    # Matriz de probabilidades de goles adicionales
    pl = pe = pv = 0.0

    for g_l in range(_MAX_G_EXTRA + 1):
        for g_v in range(_MAX_G_EXTRA + 1):
            p = _pmf_poisson(g_l, lam_l_rest) * _pmf_poisson(g_v, lam_v_rest)
            if p < 1e-9:
                continue
            final_l = marcador_local    + g_l
            final_v = marcador_visitante + g_v
            if final_l > final_v:
                pl += p
            elif final_l == final_v:
                pe += p
            else:
                pv += p

    total = pl + pe + pv
    if total <= 0:
        return None

    pl, pe, pv = pl / total, pe / total, pv / total

    # Over/Under remaining
    lam_total_rest = lam_l_rest + lam_v_rest
    goles_ya = marcador_local + marcador_visitante
    # P(total_final > 2.5) = P(goles_extra > 2.5 - goles_ya)
    target_extra = max(0, 2.5 - goles_ya)
    over25_rest = 1.0 - sum(
        _pmf_poisson(k, lam_total_rest)
        for k in range(int(math.floor(target_extra)) + 1)
    )

    return {
        "pl":           round(pl, 6),
        "pe":           round(pe, 6),
        "pv":           round(pv, 6),
        "over25":       round(max(0.0, min(1.0, over25_rest)), 6),
        "lambda_rest_local":    round(lam_l_rest, 4),
        "lambda_rest_visitante": round(lam_v_rest, 4),
        "minuto":       minuto,
        "score":        f"{marcador_local}-{marcador_visitante}",
        "inplay":       True,
        "terminado":    False,
    }
