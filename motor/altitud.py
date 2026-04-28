# -*- coding: utf-8 -*-
"""
Ajuste por altitud del estadio.

Estadios sobre 2000m afectan significativamente a los visitantes
no aclimatados (estudios FIFA/CONMEBOL confirman ~15% reducción).
El equipo local está adaptado; el visitante no.

Fuente: coordenadas y altitudes de datos públicos (Wikipedia, Google Maps).
"""
from __future__ import annotations
from typing import Optional

# Altitud en metros de estadios conocidos
# Formato: "ciudad_o_estadio_lower" → (altitud_m, lat, lon)
_ALTITUDES: dict[str, tuple[int, float, float]] = {
    # Sudamérica — ligas con efectos severos
    "la paz":          (3640, -16.5, -68.1),   # Bolivia — El más extremo
    "cuzco":           (3399, -13.5, -71.9),   # Perú
    "cusco":           (3399, -13.5, -71.9),
    "quito":           (2850, -0.23, -78.5),   # Ecuador
    "bogota":          (2625,  4.71, -74.1),   # Colombia
    "bogotá":          (2625,  4.71, -74.1),
    "santa fe":        (2625,  4.71, -74.1),   # Santa Fe (Colombia) usa Bogotá
    "millonarios":     (2625,  4.71, -74.1),
    "deportivo cali":  (1018,  3.43, -76.5),   # Cali, efecto menor
    "medellin":        (1495,  6.25, -75.6),   # Medellín
    "medellín":        (1495,  6.25, -75.6),
    "mexico":          (2240, 19.43, -99.1),   # Ciudad de México
    "ciudad de mexico":(2240, 19.43, -99.1),
    "toluca":          (2667, 19.28, -99.7),   # Estadio Nemesio Diez
    "puebla":          (2160, 19.05, -98.2),
    "guadalajara":     (1566, 20.66,-103.3),   # Jalisco, efecto menor
    "lima":            ( 154,-12.07, -77.0),   # Lima (baja altitud)
    "arequipa":        (2335,-16.41, -71.5),   # Perú
    "juliaca":         (3825,-15.49, -70.1),   # Perú — muy alto
    "addis abeba":     (2355,  9.02,  38.7),   # Etiopía (si se añade)
    "johannesburg":    (1753,-26.20,  28.0),   # Sudáfrica
    "pretoria":        (1339,-25.74,  28.2),
    # Europa — generalmente baja altitud, pero hay excepciones
    "berna":           ( 549, 46.95,   7.4),   # Suiza
    "zurich":          ( 408, 47.37,   8.5),
    "innsbruck":       ( 574, 47.26,  11.4),
    "madrid":          ( 667, 40.42,  -3.7),   # Efecto menor
    "granada":         ( 738, 37.18,  -3.6),
}

# Umbral de altitud para aplicar ajuste
_UMBRAL_M = 1800
# Factor de reducción por cada 1000m sobre el umbral
_FACTOR_POR_1000M = 0.08   # -8% lambda visitante por cada 1000m extra sobre umbral
_FACTOR_LOCAL_BONUS = 0.03 # +3% lambda local si está muy en altura (adaptados)


def _altitud_ciudad(nombre: str) -> Optional[int]:
    """Busca altitud de una ciudad o estadio conocido."""
    norm = nombre.lower().strip()
    # Exacto
    if norm in _ALTITUDES:
        return _ALTITUDES[norm][0]
    # Parcial
    for k, (alt, lat, lon) in _ALTITUDES.items():
        if norm in k or k in norm:
            return alt
    return None


def obtener_factores_altitud(
    equipo_local: str,
    equipo_visitante: str,
    ciudad_estadio: Optional[str] = None,
) -> tuple[float, float]:
    """
    Retorna (factor_lambda_local, factor_lambda_visitante).

    El factor visitante se reduce en estadios de gran altitud.
    El factor local aumenta levemente (adaptación).
    Retorna (1.0, 1.0) si no hay datos o altitud normal.

    Args:
        equipo_local: Para búsqueda de ciudad si no se da ciudad_estadio.
        ciudad_estadio: Ciudad o nombre del estadio (más preciso).
    """
    busqueda = ciudad_estadio or equipo_local
    altitud = _altitud_ciudad(busqueda)

    if altitud is None or altitud < _UMBRAL_M:
        return 1.0, 1.0

    metros_extra = (altitud - _UMBRAL_M) / 1000.0
    factor_visitante = max(0.80, 1.0 - _FACTOR_POR_1000M * metros_extra)
    factor_local     = min(1.06, 1.0 + _FACTOR_LOCAL_BONUS * (metros_extra / 2))

    return round(factor_local, 4), round(factor_visitante, 4)
