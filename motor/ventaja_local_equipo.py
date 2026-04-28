# -*- coding: utf-8 -*-
"""
Ventaja local específica por equipo — calculada desde CSVs históricos.

El modelo DC tiene un gamma global (ventaja_local ≈ 0.20).
Este módulo calcula cuánto se desvía cada equipo de esa media global,
y retorna un factor adicional para ajustar lambda_local.

Equipos con fuerte ventaja en casa: Liverpool, Atletico Madrid, Dortmund…
Equipos que juegan igual en casa/fuera: PSG, City (ya fuertes en cualquier lado)
"""
from __future__ import annotations
import csv
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

ROOT   = Path(__file__).resolve().parent.parent
CRUDOS = ROOT / "datos" / "crudos"
_CODIGOS = ["E0", "SP1", "I1", "D1", "F1", "P1", "B1", "N1"]
_MIN_PARTIDOS = 20
_K_VENTAJA = 0.08   # máximo ±4% de ajuste adicional

@lru_cache(maxsize=1)
def _calcular_ventajas() -> dict[str, float]:
    """
    Para cada equipo, calcula su ratio de rendimiento local vs visitante.
    Retorna: {equipo_lower: factor_adicional} donde 1.0 = promedio global.
    """
    home_stats: dict[str, dict] = defaultdict(lambda: {"pts_home": 0, "n_home": 0, "pts_away": 0, "n_away": 0})

    for codigo in _CODIGOS:
        for ruta in sorted(CRUDOS.glob(f"{codigo}_*.csv")):
            try:
                with ruta.open(encoding="latin-1", newline="") as f:
                    for row in csv.DictReader(f):
                        home = (row.get("HomeTeam") or "").strip().lower()
                        away = (row.get("AwayTeam") or "").strip().lower()
                        ftr  = (row.get("FTR") or "").strip()
                        if not home or not away or ftr not in ("H", "D", "A"):
                            continue
                        # Puntos local
                        pts_h = 3 if ftr == "H" else (1 if ftr == "D" else 0)
                        pts_a = 3 if ftr == "A" else (1 if ftr == "D" else 0)
                        home_stats[home]["pts_home"] += pts_h
                        home_stats[home]["n_home"]   += 1
                        home_stats[away]["pts_away"] += pts_a
                        home_stats[away]["n_away"]   += 1
            except Exception:
                continue

    # Media global de puntos por partido (home vs away)
    all_pts_home = [s["pts_home"] / s["n_home"] for s in home_stats.values() if s["n_home"] >= _MIN_PARTIDOS]
    all_pts_away = [s["pts_away"] / s["n_away"] for s in home_stats.values() if s["n_away"] >= _MIN_PARTIDOS]
    if not all_pts_home or not all_pts_away:
        return {}

    media_home = sum(all_pts_home) / len(all_pts_home)
    media_away = sum(all_pts_away) / len(all_pts_away)
    ventaja_global = media_home - media_away  # típicamente ~0.4 pts

    factores: dict[str, float] = {}
    for equipo, s in home_stats.items():
        if s["n_home"] < _MIN_PARTIDOS or s["n_away"] < _MIN_PARTIDOS:
            continue
        pph = s["pts_home"] / s["n_home"]
        ppa = s["pts_away"] / s["n_away"]
        ventaja_eq = pph - ppa
        # Desviación de la ventaja global
        desviacion = ventaja_eq - ventaja_global
        # Factor: equipos con más ventaja en casa → lambda_local +4% máx
        factor = max(0.96, min(1.04, 1.0 + _K_VENTAJA * (desviacion / max(ventaja_global, 0.1))))
        factores[equipo] = round(factor, 4)

    return factores


def obtener_factor_ventaja_local(equipo_local: str) -> float:
    """
    Retorna factor multiplicativo adicional para lambda_local.
    1.0 = ventaja local promedio (sin ajuste extra).
    >1.0 = equipo especialmente fuerte en casa.
    <1.0 = equipo que no aprovecha la localía.
    """
    factores = _calcular_ventajas()
    norm = equipo_local.lower().strip()
    if norm in factores:
        return factores[norm]
    for k, v in factores.items():
        if (norm in k or k in norm) and len(min(norm, k, key=len)) >= 5:
            return v
    return 1.0


def invalidar_cache() -> None:
    _calcular_ventajas.cache_clear()
