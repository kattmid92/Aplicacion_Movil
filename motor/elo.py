# -*- coding: utf-8 -*-
"""
ELO ratings calculados desde CSVs históricos (Football-Data.co.uk).
Usado para ponderar la calidad del rival en el cálculo de forma.

Mantiene dos niveles:
  - Global: todos los equipos de todas las ligas (comportamiento original)
  - Por liga: ELO independiente dentro de cada liga (mejor para recién ascendidos)
"""
from __future__ import annotations
import csv
from datetime import datetime
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CRUDOS = ROOT / "datos" / "crudos"

_K = 20.0
_D = 400.0
_INICIO = 1500.0

_LIGA_CODIGOS = ["E0", "SP1", "I1", "D1", "F1", "P1", "B1", "N1"]

# Mapeo nombre largo → código CSV (para obtener_elo con liga por nombre)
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


def _elo_esperado(r_a: float, r_b: float) -> float:
    return 1.0 / (1.0 + 10.0 ** ((r_b - r_a) / _D))


def _actualizar_ratings(ratings: dict, home: str, away: str, gh: int, ga: int) -> None:
    r_h = ratings.setdefault(home, _INICIO)
    r_a = ratings.setdefault(away, _INICIO)
    e_h = _elo_esperado(r_h, r_a)
    e_a = 1.0 - e_h
    if gh > ga:
        s_h, s_a = 1.0, 0.0
    elif gh == ga:
        s_h = s_a = 0.5
    else:
        s_h, s_a = 0.0, 1.0
    ratings[home] = r_h + _K * (s_h - e_h)
    ratings[away]  = r_a + _K * (s_a - e_a)


@lru_cache(maxsize=1)
def _calcular_elos() -> tuple[dict[str, float], dict[str, dict[str, float]]]:
    """
    Calcula ELO desde todos los CSVs cronológicamente.
    Retorna (global_ratings, per_liga_ratings) donde per_liga_ratings es
    {codigo: {equipo: elo}} con ELO independiente por competición.
    """
    partidos: list[tuple] = []
    for codigo in _LIGA_CODIGOS:
        for ruta in sorted(CRUDOS.glob(f"{codigo}_*.csv")):
            try:
                with ruta.open(encoding="latin-1", newline="") as f:
                    for row in csv.DictReader(f):
                        home = (row.get("HomeTeam") or "").strip()
                        away = (row.get("AwayTeam") or "").strip()
                        fthg = row.get("FTHG") or row.get("HG") or ""
                        ftag = row.get("FTAG") or row.get("AG") or ""
                        fecha_str = (row.get("Date") or "").strip()
                        if not (home and away and fthg and ftag and fecha_str):
                            continue
                        try:
                            gh, ga = int(float(fthg)), int(float(ftag))
                        except (ValueError, TypeError):
                            continue
                        fecha = None
                        for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d"):
                            try:
                                fecha = datetime.strptime(fecha_str, fmt)
                                break
                            except ValueError:
                                pass
                        if fecha:
                            partidos.append((fecha, home, away, gh, ga, codigo))
            except Exception:
                continue

    partidos.sort(key=lambda x: x[0])

    global_ratings: dict[str, float] = {}
    liga_ratings: dict[str, dict[str, float]] = {c: {} for c in _LIGA_CODIGOS}

    for _, home, away, gh, ga, codigo in partidos:
        _actualizar_ratings(global_ratings, home, away, gh, ga)
        _actualizar_ratings(liga_ratings[codigo], home, away, gh, ga)

    return global_ratings, liga_ratings


def _buscar_en(ratings: dict[str, float], equipo: str) -> float | None:
    if equipo in ratings:
        return ratings[equipo]
    norm = equipo.lower().strip()
    for k, v in ratings.items():
        if k.lower().strip() == norm:
            return v
    for k, v in ratings.items():
        kn = k.lower().strip()
        if (norm in kn or kn in norm) and len(min(norm, kn, key=len)) >= 5:
            return v
    return None


def obtener_elo(equipo: str, liga: str | None = None) -> float:
    """
    ELO del equipo. Si se pasa `liga`, primero busca en el ELO de esa liga
    (más preciso para equipos recién ascendidos/descendidos).
    Fallback a ELO global si no se encuentra en la liga.
    """
    global_r, liga_r = _calcular_elos()

    if liga:
        codigo = _NOMBRE_A_CODIGO.get(liga.lower().strip()) or liga.upper().strip()
        if codigo in liga_r:
            v = _buscar_en(liga_r[codigo], equipo)
            if v is not None:
                return v

    v = _buscar_en(global_r, equipo)
    return v if v is not None else _INICIO


def invalidar_cache() -> None:
    _calcular_elos.cache_clear()
