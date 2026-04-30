# -*- coding: utf-8 -*-
"""
SCRAPER: ESPN Tabla de Posiciones
Datos: posicion, puntos, PJ, PG, PE, PP, GF, GC y diferencia.
Fuente: ESPN API, site.api.espn.com.
Frecuencia: diaria o antes de cada jornada.
Ligas: 18 ligas, incluyendo Liga 1 Peru, Libertadores y Sudamericana.
Output: datos/cache/tabla/tabla_{liga}.json.
Estado: activo.
"""
from __future__ import annotations
import json
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

ROOT      = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / "datos" / "cache" / "tabla"

_ESPN_STANDINGS = "https://site.api.espn.com/apis/v2/sports/soccer/{liga}/standings"
_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; FutbolAnalyticsIA/1.0)"}
_CACHE_TTL_H = 12  # refrescar cada 12 horas

_LIGAS_ESPN: dict[str, str] = {
    "Premier League (Inglaterra)":   "eng.1",
    "La Liga (España)":              "esp.1",
    "Bundesliga (Alemania)":         "ger.1",
    "Serie A (Italia)":              "ita.1",
    "Ligue 1 (Francia)":             "fra.1",
    "Eredivisie (Paises Bajos)":     "ned.1",
    "Primeira Liga (Portugal)":      "por.1",
    "Jupiler Pro League (Belgica)":  "bel.1",
    "Championship (Inglaterra)":     "eng.2",
    "Bundesliga 2 (Alemania)":       "ger.2",
    "Serie B (Italia)":              "ita.2",
    "La Liga 2 (España)":            "esp.2",
    "Brasileirao (Brasil)":          "bra.1",
    "Liga 1 (Perú)":                 "per.1",
    "Liga MX (Mexico)":              "mex.1",
    "MLS (Estados Unidos)":          "usa.1",
    "Premiership (Escocia)":         "sco.1",
    "Super Lig (Turquia)":           "tur.1",
}


def _cache_valida(path: Path) -> bool:
    if not path.exists():
        return False
    try:
        mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
        return (datetime.now(timezone.utc) - mtime) < timedelta(hours=_CACHE_TTL_H)
    except Exception:
        return False


def _fetch_standings(liga_code: str) -> Optional[dict]:
    url = _ESPN_STANDINGS.format(liga=liga_code)
    try:
        req = urllib.request.Request(url, headers=_HEADERS)
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


def descargar_tabla(liga: str) -> Optional[dict]:
    """Descarga y cachea la tabla de una liga."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    liga_code = _LIGAS_ESPN.get(liga)
    if not liga_code:
        return None

    cache_path = CACHE_DIR / f"tabla_{liga_code.replace('.', '_')}.json"
    if _cache_valida(cache_path):
        try:
            return json.loads(cache_path.read_text(encoding="utf-8"))
        except Exception:
            pass

    data = _fetch_standings(liga_code)
    if data:
        try:
            cache_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
    return data


def _parsear_tabla(data: dict) -> dict[str, int]:
    """Extrae {nombre_equipo: posicion} del JSON de ESPN."""
    tabla: dict[str, int] = {}
    try:
        grupos = data.get("standings", {}).get("entries", [])
        if not grupos:
            grupos = data.get("children", [{}])[0].get("standings", {}).get("entries", [])
        for entry in grupos:
            nombre = (
                entry.get("team", {}).get("displayName") or
                entry.get("team", {}).get("name") or ""
            )
            posicion = int(entry.get("stats", [{}])[0].get("value", 0))  # primer stat suele ser posición
            # Buscar stat "rank" si existe
            for stat in entry.get("stats", []):
                if stat.get("name") in ("rank", "gamesPlayed", "wins"):
                    if stat.get("name") == "rank":
                        posicion = int(stat.get("value", posicion))
                        break
            if nombre:
                tabla[nombre.lower().strip()] = posicion
    except Exception:
        pass
    return tabla


def obtener_posicion(equipo: str, liga: str) -> Optional[int]:
    """Retorna la posición en tabla del equipo (1=primero, N=último)."""
    data = descargar_tabla(liga)
    if not data:
        return None
    tabla = _parsear_tabla(data)
    norm = equipo.lower().strip()
    if norm in tabla:
        return tabla[norm]
    for k, v in tabla.items():
        if (norm in k or k in norm) and len(min(norm, k, key=len)) >= 5:
            return v
    return None


def obtener_factor_posicion(local: str, visitante: str, liga: str, n_equipos: int = 20) -> tuple[float, float]:
    """
    Retorna (factor_local, factor_visitante) según posición en tabla.
    Líder → 1.04, último → 0.97. Diferencia de 7% máximo.
    El equipo en descenso juega con presión extra (puede ir arriba o abajo).
    """
    pos_l = obtener_posicion(local, liga)
    pos_v = obtener_posicion(visitante, liga)

    def _factor(pos: Optional[int]) -> float:
        if pos is None:
            return 1.0
        # Normalizar: 1er lugar → 1.04, último → 0.97
        ratio = (n_equipos - pos) / (n_equipos - 1)  # 1.0 si es líder, 0.0 si es último
        return round(max(0.97, min(1.04, 0.97 + ratio * 0.07)), 4)

    return _factor(pos_l), _factor(pos_v)


def descargar_todas(ligas: Optional[list[str]] = None, progress_cb=None) -> dict:
    """Descarga tablas de todas las ligas configuradas."""
    ligas = ligas or list(_LIGAS_ESPN.keys())
    ok = err = 0
    for liga in ligas:
        if progress_cb:
            progress_cb(f"  Descargando tabla: {liga}...")
        data = descargar_tabla(liga)
        if data:
            ok += 1
        else:
            err += 1
    return {"ok": ok, "errores": err}
