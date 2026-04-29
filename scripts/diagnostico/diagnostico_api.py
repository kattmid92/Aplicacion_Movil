# -*- coding: utf-8 -*-
# ruff: noqa: E402
"""
Script de diagnóstico para verificar conexión con API-Football.
Ejecutar: python scripts/diagnostico/diagnostico_api.py
Compatible con Windows (sin emojis que rompan cp1252).
"""
from datetime import date, timedelta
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

LIGAS_IDS = {39, 140, 78, 135, 61, 268, 2, 3, 13, 11, 9, 1}

def get(endpoint, params):
    r = httpx.get(f"{BASE_URL}/{endpoint}", headers=HEADERS, params=params, timeout=15)
    return r.json()

print("=" * 60)
print("DIAGNOSTICO - consulta por fecha (plan Free)")
print("=" * 60)
if not API_KEY:
    raise SystemExit("APIFOOTBALL_KEY no configurada en .env")

# Estado de la cuenta
data_status = get("status", {})
rsp = data_status.get("response", {})
if isinstance(rsp, dict):
    reqs = rsp.get("requests", {})
    plan = rsp.get("subscription", {}).get("plan", "?")
    print(f"Plan: {plan}")
    print(f"Requests hoy: {reqs.get('current','?')} / {reqs.get('limit_day','?')}")
else:
    print(f"Estado: {data_status}")

print()

total = 0
for offset in range(0, 8):
    fecha = (date.today() + timedelta(days=offset)).isoformat()
    data = get("fixtures", {"date": fecha})
    errores = data.get("errors", {})
    if errores:
        print(f"  {fecha}: ERROR -> {errores}")
        continue
    todos_fixtures = data.get("response", [])
    partidos = [f for f in todos_fixtures if f.get("league", {}).get("id") in LIGAS_IDS]
    label = "HOY" if offset == 0 else f"+{offset}d"
    print(f"  {fecha} ({label}): {len(partidos)} partidos en tus ligas (de {len(todos_fixtures)} totales)")
    for f in partidos[:3]:
        t = f.get("teams", {})
        liga = f.get("league", {})
        print(f"    -> {t.get('home',{}).get('name','?')} vs {t.get('away',{}).get('name','?')}  [{liga.get('name','?')}]")
    total += len(partidos)

print()
print(f"TOTAL: {total} partidos en los proximos 8 dias")
print("Requests usados en este diagnostico: 8")
print("=" * 60)
