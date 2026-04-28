# -*- coding: utf-8 -*-
"""
xG proxy secundario desde córners (HC/AC) de Football-Data CSVs.
Peso bajo (0.10) para complementar sin distorsionar el lambda DC.
"""
from __future__ import annotations
import csv
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

ROOT   = Path(__file__).resolve().parent.parent
CRUDOS = ROOT / "datos" / "crudos"
_CODIGOS      = ["E0", "SP1", "I1", "D1", "F1", "P1", "B1", "N1"]
_N_PARTIDOS   = 15
_PESO_CORNERS = 0.10
_MIN_CORNERS  = 3


@lru_cache(maxsize=1)
def _cargar_datos_corners() -> dict:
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
                            hc   = float(row.get("HC") or 0)
                            ac   = float(row.get("AC") or 0)
                            fthg = float(row.get("FTHG") or 0)
                            ftag = float(row.get("FTAG") or 0)
                        except (ValueError, TypeError):
                            continue
                        fecha = str(row.get("Date") or "")
                        if hc >= _MIN_CORNERS:
                            registros[home.lower()].append(
                                {"es_local": True, "corners": hc, "goles": fthg, "fecha": fecha}
                            )
                        if ac >= _MIN_CORNERS:
                            registros[away.lower()].append(
                                {"es_local": False, "corners": ac, "goles": ftag, "fecha": fecha}
                            )
            except Exception:
                continue
    for k in registros:
        registros[k].sort(key=lambda r: r["fecha"], reverse=True)
    return dict(registros)


def _factor_conversion_global() -> float:
    datos = _cargar_datos_corners()
    total_goles = total_corners = 0
    for regs in datos.values():
        for r in regs:
            total_goles   += r["goles"]
            total_corners += r["corners"]
    return total_goles / total_corners if total_corners else 0.07


def obtener_xg_proxy(equipo: str, como_local: bool, n: int = _N_PARTIDOS):
    datos  = _cargar_datos_corners()
    factor = _factor_conversion_global()
    norm   = equipo.lower().strip()
    regs   = datos.get(norm, [])
    fil    = [r for r in regs if r["es_local"] == como_local][:n]
    if len(fil) < 3:
        for k, v in datos.items():
            if (norm in k or k in norm) and len(min(norm, k, key=len)) >= 4:
                fil = [r for r in v if r["es_local"] == como_local][:n]
                if len(fil) >= 3:
                    break
    if len(fil) < 3:
        return None
    return sum(r["corners"] for r in fil) / len(fil) * factor


def blend_corners(lambda_dc: float, equipo: str, como_local: bool, peso: float = _PESO_CORNERS) -> float:
    xg = obtener_xg_proxy(equipo, como_local)
    if xg is None or xg <= 0:
        return lambda_dc
    return round(max(0.18, min(5.0, (1.0 - peso) * lambda_dc + peso * xg)), 6)


def invalidar_cache() -> None:
    _cargar_datos_corners.cache_clear()
