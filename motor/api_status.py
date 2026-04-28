"""
api_status.py — Verifica el estado de las 3 APIs disponibles
y selecciona automáticamente la que tiene más requests libres.

APIs configuradas:
  1. API-Football principal  (APIFOOTBALL_KEY)
  2. API-Football respaldo 1 (APIFOOTBALL_KEY_2)
  3. API-Football respaldo 2 (APIFOOTBALL_KEY_3)

Cómo agregar una API de respaldo:
  1. Ve a https://dashboard.api-football.com/register
  2. Crea cuenta con un correo diferente (puede ser gmail + alias: tumail+2@gmail.com)
  3. Copia tu API key y pégala en `.env`
"""

import httpx
from typing import Optional
from motor.credenciales import api_football_keys

# ── API keys leídas desde entorno (.env) ───────────────────────────────
_keys = api_football_keys()
APIS = [
    {
        "nombre": "Principal",
        "key":    _keys[0] if len(_keys) > 0 else "",
        "url":    "https://v3.football.api-sports.io",
    },
    {
        "nombre": "Respaldo 1",
        "key":    _keys[1] if len(_keys) > 1 else "",
        "url":    "https://v3.football.api-sports.io",
    },
    {
        "nombre": "Respaldo 2",
        "key":    _keys[2] if len(_keys) > 2 else "",
        "url":    "https://v3.football.api-sports.io",
    },
]
# ────────────────────────────────────────────────────────────────────────

_TIMEOUT = 6


def obtener_estado_todas() -> list[dict]:
    """
    Consulta el /status de cada API y devuelve lista con estado de cada una.
    Omite las que no tienen key configurada.
    """
    resultados = []
    for api in APIS:
        if not api["key"]:
            resultados.append({
                "nombre":    api["nombre"],
                "key":       "",
                "usadas":    0,
                "limite":    100,
                "libres":    0,
                "pct":       100,
                "activa":    False,
                "error":     "Sin configurar",
            })
            continue
        try:
            r = httpx.get(
                f"{api['url']}/status",
                headers={"x-apisports-key": api["key"]},
                timeout=_TIMEOUT,
            )
            payload = r.json()
            errors = payload.get("errors") or {}
            if errors:
                resultados.append({
                    "nombre":  api["nombre"],
                    "key":     api["key"],
                    "usadas":  0,
                    "limite":  100,
                    "libres":  0,
                    "pct":     100,
                    "activa":  False,
                    "error":   str(errors)[:60],
                })
                continue

            d = payload.get("response", {})
            if isinstance(d, list):
                d = d[0] if d else {}

            usadas = d.get("requests", {}).get("current", 0) or 0
            limite = d.get("requests", {}).get("limit_day", 100) or 100
            libres = max(limite - usadas, 0)
            resultados.append({
                "nombre":  api["nombre"],
                "key":     api["key"],
                "usadas":  usadas,
                "limite":  limite,
                "libres":  libres,
                "pct":     int(usadas / limite * 100) if limite else 100,
                "activa":  True,
                "error":   None,
            })
        except Exception as e:
            resultados.append({
                "nombre":  api["nombre"],
                "key":     api["key"],
                "usadas":  0,
                "limite":  100,
                "libres":  0,
                "pct":     100,
                "activa":  False,
                "error":   str(e)[:60],
            })
    return resultados


def mejor_api() -> Optional[dict]:
    """
    Devuelve la API con más requests libres.
    Si todas tienen 0 libres o están caídas, devuelve None.
    """
    estados = obtener_estado_todas()
    activas = [e for e in estados if e["activa"] and e["libres"] > 0]
    if not activas:
        return None
    return max(activas, key=lambda x: x["libres"])


def get_headers_mejor_api() -> Optional[dict]:
    """
    Devuelve los headers HTTP listos para usar con la mejor API disponible.
    """
    api = mejor_api()
    if not api:
        return None
    return {"x-apisports-key": api["key"]}
