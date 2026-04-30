# -*- coding: utf-8 -*-
"""
SCRAPER: Understat (xG real)
Datos: xG y xA por equipo/jugador por partido.
Fuente: understat.com, scraping de JSON embebido.
Frecuencia: semanal, despues de que termine la jornada.
Ligas: EPL, La Liga, Serie A, Bundesliga y Ligue 1.
Output: datos/cache/xg/understat_{liga}_{anio}.json.
Estado: activo; ejecutar para refrescar xG real del incremental vigente.
"""
from __future__ import annotations
import json
import re
import time
import urllib.request
from typing import Optional

from motor.rutas_datos import CACHE_DIR

CRUDOS = CACHE_DIR / "xg"

LIGAS_UNDERSTAT = {
    "EPL":        "Premier League (Inglaterra)",
    "La_liga":    "La Liga (España)",
    "Bundesliga": "Bundesliga (Alemania)",
    "Serie_A":    "Serie A (Italia)",
    "Ligue_1":    "Ligue 1 (Francia)",
}

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

def _fetch(url: str) -> str:
    req = urllib.request.Request(url, headers=_HEADERS)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", errors="replace")

def _extraer_teams_data(html: str) -> Optional[dict]:
    """Extrae teamsData embebido en el HTML de Understat."""
    pattern = r"var teamsData\s*=\s*JSON\.parse\('(.+?)'\)"
    m = re.search(pattern, html, re.DOTALL)
    if not m:
        return None
    encoded = m.group(1)
    # Understat escapa Unicode con \uXXXX
    try:
        decoded = encoded.encode("utf-8").decode("unicode_escape")
        return json.loads(decoded)
    except Exception:
        try:
            # Alternativa: reemplazar escapes manualmente
            decoded2 = bytes(encoded, "utf-8").decode("unicode_escape")
            return json.loads(decoded2)
        except Exception:
            return None

def descargar_liga(
    liga_code: str,
    temporadas: list[str],
    progress_cb=None,
    omitir_existentes: bool = True,
) -> dict:
    """
    Descarga xG de Understat para una liga y lista de temporadas.
    temporadas: ["2018", "2019", ..., "2024"] (año de inicio de temporada)
    """
    CRUDOS.mkdir(parents=True, exist_ok=True)
    guardados = errores = omitidos = 0

    for temporada in temporadas:
        ruta = CRUDOS / f"understat_{liga_code}_{temporada}.json"
        if omitir_existentes and ruta.exists() and ruta.stat().st_size > 100:
            omitidos += 1
            if progress_cb:
                progress_cb(f"  Ya existe: understat_{liga_code}_{temporada}.json")
            continue

        url = f"https://understat.com/league/{liga_code}/{temporada}"
        if progress_cb:
            progress_cb(f"  Descargando {liga_code} {temporada}...")
        try:
            html = _fetch(url)
            datos = _extraer_teams_data(html)
            if datos:
                ruta.write_text(
                    json.dumps(datos, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                guardados += 1
                if progress_cb:
                    progress_cb(f"    OK {liga_code} {temporada}: {len(datos)} equipos")
            else:
                errores += 1
                if progress_cb:
                    progress_cb(f"    ERROR {liga_code} {temporada}: no se pudo parsear JSON")
            time.sleep(2.5)
        except Exception as e:
            errores += 1
            if progress_cb:
                progress_cb(f"    ERROR {liga_code} {temporada}: {e}")
            time.sleep(4)

    return {"guardados": guardados, "errores": errores, "omitidos": omitidos}

def descargar_todo(
    temporadas: Optional[list[str]] = None,
    progress_cb=None,
) -> dict:
    """Descarga xG de Understat para todas las ligas disponibles."""
    if temporadas is None:
        temporadas = [str(y) for y in range(2018, 2025)]
    total_g = total_e = total_o = 0
    for liga_code in LIGAS_UNDERSTAT:
        r = descargar_liga(liga_code, temporadas, progress_cb)
        total_g += r["guardados"]
        total_e += r["errores"]
        total_o += r["omitidos"]
    return {"guardados": total_g, "errores": total_e, "omitidos": total_o}
