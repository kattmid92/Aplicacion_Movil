# -*- coding: utf-8 -*-
"""
Blend del over/under del modelo con cuotas de mercado (B365>2.5 / Avg>2.5).

Los mercados son más precisos que cualquier modelo estadístico para over/under:
- Pinnacle tiene ~2% de margen → implica ~4% de error vs el 8-12% del modelo
- El blend óptimo histórico está en 40-50% mercado para over/under

También calibra el BTTS usando la tasa histórica del equipo.
"""
from __future__ import annotations

import csv
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Optional

ROOT   = Path(__file__).resolve().parent.parent
CRUDOS = ROOT / "datos" / "crudos"
PESOS_PATH = ROOT / "datos" / "pesos_ensemble.json"

_CODIGOS     = ["E0", "SP1", "I1", "D1", "F1", "P1", "B1", "N1"]
_PESO_MERCADO_OU = 0.45   # 45% mercado, 55% modelo para over/under
_MIN_PARTIDOS    = 10


def _prob_from_odds(cuota: float) -> Optional[float]:
    """Convierte cuota decimal a probabilidad implícita (sin margen)."""
    if cuota is None or cuota <= 1.0:
        return None
    return 1.0 / cuota


def blend_over25_mercado(
    over25_modelo:  float,
    cuota_over25:   Optional[float] = None,
    cuota_under25:  Optional[float] = None,
    peso_mercado:   float = _PESO_MERCADO_OU,
) -> float:
    """
    Mezcla la probabilidad over2.5 del modelo con las cuotas de mercado.

    Args:
        over25_modelo: Probabilidad over2.5 del modelo Poisson/DC.
        cuota_over25:  Cuota decimal para over2.5 (ej: 1.85).
        cuota_under25: Cuota decimal para under2.5 (ej: 1.95).
        peso_mercado:  Peso del mercado en el blend (default 45%).

    Returns:
        float: Probabilidad over2.5 blended en [0, 1].
    """
    if not cuota_over25 and not cuota_under25:
        return over25_modelo

    # Calcular prob de mercado eliminando el margen (overround)
    p_over  = _prob_from_odds(cuota_over25)
    p_under = _prob_from_odds(cuota_under25)

    if p_over is not None and p_under is not None:
        # Eliminar margen de la casa
        total = p_over + p_under
        p_over_limpio = p_over / total
    elif p_over is not None:
        p_over_limpio = min(0.90, p_over)
    elif p_under is not None:
        p_over_limpio = max(0.10, 1.0 - min(0.90, p_under))
    else:
        return over25_modelo

    blended = (1.0 - peso_mercado) * over25_modelo + peso_mercado * p_over_limpio
    return round(max(0.05, min(0.95, blended)), 6)


@lru_cache(maxsize=1)
def _cargar_btts_historico() -> dict[str, dict]:
    """
    Calcula tasa BTTS (ambos anotan) por equipo desde CSVs históricos.
    Retorna: {equipo_lower: {"btts_rate": float, "n": int}}
    """
    stats: dict[str, dict] = defaultdict(lambda: {"btts": 0, "n": 0})

    for codigo in _CODIGOS:
        for ruta in sorted(CRUDOS.glob(f"{codigo}_*.csv"), reverse=True):
            try:
                with ruta.open(encoding="latin-1", newline="") as f:
                    for row in csv.DictReader(f):
                        home = (row.get("HomeTeam") or "").strip().lower()
                        away = (row.get("AwayTeam") or "").strip().lower()
                        if not home or not away:
                            continue
                        try:
                            fthg = float(row.get("FTHG") or 0)
                            ftag = float(row.get("FTAG") or 0)
                        except (ValueError, TypeError):
                            continue
                        btts = 1 if fthg >= 1 and ftag >= 1 else 0
                        stats[home]["btts"] += btts
                        stats[home]["n"]    += 1
                        stats[away]["btts"] += btts
                        stats[away]["n"]    += 1
            except Exception:
                continue

    return {
        k: {"btts_rate": v["btts"] / v["n"], "n": v["n"]}
        for k, v in stats.items()
        if v["n"] >= _MIN_PARTIDOS
    }


def _buscar_btts(nombre: str, stats: dict) -> Optional[float]:
    norm = nombre.lower().strip()
    if norm in stats:
        return stats[norm]["btts_rate"]
    for k, v in stats.items():
        if (norm in k or k in norm) and len(min(norm, k, key=len)) >= 4:
            return v["btts_rate"]
    return None


def ajustar_btts(
    btts_modelo: float,
    local:       str,
    visitante:   str,
    peso:        float = 0.30,
) -> float:
    """
    Ajusta BTTS blending con la tasa histórica de ambos equipos.
    Solo aplica si ambos equipos tienen historial suficiente.
    """
    stats = _cargar_btts_historico()
    tasa_l = _buscar_btts(local,     stats)
    tasa_v = _buscar_btts(visitante, stats)

    if tasa_l is None or tasa_v is None:
        return btts_modelo

    # BTTS ocurre cuando ambos anotan → usar la media geométrica de tasas
    tasa_historica = (tasa_l * tasa_v) ** 0.5
    blended = (1.0 - peso) * btts_modelo + peso * tasa_historica
    return round(max(0.05, min(0.95, blended)), 6)


def invalidar_cache() -> None:
    _cargar_btts_historico.cache_clear()
