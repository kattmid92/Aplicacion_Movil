"""
Cliente HTTP liviano para consumir la API FastAPI desde Streamlit.
"""

from __future__ import annotations

import os
from typing import Any

import httpx


def api_base_url() -> str:
    return (
        os.getenv("FUTBOLIA_API_URL")
        or os.getenv("API_URL")
        or "http://127.0.0.1:8000"
    ).rstrip("/")


def _get_json(path: str, timeout: float = 12.0, params: dict[str, Any] | None = None) -> dict[str, Any]:
    response = httpx.get(f"{api_base_url()}{path}", params=params, timeout=timeout)
    response.raise_for_status()
    return response.json()


def obtener_partidos_hoy_api() -> list[dict[str, Any]]:
    return _get_json("/partidos/hoy").get("partidos", [])


def obtener_partidos_por_fecha_api(fecha: str) -> list[dict[str, Any]]:
    return _get_json(f"/partidos/fecha/{fecha}").get("partidos", [])


def obtener_proximos_api(dias: int = 7) -> list[dict[str, Any]]:
    return _get_json("/partidos/proximos", params={"dias": dias}).get("partidos", [])


def obtener_restantes_api(
    liga: str | None = None,
    desde: str | None = None,
    hasta: str | None = None,
    limite: int = 40,
) -> list[dict[str, Any]]:
    params = {
        "liga": liga,
        "desde": desde,
        "hasta": hasta,
        "limite": limite,
    }
    params = {k: v for k, v in params.items() if v is not None}
    return _get_json("/partidos/restantes", timeout=20.0, params=params).get("partidos", [])


def obtener_partidos_envivo_api() -> list[dict[str, Any]]:
    return _get_json("/partidos/envivo").get("partidos", [])


def obtener_prediccion_api(partido_id: int | str) -> dict[str, Any]:
    return _get_json(f"/prediccion/{partido_id}")
