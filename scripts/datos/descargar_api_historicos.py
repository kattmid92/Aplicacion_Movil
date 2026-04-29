# ruff: noqa: E402
"""
Descarga historicos via API-Football para las ligas no cubiertas por football-data.

Uso:
    python scripts/datos/descargar_api_historicos.py
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date
from pathlib import Path

import httpx
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from motor.credenciales import api_football_key_principal
from motor.rutas_datos import (
    ANIO_INCREMENTAL_ACTUAL,
    API_FOOTBALL_CACHE_HISTORICO_DIR,
    directorio_api_football_temporada,
    ensure_data_dirs,
)

API_KEY = api_football_key_principal()
BASE_URL = "https://v3.football.api-sports.io"
HEADERS = {"x-apisports-key": API_KEY} if API_KEY else {}

SCRAPER_NOMBRE = "api_football_live"
CACHE_DIR = API_FOOTBALL_CACHE_HISTORICO_DIR


def temporadas_europeas_desde_2016(hoy: date | None = None) -> list[int]:
    hoy = hoy or date.today()
    temporada_final = hoy.year if hoy.month >= 7 else hoy.year - 1
    return list(range(2016, temporada_final + 1))


def temporadas_anuales_desde_2016(hoy: date | None = None) -> list[int]:
    hoy = hoy or date.today()
    return list(range(2016, hoy.year + 1))


LIGAS_HISTORICAS = {
    "Champions_League": {
        "id": 2,
        "nombre": "Champions League",
        "temporadas": temporadas_europeas_desde_2016(),
    },
    "Europa_League": {
        "id": 3,
        "nombre": "Europa League",
        "temporadas": temporadas_europeas_desde_2016(),
    },
    "Copa_Libertadores": {
        "id": 13,
        "nombre": "Copa Libertadores",
        "temporadas": temporadas_anuales_desde_2016(),
    },
    "Copa_Sudamericana": {
        "id": 11,
        "nombre": "Copa Sudamericana",
        "temporadas": temporadas_anuales_desde_2016(),
    },
    "Liga1_Peru": {
        "id": 268,
        "nombre": "Liga 1 (Peru)",
        "temporadas": temporadas_anuales_desde_2016(),
    },
    "Copa_America": {
        "id": 9,
        "nombre": "Copa America",
        "temporadas": [2016, 2019, 2021, 2024],
    },
    "Mundial": {
        "id": 1,
        "nombre": "Mundial",
        "temporadas": [2018, 2022],
    },
}


def separador(titulo: str) -> None:
    print(f"\n{'=' * 60}\n  {titulo}\n{'=' * 60}")


def verificar_requests_restantes() -> int:
    try:
        response = httpx.get(f"{BASE_URL}/status", headers=HEADERS, timeout=10)
        payload = response.json()
        if payload.get("errors"):
            print(f"  ERROR de autenticacion: {payload['errors']}")
            return 0

        cuenta = payload.get("response", {}).get("requests", {})
        usados = cuenta.get("current", 0) or 0
        limite = cuenta.get("limit_day", 100) or 100
        restantes = max(limite - usados, 0)
        print(f"  Requests hoy: {usados}/{limite} usados -> {restantes} restantes")
        return restantes
    except Exception as error:
        print(f"  No se pudo verificar estado API: {error}")
        return 100


def descargar_fixtures(liga_id: int, temporada: int, cache_path, forzar: bool = False) -> list[dict]:
    if cache_path.exists() and not forzar:
        return json.loads(cache_path.read_text(encoding="utf-8"))

    try:
        response = httpx.get(
            f"{BASE_URL}/fixtures",
            headers=HEADERS,
            params={"league": liga_id, "season": temporada, "status": "FT"},
            timeout=30,
        )
        payload = response.json()
        if payload.get("errors"):
            print(f"     ERROR API: {payload['errors']}")
            return []

        fixtures = payload.get("response", [])
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(fixtures, ensure_ascii=False), encoding="utf-8")
        return fixtures
    except Exception as error:
        print(f"     ERROR descargando temporada {temporada}: {error}")
        return []


def fixtures_a_dataframe(fixtures: list[dict], nombre_liga: str) -> pd.DataFrame:
    filas: list[dict] = []
    for fixture in fixtures:
        teams = fixture.get("teams", {})
        goals = fixture.get("goals", {})
        fixture_meta = fixture.get("fixture", {})

        goles_local = goals.get("home")
        goles_visitante = goals.get("away")
        fecha_utc = fixture_meta.get("date", "")
        if goles_local is None or goles_visitante is None or not fecha_utc:
            continue

        filas.append(
            {
                "fecha_utc": fecha_utc[:10],
                "equipo_local_id": teams.get("home", {}).get("name", ""),
                "equipo_visitante_id": teams.get("away", {}).get("name", ""),
                "goles_local": int(goles_local),
                "goles_visitante": int(goles_visitante),
                "liga_id": nombre_liga,
                "temporada": fecha_utc[:4],
            }
        )

    return pd.DataFrame(filas) if filas else pd.DataFrame()


def _parse_fecha(valor: str) -> date:
    try:
        return date.fromisoformat(valor)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Usa formato YYYY-MM-DD") from exc


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Descarga API-Football historico/incremental.")
    parser.add_argument("--desde", type=_parse_fecha, help="Fecha inicial explicita YYYY-MM-DD")
    parser.add_argument("--hasta", type=_parse_fecha, help="Fecha final explicita YYYY-MM-DD")
    parser.add_argument("--temporada", type=int, help="Temporada explicita API-Football, ejemplo 2026")
    parser.add_argument(
        "--solo-actual",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Por defecto solo consulta el anio incremental actual.",
    )
    parser.add_argument("--historico-completo", action="store_true", help="Descarga todo el historico soportado.")
    parser.add_argument("--forzar", action="store_true", help="Ignora cache local y redescarga.")
    return parser.parse_args()


def _temporadas_objetivo(temporadas: list[int], args: argparse.Namespace) -> list[int]:
    if args.temporada:
        return [args.temporada] if args.temporada in temporadas else []
    if args.desde or args.hasta:
        desde = args.desde or date(ANIO_INCREMENTAL_ACTUAL, 1, 1)
        hasta = args.hasta or date.today()
        return [t for t in temporadas if desde.year <= t <= hasta.year]
    if args.historico_completo or not args.solo_actual:
        return temporadas
    return [ANIO_INCREMENTAL_ACTUAL] if ANIO_INCREMENTAL_ACTUAL in temporadas else []


def main() -> None:
    args = parse_args()
    print("\n" + "⚽ " * 24)
    print("  DESCARGA HISTORICA VIA API-FOOTBALL")
    print(f"  Scraper: {SCRAPER_NOMBRE}")
    print("⚽ " * 24)

    if not API_KEY:
        print("\nAPIFOOTBALL_KEY no configurada en .env. Abortando.\n")
        return

    ensure_data_dirs()
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    separador("VERIFICANDO CUENTA API")
    restantes = verificar_requests_restantes()
    plan_temporadas = {
        clave: _temporadas_objetivo(config["temporadas"], args)
        for clave, config in LIGAS_HISTORICAS.items()
    }
    total_requests = sum(len(v) for v in plan_temporadas.values())

    print(f"\n  Ligas a descargar: {len(LIGAS_HISTORICAS)}")
    print(f"  Requests necesarios aprox.: {total_requests}")
    print(f"  Requests disponibles: {restantes}")

    if restantes < total_requests:
        print("\n  Advertencia: no alcanzan los requests para una carga completa hoy.")
        print("  El cache evita volver a gastar en temporadas ya descargadas.\n")

    resumen: list[tuple[str, int, Path]] = []
    requests_usados = 0

    for clave, config in LIGAS_HISTORICAS.items():
        separador(config["nombre"])
        frames = []

        temporadas = plan_temporadas[clave]
        if not temporadas:
            print("  Sin temporadas objetivo para esta ejecucion.")
            continue

        for temporada in temporadas:
            cache_path = CACHE_DIR / f"{clave}_{temporada}.json"
            en_cache = cache_path.exists() and not args.forzar
            origen = "cache" if en_cache else "api"
            print(f"  {temporada} [{origen}] ... ", end="", flush=True)

            fixtures = descargar_fixtures(config["id"], temporada, cache_path, args.forzar)
            print(f"{len(fixtures)} partidos")

            if not en_cache:
                requests_usados += 1
                time.sleep(1.5)

            df = fixtures_a_dataframe(fixtures, config["nombre"])
            if not df.empty:
                frames.append(df)

        if not frames:
            print("  Sin datos para esta competencia.")
            continue

        df_liga = pd.concat(frames, ignore_index=True)
        salida_dir = directorio_api_football_temporada(max(temporadas))
        nombre_csv = f"{clave}_historico.csv" if max(temporadas) <= 2025 else f"{clave}_{max(temporadas)}.csv"
        csv_path = salida_dir / nombre_csv
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        df_liga.to_csv(csv_path, index=False, encoding="utf-8")
        resumen.append((config["nombre"], len(df_liga), csv_path))
        print(f"  Guardado: {csv_path.name} ({len(df_liga):,} partidos)")

    separador("DESCARGA COMPLETADA")
    print(f"  Requests usados esta ejecucion: {requests_usados}")
    total_partidos = 0
    for nombre, cantidad, path in resumen:
        print(f"  {nombre:30s} -> {cantidad:,} partidos -> {path.name}")
        total_partidos += cantidad
    print(f"\n  Total partidos historicos disponibles: {total_partidos:,}")
    print("  Siguiente paso: python scripts/datos/descargar_y_entrenar.py\n")


if __name__ == "__main__":
    main()
