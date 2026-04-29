# ruff: noqa: E402
"""
Actualizacion incremental de datos hasta una fecha de corte.

Fuentes:
- football-data.co.uk para ligas europeas
- API-Football para copas y ligas fuera de football-data
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import httpx
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from motor.credenciales import api_football_key_principal
from motor.rutas_datos import (
    API_FOOTBALL_CACHE_HISTORICO_DIR,
    directorio_api_football_temporada,
    directorio_football_data_temporada,
    ensure_data_dirs,
    iter_csv_api_football,
    iter_csv_football_data,
)

try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

API_KEY = api_football_key_principal()
BASE_URL = "https://v3.football.api-sports.io"
HEADERS = {"x-apisports-key": API_KEY} if API_KEY else {}
DIR_CACHE = API_FOOTBALL_CACHE_HISTORICO_DIR
HOY = date.today()
API_ENABLED = str(os.getenv("APIFOOTBALL_ENABLED", "1")).strip().lower() in (
    "1",
    "true",
    "yes",
    "on",
)

LIGAS_CSV = {
    "E0": "Premier League (Inglaterra)",
    "SP1": "La Liga (Espana)",
    "I1": "Serie A (Italia)",
    "D1": "Bundesliga (Alemania)",
    "F1": "Ligue 1 (Francia)",
    "P1": "Primeira Liga (Portugal)",
    "B1": "Jupiler League (Belgica)",
    "N1": "Eredivisie (Paises Bajos)",
}

LIGAS_API = {
    "Champions_League": {
        "id": 2,
        "nombre": "Champions League",
        "modo_temporada": "europea",
    },
    "Europa_League": {
        "id": 3,
        "nombre": "Europa League",
        "modo_temporada": "europea",
    },
    "Copa_Libertadores": {
        "id": 13,
        "nombre": "Copa Libertadores",
        "modo_temporada": "anual",
    },
    "Copa_Sudamericana": {
        "id": 11,
        "nombre": "Copa Sudamericana",
        "modo_temporada": "anual",
    },
    "Liga1_Peru": {
        "id": 268,
        "nombre": "Liga 1 (Peru)",
        "modo_temporada": "anual",
    },
    "Copa_America": {
        "id": 9,
        "nombre": "Copa America",
        "modo_temporada": "anual",
    },
    "Mundial": {
        "id": 1,
        "nombre": "Mundial",
        "modo_temporada": "anual",
    },
}


def sep(titulo: str) -> None:
    print(f"\n{'=' * 60}\n  {titulo}\n{'=' * 60}")


def temporada_actual_csv(referencia: date) -> str:
    if referencia.month >= 7:
        return f"{str(referencia.year)[2:]}{str(referencia.year + 1)[2:]}"
    return f"{str(referencia.year - 1)[2:]}{str(referencia.year)[2:]}"


def temporada_actual_api(modo_temporada: str, referencia: date) -> int:
    if modo_temporada == "europea":
        return referencia.year if referencia.month >= 7 else referencia.year - 1
    return referencia.year


def inicio_temporada_api(modo_temporada: str, temporada: int) -> date:
    if modo_temporada == "europea":
        return date(temporada, 7, 1)
    return date(temporada, 1, 1)


def _fechas_partidos_completados(df: pd.DataFrame, col_fecha: str) -> pd.Series:
    fechas = pd.to_datetime(df[col_fecha], dayfirst=True, errors="coerce").dt.date
    mascara = fechas.notna()

    if {"FTHG", "FTAG"}.issubset(df.columns):
        goles_local = pd.to_numeric(df["FTHG"], errors="coerce")
        goles_visitante = pd.to_numeric(df["FTAG"], errors="coerce")
        mascara &= goles_local.notna() & goles_visitante.notna()
    elif {"goles_local", "goles_visitante"}.issubset(df.columns):
        goles_local = pd.to_numeric(df["goles_local"], errors="coerce")
        goles_visitante = pd.to_numeric(df["goles_visitante"], errors="coerce")
        mascara &= goles_local.notna() & goles_visitante.notna()

    return fechas[mascara]


def ultima_fecha_csv(codigo: str) -> date | None:
    archivos = sorted(p for p in iter_csv_football_data() if p.name.startswith(f"{codigo}_"))
    if not archivos:
        return None
    df = pd.read_csv(archivos[-1], dtype=str, on_bad_lines="skip")
    col_fecha = next((c for c in df.columns if c.lower() in ("date", "fecha_utc")), None)
    if not col_fecha:
        return None
    fechas = _fechas_partidos_completados(df, col_fecha)
    if fechas.empty:
        return None
    return fechas.max()


def ultima_fecha_historico_api(clave: str) -> date | None:
    archivos = [
        p
        for p in iter_csv_api_football()
        if p.name == f"{clave}_historico.csv" or p.name.startswith(f"{clave}_")
    ]
    if not archivos:
        return None
    archivo = sorted(archivos)[-1]
    df = pd.read_csv(archivo, dtype=str)
    fechas = pd.to_datetime(df.get("fecha_utc", pd.Series(dtype="object")), errors="coerce").dropna()
    if fechas.empty:
        return None
    return fechas.max().date()


def actualizar_csv(fecha_corte: date, temporada_override: str | None = None, forzar: bool = False) -> int:
    sep("FASE 1 - ACTUALIZANDO LIGAS CSV")
    temporada = temporada_override or temporada_actual_csv(fecha_corte)
    print(f"  Temporada actual CSV: {temporada}")

    nuevos_total = 0
    for codigo, nombre in LIGAS_CSV.items():
        ultima = ultima_fecha_csv(codigo)
        print(f"\n  {nombre}")
        print(f"     Ultimo dato local: {ultima or 'ninguno'}")

        if ultima and ultima >= fecha_corte and not forzar:
            print("     OK - ya esta al dia")
            continue

        url = f"https://www.football-data.co.uk/mmz4281/{temporada}/{codigo}.csv"
        destino = directorio_football_data_temporada(temporada) / f"{codigo}_{temporada}.csv"
        print(f"     Descargando {url}...")

        try:
            import urllib.request

            destino.parent.mkdir(parents=True, exist_ok=True)
            urllib.request.urlretrieve(url, destino)
            df_nuevo = pd.read_csv(destino, dtype=str, on_bad_lines="skip")
            col_fecha = next((c for c in df_nuevo.columns if c.lower() in ("date", "fecha_utc")), None)

            if col_fecha:
                fechas = _fechas_partidos_completados(df_nuevo, col_fecha)
                if ultima:
                    nuevos = int(((fechas > ultima) & (fechas <= fecha_corte)).sum())
                else:
                    nuevos = int((fechas <= fecha_corte).sum())
                nuevos_total += nuevos
                ultima_descargada = fechas.max() if not fechas.empty else "sin resultados"
                print(f"     OK - {nuevos} partidos nuevos hasta {ultima_descargada}")
            else:
                print(f"     OK - descargado ({len(df_nuevo)} filas)")
        except Exception as e:
            print(f"     ERROR - {e}")

        time.sleep(0.5)

    print(f"\n  Total partidos nuevos CSV: {nuevos_total}")
    return nuevos_total


def _requests_restantes() -> int:
    try:
        response = httpx.get(f"{BASE_URL}/status", headers=HEADERS, timeout=8)
        payload = response.json().get("response", {})
        usados = payload.get("requests", {}).get("current", 0) or 0
        limite = payload.get("requests", {}).get("limit_day", 100) or 100
        libres = max(limite - usados, 0)
        print(f"  API requests: {usados}/{limite} usados - {libres} disponibles")
        return libres
    except Exception as e:
        print(f"  No se pudo verificar estado API: {e}")
        return 50


def actualizar_api(
    fecha_corte: date,
    temporada_override: int | None = None,
    forzar: bool = False,
) -> tuple[int, list[str]]:
    sep("FASE 2 - ACTUALIZANDO LIGAS API")

    if not API_ENABLED:
        print("  APIFOOTBALL_ENABLED=0. Saltando ligas API.")
        return 0, []
    if not API_KEY:
        print("  APIFOOTBALL_KEY no configurada en .env. Saltando ligas API.")
        return 0, []

    DIR_CACHE.mkdir(parents=True, exist_ok=True)
    libres = _requests_restantes()
    if libres < 5:
        print("  Menos de 5 requests disponibles. Saltando actualizacion API.")
        return 0, []

    nuevos_total = 0
    requests_usados = 0
    bloqueadas: list[str] = []
    temporada_max_plan: int | None = None

    for clave, config in LIGAS_API.items():
        ultima = ultima_fecha_historico_api(clave)
        temporada = temporada_override or temporada_actual_api(config["modo_temporada"], fecha_corte)
        inicio_temporada = inicio_temporada_api(config["modo_temporada"], temporada)
        desde_fecha = max((ultima + timedelta(days=1)) if ultima else inicio_temporada, inicio_temporada)

        print(f"\n  {config['nombre']}")
        print(f"     Ultimo dato local: {ultima or 'ninguno'}")
        print(f"     Temporada API: {temporada} ({config['modo_temporada']})")

        if temporada_max_plan is not None and temporada > temporada_max_plan:
            print(
                f"     Saltado: el plan actual solo permite hasta la temporada {temporada_max_plan}"
            )
            bloqueadas.append(config["nombre"])
            continue
        if ultima and ultima >= fecha_corte and not forzar:
            print("     OK - ya esta al dia")
            continue
        if desde_fecha > fecha_corte:
            print("     OK - no hay hueco nuevo para consultar")
            continue
        if requests_usados >= libres - 2:
            print("     Saltado por limite de requests")
            continue

        print(f"     Descargando desde {desde_fecha} hasta {fecha_corte}...")

        try:
            response = httpx.get(
                f"{BASE_URL}/fixtures",
                headers=HEADERS,
                params={
                    "league": config["id"],
                    "season": temporada,
                    "from": desde_fecha.isoformat(),
                    "to": fecha_corte.isoformat(),
                    "status": "FT",
                },
                timeout=20,
            )
            requests_usados += 1
            payload = response.json()
            if payload.get("errors"):
                detalle_error = str(payload["errors"])
                print(f"     ERROR API - {detalle_error}")
                if "Free plans do not have access to this season" in detalle_error:
                    bloqueadas.append(config["nombre"])
                    coincidencia = re.search(r"try from \d{4} to (\d{4})", detalle_error)
                    if coincidencia:
                        temporada_max_plan = int(coincidencia.group(1))
                continue

            fixtures = payload.get("response", [])
            if not fixtures:
                print("     Sin partidos nuevos en ese rango")
                continue

            nuevas = []
            for fixture in fixtures:
                teams = fixture.get("teams", {})
                goals = fixture.get("goals", {})
                fecha_str = fixture.get("fixture", {}).get("date", "")
                goles_local = goals.get("home")
                goles_visitante = goals.get("away")
                if goles_local is None or goles_visitante is None:
                    continue
                nuevas.append(
                    {
                        "fecha_utc": fecha_str[:10],
                        "equipo_local_id": teams.get("home", {}).get("name", ""),
                        "equipo_visitante_id": teams.get("away", {}).get("name", ""),
                        "goles_local": int(goles_local),
                        "goles_visitante": int(goles_visitante),
                        "liga_id": config["nombre"],
                        "temporada": str(temporada),
                    }
                )

            if not nuevas:
                print("     Sin filas utilizables")
                continue

            salida_dir = directorio_api_football_temporada(temporada)
            nombre_csv = f"{clave}_historico.csv" if temporada <= 2025 else f"{clave}_{temporada}.csv"
            archivo_hist = salida_dir / nombre_csv
            archivo_hist.parent.mkdir(parents=True, exist_ok=True)
            df_nuevos = pd.DataFrame(nuevas)
            if archivo_hist.exists():
                df_hist = pd.read_csv(archivo_hist)
                df_combinado = pd.concat([df_hist, df_nuevos], ignore_index=True)
                df_combinado = df_combinado.drop_duplicates(
                    subset=["fecha_utc", "equipo_local_id", "equipo_visitante_id"]
                )
            else:
                df_combinado = df_nuevos

            df_combinado.to_csv(archivo_hist, index=False, encoding="utf-8")
            nuevos_total += len(df_nuevos)
            print(f"     OK - {len(df_nuevos)} partidos nuevos guardados")
        except Exception as e:
            print(f"     ERROR - {e}")

        time.sleep(1.5)

    print(f"\n  Total partidos nuevos API: {nuevos_total}")
    print(f"  Requests usados: {requests_usados}")
    if bloqueadas:
        print("  Ligas bloqueadas por plan API:")
        for nombre in bloqueadas:
            print(f"     - {nombre}")
    return nuevos_total, bloqueadas


def re_entrenar() -> None:
    sep("FASE 3 - REENTRENANDO MODELOS")
    script = PROJECT_ROOT / "scripts" / "datos" / "descargar_y_entrenar.py"
    print(f"  Ejecutando {script.relative_to(PROJECT_ROOT)} ...")
    result = subprocess.run([sys.executable, str(script)], cwd=PROJECT_ROOT, capture_output=False)
    if result.returncode == 0:
        print("  OK - modelos actualizados correctamente")
    else:
        print("  ERROR - fallo durante el entrenamiento")


def main() -> None:
    parser = argparse.ArgumentParser(description="Actualiza datos incrementales hasta una fecha de corte")
    parser.add_argument("--solo-csv", action="store_true", help="Solo actualizar ligas CSV")
    parser.add_argument("--solo-api", action="store_true", help="Solo actualizar ligas API")
    parser.add_argument("--no-entrenar", action="store_true", help="No re-entrenar modelos")
    parser.add_argument("--desde", help="Fecha inicial explicita YYYY-MM-DD")
    parser.add_argument("--hasta", help="Alias de --fecha-corte en formato YYYY-MM-DD")
    parser.add_argument("--temporada", help="Temporada explicita: 2526 para CSV o 2026 para API")
    parser.add_argument(
        "--solo-actual",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Por defecto opera sobre el incremental vigente.",
    )
    parser.add_argument("--forzar", action="store_true", help="Actualiza aunque el archivo local parezca al dia")
    parser.add_argument(
        "--fecha-corte",
        default=HOY.isoformat(),
        help="Fecha maxima incluida en formato YYYY-MM-DD. Default: hoy.",
    )
    args = parser.parse_args()

    try:
        fecha_corte = date.fromisoformat(args.hasta or args.fecha_corte)
    except ValueError:
        raise SystemExit("fecha-corte invalida. Usa YYYY-MM-DD")

    print("\n" + "⚽ " * 24)
    print("  ACTUALIZACION INCREMENTAL DE DATOS")
    print(f"  Descargando partidos hasta: {fecha_corte}")
    print("⚽ " * 24)

    ensure_data_dirs()

    nuevos_csv = 0
    nuevos_api = 0
    bloqueadas_api: list[str] = []

    temporada_csv = args.temporada if args.temporada and len(args.temporada) == 4 else None
    temporada_api = int(args.temporada) if args.temporada and args.temporada.isdigit() and len(args.temporada) == 4 and args.temporada.startswith("20") else None

    if not args.solo_api:
        nuevos_csv = actualizar_csv(fecha_corte, temporada_csv, args.forzar)
    if not args.solo_csv:
        nuevos_api, bloqueadas_api = actualizar_api(fecha_corte, temporada_api, args.forzar)

    total_nuevos = nuevos_csv + nuevos_api

    sep("RESUMEN")
    print(f"  Partidos nuevos CSV : {nuevos_csv}")
    print(f"  Partidos nuevos API : {nuevos_api}")
    print(f"  Total nuevos        : {total_nuevos}")
    if bloqueadas_api:
        print(f"  API bloqueada en    : {len(bloqueadas_api)} competiciones")

    if total_nuevos > 0 and not args.no_entrenar:
        print("\n  Hay datos nuevos -> reentrenando modelos...")
        re_entrenar()
    elif total_nuevos == 0 and bloqueadas_api:
        print("\n  Actualizacion parcial: hay competiciones API bloqueadas por tu plan actual.")
    elif total_nuevos == 0:
        print("\n  Todo esta al dia. No hay partidos nuevos.")
    else:
        print("\n  Entrenamiento omitido (--no-entrenar)")

    print("\n  Listo. Recarga el dashboard con F5.\n")


if __name__ == "__main__":
    main()
