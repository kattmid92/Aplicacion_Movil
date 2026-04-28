# -*- coding: utf-8 -*-
"""
Value betting: Expected Value por mercado y filtro de picks rentables.

EV = prob_modelo × cuota - 1
  > 0  → el modelo ve más valor que el mercado
  > 3% → umbral práctico (cubre error del modelo + margen de la casa)

Uso:
    from motor.value_betting import analizar_partido
    picks = analizar_partido(pl, pe, pv, over25, btts,
                             cuota_l=1.90, cuota_e=3.50, cuota_v=4.20,
                             cuota_over25=1.85, cuota_under25=2.00)
"""
from __future__ import annotations
from typing import Optional

_UMBRAL_EV   = 0.03   # EV mínimo para reportar un pick
_UMBRAL_PROB = 0.35   # Probabilidad mínima del modelo para considerar


def calcular_ev(prob: float, cuota: float) -> float:
    """EV normalizado. Positivo = value bet."""
    if cuota <= 1.0 or prob <= 0:
        return -1.0
    return round(prob * cuota - 1.0, 4)


def _etiqueta(ev: float) -> str:
    if ev >= 0.12:
        return "[EXCELENTE]"
    if ev >= 0.07:
        return "[BUENO]    "
    return "[MARGINAL] "


def analizar_partido(
    pl:            float,
    pe:            float,
    pv:            float,
    over25:        float,
    btts:          float,
    cuota_l:       Optional[float] = None,
    cuota_e:       Optional[float] = None,
    cuota_v:       Optional[float] = None,
    cuota_over25:  Optional[float] = None,
    cuota_under25: Optional[float] = None,
    umbral_ev:     float = _UMBRAL_EV,
    umbral_prob:   float = _UMBRAL_PROB,
) -> list[dict]:
    """
    Analiza todos los mercados disponibles y retorna picks con EV positivo.

    Returns:
        Lista ordenada por EV descendente. Cada item:
        {mercado, prob, cuota, ev, ev_pct, etiqueta}
    """
    candidatos: list[tuple[str, float, float]] = []

    if cuota_l:
        candidatos.append(("1 (local gana)",    pl,          cuota_l))
    if cuota_e:
        candidatos.append(("X (empate)",         pe,          cuota_e))
    if cuota_v:
        candidatos.append(("2 (visitante gana)", pv,          cuota_v))
    if cuota_over25:
        candidatos.append(("Over 2.5",           over25,      cuota_over25))
    if cuota_under25:
        candidatos.append(("Under 2.5",          1.0 - over25, cuota_under25))

    picks = []
    for mercado, prob, cuota in candidatos:
        if prob < umbral_prob:
            continue
        ev = calcular_ev(prob, cuota)
        if ev >= umbral_ev:
            picks.append({
                "mercado":  mercado,
                "prob":     round(prob, 4),
                "cuota":    round(cuota, 2),
                "ev":       ev,
                "ev_pct":   f"{ev * 100:.1f}%",
                "etiqueta": _etiqueta(ev),
            })

    picks.sort(key=lambda x: x["ev"], reverse=True)
    return picks


def resumen_picks(picks: list[dict]) -> str:
    """Genera string legible con los picks de value."""
    if not picks:
        return "Sin picks de value en este partido."
    lineas = [f"  {p['etiqueta']}  {p['mercado']:25s}  prob={p['prob']:.1%}  @{p['cuota']:.2f}  EV={p['ev_pct']}"
              for p in picks]
    return "\n".join(lineas)
