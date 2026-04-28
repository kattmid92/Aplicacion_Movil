# -*- coding: utf-8 -*-
"""
Scraper multi-fuente para partidos restantes.

Fuentes publicas usadas:
- ESPN Site API: fixtures amplios por liga/competicion.
- Football-Data: fixtures proximos con odds para ligas europeas.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import unicodedata
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import pandas as pd

TZ_LIMA = timezone(timedelta(hours=-5))
ROOT = Path(__file__).resolve().parent
OUT_CSV = ROOT / "datos" / "procesados" / "fixtures_restantes.csv"
OUT_JSON = ROOT / "datos" / "cache" / "fixtures_restantes.json"

ESPN_SCOREBOARD_URL = (
    "https://site.api.espn.com/apis/site/v2/sports/soccer/{codigo}/scoreboard"
)
FOOTBALL_DATA_FIXTURES_URL = "https://www.football-data.co.uk/fixtures.csv"
API_FOOTBALL_CACHE = ROOT / "datos" / "cache" / "proximos_8dias.json"
API_FOOTBALL_FECHAS_DIR = ROOT / "datos" / "cache" / "partidos_por_fecha"

ESPN_LIGAS: dict[str, dict[str, str]] = {
    "eng.1": {"liga": "Premier League (Inglaterra)", "pais": "Inglaterra"},
    "eng.2": {"liga": "Championship (Inglaterra)", "pais": "Inglaterra"},
    "eng.3": {"liga": "League One (Inglaterra)", "pais": "Inglaterra"},
    "eng.4": {"liga": "League Two (Inglaterra)", "pais": "Inglaterra"},
    "esp.1": {"liga": "La Liga (España)", "pais": "España"},
    "esp.2": {"liga": "La Liga 2 (España)", "pais": "España"},
    "ita.1": {"liga": "Serie A (Italia)", "pais": "Italia"},
    "ita.2": {"liga": "Serie B (Italia)", "pais": "Italia"},
    "ger.1": {"liga": "Bundesliga (Alemania)", "pais": "Alemania"},
    "ger.2": {"liga": "Bundesliga 2 (Alemania)", "pais": "Alemania"},
    "fra.1": {"liga": "Ligue 1 (Francia)", "pais": "Francia"},
    "fra.2": {"liga": "Ligue 2 (Francia)", "pais": "Francia"},
    "ned.1": {"liga": "Eredivisie (Paises Bajos)", "pais": "Paises Bajos"},
    "por.1": {"liga": "Primeira Liga (Portugal)", "pais": "Portugal"},
    "bel.1": {"liga": "Jupiler Pro League (Belgica)", "pais": "Belgica"},
    "sco.1": {"liga": "Premiership (Escocia)", "pais": "Escocia"},
    "tur.1": {"liga": "Super Lig (Turquia)", "pais": "Turquia"},
    "usa.1": {"liga": "MLS (Estados Unidos)", "pais": "Estados Unidos"},
    "mex.1": {"liga": "Liga MX (Mexico)", "pais": "Mexico"},
    "arg.1": {"liga": "Primera Division (Argentina)", "pais": "Argentina"},
    "bra.1": {"liga": "Brasileirao (Brasil)", "pais": "Brasil"},
    "col.1": {"liga": "Primera A (Colombia)", "pais": "Colombia"},
    "ecu.1": {"liga": "Liga Pro (Ecuador)", "pais": "Ecuador"},
    "chi.1": {"liga": "Primera Division (Chile)", "pais": "Chile"},
    "uru.1": {"liga": "Primera Division (Uruguay)", "pais": "Uruguay"},
    "per.1": {"liga": "Liga 1 (Perú)", "pais": "Peru"},
    "uefa.champions": {"liga": "Champions League", "pais": "Europa"},
    "uefa.europa": {"liga": "Europa League", "pais": "Europa"},
    "uefa.europa.conf": {"liga": "Conference League", "pais": "Europa"},
    "conmebol.libertadores": {"liga": "Copa Libertadores", "pais": "Sudamerica"},
    "conmebol.sudamericana": {"liga": "Copa Sudamericana", "pais": "Sudamerica"},
    "conmebol.america": {"liga": "Copa América", "pais": "Sudamerica"},
    "fifa.world": {"liga": "Mundial", "pais": "Mundo"},
}

FOOTBALL_DATA_DIVS: dict[str, dict[str, str]] = {
    "E0": {"liga": "Premier League (Inglaterra)", "pais": "Inglaterra"},
    "E1": {"liga": "Championship (Inglaterra)", "pais": "Inglaterra"},
    "E2": {"liga": "League One (Inglaterra)", "pais": "Inglaterra"},
    "E3": {"liga": "League Two (Inglaterra)", "pais": "Inglaterra"},
    "EC": {"liga": "National League (Inglaterra)", "pais": "Inglaterra"},
    "SC0": {"liga": "Premiership (Escocia)", "pais": "Escocia"},
    "SC1": {"liga": "Championship (Escocia)", "pais": "Escocia"},
    "SC2": {"liga": "League One (Escocia)", "pais": "Escocia"},
    "SC3": {"liga": "League Two (Escocia)", "pais": "Escocia"},
    "D1": {"liga": "Bundesliga (Alemania)", "pais": "Alemania"},
    "D2": {"liga": "Bundesliga 2 (Alemania)", "pais": "Alemania"},
    "I1": {"liga": "Serie A (Italia)", "pais": "Italia"},
    "I2": {"liga": "Serie B (Italia)", "pais": "Italia"},
    "SP1": {"liga": "La Liga (España)", "pais": "España"},
    "SP2": {"liga": "La Liga 2 (España)", "pais": "España"},
    "F1": {"liga": "Ligue 1 (Francia)", "pais": "Francia"},
    "F2": {"liga": "Ligue 2 (Francia)", "pais": "Francia"},
    "N1": {"liga": "Eredivisie (Paises Bajos)", "pais": "Paises Bajos"},
    "B1": {"liga": "Jupiler Pro League (Belgica)", "pais": "Belgica"},
    "P1": {"liga": "Primeira Liga (Portugal)", "pais": "Portugal"},
    "T1": {"liga": "Super Lig (Turquia)", "pais": "Turquia"},
    "G1": {"liga": "Super League (Grecia)", "pais": "Grecia"},
}

PREDICCION_CAMPOS = {
    "pl": None,
    "pe": None,
    "pv": None,
    "over25": None,
    "btts": None,
    "lambda_local": None,
    "lambda_visitante": None,
    "confianza": "baja",
    "origen_prob": "sin_historico",
    "prediccion_disponible": False,
}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def _normalizar_texto(valor: object) -> str:
    texto = str(valor or "").strip()
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    texto = texto.lower()
    texto = texto.replace("&", " and ")
    texto = re.sub(r"[^a-z0-9 ]+", " ", texto)
    tokens = [
        t
        for t in texto.split()
        if t not in {"fc", "cf", "sc", "ac", "cd", "club", "the", "de", "la"}
    ]
    normalizado = " ".join(tokens).strip()
    alias = {
        "man united": "manchester united",
        "man city": "manchester city",
        "nottm forest": "nottingham forest",
        "newcastle": "newcastle united",
        "wolves": "wolverhampton wanderers",
        "spurs": "tottenham hotspur",
        "st gilloise": "union saint gilloise",
        "st truiden": "sint truiden",
        "ein frankfurt": "eintracht frankfurt",
        "leverkusen": "bayer leverkusen",
        "ath bilbao": "athletic bilbao",
        "ath madrid": "atletico madrid",
        "betis": "real betis",
        "sociedad": "real sociedad",
        "psg": "paris saint germain",
        "inter": "internazionale",
    }
    return alias.get(normalizado, normalizado)


def _fecha_default_desde() -> date:
    return datetime.now(TZ_LIMA).date()


def _fecha_default_hasta(desde: date) -> date:
    return desde + timedelta(days=100)


def _parse_fecha(valor: str) -> date:
    try:
        return date.fromisoformat(valor)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Usa formato YYYY-MM-DD") from exc


def _dt_espn(fecha_iso: str) -> tuple[str, str, str, str]:
    dt = datetime.fromisoformat(str(fecha_iso).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    dt_utc = dt.astimezone(timezone.utc)
    dt_lima = dt.astimezone(TZ_LIMA)
    return (
        dt_utc.date().isoformat(),
        dt_utc.strftime("%H:%M"),
        dt_lima.date().isoformat(),
        dt_lima.strftime("%H:%M"),
    )


def _dt_football_data(fecha_str: object, hora_str: object) -> tuple[str, str, str, str] | None:
    fecha_txt = str(fecha_str or "").strip()
    hora_txt = str(hora_str or "").strip() or "00:00"
    fecha = None
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d"):
        try:
            fecha = datetime.strptime(fecha_txt, fmt).date()
            break
        except ValueError:
            continue
    if fecha is None:
        return None

    try:
        hora = datetime.strptime(hora_txt[:5], "%H:%M").time()
    except ValueError:
        hora = time(0, 0)

    # Football-Data publica fixtures en hora UK; se normaliza como UTC para
    # mantener compatibilidad simple con el resto del proyecto.
    dt_utc = datetime.combine(fecha, hora, tzinfo=timezone.utc)
    dt_lima = dt_utc.astimezone(TZ_LIMA)
    return (
        dt_utc.date().isoformat(),
        dt_utc.strftime("%H:%M"),
        dt_lima.date().isoformat(),
        dt_lima.strftime("%H:%M"),
    )


def _en_ventana_restante(
    fecha_lima: str,
    hora_lima: str,
    desde: date,
    hasta: date,
    permitir_en_curso: bool = False,
) -> bool:
    try:
        fecha_partido = date.fromisoformat(fecha_lima)
    except ValueError:
        return False
    if fecha_partido < desde or fecha_partido > hasta:
        return False
    if permitir_en_curso:
        return True

    ahora_lima = datetime.now(TZ_LIMA).replace(second=0, microsecond=0)
    if fecha_partido != ahora_lima.date():
        return True
    try:
        dt_partido = datetime.fromisoformat(f"{fecha_lima}T{hora_lima}:00").replace(tzinfo=TZ_LIMA)
    except ValueError:
        return True
    return dt_partido >= ahora_lima


def _float_or_none(valor: object) -> float | None:
    if valor is None:
        return None
    try:
        if pd.isna(valor):
            return None
    except TypeError:
        pass
    try:
        num = float(str(valor).strip())
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    return num


def _link_evento(evento: dict[str, Any]) -> str | None:
    for link in evento.get("links") or []:
        href = link.get("href")
        if href:
            return str(href)
    return None


def _competidores_espn(evento: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]] | None:
    comps = evento.get("competitions") or []
    if not comps:
        return None
    competidores = comps[0].get("competitors") or []
    local = next((c for c in competidores if c.get("homeAway") == "home"), None)
    visitante = next((c for c in competidores if c.get("homeAway") == "away"), None)
    if not local or not visitante:
        return None
    return local, visitante


def _nombre_equipo(competidor: dict[str, Any]) -> str:
    equipo = competidor.get("team") or {}
    return str(
        equipo.get("displayName")
        or equipo.get("shortDisplayName")
        or equipo.get("name")
        or competidor.get("id")
        or ""
    ).strip()


def _fila_base() -> dict[str, Any]:
    fila = dict(PREDICCION_CAMPOS)
    fila.update(
        {
            "fixture_id": None,
            "id": None,
            "fuente": None,
            "fuente_detalle": None,
            "liga_codigo": None,
            "liga": None,
            "pais": None,
            "temporada": None,
            "fecha_utc": None,
            "hora_utc": None,
            "fecha_lima": None,
            "hora_lima": None,
            "fecha": None,
            "hora": None,
            "local": None,
            "visitante": None,
            "equipo_local_id": None,
            "equipo_visitante_id": None,
            "estado": "programado",
            "estado_detalle": None,
            "minuto": None,
            "marcador_local": None,
            "marcador_visitante": None,
            "url": None,
            "cuota_local": None,
            "cuota_empate": None,
            "cuota_visitante": None,
            "avg_over25": None,
            "avg_under25": None,
            "pl_model": None,
            "pe_model": None,
            "pv_model": None,
            "cuotas_reales": False,
            "ev_local": None,
            "ev_empate": None,
            "ev_visitante": None,
            "ev_disponible": False,
            "mercados_secundarios": {},
            "scraped_at_utc": None,
            # Campos nuevos para ajustes contextuales
            "arbitro": None,
            "ciudad": None,
            # Top marcadores más probables (lista de dicts)
            "top_scores": [],
        }
    )
    return fila


def descargar_espn(desde: date, hasta: date, timeout: float = 25.0) -> tuple[list[dict], list[str]]:
    fechas = f"{desde:%Y%m%d}-{hasta:%Y%m%d}"
    partidos: list[dict[str, Any]] = []
    errores: list[str] = []
    scraped_at = _utc_now().isoformat()

    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        for codigo, meta in ESPN_LIGAS.items():
            try:
                response = client.get(
                    ESPN_SCOREBOARD_URL.format(codigo=codigo),
                    params={"dates": fechas, "limit": 1000},
                    headers={"User-Agent": "Mozilla/5.0"},
                )
                if response.status_code == 404:
                    errores.append(f"espn:{codigo}:404")
                    continue
                response.raise_for_status()
                data = response.json()
            except Exception as exc:
                errores.append(f"espn:{codigo}:{type(exc).__name__}")
                continue

            for evento in data.get("events") or []:
                status = evento.get("status", {}).get("type", {})
                if bool(status.get("completed")) or status.get("state") == "post":
                    continue

                competidores = _competidores_espn(evento)
                if competidores is None:
                    continue
                local, visitante = competidores
                local_nombre = _nombre_equipo(local)
                visitante_nombre = _nombre_equipo(visitante)
                if not local_nombre or not visitante_nombre:
                    continue

                try:
                    fecha_utc, hora_utc, fecha_lima, hora_lima = _dt_espn(str(evento.get("date")))
                except Exception:
                    continue
                estado = "vivo" if status.get("state") == "in" else "programado"
                if not _en_ventana_restante(
                    fecha_lima,
                    hora_lima,
                    desde,
                    hasta,
                    permitir_en_curso=estado == "vivo",
                ):
                    continue

                # Extraer venue y árbitro si están disponibles en la competición
                competicion = (evento.get("competitions") or [{}])[0]
                venue_data  = competicion.get("venue", {})
                ciudad_raw  = (
                    venue_data.get("address", {}).get("city")
                    or venue_data.get("city")
                    or None
                )
                arbitro_raw = None
                for oficial in (competicion.get("officials") or []):
                    pos = str(oficial.get("position", {}).get("name", "")).lower()
                    if "referee" in pos or "arbitro" in pos or pos in ("main", ""):
                        arbitro_raw = oficial.get("displayName") or oficial.get("name")
                        break

                fila = _fila_base()
                fila.update(
                    {
                        "fixture_id": f"espn:{codigo}:{evento.get('id')}",
                        "id": f"espn:{codigo}:{evento.get('id')}",
                        "fuente": "espn",
                        "fuente_detalle": "ESPN Site API",
                        "liga_codigo": codigo,
                        "liga": meta["liga"],
                        "pais": meta["pais"],
                        "temporada": "2025/2026",
                        "fecha_utc": fecha_utc,
                        "hora_utc": hora_utc,
                        "fecha_lima": fecha_lima,
                        "hora_lima": hora_lima,
                        "fecha": fecha_lima,
                        "hora": hora_lima,
                        "local": local_nombre,
                        "visitante": visitante_nombre,
                        "equipo_local_id": local.get("team", {}).get("id"),
                        "equipo_visitante_id": visitante.get("team", {}).get("id"),
                        "estado": estado,
                        "estado_detalle": status.get("description") or status.get("detail"),
                        "minuto": evento.get("status", {}).get("displayClock"),
                        "marcador_local": _float_or_none(local.get("score")),
                        "marcador_visitante": _float_or_none(visitante.get("score")),
                        "url": _link_evento(evento),
                        "scraped_at_utc": scraped_at,
                        "ciudad": ciudad_raw,
                        "arbitro": arbitro_raw,
                    }
                )
                partidos.append(fila)

    return partidos, errores


def descargar_football_data(desde: date, hasta: date, timeout: float = 25.0) -> tuple[list[dict], list[str]]:
    scraped_at = _utc_now().isoformat()
    try:
        response = httpx.get(
            FOOTBALL_DATA_FIXTURES_URL,
            timeout=timeout,
            follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        response.raise_for_status()
        from io import StringIO

        df = pd.read_csv(StringIO(response.text), encoding="utf-8-sig")
    except Exception as exc:
        return [], [f"football-data:{type(exc).__name__}"]

    partidos: list[dict[str, Any]] = []
    for _, row in df.iterrows():
        div = str(row.get("Div") or "").strip()
        meta = FOOTBALL_DATA_DIVS.get(div, {"liga": div or "Football-Data", "pais": None})
        dt = _dt_football_data(row.get("Date"), row.get("Time"))
        if dt is None:
            continue
        fecha_utc, hora_utc, fecha_lima, hora_lima = dt
        if not _en_ventana_restante(fecha_lima, hora_lima, desde, hasta):
            continue
        local = str(row.get("HomeTeam") or "").strip()
        visitante = str(row.get("AwayTeam") or "").strip()
        if not local or not visitante:
            continue

        fila = _fila_base()
        fila.update(
            {
                "fixture_id": f"football-data:{div}:{fecha_lima}:{_normalizar_texto(local)}:{_normalizar_texto(visitante)}",
                "id": f"football-data:{div}:{fecha_lima}:{_normalizar_texto(local)}:{_normalizar_texto(visitante)}",
                "fuente": "football-data",
                "fuente_detalle": "Football-Data fixtures.csv",
                "liga_codigo": div,
                "liga": meta["liga"],
                "pais": meta.get("pais"),
                "temporada": "2025/2026",
                "fecha_utc": fecha_utc,
                "hora_utc": hora_utc,
                "fecha_lima": fecha_lima,
                "hora_lima": hora_lima,
                "fecha": fecha_lima,
                "hora": hora_lima,
                "local": local,
                "visitante": visitante,
                "equipo_local_id": _normalizar_texto(local),
                "equipo_visitante_id": _normalizar_texto(visitante),
                "estado": "programado",
                "estado_detalle": "Scheduled",
                "url": FOOTBALL_DATA_FIXTURES_URL,
                "cuota_local": _float_or_none(row.get("AvgH")) or _float_or_none(row.get("B365H")),
                "cuota_empate": _float_or_none(row.get("AvgD")) or _float_or_none(row.get("B365D")),
                "cuota_visitante": _float_or_none(row.get("AvgA")) or _float_or_none(row.get("B365A")),
                "avg_over25": _float_or_none(row.get("Avg>2.5")) or _float_or_none(row.get("B365>2.5")),
                "avg_under25": _float_or_none(row.get("Avg<2.5")) or _float_or_none(row.get("B365<2.5")),
                "scraped_at_utc": scraped_at,
            }
        )
        partidos.append(fila)

    return partidos, []


def _leer_json_cache(path: Path) -> Any:
    try:
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _partidos_cache_api_football() -> list[dict[str, Any]]:
    registros: list[dict[str, Any]] = []
    data = _leer_json_cache(API_FOOTBALL_CACHE)
    if isinstance(data, dict):
        partidos = data.get("partidos") or []
        if isinstance(partidos, list):
            registros.extend(p for p in partidos if isinstance(p, dict))
    elif isinstance(data, list):
        registros.extend(p for p in data if isinstance(p, dict))

    if API_FOOTBALL_FECHAS_DIR.exists():
        for path in sorted(API_FOOTBALL_FECHAS_DIR.glob("*.json")):
            data_fecha = _leer_json_cache(path)
            if isinstance(data_fecha, dict):
                partidos = data_fecha.get("partidos") or []
            elif isinstance(data_fecha, list):
                partidos = data_fecha
            else:
                partidos = []
            registros.extend(p for p in partidos if isinstance(p, dict))

    vistos: set[str] = set()
    unicos: list[dict[str, Any]] = []
    for partido in registros:
        clave = str(partido.get("id") or "")
        if not clave:
            clave = "|".join(
                [
                    str(partido.get("liga") or ""),
                    str(partido.get("fecha") or ""),
                    str(partido.get("local") or ""),
                    str(partido.get("visitante") or ""),
                ]
            )
        if clave in vistos:
            continue
        vistos.add(clave)
        unicos.append(partido)
    return unicos


def descargar_cache_api_football(desde: date, hasta: date) -> tuple[list[dict], list[str]]:
    scraped_at = _utc_now().isoformat()
    partidos: list[dict[str, Any]] = []
    for raw in _partidos_cache_api_football():
        estado_raw = str(raw.get("estado") or "").lower()
        if estado_raw in {"fin", "ft", "post", "finalizado"}:
            continue
        fecha_lima = str(raw.get("fecha") or "")[:10]
        hora_lima = str(raw.get("hora") or "00:00")[:5]
        estado = "vivo" if estado_raw in {"vivo", "live", "in"} else "programado"
        if not _en_ventana_restante(
            fecha_lima,
            hora_lima,
            desde,
            hasta,
            permitir_en_curso=estado == "vivo",
        ):
            continue

        fila = _fila_base()
        fila.update(
            {
                "fixture_id": f"api-football:{raw.get('id')}",
                "id": raw.get("id"),
                "fuente": "api-football-cache",
                "fuente_detalle": "API-Football cache local",
                "liga_codigo": raw.get("liga"),
                "liga": raw.get("liga"),
                "temporada": "2025/2026",
                "fecha_utc": fecha_lima,
                "hora_utc": hora_lima,
                "fecha_lima": fecha_lima,
                "hora_lima": hora_lima,
                "fecha": fecha_lima,
                "hora": hora_lima,
                "local": raw.get("local"),
                "visitante": raw.get("visitante"),
                "equipo_local_id": _normalizar_texto(raw.get("local")),
                "equipo_visitante_id": _normalizar_texto(raw.get("visitante")),
                "estado": estado,
                "estado_detalle": raw.get("estado"),
                "minuto": raw.get("min"),
                "marcador_local": raw.get("gl"),
                "marcador_visitante": raw.get("gv"),
                "cuota_local": _float_or_none(raw.get("cuota_local")),
                "cuota_empate": _float_or_none(raw.get("cuota_empate")),
                "cuota_visitante": _float_or_none(raw.get("cuota_visitante")),
                "pl": _float_or_none(raw.get("pl")),
                "pe": _float_or_none(raw.get("pe")),
                "pv": _float_or_none(raw.get("pv")),
                "pl_model": _float_or_none(raw.get("pl_model")),
                "pe_model": _float_or_none(raw.get("pe_model")),
                "pv_model": _float_or_none(raw.get("pv_model")),
                "over25": _float_or_none(raw.get("over25")),
                "btts": _float_or_none(raw.get("btts")),
                "lambda_local": _float_or_none(raw.get("lambda_local")),
                "lambda_visitante": _float_or_none(raw.get("lambda_visitante")),
                "confianza": raw.get("confianza") or "media",
                "origen_prob": raw.get("origen_prob") or "api_football_cache",
                "prediccion_disponible": raw.get("pl") is not None,
                "cuotas_reales": bool(raw.get("cuotas_reales", False)),
                "ev_local": _float_or_none(raw.get("ev_local")),
                "ev_empate": _float_or_none(raw.get("ev_empate")),
                "ev_visitante": _float_or_none(raw.get("ev_visitante")),
                "ev_disponible": bool(raw.get("ev_disponible", False)),
                "mercados_secundarios": raw.get("mercados_secundarios") or {},
                "scraped_at_utc": scraped_at,
            }
        )
        partidos.append(fila)
    return partidos, []


def _similitud(a: str, b: str) -> float:
    from difflib import SequenceMatcher

    return SequenceMatcher(None, _normalizar_texto(a), _normalizar_texto(b)).ratio()


def _mismo_partido(a: dict[str, Any], b: dict[str, Any]) -> bool:
    if a.get("fecha_lima") != b.get("fecha_lima"):
        return False
    if _normalizar_texto(a.get("liga")) != _normalizar_texto(b.get("liga")):
        return False
    return _similitud(str(a.get("local")), str(b.get("local"))) >= 0.82 and _similitud(
        str(a.get("visitante")), str(b.get("visitante"))
    ) >= 0.82


def _agregar_fuente(destino: dict[str, Any], nueva_fuente: str) -> None:
    actual = str(destino.get("fuente") or "")
    if nueva_fuente not in actual.split("+"):
        destino["fuente"] = f"{actual}+{nueva_fuente}" if actual else nueva_fuente


def _merge_datos(destino: dict[str, Any], fuente: dict[str, Any]) -> None:
    for campo in (
        "cuota_local",
        "cuota_empate",
        "cuota_visitante",
        "avg_over25",
        "avg_under25",
        "pl",
        "pe",
        "pv",
        "pl_model",
        "pe_model",
        "pv_model",
        "over25",
        "btts",
        "lambda_local",
        "lambda_visitante",
        "ev_local",
        "ev_empate",
        "ev_visitante",
    ):
        if destino.get(campo) is None and fuente.get(campo) is not None:
            destino[campo] = fuente[campo]
    for campo in ("cuotas_reales", "ev_disponible", "prediccion_disponible"):
        if not destino.get(campo) and fuente.get(campo):
            destino[campo] = fuente[campo]
    if destino.get("mercados_secundarios") in (None, {}) and fuente.get("mercados_secundarios"):
        destino["mercados_secundarios"] = fuente["mercados_secundarios"]
    for campo in ("confianza", "origen_prob"):
        if destino.get(campo) in (None, "", "sin_historico") and fuente.get(campo):
            destino[campo] = fuente[campo]
    _agregar_fuente(destino, str(fuente.get("fuente") or "desconocida"))


def deduplicar(partidos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    espn = [p for p in partidos if str(p.get("fuente", "")).startswith("espn")]
    otros = [p for p in partidos if not str(p.get("fuente", "")).startswith("espn")]
    salida = list(espn)

    for partido in otros:
        match = next((p for p in salida if _mismo_partido(p, partido)), None)
        if match:
            _merge_datos(match, partido)
            continue
        salida.append(partido)

    vistos: set[tuple[str, str, str, str]] = set()
    unicos: list[dict[str, Any]] = []
    for partido in sorted(
        salida,
        key=lambda p: (
            str(p.get("fecha_lima") or ""),
            str(p.get("hora_lima") or ""),
            str(p.get("liga") or ""),
            str(p.get("local") or ""),
        ),
    ):
        clave = (
            _normalizar_texto(partido.get("liga")),
            str(partido.get("fecha_lima") or ""),
            _normalizar_texto(partido.get("local")),
            _normalizar_texto(partido.get("visitante")),
        )
        if clave in vistos:
            continue
        vistos.add(clave)
        unicos.append(partido)
    return unicos


def aplicar_predicciones(partidos: list[dict[str, Any]]) -> None:
    # ── Cargar predictor avanzado (DC-MLE + blend mercado) ───────────────────
    try:
        from motor.predictor_avanzado import predecir as _predecir_avanzado
        _usa_avanzado = True
    except Exception:
        _usa_avanzado = False

    # ── Calibrador de temperatura ────────────────────────────────────────────
    try:
        from motor.calibrador_global import calibrar as _calibrar, entrenar as _entrenar_cal, necesita_entrenar
        if necesita_entrenar():
            _entrenar_cal()
    except Exception:
        _calibrar = None

    # ── Scraper de alineaciones ──────────────────────────────────────────────
    try:
        from motor.scraper_alineaciones import obtener_factor_alineacion as _factor_lineup
    except Exception:
        _factor_lineup = None

    # ── Fallback: predictor histórico simple ─────────────────────────────────
    try:
        from motor.api_football import _prediccion_desde_historico as _predecir_simple
    except Exception:
        _predecir_simple = None

    # Cargar modelo inplay
    try:
        from motor.inplay import predecir_inplay as _predecir_inplay
    except Exception:
        _predecir_inplay = None

    for partido in partidos:
        origen_actual = str(partido.get("origen_prob") or "")
        es_vivo = str(partido.get("estado") or "").lower() in ("vivo", "live", "in")
        # Siempre recalcular partidos en vivo; para programados, saltar si ya tienen predicción buena
        if not es_vivo and partido.get("prediccion_disponible") and origen_actual not in (
            "", "sin_historico", "modelo_historico", "dc_mle", "dc_mle_mercado"
        ):
            continue

        liga      = str(partido.get("liga")      or "")
        local     = str(partido.get("local")     or "")
        visitante = str(partido.get("visitante") or "")
        cuota_l   = partido.get("cuota_local")
        cuota_e   = partido.get("cuota_empate")
        cuota_v   = partido.get("cuota_visitante")
        fid       = str(partido.get("fixture_id") or "")
        arbitro   = partido.get("arbitro") or None
        ciudad    = partido.get("ciudad")  or None

        # Parsear fecha_utc del partido como datetime para clima
        fecha_utc_dt = None
        try:
            fu = str(partido.get("fecha_utc") or "")
            hu = str(partido.get("hora_utc")  or "")
            if fu and hu:
                from datetime import datetime as _dt, timezone as _tz
                fecha_utc_dt = _dt.fromisoformat(f"{fu}T{hu}:00+00:00")
        except Exception:
            pass

        cuota_over25  = partido.get("avg_over25")
        cuota_under25 = partido.get("avg_under25")

        pred = None

        # 1. Predictor avanzado Dixon-Coles con todos los ajustes
        if _usa_avanzado:
            try:
                pred = _predecir_avanzado(
                    liga, local, visitante,
                    cuota_l, cuota_e, cuota_v,
                    fixture_id=fid,
                    arbitro=arbitro,
                    ciudad=ciudad,
                    fecha_utc=fecha_utc_dt,
                    cuota_over25=cuota_over25,
                    cuota_under25=cuota_under25,
                )
            except Exception:
                pred = None

        # 2. Fallback al predictor histórico simple
        if not pred and _predecir_simple:
            try:
                pred = _predecir_simple(liga, local, visitante)
                if pred:
                    pred["origen_prob"] = "modelo_historico"
            except Exception:
                pred = None

        if not pred:
            continue

        pl  = float(pred.get("pl",    0.0))
        pe  = float(pred.get("pe",    0.0))
        pv  = float(pred.get("pv",    0.0))
        lh  = float(pred.get("lambda_local",     0.0))
        la  = float(pred.get("lambda_visitante", 0.0))
        over25 = float(pred.get("over25", 0.0))
        btts   = float(pred.get("btts",   0.0))

        # 3. In-play: sobreescribir probs si el partido está en curso
        origen_final = str(pred.get("origen_prob", "dc_mle"))
        if es_vivo and _predecir_inplay and lh > 0 and la > 0:
            try:
                minuto_raw = partido.get("minuto") or 0
                minuto = int(str(minuto_raw).replace("'", "").replace("+", "").split(":")[0])
                ml = int(partido.get("marcador_local",    0) or 0)
                mv = int(partido.get("marcador_visitante", 0) or 0)
                estado_det = str(partido.get("estado_detalle") or "")
                ip = _predecir_inplay(ml, mv, minuto, lh, la, estado_det)
                if ip and not ip.get("terminado"):
                    pl     = ip["pl"]
                    pe     = ip["pe"]
                    pv     = ip["pv"]
                    over25 = ip.get("over25", over25)
                    origen_final = origen_final + "_inplay"
            except Exception:
                pass

        # 4. Calibración temperature scaling (global)
        if _calibrar:
            try:
                pl, pe, pv = _calibrar(pl, pe, pv)
            except Exception:
                pass

        partido.update({
            "pl":               round(pl,     6),
            "pe":               round(pe,     6),
            "pv":               round(pv,     6),
            "over25":           round(over25, 6),
            "btts":             round(btts,   6),
            "lambda_local":     round(lh,     6),
            "lambda_visitante": round(la,     6),
            "confianza":        str(pred.get("confianza", "media")),
            "origen_prob":      origen_final,
            "prediccion_disponible": True,
            "top_scores":       pred.get("top_scores", []),
        })


def _limpiar_json(valor: Any) -> Any:
    if isinstance(valor, float) and (math.isnan(valor) or math.isinf(valor)):
        return None
    if isinstance(valor, dict):
        return {k: _limpiar_json(v) for k, v in valor.items()}
    if isinstance(valor, list):
        return [_limpiar_json(v) for v in valor]
    return valor


def guardar(partidos: list[dict[str, Any]], metadata: dict[str, Any]) -> None:
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)

    campos: list[str] = []
    for partido in partidos:
        for key in partido:
            if key not in campos:
                campos.append(key)

    with OUT_CSV.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=campos)
        writer.writeheader()
        writer.writerows(partidos)

    payload = {"metadata": metadata, "partidos": partidos}
    OUT_JSON.write_text(
        json.dumps(_limpiar_json(payload), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def construir_metadata(
    partidos: list[dict[str, Any]],
    desde: date,
    hasta: date,
    errores: list[str],
) -> dict[str, Any]:
    por_liga: dict[str, int] = {}
    por_fuente: dict[str, int] = {}
    for partido in partidos:
        liga = str(partido.get("liga") or "sin_liga")
        fuente = str(partido.get("fuente") or "sin_fuente")
        por_liga[liga] = por_liga.get(liga, 0) + 1
        por_fuente[fuente] = por_fuente.get(fuente, 0) + 1

    return {
        "generado_en_utc": _utc_now().isoformat(),
        "desde": desde.isoformat(),
        "hasta": hasta.isoformat(),
        "corte_lima": datetime.now(TZ_LIMA).replace(microsecond=0).isoformat(),
        "total": len(partidos),
        "con_prediccion": sum(1 for p in partidos if p.get("prediccion_disponible")),
        "fuentes_configuradas": {
            "espn": sorted(ESPN_LIGAS.keys()),
            "football_data": FOOTBALL_DATA_FIXTURES_URL,
            "api_football_cache": [str(API_FOOTBALL_CACHE), str(API_FOOTBALL_FECHAS_DIR)],
        },
        "por_fuente": dict(sorted(por_fuente.items())),
        "por_liga": dict(sorted(por_liga.items())),
        "errores": errores,
    }


def actualizar_fixtures(desde: date, hasta: date) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    partidos_espn, errores_espn = descargar_espn(desde, hasta)
    partidos_api, errores_api = descargar_cache_api_football(desde, hasta)
    partidos_fd, errores_fd = descargar_football_data(desde, hasta)
    partidos = deduplicar(partidos_espn + partidos_api + partidos_fd)
    aplicar_predicciones(partidos)
    metadata = construir_metadata(partidos, desde, hasta, errores_espn + errores_api + errores_fd)
    guardar(partidos, metadata)
    return partidos, metadata


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Actualiza fixtures restantes multi-fuente.")
    parser.add_argument("--desde", type=_parse_fecha, default=_fecha_default_desde())
    parser.add_argument("--hasta", type=_parse_fecha)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    desde: date = args.desde
    hasta: date = args.hasta or _fecha_default_hasta(desde)
    if hasta < desde:
        raise SystemExit("--hasta no puede ser menor que --desde")

    partidos, metadata = actualizar_fixtures(desde, hasta)
    print(f"fixtures_restantes={len(partidos)}")
    print(f"con_prediccion={metadata['con_prediccion']}")
    print(f"csv={OUT_CSV}")
    print(f"json={OUT_JSON}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
