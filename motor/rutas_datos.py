"""Rutas y reglas comunes para datos, scrapers y deduplicacion."""

from __future__ import annotations

import re
import unicodedata
from datetime import date
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.yaml"
DATOS_DIR = ROOT / "datos"


def _leer_config() -> dict[str, Any]:
    try:
        import yaml

        if CONFIG_PATH.exists():
            data = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8")) or {}
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}
    return {}


_CONFIG = _leer_config()
_DATOS_CFG = _CONFIG.get("datos", {}) if isinstance(_CONFIG.get("datos"), dict) else {}
_RUTAS_CFG = _DATOS_CFG.get("rutas", {}) if isinstance(_DATOS_CFG.get("rutas"), dict) else {}

ANIO_HISTORICO_CONGELADO = int(_DATOS_CFG.get("anio_historico_congelado", 2025))
ANIO_INCREMENTAL_ACTUAL = int(_DATOS_CFG.get("anio_incremental_actual", 2026))


def _ruta_config(clave: str, default: str) -> Path:
    valor = _RUTAS_CFG.get(clave, default)
    path = Path(str(valor))
    return path if path.is_absolute() else ROOT / path


HISTORICOS_DIR = _ruta_config("historicos", "datos/historico_cerrado")
FOOTBALL_DATA_HISTORICO_DIR = HISTORICOS_DIR / "football_data"
API_FOOTBALL_HISTORICO_DIR = HISTORICOS_DIR / "api_football"
INCREMENTAL_DIR = _ruta_config("incremental", "datos/incremental")
INCREMENTAL_ANIO_DIR = INCREMENTAL_DIR / str(ANIO_INCREMENTAL_ACTUAL)
FOOTBALL_DATA_INCREMENTAL_DIR = INCREMENTAL_ANIO_DIR / "football_data"
API_FOOTBALL_INCREMENTAL_DIR = INCREMENTAL_ANIO_DIR / "api_football"
CACHE_DIR = _ruta_config("cache", "datos/cache")
API_FOOTBALL_CACHE_HISTORICO_DIR = CACHE_DIR / "api_football_historico"
PROCESADOS_DIR = _ruta_config("procesados", "datos/procesados")
MODELOS_DIR = _ruta_config("modelos", "datos/modelos")
REPORTES_DIR = _ruta_config("reportes", "datos/reportes")

LEGACY_CRUDOS_DIR = DATOS_DIR / "crudos"
LEGACY_CACHE_API_DIR = DATOS_DIR / "cache_api"

FUENTE_PRIORIDAD = {
    "espn": 40,
    "football-data": 35,
    "api-football-cache": 30,
    "api_football": 30,
    "api-football": 30,
}


def ensure_data_dirs() -> None:
    for path in (
        FOOTBALL_DATA_HISTORICO_DIR,
        API_FOOTBALL_HISTORICO_DIR,
        FOOTBALL_DATA_INCREMENTAL_DIR,
        API_FOOTBALL_INCREMENTAL_DIR,
        API_FOOTBALL_CACHE_HISTORICO_DIR,
        PROCESADOS_DIR,
        MODELOS_DIR,
        REPORTES_DIR,
    ):
        path.mkdir(parents=True, exist_ok=True)


def temporada_codigo_actual(hoy: date | None = None) -> str:
    hoy = hoy or date.today()
    if hoy.month >= 7:
        return f"{str(hoy.year)[2:]}{str(hoy.year + 1)[2:]}"
    return f"{str(hoy.year - 1)[2:]}{str(hoy.year)[2:]}"


def temporada_codigo_desde_fecha(fecha: date) -> str:
    if fecha.month >= 7:
        return f"{str(fecha.year)[2:]}{str(fecha.year + 1)[2:]}"
    return f"{str(fecha.year - 1)[2:]}{str(fecha.year)[2:]}"


def temporada_anios(codigo_temporada: str) -> tuple[int, int]:
    codigo = str(codigo_temporada).strip()
    if not re.fullmatch(r"\d{4}", codigo):
        raise ValueError(f"Temporada invalida: {codigo_temporada!r}")
    return 2000 + int(codigo[:2]), 2000 + int(codigo[2:])


def temporadas_codigo_entre(desde: date, hasta: date) -> list[str]:
    if hasta < desde:
        raise ValueError("hasta no puede ser menor que desde")
    inicio = temporada_anios(temporada_codigo_desde_fecha(desde))[0]
    fin = temporada_anios(temporada_codigo_desde_fecha(hasta))[0]
    return [f"{str(anio)[2:]}{str(anio + 1)[2:]}" for anio in range(inicio, fin + 1)]


