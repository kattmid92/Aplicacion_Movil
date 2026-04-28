# -*- coding: utf-8 -*-
"""
Análisis de marcadores al descanso (HTHG/HTAG) de Football-Data CSVs.
Ajuste máximo ±5% sobre lambda para calibrar over/under.
"""
from __future__ import annotations
import csv
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Optional

ROOT   = Path(__file__).resolve().parent.parent
CRUDOS = ROOT / "datos" / "crudos"
_CODIGOS    = ["E0", "SP1", "I1", "D1", "F1", "P1", "B1", "N1"]
_N_PARTIDOS = 20
_K_HT       = 0.10


@lru_cache(maxsize=1)
def _cargar_datos_ht() -> dict:
    registros: dict[str, list] = defaultdict(list)
    for codigo in _CODIGOS:
        for ruta in sorted(CRUDOS.glob(f"{codigo}_*.csv"), reverse=True):
            try:
                with ruta.open(encoding="latin-1", newline="") as f:
                    for row in csv.DictReader(f):
                        home = (row.get("HomeTeam") or "").strip()
                        away = (row.get("AwayTeam") or "").strip()
                        if not home or not away:
                            continue
                        try:
                            hthg = float(row.get("HTHG") or 0)
                            htag = float(row.get("HTAG") or 0)
                            fthg = float(row.get("FTHG") or 0)
                            ftag = float(row.get("FTAG") or 0)
                        except (ValueError, TypeError):
                            continue
                        fecha = str(row.get("Date") or "")
                        registros[home.lower()].append(
                            {"es_local": True,  "goles_ht": hthg, "goles_ft": fthg, "fecha": fecha}
                        )
                        registros[away.lower()].append(
                            {"es_local": False, "goles_ht": htag, "goles_ft": ftag, "fecha": fecha}
                        )
            except Exception:
                continue
    for k in registros:
        registros[k].sort(key=lambda r: r["fecha"], reverse=True)
    return dict(registros)


def _media_global_ft() -> float:
    datos = _cargar_datos_ht()
    total = n = 0
    for regs in datos.values():
        for r in regs:
            total += r["goles_ft"]
            n     += 1
    return total / n if n else 1.5


def obtener_factor_ht(equipo: str, como_local: bool, n: int = _N_PARTIDOS) -> Optional[dict]:
    datos = _cargar_datos_ht()
    norm  = equipo.lower().strip()
    regs  = datos.get(norm, [])
    fil   = [r for r in regs if r["es_local"] == como_local][:n]
    if len(fil) < 5:
        for k, v in datos.items():
            if (norm in k or k in norm) and len(min(norm, k, key=len)) >= 4:
                fil = [r for r in v if r["es_local"] == como_local][:n]
                if len(fil) >= 5:
                    break
    if len(fil) < 5:
        return None
    goles_ft_avg = sum(r["goles_ft"] for r in fil) / len(fil)
    goles_ht_avg = sum(r["goles_ht"] for r in fil) / len(fil)
    media_global = _media_global_ft()
    factor_over  = goles_ft_avg / media_global if media_global else 1.0
    return {
        "goles_ht_avg": round(goles_ht_avg, 3),
        "goles_ft_avg": round(goles_ft_avg, 3),
        "factor_over":  round(factor_over,  4),
        "n": len(fil),
    }


def ajustar_lambda_ht(lambda_dc: float, equipo: str, como_local: bool) -> float:
    info = obtener_factor_ht(equipo, como_local)
    if info is None:
        return lambda_dc
    factor = info["factor_over"]
    ajuste = 1.0 + max(-_K_HT, min(_K_HT, (factor - 1.0) * 0.5))
    return round(max(0.18, min(5.0, lambda_dc * ajuste)), 6)


def invalidar_cache() -> None:
    _cargar_datos_ht.cache_clear()
