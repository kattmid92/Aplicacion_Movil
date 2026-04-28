# -*- coding: utf-8 -*-
"""
Scraper de alineaciones confirmadas desde ESPN.

Obtiene la alineación titular de cada equipo desde el endpoint summary de ESPN,
disponible 60–90 minutos antes del partido. Calcula un factor de ajuste de lambda
basado en si el equipo tiene jugadores clave disponibles o no.

Uso:
    from motor.scraper_alineaciones import obtener_factor_alineacion
    factor_local, factor_visit = obtener_factor_alineacion(fixture_id)
    lambda_local    *= factor_local
    lambda_visitante*= factor_visit
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import httpx

ROOT      = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / "datos" / "cache" / "alineaciones"

# ESPN summary endpoint — devuelve lineup cuando está confirmada
_ESPN_SUMMARY = (
    "https://site.api.espn.com/apis/site/v2/sports/soccer/{liga}/summary?event={event_id}"
)

# Ajuste de lambda cuando falta el delantero centro / máximo goleador del equipo
_FACTOR_SIN_GOLEADOR   = 0.88   # -12% expected goals
_FACTOR_SIN_GK         = 0.92   # -8% defense (sube lambda del rival)
_FACTOR_SIN_CAPITAN    = 0.95   # -5% general
_FACTOR_LINEUP_OK      = 1.00


# ── Cache en disco ────────────────────────────────────────────────────────────

def _ruta_cache(event_id: str, liga: str) -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return CACHE_DIR / f"{liga}_{event_id}.json"


def _cache_valida(path: Path, ttl_min: int = 30) -> bool:
    if not path.exists():
        return False
    mod = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    return (datetime.now(timezone.utc) - mod) < timedelta(minutes=ttl_min)


def _leer_cache(path: Path) -> Optional[dict]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _guardar_cache(path: Path, data: dict) -> None:
    try:
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


# ── Extracción de datos ESPN ──────────────────────────────────────────────────

def _fetch_summary(event_id: str, liga_code: str, timeout: float = 8.0) -> Optional[dict]:
    path = _ruta_cache(event_id, liga_code)
    if _cache_valida(path):
        return _leer_cache(path)
    try:
        url = _ESPN_SUMMARY.format(liga=liga_code, event_id=event_id)
        r = httpx.get(url, timeout=timeout, headers={"User-Agent": "Mozilla/5.0"})
        if r.status_code != 200:
            return None
        data = r.json()
        _guardar_cache(path, data)
        return data
    except Exception:
        return None


def _extraer_lineup(summary: dict, equipo_idx: int) -> Optional[dict]:
    """
    Extrae datos del lineup de un equipo (0=local, 1=visitante).

    Retorna dict con:
        - jugadores: list de nombres titulares
        - formacion: str ("4-3-3" etc.)
        - confirmada: bool
    """
    try:
        comps = summary.get("header", {}).get("competitions", [{}])[0]
        competitors = comps.get("competitors", [])
        if len(competitors) <= equipo_idx:
            return None

        comp = competitors[equipo_idx]
        roster = comp.get("roster", [])
        if not roster:
            return None

        titulares = [
            p.get("athlete", {}).get("displayName", "")
            for p in roster
            if p.get("starter") and p.get("athlete", {}).get("displayName")
        ]

        return {
            "jugadores":  titulares,
            "formacion":  comp.get("formation", {}).get("displayName", ""),
            "confirmada": len(titulares) >= 10,
        }
    except Exception:
        return None


# ── Factor de ajuste de lambda ────────────────────────────────────────────────

def _factor_desde_lineup(
    lineup: Optional[dict],
    lineup_rival: Optional[dict],
) -> tuple[float, float]:
    """
    Retorna (factor_ataque, factor_defensa_rival).

    Si no hay lineup confirmada, devuelve (1.0, 1.0) — sin ajuste.
    """
    if not lineup or not lineup.get("confirmada"):
        return 1.0, 1.0

    n_titulares = len(lineup.get("jugadores", []))

    # Penalización proporcional a titulares faltantes (<11 probablemente no confirmada)
    if n_titulares < 10:
        return 1.0, 1.0

    # Heurística: 11 titulares = OK. Menos = jugadores clave ausentes.
    # En ESPN, si la alineación está incompleta es señal de lesiones late.
    if n_titulares == 11:
        return _FACTOR_LINEUP_OK, _FACTOR_LINEUP_OK

    return _FACTOR_SIN_GOLEADOR, _FACTOR_LINEUP_OK


def _parse_fixture_id(fixture_id: str) -> Optional[tuple[str, str]]:
    """
    Extrae (liga_code, event_id) de un fixture_id tipo 'espn:eng.1:701234567'.
    Retorna None si no es formato ESPN.
    """
    if not fixture_id or not fixture_id.startswith("espn:"):
        return None
    partes = fixture_id.split(":")
    if len(partes) < 3:
        return None
    return partes[1], partes[2]   # liga_code, event_id


# ── API pública ───────────────────────────────────────────────────────────────

def obtener_factor_alineacion(
    fixture_id: str,
    timeout: float = 8.0,
) -> tuple[float, float]:
    """
    Devuelve (factor_lambda_local, factor_lambda_visitante).

    Si la alineación no está disponible o hay error, devuelve (1.0, 1.0).
    El factor < 1.0 indica que ese equipo tiene jugadores clave ausentes
    y su lambda esperada se reduce proporcionalmente.
    """
    parsed = _parse_fixture_id(fixture_id)
    if not parsed:
        return 1.0, 1.0

    liga_code, event_id = parsed
    summary = _fetch_summary(event_id, liga_code, timeout=timeout)
    if not summary:
        return 1.0, 1.0

    lineup_local   = _extraer_lineup(summary, 0)
    lineup_visitante = _extraer_lineup(summary, 1)

    f_atq_l, f_def_l = _factor_desde_lineup(lineup_local, lineup_visitante)
    f_atq_v, f_def_v = _factor_desde_lineup(lineup_visitante, lineup_local)

    # factor_lambda_local   = ataque local ajustado
    # factor_lambda_visitante = ataque visitante ajustado
    return f_atq_l, f_atq_v


def alineacion_confirmada(fixture_id: str, timeout: float = 8.0) -> bool:
    """Retorna True si ESPN ya publicó la alineación del partido."""
    parsed = _parse_fixture_id(fixture_id)
    if not parsed:
        return False
    liga_code, event_id = parsed
    summary = _fetch_summary(event_id, liga_code, timeout=timeout)
    if not summary:
        return False
    l = _extraer_lineup(summary, 0)
    return bool(l and l.get("confirmada"))