def temporada_es_incremental(codigo_temporada: str) -> bool:
    _, fin = temporada_anios(codigo_temporada)
    return fin > ANIO_HISTORICO_CONGELADO


def directorio_football_data_temporada(codigo_temporada: str) -> Path:
    if temporada_es_incremental(codigo_temporada):
        return FOOTBALL_DATA_INCREMENTAL_DIR
    return FOOTBALL_DATA_HISTORICO_DIR


def directorio_api_football_temporada(temporada: int) -> Path:
    if int(temporada) > ANIO_HISTORICO_CONGELADO:
        return API_FOOTBALL_INCREMENTAL_DIR
    return API_FOOTBALL_HISTORICO_DIR


def _iter_unicos(paths: Iterable[Path]) -> list[Path]:
    vistos: set[Path] = set()
    salida: list[Path] = []
    for path in paths:
        resolved = path.resolve()
        if resolved in vistos or not path.exists():
            continue
        vistos.add(resolved)
        salida.append(path)
    return sorted(salida, key=lambda p: str(p).lower())


def iter_csv_football_data(include_legacy: bool = True) -> list[Path]:
    paths: list[Path] = []
    paths.extend(FOOTBALL_DATA_HISTORICO_DIR.glob("*.csv"))
    paths.extend((INCREMENTAL_DIR).glob("*/football_data/*.csv"))
    if include_legacy and LEGACY_CRUDOS_DIR.exists():
        paths.extend(LEGACY_CRUDOS_DIR.glob("[A-Z0-9]*_[0-9][0-9][0-9][0-9].csv"))
    return _iter_unicos(paths)


def iter_csv_api_football(include_legacy: bool = True) -> list[Path]:
    paths: list[Path] = []
    paths.extend(API_FOOTBALL_HISTORICO_DIR.glob("*.csv"))
    paths.extend((INCREMENTAL_DIR).glob("*/api_football/*.csv"))
    if include_legacy and LEGACY_CRUDOS_DIR.exists():
        paths.extend(LEGACY_CRUDOS_DIR.glob("*_historico.csv"))
    return _iter_unicos(paths)


def iter_cache_api_football(include_legacy: bool = True) -> list[Path]:
    paths: list[Path] = []
    paths.extend(API_FOOTBALL_CACHE_HISTORICO_DIR.glob("*.json"))
    if include_legacy and LEGACY_CACHE_API_DIR.exists():
        paths.extend(LEGACY_CACHE_API_DIR.glob("*.json"))
    return _iter_unicos(paths)


def normalizar_nombre_equipo(valor: object) -> str:
    texto = str(valor or "").strip()
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    texto = texto.lower().replace("&", " and ")
    texto = re.sub(r"[^a-z0-9 ]+", " ", texto)
    tokens = [
        token
        for token in texto.split()
        if token not in {"fc", "cf", "sc", "ac", "cd", "club", "the", "de", "la"}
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


def clave_fixture(partido: dict[str, Any], incluir_fuente: bool = True) -> tuple[str, ...]:
    fecha = str(partido.get("fecha_lima") or partido.get("fecha") or partido.get("date") or "")[:10]
    liga = normalizar_nombre_equipo(partido.get("liga") or partido.get("league") or "")
    local = normalizar_nombre_equipo(partido.get("local") or partido.get("HomeTeam") or "")
    visitante = normalizar_nombre_equipo(partido.get("visitante") or partido.get("AwayTeam") or "")
    if incluir_fuente:
        fuente = str(partido.get("fuente") or partido.get("source") or "").strip().lower()
        return fecha, liga, local, visitante, fuente
    return fecha, liga, local, visitante


def prioridad_fuente(fuente: object) -> int:
    texto = str(fuente or "").lower()
    for nombre, prioridad in FUENTE_PRIORIDAD.items():
        if nombre in texto:
            return prioridad
    return 0


def completitud_registro(registro: dict[str, Any]) -> int:
    vacios = (None, "", [], {}, "sin_historico")
    return sum(1 for valor in registro.values() if valor not in vacios)


def puntaje_registro(registro: dict[str, Any]) -> tuple[int, int]:
    return completitud_registro(registro), prioridad_fuente(registro.get("fuente"))
