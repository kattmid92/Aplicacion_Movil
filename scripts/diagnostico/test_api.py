# -*- coding: utf-8 -*-
# ruff: noqa: E402
"""
Script para probar la conexion con API-Football.
Ejecutar: python scripts/diagnostico/test_api.py
Compatible con Windows (sin emojis que rompan cp1252).
"""
from datetime import date
from pathlib import Path
import sys

import httpx

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from motor.credenciales import api_football_key_principal

API_KEY  = api_football_key_principal()
BASE_URL = "https://v3.football.api-sports.io"
HEADERS  = {"x-apisports-key": API_KEY} if API_KEY else {}
__test__ = False


def probar_endpoint(endpoint, params):
    print(f"\nGET /{endpoint}  params={params}")
    try:
        r = httpx.get(f"{BASE_URL}/{endpoint}", headers=HEADERS, params=params, timeout=10)
        print(f"  HTTP: {r.status_code}")
        data = r.json()
        errores = data.get("errors", {})
        if errores:
            print(f"  ERROR: {errores}")
            return
        response = data.get("response", [])
        # /status devuelve un objeto dict, no lista
        if isinstance(response, dict):
            reqs = response.get("requests", {})
            plan = response.get("subscription", {}).get("plan", "?")
            print(f"  OK - Plan: {plan} | Requests: {reqs.get('current','?')}/{reqs.get('limit_day','?')}")
        elif isinstance(response, list):
            print(f"  OK - Resultados: {len(response)}")
            for item in response[:3]:
                teams = item.get("teams", {})
                if teams:
                    h = teams.get("home", {}).get("name", "")
                    a = teams.get("away", {}).get("name", "")
                    liga = item.get("league", {}).get("name", "")
                    print(f"    -> {h} vs {a}  [{liga}]")
                else:
                    print(f"    -> {str(item)[:80]}")
        else:
            print(f"  Respuesta: {str(response)[:200]}")
    except Exception as e:
        print(f"  EXCEPCION: {e}")


def main() -> int:
    hoy = date.today().isoformat()
    if not API_KEY:
        raise SystemExit("APIFOOTBALL_KEY no configurada en .env")

    # 1. Estado de la cuenta
    probar_endpoint("status", {})

    # 2. Partidos en vivo ahora
    probar_endpoint("fixtures", {"live": "all"})

    # 3. Partidos de hoy (sin season - compatible plan Free)
    probar_endpoint("fixtures", {"date": hoy})

    # 4. Partidos de hoy La Liga (sin season)
    probar_endpoint("fixtures", {"league": 140, "date": hoy})

    # 5. Partidos de hoy Premier League (sin season)
    probar_endpoint("fixtures", {"league": 39, "date": hoy})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
