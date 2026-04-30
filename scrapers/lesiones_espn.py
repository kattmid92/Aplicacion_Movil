# -*- coding: utf-8 -*-
"""
SCRAPER: ESPN Lesiones y Suspensiones
Datos: jugador, tipo de lesion y fecha de retorno estimada.
Fuente: ESPN web, scraping HTML tolerante.
Frecuencia: diaria antes de predicciones.
Ligas: equipos cubiertos por ESPN.
Output: datos/cache/lesiones_{liga}.json.
Estado: creado v4.1; pendiente de ejecucion operativa recurrente.
"""
from __future__ import annotations

import json
import re
from html import unescape
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / "datos" / "cache"
URL = "https://www.espn.com/soccer/team/injuries/_/id/{team_id}"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

_LIGA_TEAM_IDS: dict[str, dict[str, str]] = {}


def _limpiar(texto: str) -> str:
    texto = unescape(re.sub(r"<[^>]+>", " ", texto))
    return re.sub(r"\s+", " ", texto).strip()


def _parsear_lesiones(html: str) -> list[dict[str, str]]:
    lesiones: list[dict[str, str]] = []
    filas = re.findall(r"<tr[^>]*>(.*?)</tr>", html, flags=re.I | re.S)
    for fila in filas:
        celdas = [_limpiar(c) for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", fila, flags=re.I | re.S)]
        celdas = [c for c in celdas if c]
        if len(celdas) < 2:
            continue
        jugador = celdas[0]
        tipo = celdas[1] if len(celdas) > 1 else ""
        retorno = celdas[2] if len(celdas) > 2 else ""
        if jugador.lower() in {"player", "jugador", "name"}:
            continue
        lesiones.append({"jugador": jugador, "tipo": tipo, "retorno": retorno})
    return lesiones


def descargar_equipo(team_id: str, timeout: float = 15.0) -> list[dict[str, str]]:
    try:
        with httpx.Client(headers=HEADERS, timeout=timeout, follow_redirects=True) as client:
            response = client.get(URL.format(team_id=team_id))
            response.raise_for_status()
            return _parsear_lesiones(response.text)
    except Exception:
        return []


def descargar_liga(
    liga: str,
    equipos: dict[str, str] | None = None,
    progress_cb=None,
) -> dict[str, list[dict[str, str]]]:
    equipos = equipos or _LIGA_TEAM_IDS.get(liga, {})
    resultado: dict[str, list[dict[str, str]]] = {}
    for equipo, team_id in equipos.items():
        if progress_cb:
            progress_cb(f"Lesiones ESPN: {liga} - {equipo}")
        resultado[equipo] = descargar_equipo(str(team_id))

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    nombre = re.sub(r"[^a-z0-9]+", "_", liga.lower()).strip("_") or "sin_liga"
    ruta = CACHE_DIR / f"lesiones_{nombre}.json"
    ruta.write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")
    return resultado


def descargar_todas(progress_cb=None) -> dict[str, Any]:
    resumen: dict[str, Any] = {"ligas": 0, "equipos": 0, "lesiones": 0, "errores": 0}
    for liga, equipos in _LIGA_TEAM_IDS.items():
        try:
            data = descargar_liga(liga, equipos=equipos, progress_cb=progress_cb)
            resumen["ligas"] += 1
            resumen["equipos"] += len(data)
            resumen["lesiones"] += sum(len(v) for v in data.values())
        except Exception:
            resumen["errores"] += 1
    return resumen
