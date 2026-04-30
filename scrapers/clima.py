# -*- coding: utf-8 -*-
"""
SCRAPER: Open-Meteo (Clima)
Datos: temperatura, lluvia y viento por coordenadas de estadio.
Fuente: api.open-meteo.com, gratis y sin API key.
Frecuencia: bajo demanda al predecir partido.
Ligas: todas, usando coordenadas del estadio o ciudad.
Output: datos/cache/clima/{estadio}_{fecha}.json.
Estado: activo, uso minimo.
"""
from __future__ import annotations
import json
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Optional

ROOT      = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / "datos" / "cache" / "clima"

_BASE_URL = (
    "https://api.open-meteo.com/v1/forecast"
    "?latitude={lat}&longitude={lon}"
    "&hourly=precipitation,windspeed_10m,temperature_2m"
    "&forecast_days=7&timezone=auto"
)
_HEADERS = {"User-Agent": "FutbolAnalyticsIA/1.0"}

# Coordenadas aproximadas por ciudad/equipo para lookup rápido
_COORD_LIGAS: dict[str, tuple[float, float]] = {
    "Premier League (Inglaterra)":   (51.5, -0.1),
    "La Liga (España)":              (40.4, -3.7),
    "Bundesliga (Alemania)":         (48.1, 11.6),
    "Serie A (Italia)":              (41.9, 12.5),
    "Ligue 1 (Francia)":             (48.9,  2.3),
    "Eredivisie (Paises Bajos)":     (52.3,  4.9),
    "Primeira Liga (Portugal)":      (38.7, -9.1),
    "Jupiler Pro League (Belgica)":  (50.8,  4.4),
    "Brasileirao (Brasil)":          (-23.5, -46.6),
    "Liga 1 (Perú)":                 (-12.1, -77.0),
    "MLS (Estados Unidos)":          (40.7, -74.0),
    "Liga MX (Mexico)":              (19.4, -99.1),
}


def _fetch_clima(lat: float, lon: float) -> Optional[dict]:
    url = _BASE_URL.format(lat=round(lat, 2), lon=round(lon, 2))
    try:
        req = urllib.request.Request(url, headers=_HEADERS)
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


def _factor_lluvia(precipitacion_mm: float) -> float:
    """Más lluvia → menos goles. Efecto máximo -10%."""
    if precipitacion_mm < 1.0:
        return 1.00
    if precipitacion_mm < 3.0:
        return 0.97
    if precipitacion_mm < 8.0:
        return 0.95
    return 0.92


def _factor_viento(viento_kmh: float) -> float:
    """Viento fuerte → menos goles. Efecto máximo -7%."""
    if viento_kmh < 20:
        return 1.00
    if viento_kmh < 40:
        return 0.98
    if viento_kmh < 60:
        return 0.96
    return 0.93


def obtener_factor_clima(
    lat: float,
    lon: float,
    fecha_utc: Optional[datetime] = None,
) -> tuple[float, float]:
    """
    Retorna (factor_lambda_local, factor_lambda_visitante).
    Ambos equipos se ven igualmente afectados por el clima.
    """
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    fecha = (fecha_utc or datetime.now()).date()
    cache_key = f"{round(lat,1)}_{round(lon,1)}_{fecha}"
    cache_path = CACHE_DIR / f"{cache_key}.json"

    if cache_path.exists():
        try:
            data = json.loads(cache_path.read_text())
        except Exception:
            data = None
    else:
        data = _fetch_clima(lat, lon)
        if data:
            try:
                cache_path.write_text(json.dumps(data), encoding="utf-8")
            except Exception:
                pass

    if not data:
        return 1.0, 1.0

    # Extraer datos del día del partido
    try:
        fechas_hora = data.get("hourly", {}).get("time", [])
        precipitaciones = data.get("hourly", {}).get("precipitation", [])
        vientos = data.get("hourly", {}).get("windspeed_10m", [])

        fecha_str = str(fecha)
        indices = [i for i, t in enumerate(fechas_hora) if t.startswith(fecha_str)]
        if not indices:
            return 1.0, 1.0

        lluvia_max = max((precipitaciones[i] for i in indices if i < len(precipitaciones)), default=0.0)
        viento_max = max((vientos[i] for i in indices if i < len(vientos)), default=0.0)
    except Exception:
        return 1.0, 1.0

    factor = _factor_lluvia(lluvia_max) * _factor_viento(viento_max)
    factor = round(max(0.88, factor), 4)
    return factor, factor  # igual para ambos equipos


def obtener_factor_clima_liga(liga: str, fecha_utc: Optional[datetime] = None) -> tuple[float, float]:
    """Atajo: usa coordenadas de la capital/ciudad típica de la liga."""
    coords = _COORD_LIGAS.get(liga)
    if not coords:
        return 1.0, 1.0
    return obtener_factor_clima(coords[0], coords[1], fecha_utc)
