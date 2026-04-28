# -*- coding: utf-8 -*-
"""
Forma reciente específica por localía.
- Local: solo últimos N partidos EN CASA
- Visitante: solo últimos N partidos FUERA

Factor resultante en [0.91, 1.09] con ponderación exponencial.
"""
from __future__ import annotations
import csv
import math
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

ROOT   = Path(__file__).resolve().parent.parent
CRUDOS = ROOT / "datos" / "crudos"
_CODIGOS   = ["E0", "SP1", "I1", "D1", "F1", "P1", "B1", "N1"]
_N_DEFAULT = 6
_DECAY     = 0.25


@lru_cache(maxsize=1)
def _cargar_resultados() -> dict:
    datos: dict[str, dict] = defaultdict(lambda: {"local": [], "visitante": []})
    for codigo in _CODIGOS:
        for ruta in sorted(CRUDOS.glob(f"{codigo}_*.csv"), reverse=True):
            try:
                with ruta.open(encoding="latin-1", newline="") as f:
                    filas = list(csv.DictReader(f))
                filas.sort(key=lambda r: str(r.get("Date") or ""), reverse=True)
                for row in filas:
                    home = (row.get("HomeTeam") or "").strip().lower()
                    away = (row.get("AwayTeam") or "").strip().lower()
                    ftr  = (row.get("FTR") or "").strip()
                    if not home or not away or ftr not in ("H", "D", "A"):
                        continue
                    pts_h = 1.0 if ftr == "H" else (0.5 if ftr == "D" else 0.0)
                    pts_a = 1.0 if ftr == "A" else (0.5 if ftr == "D" else 0.0)
                    datos[home]["local"].append(pts_h)
                    datos[away]["visitante"].append(pts_a)
            except Exception:
                continue
    return dict(datos)


def _factor_racha(puntos: list, n: int) -> float:
    sel   = puntos[:n]
    if not sel:
        return 1.0
    pesos  = [math.exp(-_DECAY * i) for i in range(len(sel))]
    sp     = sum(pesos)
    media  = sum(p * v for p, v in zip(pesos, sel)) / sp
    return round(0.91 + media * 0.18, 4)


def _buscar(datos: dict, norm: str, clave: str) -> list:
    pts = datos.get(norm, {}).get(clave, [])
    if len(pts) >= 3:
        return pts
    for k, v in datos.items():
        if (norm in k or k in norm) and len(min(norm, k, key=len)) >= 4:
            pts = v.get(clave, [])
            if len(pts) >= 3:
                return pts
    return []


def obtener_factor_forma_local(equipo: str, n: int = _N_DEFAULT) -> float:
    datos = _cargar_resultados()
    pts   = _buscar(datos, equipo.lower().strip(), "local")
    return _factor_racha(pts, n) if len(pts) >= 3 else 1.0


def obtener_factor_forma_visitante(equipo: str, n: int = _N_DEFAULT) -> float:
    datos = _cargar_resultados()
    pts   = _buscar(datos, equipo.lower().strip(), "visitante")
    return _factor_racha(pts, n) if len(pts) >= 3 else 1.0


def obtener_factores_racha(local: str, visitante: str, n: int = _N_DEFAULT) -> tuple:
    return obtener_factor_forma_local(local, n), obtener_factor_forma_visitante(visitante, n)


# ── Clean sheets defensivo ────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def _cargar_cs() -> dict:
    """Tasa de clean sheets por equipo y localía (no conceder goles)."""
    datos: dict[str, dict] = defaultdict(lambda: {"cs_local": [], "cs_visitante": []})
    for codigo in _CODIGOS:
        for ruta in sorted(CRUDOS.glob(f"{codigo}_*.csv"), reverse=True):
            try:
                with ruta.open(encoding="latin-1", newline="") as f:
                    filas = list(csv.DictReader(f))
                filas.sort(key=lambda r: str(r.get("Date") or ""), reverse=True)
                for row in filas:
                    home = (row.get("HomeTeam") or "").strip().lower()
                    away = (row.get("AwayTeam") or "").strip().lower()
                    if not home or not away:
                        continue
                    try:
                        fthg = int(float(row.get("FTHG") or -1))
                        ftag = int(float(row.get("FTAG") or -1))
                    except (ValueError, TypeError):
                        continue
                    if fthg < 0 or ftag < 0:
                        continue
                    datos[home]["cs_local"].append(1 if ftag == 0 else 0)
                    datos[away]["cs_visitante"].append(1 if fthg == 0 else 0)
            except Exception:
                continue
    return dict(datos)


def obtener_factor_cs_defensivo(equipo: str, como_local: bool, n: int = _N_DEFAULT) -> float:
    """
    Factor defensivo basado en portería a cero (clean sheets).
    Alta tasa CS → factor < 1.0 para reducir la lambda ofensiva del rival.
    Rango: [0.88, 1.00]. Neutral (1.0) si < 3 partidos.
    """
    datos = _cargar_cs()
    clave = "cs_local" if como_local else "cs_visitante"
    partidos = _buscar(datos, equipo.lower().strip(), clave)
    if len(partidos) < 3:
        return 1.0
    sel   = partidos[:n]
    pesos = [math.exp(-_DECAY * i) for i in range(len(sel))]
    sp    = sum(pesos)
    tasa  = sum(p * v for p, v in zip(pesos, sel)) / sp
    # tasa CS 0.0 → factor 1.00 (sin efecto), tasa 1.0 → factor 0.88 (−12% lambda rival)
    return round(1.0 - tasa * 0.12, 4)


def invalidar_cache() -> None:
    _cargar_resultados.cache_clear()
    _cargar_cs.cache_clear()
