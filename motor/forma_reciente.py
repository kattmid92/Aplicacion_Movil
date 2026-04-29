# -*- coding: utf-8 -*-
"""
Forma reciente de equipos calculada desde CSVs históricos + partidos recientes.

Calcula un factor multiplicativo para ajustar lambda_local y lambda_visitante
basado en el rendimiento de cada equipo en los últimos N partidos.

Factor = 1 + k * (forma - 0.5)
  - forma = pts_obtenidos / (3 * n_partidos) → [0.0, 1.0]
  - k = 0.18 (máximo ±9% de ajuste para equipos perfectos/pésimos)
  - forma=0.5 → factor=1.0 (sin ajuste, promedio)
  - forma=1.0 → factor=1.09 (equipo en racha perfecta)
  - forma=0.0 → factor=0.91 (equipo sin puntos en N partidos)

Uso:
    from motor.forma_reciente import obtener_factores_forma
    f_local, f_visit = obtener_factores_forma('Arsenal', 'Chelsea', n=5)
    lambda_local    *= f_local
    lambda_visitante *= f_visit
"""
from __future__ import annotations

import csv
import math
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Optional

ROOT      = Path(__file__).resolve().parent.parent
CRUDOS    = ROOT / "datos" / "crudos"
CACHE_DIR = ROOT / "datos" / "cache" / "forma"

# Peso del ajuste por forma (k en la fórmula)
_K_FORMA = 0.18
# Número de partidos recientes por defecto
_N_DEFAULT = 5
# TTL del cache en disco (horas)
_CACHE_TTL_H = 6
# Máximo de CSVs a leer para encontrar datos recientes
_MAX_CSVS_POR_LIGA = 3

_LIGA_MAP = {
    "E0":  "Premier League (Inglaterra)",
    "SP1": "La Liga",
    "I1":  "Serie A",
    "D1":  "Bundesliga",
    "F1":  "Ligue 1",
    "P1":  "Primeira Liga",
    "B1":  "Jupiler Pro League",
    "N1":  "Eredivisie",
}


# ── Cache en disco ────────────────────────────────────────────────────────────

def _ruta_cache(equipo: str) -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    nombre = "".join(c if c.isalnum() else "_" for c in equipo.lower())
    return CACHE_DIR / f"{nombre}.json"


def _cache_valida(path: Path) -> bool:
    if not path.exists():
        return False
    try:
        mtime = datetime.fromtimestamp(path.stat().st_mtime)
        return (datetime.now() - mtime) < timedelta(hours=_CACHE_TTL_H)
    except Exception:
        return False


# ── Carga de partidos desde CSVs ──────────────────────────────────────────────

@lru_cache(maxsize=1)
def _cargar_todos_los_partidos() -> list[dict]:
    """
    Lee todos los CSVs Football-Data y devuelve lista de partidos ordenados
    por fecha descendente (más recientes primero).
    """
    partidos: list[dict] = []

    for codigo in _LIGA_MAP:
        # Tomar solo los últimos _MAX_CSVS_POR_LIGA archivos (más recientes)
        archivos = sorted(CRUDOS.glob(f"{codigo}_*.csv"))[-_MAX_CSVS_POR_LIGA:]
        for ruta in archivos:
            try:
                with ruta.open(encoding="latin-1", newline="") as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        home = (row.get("HomeTeam") or "").strip()
                        away = (row.get("AwayTeam") or "").strip()
                        fthg = row.get("FTHG") or row.get("HG") or ""
                        ftag = row.get("FTAG") or row.get("AG") or ""
                        fecha_str = (row.get("Date") or "").strip()
                        if not (home and away and fthg and ftag and fecha_str):
                            continue
                        try:
                            gh = int(float(fthg))
                            ga = int(float(ftag))
                        except (ValueError, TypeError):
                            continue
                        # Parsear fecha DD/MM/YY o DD/MM/YYYY
                        for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d"):
                            try:
                                fecha = datetime.strptime(fecha_str, fmt)
                                break
                            except ValueError:
                                fecha = None
                        if not fecha:
                            continue
                        partidos.append({
                            "fecha": fecha,
                            "home": home,
                            "away": away,
                            "gh": gh,
                            "ga": ga,
                        })
            except Exception:
                continue

    # Ordenar por fecha descendente
    partidos.sort(key=lambda x: x["fecha"], reverse=True)
    return partidos


