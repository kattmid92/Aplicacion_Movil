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

from functools import lru_cache
from typing import Optional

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
    if not fixture_id:
        return _FACTOR_DEFAULT

    # Revisar cache
    if fixture_id in _cache:
        factor_l, factor_v = _cache[fixture_id]
        # No podemos saber si el equipo es local/visitante sin el contexto completo
        # Retornamos el factor promedio como aproximación
        return (factor_l + factor_v) / 2

    lineup = _obtener_lineup(fixture_id)
    if not lineup:
        return _FACTOR_DEFAULT

    ausencias_l = _contar_ausencias(lineup, como_local=True)
    ausencias_v = _contar_ausencias(lineup, como_local=False)

    factor_l = _FACTORES.get(ausencias_l, _FACTOR_DEFAULT) if ausencias_l >= 0 else _FACTOR_DEFAULT
    factor_v = _FACTORES.get(ausencias_v, _FACTOR_DEFAULT) if ausencias_v >= 0 else _FACTOR_DEFAULT

    _cache[fixture_id] = (factor_l, factor_v)
    return _FACTOR_DEFAULT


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
    if not fixture_id:
        return _FACTOR_DEFAULT, _FACTOR_DEFAULT

    if fixture_id in _cache:
        return _cache[fixture_id]

    lineup = _obtener_lineup(fixture_id)
    if not lineup:
        return _FACTOR_DEFAULT, _FACTOR_DEFAULT

    ausencias_l = _contar_ausencias(lineup, como_local=True)
    ausencias_v = _contar_ausencias(lineup, como_local=False)

    factor_l = _FACTORES.get(ausencias_l, _FACTOR_DEFAULT) if ausencias_l >= 0 else _FACTOR_DEFAULT
    factor_v = _FACTORES.get(ausencias_v, _FACTOR_DEFAULT) if ausencias_v >= 0 else _FACTOR_DEFAULT

    _cache[fixture_id] = (factor_l, factor_v)
    return factor_l, factor_v


def invalidar_cache() -> None:
    _cache.clear()
