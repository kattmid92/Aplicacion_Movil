# -*- coding: utf-8 -*-
"""Lectura de fixtures restantes normalizados."""

from __future__ import annotations

import csv
import json
import re
import unicodedata
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CACHE_JSON = ROOT / "datos" / "cache" / "fixtures_restantes.json"
CACHE_CSV = ROOT / "datos" / "procesados" / "fixtures_restantes.csv"

_ALIAS_EQUIPOS = {
    "borussia dortmund": "dortmund",
    "sc freiburg": "freiburg",
    "heracles almelo": "heracles",
    "fc volendam": "volendam",
    "sporting cp": "sp lisbon",
    "sporting lisbon": "sp lisbon",
    "celta vigo": "celta",
    "celta de vigo": "celta",
    "union st gilloise": "union saint gilloise",
    "st gilloise": "union saint gilloise",
    "sint truidense": "st truiden",
    "sint truiden": "st truiden",
    "kv mechelen": "mechelen",
    "real oviedo": "oviedo",
    "vfb stuttgart": "stuttgart",
}


def _parse_fecha(valor: str | None) -> date | None:
    if not valor:
        return None
    try:
        return date.fromisoformat(str(valor)[:10])
    except ValueError:
        return None


def _normalizar(valor: object) -> str:
    texto = unicodedata.normalize("NFKD", str(valor or "")).encode("ascii", "ignore").decode("ascii")
    texto = texto.lower().replace("&", " and ")
    texto = re.sub(r"[^a-z0-9 ]+", " ", texto)
    tokens = [
        t
        for t in texto.split()
        if t not in {"fc", "cf", "sc", "ac", "cd", "club", "the", "de", "la"}
    ]
    limpio = " ".join(tokens).strip()
    return _ALIAS_EQUIPOS.get(limpio, limpio)


def _similitud(a: object, b: object) -> float:
    return SequenceMatcher(None, _normalizar(a), _normalizar(b)).ratio()


def _misma_liga(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return _normalizar(a.get("liga")) == _normalizar(b.get("liga"))


def _mismo_partido(a: dict[str, Any], b: dict[str, Any]) -> bool:
    fecha_a = str(a.get("fecha_lima") or a.get("fecha") or "")[:10]
    fecha_b = str(b.get("fecha_lima") or b.get("fecha") or "")[:10]
    if fecha_a != fecha_b or not _misma_liga(a, b):
        return False
    return (
        _similitud(a.get("local"), b.get("local")) >= 0.78
        and _similitud(a.get("visitante"), b.get("visitante")) >= 0.78
    )


def _calidad(partido: dict[str, Any]) -> tuple[float, int, int, int, float]:
    confianza = {"alta": 3, "media": 2, "baja": 1}.get(
        str(partido.get("confianza") or "").lower(),
        0,
    )
    fuente = str(partido.get("fuente") or "")
    fuente_score = 0
    if "football-data" in fuente:
        fuente_score += 2
    if "api-football-cache" in fuente:
        fuente_score += 1
    try:
        prob = max(float(partido.get("pl") or 0), float(partido.get("pv") or 0))
    except Exception:
        prob = 0.0
    return (
        1.0 if partido.get("prediccion_disponible") else 0.0,
        confianza,
        fuente_score,
        1 if partido.get("cuota_local") or partido.get("cuota_visitante") else 0,
        prob,
    )


def _deduplicar_partidos(partidos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    unicos: list[dict[str, Any]] = []
    for partido in partidos:
        reemplazado = False
        for idx, existente in enumerate(unicos):
            if not _mismo_partido(partido, existente):
                continue
            if _calidad(partido) > _calidad(existente):
                unicos[idx] = partido
            reemplazado = True
            break
        if not reemplazado:
            unicos.append(partido)
    return unicos


def _leer_json() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if not CACHE_JSON.exists():
        return [], {}
    data = json.loads(CACHE_JSON.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        partidos = data.get("partidos") or []
        metadata = data.get("metadata") or {}
        if isinstance(partidos, list) and isinstance(metadata, dict):
            return partidos, metadata
    return [], {}


def _leer_csv() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if not CACHE_CSV.exists():
        return [], {}
    with CACHE_CSV.open("r", encoding="utf-8", newline="") as f:
        partidos = list(csv.DictReader(f))
    return partidos, {"origen": str(CACHE_CSV), "total": len(partidos)}


def cargar_payload() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    partidos, metadata = _leer_json()
    if partidos:
        return partidos, metadata
    return _leer_csv()


def cargar_fixtures_restantes(
    liga: str | None = None,
    desde: str | None = None,
    hasta: str | None = None,
    limite: int | None = None,
) -> list[dict[str, Any]]:
    partidos, _ = cargar_payload()
    fecha_desde = _parse_fecha(desde)
    fecha_hasta = _parse_fecha(hasta)
    liga_q = str(liga or "").strip().lower()

    filtrados: list[dict[str, Any]] = []
    for partido in partidos:
        if liga_q and liga_q not in str(partido.get("liga") or "").lower():
            continue
        fecha = _parse_fecha(str(partido.get("fecha_lima") or partido.get("fecha") or ""))
        if fecha_desde and fecha and fecha < fecha_desde:
            continue
        if fecha_hasta and fecha and fecha > fecha_hasta:
            continue
        filtrados.append(partido)

    filtrados = _deduplicar_partidos(filtrados)
    filtrados.sort(
        key=lambda p: (
            str(p.get("fecha_lima") or p.get("fecha") or ""),
            str(p.get("hora_lima") or p.get("hora") or ""),
            str(p.get("liga") or ""),
            str(p.get("local") or ""),
        )
    )
    if limite and limite > 0:
        return filtrados[:limite]
    return filtrados


def metadata_fixtures_restantes() -> dict[str, Any]:
    _, metadata = cargar_payload()
    return metadata