def _normalizar(nombre: str) -> str:
    return nombre.lower().strip()


def _puntos(gh: int, ga: int, es_local: bool) -> int:
    if es_local:
        return 3 if gh > ga else (1 if gh == ga else 0)
    else:
        return 3 if ga > gh else (1 if gh == ga else 0)


# ── Forma de un equipo ────────────────────────────────────────────────────────

def _forma_equipo_simple(nombre: str, n: int = _N_DEFAULT) -> float:
    """
    Devuelve la forma normalizada [0.0, 1.0] del equipo en sus últimos n partidos.
    0.5 = promedio, 1.0 = perfecto (todos ganados), 0.0 = sin puntos.
    Versión simple sin ponderación ELO (usado como fallback).
    """
    nombre_norm = _normalizar(nombre)
    todos = _cargar_todos_los_partidos()

    pts_total = 0
    n_partidos = 0

    for p in todos:
        if n_partidos >= n:
            break
        if _normalizar(p["home"]) == nombre_norm:
            pts_total += _puntos(p["gh"], p["ga"], es_local=True)
            n_partidos += 1
        elif _normalizar(p["away"]) == nombre_norm:
            pts_total += _puntos(p["gh"], p["ga"], es_local=False)
            n_partidos += 1

    if n_partidos == 0:
        return 0.5  # sin datos = promedio

    return pts_total / (3.0 * n_partidos)


# ── Forma local/visitante separada ────────────────────────────────────────────

def _forma_especifica_simple(nombre: str, como_local: bool, n: int = _N_DEFAULT) -> float:
    """
    Forma del equipo solo en partidos como local (o como visitante).
    Más precisa para ajustar lambdas específicas.
    Versión simple sin ponderación ELO (usado como fallback).
    """
    nombre_norm = _normalizar(nombre)
    todos = _cargar_todos_los_partidos()

    pts_total = 0
    n_partidos = 0

    for p in todos:
        if n_partidos >= n:
            break
        if como_local and _normalizar(p["home"]) == nombre_norm:
            pts_total += _puntos(p["gh"], p["ga"], es_local=True)
            n_partidos += 1
        elif not como_local and _normalizar(p["away"]) == nombre_norm:
            pts_total += _puntos(p["gh"], p["ga"], es_local=False)
            n_partidos += 1

    if n_partidos == 0:
        # Fallback: forma general
        return _forma_equipo_simple(nombre, n)

    return pts_total / (3.0 * n_partidos)


def _forma_equipo_elo(nombre: str, n: int = _N_DEFAULT, como_local: Optional[bool] = None) -> float:
    """
    Forma ponderada por calidad del rival (ELO) y decay exponencial por recencia.

    Reemplaza la forma simple pts/(3*n).
    Retorna [0.0, 1.0] donde 0.5 = promedio.
    """
    try:
        from motor.elo import obtener_elo
    except Exception:
        # Fallback a forma simple si ELO no disponible
        if como_local is None:
            return _forma_equipo_simple(nombre, n)
        return _forma_especifica_simple(nombre, como_local, n)

    nombre_norm = _normalizar(nombre)
    todos = _cargar_todos_los_partidos()

    suma_peso = 0.0
    suma_pts_peso = 0.0
    n_encontrados = 0

    for i, p in enumerate(todos):
        if n_encontrados >= n:
            break

        es_home = _normalizar(p["home"]) == nombre_norm
        es_away = _normalizar(p["away"]) == nombre_norm

        if como_local is True and not es_home:
            continue
        if como_local is False and not es_away:
            continue
        if not (es_home or es_away):
            continue

        rival = p["away"] if es_home else p["home"]
        elo_rival = obtener_elo(rival)
        # Normalizar calidad: ELO 1500 = 1.0
        calidad = max(0.5, elo_rival / 1500.0)
        # Decay exponencial: match más reciente tiene decay=1.0
        decay = math.exp(-0.25 * n_encontrados)
        peso = calidad * decay

        pts = _puntos(p["gh"], p["ga"], es_local=es_home)
        suma_pts_peso += pts * peso
        suma_peso += 3.0 * peso  # máximo posible con ese peso
        n_encontrados += 1

    if suma_peso <= 0 or n_encontrados == 0:
        return 0.5

    return max(0.0, min(1.0, suma_pts_peso / suma_peso))


