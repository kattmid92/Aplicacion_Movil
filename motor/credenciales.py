"""
Utilidades de credenciales para FutbolIA.

Centraliza la lectura de claves desde variables de entorno y `.env`.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv


@lru_cache(maxsize=1)
def cargar_entorno() -> None:
    """Carga `.env` del proyecto si existe."""
    base_dir = Path(__file__).resolve().parents[1]
    ruta_env = base_dir / ".env"
    if ruta_env.exists():
        load_dotenv(dotenv_path=ruta_env, override=False)
    else:
        load_dotenv(override=False)


def _leer(nombre: str, default: str = "") -> str:
    cargar_entorno()
    return (os.getenv(nombre, default) or "").strip()


def api_football_keys() -> list[str]:
    """Retorna las keys configuradas para API-Football en orden de prioridad."""
    return [
        k
        for k in (
            _leer("APIFOOTBALL_KEY"),
            _leer("APIFOOTBALL_KEY_2"),
            _leer("APIFOOTBALL_KEY_3"),
        )
        if k
    ]


def api_football_key_principal() -> str:
    """Retorna la key principal de API-Football o cadena vacía."""
    keys = api_football_keys()
    return keys[0] if keys else ""


def openai_api_key() -> str:
    """Retorna la key de OpenAI."""
    return _leer("OPENAI_API_KEY")


def openai_model(default: str = "gpt-4.1-mini") -> str:
    """Retorna el modelo de OpenAI configurado."""
    return _leer("OPENAI_MODEL", default)


def odds_api_key() -> str:
    """Retorna la key de The Odds API."""
    return _leer("ODDS_API_KEY")
