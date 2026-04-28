# -*- coding: utf-8 -*-
"""
Head-to-Head (H2H) — historial de enfrentamientos directos desde CSVs.
Ajuste conservador: máximo ±5% sobre pl y pv finales.
"""
from __future__ import annotations
import csv
from datetime import datetime
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CRUDOS = ROOT / "datos" / "crudos"

_LIGA_CODIGOS = ["E0", "SP1", "I1", "D1", "F1", "P1", "B1", "N1"]
_N_H2H = 10      # Últimos N enfrentamientos directos
_K_H2H = 0.10    # Máximo ±5% de ajuste en probs

@lru_cache(maxsize=1)
def _cargar_partidos_h2h() -> list[tuple]:
    """Carga todos los partidos históricos. Retorna list de (fecha, home, away, gh, ga)."""
    partidos = []
    for codigo in _LIGA_CODIGOS:
        for ruta in sorted(CRUDOS.glob(f"{codigo}_*.csv")):
            try:
                with ruta.open(encoding="latin-1", newline="") as f:
                    for row in csv.DictReader(f):
                        home = (row.get("HomeTeam") or "").strip().lower()
                        away = (row.get("AwayTeam") or "").strip().lower()
                        fthg = row.get("FTHG") or row.get("HG") or ""
                        ftag = row.get("FTAG") or row.get("AG") or ""
                        fecha_str = (row.get("Date") or "").strip()
                        if not (home and away and fthg and ftag):
                            continue
                        try:
                            gh, ga = int(float(fthg)), int(float(ftag))
                        except (ValueError, TypeError):
                            continue
                        fecha = datetime.min
                        for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d"):
                            try:
                                fecha = datetime.strptime(fecha_str, fmt)
                                break
                            except ValueError:
                                pass
                        partidos.append((fecha, home, away, gh, ga))
            except Exception:
                continue
    partidos.sort(key=lambda x: x[0], reverse=True)
    return partidos

def obtener_h2h(local: str, visitante: str, n: int = _N_H2H) -> dict:
    """
    Estadísticas de los últimos N enfrentamientos directos.
    Retorna factor_local y factor_visitante para ajustar probs finales.
    """
    ln = local.lower().strip()
    vn = visitante.lower().strip()

    encuentros = []
    for _, home, away, gh, ga in _cargar_partidos_h2h():
        if len(encuentros) >= n:
            break
        if home == ln and away == vn:
            res = 1.0 if gh > ga else (0.5 if gh == ga else 0.0)
            encuentros.append(res)
        elif home == vn and away == ln:
            res = 1.0 if ga > gh else (0.5 if gh == ga else 0.0)
            encuentros.append(res)

    if not encuentros:
        return {"n": 0, "dominancia": 0.5, "factor_local": 1.0, "factor_visitante": 1.0}

    dominancia = sum(encuentros) / len(encuentros)  # 0.5 = equilibrado
    factor_l = max(0.95, min(1.05, 1.0 + _K_H2H * (dominancia - 0.5)))
    factor_v = max(0.95, min(1.05, 1.0 + _K_H2H * (0.5 - dominancia)))

    return {
        "n": len(encuentros),
        "dominancia": round(dominancia, 3),
        "factor_local": round(factor_l, 4),
        "factor_visitante": round(factor_v, 4),
    }

def invalidar_cache() -> None:
    _cargar_partidos_h2h.cache_clear()