# ── Factor lambda ─────────────────────────────────────────────────────────────

def _factor_de_forma(forma: float, k: float = _K_FORMA) -> float:
    """Convierte forma [0,1] a factor multiplicativo centrado en 1.0."""
    return max(0.80, min(1.20, 1.0 + k * (forma - 0.5)))


def _xg_para_partido(partido: dict, equipo: str, es_local: bool) -> tuple[float, float]:
    rival = partido["away"] if es_local else partido["home"]
    try:
        from motor.xg_csv import obtener_xg_proxy

        xg_equipo = obtener_xg_proxy(equipo, como_local=es_local) or 0.0
        xg_rival = obtener_xg_proxy(rival, como_local=not es_local) or 0.0
        if xg_equipo > 0 and xg_rival > 0:
            return xg_equipo, xg_rival
    except Exception:
        pass

    gf = partido["gh"] if es_local else partido["ga"]
    ga = partido["ga"] if es_local else partido["gh"]
    return max(0.25, 0.65 * gf + 0.45), max(0.25, 0.65 * ga + 0.45)


def calcular_xpts(equipo: str, ultimos_n: int = 10) -> Optional[float]:
    try:
        import numpy as np
    except Exception:
        return None

    equipo_norm = _normalizar(equipo)
    partidos = []
    for p in _cargar_todos_los_partidos():
        es_local = _normalizar(p["home"]) == equipo_norm
        es_visitante = _normalizar(p["away"]) == equipo_norm
        if not (es_local or es_visitante):
            continue
        partidos.append((p, es_local))
        if len(partidos) >= ultimos_n:
            break

    if len(partidos) < 3:
        return None

    seed = abs(hash(equipo_norm)) % (2**32)
    rng = np.random.default_rng(seed)
    total_xpts = 0.0
    for partido, es_local in partidos:
        xg_equipo, xg_rival = _xg_para_partido(partido, equipo, es_local)
        goles_eq = rng.poisson(max(0.05, xg_equipo), size=10000)
        goles_rival = rng.poisson(max(0.05, xg_rival), size=10000)
        p_win = float((goles_eq > goles_rival).mean())
        p_draw = float((goles_eq == goles_rival).mean())
        total_xpts += 3.0 * p_win + p_draw
    return total_xpts


def _blend_factor_xpts(equipo: str, factor_actual: float, n: int) -> float:
    n_xpts = max(3, n)
    xpts = calcular_xpts(equipo, ultimos_n=n_xpts)
    if xpts is None:
        return factor_actual
    factor_xpts = max(0.80, min(1.20, xpts / (n_xpts * 1.4)))
    return max(0.80, min(1.20, 0.6 * factor_actual + 0.4 * factor_xpts))


# ── API pública ───────────────────────────────────────────────────────────────

def obtener_factores_forma(
    local: str,
    visitante: str,
    n: int = _N_DEFAULT,
    usar_forma_especifica: bool = True,
) -> tuple[float, float]:
    """
    Devuelve (factor_lambda_local, factor_lambda_visitante).

    factor > 1.0 → equipo en buena racha → sube su lambda
    factor < 1.0 → equipo en mala racha  → baja su lambda
    factor = 1.0 → forma promedio

    Args:
        local:     Nombre del equipo local.
        visitante: Nombre del equipo visitante.
        n:         Últimos N partidos a considerar.
        usar_forma_especifica: Si True, usa solo partidos como local/visitante.
    """
    try:
        if usar_forma_especifica:
            forma_l = _forma_equipo_elo(local,     n=n, como_local=True)
            forma_v = _forma_equipo_elo(visitante,  n=n, como_local=False)
        else:
            forma_l = _forma_equipo_elo(local,     n=n)
            forma_v = _forma_equipo_elo(visitante,  n=n)
        factor_l = _factor_de_forma(forma_l)
        factor_v = _factor_de_forma(forma_v)
        return _blend_factor_xpts(local, factor_l, n), _blend_factor_xpts(visitante, factor_v, n)
    except Exception:
        return 1.0, 1.0


def invalidar_cache() -> None:
    """Limpia la caché de partidos cargados (llamar tras actualizar CSVs)."""
    _cargar_todos_los_partidos.cache_clear()
