# -*- coding: utf-8 -*-
"""
Corrección de la subpredicción sistemática de empates.

Dixon-Coles subestima empates (~1.3% argmax vs 24.4% realidad histórica).
Esta capa aplica dos señales correctoras:

  1. Prior de liga  — draw_rate histórico por código de liga (siempre activo, β=0.15)
  2. Mercado AvgD   — cuota media de empate del CSV (activo si disponible, α=0.35)

  pe_corr = α × pe_market + β × draw_rate_liga + (1-α-β) × pe_modelo

El delta se distribuye proporcionalmente entre pl y pv para conservar suma=1.
"""
from __future__ import annotations

import csv
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Optional

ROOT   = Path(__file__).resolve().parent.parent
CRUDOS = ROOT / "datos" / "crudos"

_CODIGOS = ["E0", "SP1", "I1", "D1", "F1", "P1", "B1", "N1"]

_ALPHA_MERCADO = 0.35   # peso del mercado cuando AvgD disponible
_BETA_LIGA     = 0.15   # peso del prior histórico de liga (siempre activo)

_NOMBRE_A_CODIGO: dict[str, str] = {
    "premier league (inglaterra)": "E0",
    "la liga (españa)":            "SP1",
    "serie a (italia)":            "I1",
    "bundesliga (alemania)":       "D1",
    "ligue 1 (francia)":           "F1",
    "primeira liga (portugal)":    "P1",
    "jupiler league (bélgica)":    "B1",
    "jupiler pro league":          "B1",
    "eredivisie (países bajos)":   "N1",
}


@lru_cache(maxsize=1)
def _draw_rates() -> dict[str, float]:
    """Tasa histórica de empates por código de liga."""
    counts: dict[str, dict] = defaultdict(lambda: {"draws": 0, "total": 0})
    for codigo in _CODIGOS:
        for ruta in sorted(CRUDOS.glob(f"{codigo}_*.csv")):
            try:
                with ruta.open(encoding="latin-1", newline="") as f:
                    for row in csv.DictReader(f):
                        ftr = (row.get("FTR") or "").strip()
                        if ftr in ("H", "D", "A"):
                            counts[codigo]["total"] += 1
                            if ftr == "D":
                                counts[codigo]["draws"] += 1
            except Exception:
                continue
    return {
        c: v["draws"] / v["total"]
        for c, v in counts.items()
        if v["total"] >= 100
    }


def corregir_empate(
    pl: float,
    pe: float,
    pv: float,
    liga: str = "",
    cuota_avg_d: Optional[float] = None,
) -> tuple[float, float, float]:
    """
    Corrige la subestimación de empates del modelo DC.

    Args:
        pl, pe, pv:    Probabilidades del modelo (deben sumar ~1).
        liga:          Nombre de la liga para prior histórico.
        cuota_avg_d:   Cuota media de empate (columna AvgD del CSV), opcional.

    Returns:
        (pl, pe, pv) corregidas y normalizadas.
    """
    rates = _draw_rates()
    codigo = _NOMBRE_A_CODIGO.get(liga.lower().strip(), "")
    draw_rate_liga = rates.get(codigo, 0.245)  # fallback global ~24.5%

    alpha = 0.0
    pe_market = pe

    if cuota_avg_d and cuota_avg_d > 1.0:
        pe_market = min(0.50, 1.0 / cuota_avg_d)
        alpha = _ALPHA_MERCADO

    beta = _BETA_LIGA
    peso_modelo = max(0.0, 1.0 - alpha - beta)

    pe_new = alpha * pe_market + beta * draw_rate_liga + peso_modelo * pe

    delta = pe_new - pe
    if abs(delta) < 1e-6:
        return pl, pe, pv

    total_lv = pl + pv
    if total_lv <= 0:
        return pl, pe_new, pv

    pl_new = pl - delta * (pl / total_lv)
    pv_new = pv - delta * (pv / total_lv)

    t = pl_new + pe_new + pv_new
    if t <= 0:
        return pl, pe, pv
    return round(pl_new / t, 6), round(pe_new / t, 6), round(pv_new / t, 6)


def invalidar_cache() -> None:
    _draw_rates.cache_clear()
