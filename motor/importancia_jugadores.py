# -*- coding: utf-8 -*-
"""
Importancia de jugadores basada en alineaciones ESPN.

Cuando ESPN publica la alineación confirmada del partido,
estima si los jugadores clave están disponibles:

Estrategia:
  1. Lee la alineación via scraper_alineaciones.py
  2. Compara cantidad de titulares con el "equipo tipo" esperado (11 jugadores)
  3. Aplica un factor conservador basado en cuántos falta

Factor de penalización:
  - Alineación completa (11 titulares): 1.02  (equipo confirmado)
  - Falta 1 titular:                    1.00  (neutral)
  - Faltan 2-3 titulares:               0.96
  - Faltan 4+ titulares:                0.92

Nota: sin datos de alineación → retorna 1.0 (sin efecto).
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / "datos" / "cache"

# Tabla de factores según ausencias estimadas
_FACTORES = {
    0:  1.02,   # alineación completa
    1:  1.00,   # un titular ausente (rotation normal)
    2:  0.97,   # dos ausentes
    3:  0.94,   # tres ausentes
    4:  0.92,   # cuatro o más (crisis de plantilla)
}
_FACTOR_DEFAULT = 1.0   # sin datos

# Cache simple: fixture_id → factor
_cache: dict[str, tuple[float, float]] = {}


@lru_cache(maxsize=1)
def _cargar_lesiones_cache() -> dict[str, list[dict]]:
    lesiones: dict[str, list[dict]] = {}
    for ruta in CACHE_DIR.glob("lesiones_*.json"):
        try:
            data = json.loads(ruta.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        for equipo, items in data.items():
            if isinstance(items, list):
                lesiones[equipo.lower().strip()] = items
    return lesiones


def _lesiones_equipo(equipo: str) -> list[dict]:
    norm = equipo.lower().strip()
    data = _cargar_lesiones_cache()
    if norm in data:
        return data[norm]
    for nombre, items in data.items():
        if (norm in nombre or nombre in norm) and len(min(norm, nombre, key=len)) >= 5:
            return items
    return []


def _factor_lesiones(equipo: str) -> float:
    n_lesiones = len(_lesiones_equipo(equipo))
    if n_lesiones >= 2:
        return 0.92
    if n_lesiones == 1:
        return 0.96
    return 1.0


def _obtener_lineup(fixture_id: str) -> Optional[dict]:
    """Intenta obtener la alineación desde scraper_alineaciones."""
    try:
        from motor.scraper_alineaciones import obtener_alineacion
        return obtener_alineacion(fixture_id)
    except Exception:
        return None


def _contar_ausencias(lineup_data: dict, como_local: bool) -> int:
    """
    Estima cuántos jugadores clave faltan en base a la alineación.
    Considera "ausencia" cuando el equipo tiene menos de 11 confirmados.
    """
    clave = "local" if como_local else "visitante"
    try:
        equipo = lineup_data.get(clave, {})
        titulares = equipo.get("titulares", [])
        n_titulares = len(titulares) if titulares else 0
        ausencias = max(0, 11 - n_titulares)
        return min(ausencias, 4)  # cap en 4
    except Exception:
        return -1  # sin datos


def obtener_factor_importancia(equipo: str, fixture_id: str) -> float:
    """
    Retorna factor de ajuste de lambda según disponibilidad de plantilla.

    Args:
        equipo:     Nombre del equipo (para determinar si es local o visitante).
        fixture_id: ID del fixture (formato espn:... o similar).

    Returns:
        float en [0.92, 1.02]. 1.0 si no hay datos de alineación.
    """
    factor_les = _factor_lesiones(equipo)
    if not fixture_id:
        return factor_les

    # Revisar cache
    if fixture_id in _cache:
        factor_l, factor_v = _cache[fixture_id]
        # No podemos saber si el equipo es local/visitante sin el contexto completo
        # Retornamos el factor promedio como aproximación
        return min((factor_l + factor_v) / 2, factor_les)

    lineup = _obtener_lineup(fixture_id)
    if not lineup:
        return factor_les

    ausencias_l = _contar_ausencias(lineup, como_local=True)
    ausencias_v = _contar_ausencias(lineup, como_local=False)

    factor_l = _FACTORES.get(ausencias_l, _FACTOR_DEFAULT) if ausencias_l >= 0 else _FACTOR_DEFAULT
    factor_v = _FACTORES.get(ausencias_v, _FACTOR_DEFAULT) if ausencias_v >= 0 else _FACTOR_DEFAULT

    _cache[fixture_id] = (factor_l, factor_v)
    return min((factor_l + factor_v) / 2, factor_les)


def obtener_factores_importancia(
    local:      str,
    visitante:  str,
    fixture_id: str,
) -> tuple[float, float]:
    """
    Retorna (factor_local, factor_visitante) para ambos equipos.

    Returns:
        Tupla (f_local, f_visitante). Ambos 1.0 si no hay alineaciones.
    """
    factor_les_l = _factor_lesiones(local)
    factor_les_v = _factor_lesiones(visitante)
    if not fixture_id:
        return factor_les_l, factor_les_v

    if fixture_id in _cache:
        f_l, f_v = _cache[fixture_id]
        return min(f_l, factor_les_l), min(f_v, factor_les_v)

    lineup = _obtener_lineup(fixture_id)
    if not lineup:
        return factor_les_l, factor_les_v

    ausencias_l = _contar_ausencias(lineup, como_local=True)
    ausencias_v = _contar_ausencias(lineup, como_local=False)

    factor_l = _FACTORES.get(ausencias_l, _FACTOR_DEFAULT) if ausencias_l >= 0 else _FACTOR_DEFAULT
    factor_v = _FACTORES.get(ausencias_v, _FACTOR_DEFAULT) if ausencias_v >= 0 else _FACTOR_DEFAULT

    factor_l = min(factor_l, factor_les_l)
    factor_v = min(factor_v, factor_les_v)
    _cache[fixture_id] = (factor_l, factor_v)
    return factor_l, factor_v


def invalidar_cache() -> None:
    _cache.clear()
    _cargar_lesiones_cache.cache_clear()
