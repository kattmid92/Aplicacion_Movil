# -*- coding: utf-8 -*-
"""
Estimador de xG real desde datos de Understat.

Lee los JSON descargados por scrapers/understat.py y calcula
la tasa de xG reciente por equipo para los últimos N partidos.
Usada en predictor_avanzado.py para refinar lambda_local y lambda_visitante.
"""
from __future__ import annotations
import json
from functools import lru_cache
from pathlib import Path
from typing import Optional

ROOT   = Path(__file__).resolve().parent.parent
CRUDOS = ROOT / "datos" / "crudos"

# Peso del xG de Understat en el blend con lambda DC
# lambda_final = (1 - PESO_XG) * lambda_dc + PESO_XG * xg_rate
_PESO_XG = 0.30

# Máximo de temporadas a mirar (las más recientes primero)
_MAX_TEMPORADAS = 3

# Mapeo liga → código Understat
_LIGA_A_UNDERSTAT: dict[str, str] = {
    "Premier League (Inglaterra)": "EPL",
    "La Liga (España)":            "La_liga",
    "Bundesliga (Alemania)":       "Bundesliga",
    "Serie A (Italia)":            "Serie_A",
    "Ligue 1 (Francia)":           "Ligue_1",
}

# Ligas cubiertas por FBref (las que Understat no tiene)
_LIGAS_FBREF: set[str] = {
    "Championship (Inglaterra)",
    "Eredivisie (Paises Bajos)",
    "Primeira Liga (Portugal)",
    "Premiership (Escocia)",
    "Super Lig (Turquia)",
    "Super League (Grecia)",
    "Liga MX (Mexico)",
    "Brasileirao (Brasil)",
    "MLS (Estados Unidos)",
}


@lru_cache(maxsize=8)
def _cargar_understat(liga_code: str, temporada: str) -> dict:
    ruta = CRUDOS / f"understat_{liga_code}_{temporada}.json"
    if not ruta.exists():
        return {}
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _buscar_equipo_en_understat(equipo: str, datos: dict) -> Optional[dict]:
    """Busca el equipo en el dict de Understat con matching flexible."""
    norm = equipo.lower().strip()
    for nombre, info in datos.items():
        if nombre.lower().strip() == norm:
            return info
        if norm in nombre.lower() or nombre.lower() in norm:
            if len(min(norm, nombre.lower(), key=len)) >= 5:
                return info
    return None


def obtener_xg_equipo(
    equipo: str,
    liga: str,
    como_local: bool = True,
    n_partidos: int = 10,
) -> Optional[float]:
    """
    Retorna xG promedio por partido del equipo en sus últimos n_partidos.

    Args:
        equipo: Nombre del equipo.
        liga: Nombre completo de la liga.
        como_local: Si True, promedia xG en casa; si False, fuera.
        n_partidos: Cuántos partidos recientes considerar.

    Returns:
        xG promedio por partido, o None si no hay datos.
    """
    codigo = _LIGA_A_UNDERSTAT.get(liga)
    if not codigo:
        return None

    # Temporadas más recientes primero
    temporadas = [str(y) for y in range(2024, 2017, -1)]
    xg_values: list[float] = []

    for temp in temporadas[:_MAX_TEMPORADAS]:
        if len(xg_values) >= n_partidos:
            break
        datos = _cargar_understat(codigo, temp)
        if not datos:
            continue
        info = _buscar_equipo_en_understat(equipo, datos)
        if not info:
            continue

        # Understat structure: info["history"] es lista de partidos
        historial = info.get("history", [])
        if not historial:
            continue

        # Ordenar por fecha descendente
        historial_sorted = sorted(
            historial,
            key=lambda x: x.get("date", ""),
            reverse=True,
        )

        # Filtrar por h/a y extraer xG
        for partido in historial_sorted:
            if len(xg_values) >= n_partidos:
                break
            es_local = partido.get("h_a", "") == "h"
            if como_local and not es_local:
                continue
            if not como_local and es_local:
                continue
            try:
                xg = float(partido.get("xG", 0))
                xg_values.append(xg)
            except (TypeError, ValueError):
                pass

    if not xg_values:
        return None
    return sum(xg_values) / len(xg_values)


def blend_xg_lambda(
    lambda_dc: float,
    equipo: str,
    liga: str,
    como_local: bool = True,
    peso_xg: float = _PESO_XG,
) -> float:
    """
    Mezcla el lambda DC con la tasa de xG real.
    Fuente 1: Understat (top 5 europeas, 30%)
    Fuente 2: FBref fallback (Championship, Eredivisie, Primeira Liga, etc.)
    Si no hay datos xG en ninguna fuente, retorna lambda_dc sin cambios.
    """
    # Intentar Understat primero
    xg = obtener_xg_equipo(equipo, liga, como_local)
    # Si Understat no tiene datos, intentar FBref
    if xg is None or xg <= 0:
        xg = _obtener_xg_fbref(equipo, liga, como_local)
    if xg is None or xg <= 0:
        try:
            from motor.xg_estimativo import estimar_equipo
            xg = estimar_equipo(equipo, como_local=como_local)
        except Exception:
            xg = None
    if xg is None or xg <= 0:
        return lambda_dc
    blended = (1.0 - peso_xg) * lambda_dc + peso_xg * xg
    return round(max(0.18, min(5.0, blended)), 6)


@lru_cache(maxsize=16)
def _cargar_fbref(liga: str, temporada: str) -> list:
    """Carga registros FBref de una liga/temporada. Formato: [{date, home, away, xg_home, xg_away}]."""
    liga_code = liga.lower().replace(" ", "_").replace("(", "").replace(")", "").strip("_")
    # Quitar dobles guiones bajos
    import re as _re
    liga_code = _re.sub(r"_+", "_", liga_code)
    ruta = CRUDOS / f"fbref_{liga_code}_{temporada}.json"
    if not ruta.exists():
        return []
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except Exception:
        return []


def _obtener_xg_fbref(
    equipo: str,
    liga: str,
    como_local: bool = True,
    n_partidos: int = 10,
) -> Optional[float]:
    """
    xG promedio de FBref para ligas no cubiertas por Understat.
    Busca en temporadas 2024-2023-2022-2021 (más reciente primero).
    """
    if liga not in _LIGAS_FBREF:
        return None

    norm = equipo.lower().strip()
    xg_values: list[float] = []

    for anio in range(2024, 2019, -1):
        if len(xg_values) >= n_partidos:
            break
        temp_str = f"{anio}-{anio+1}"
        registros = _cargar_fbref(liga, temp_str)
        if not registros:
            continue

        # Ordenar más reciente primero
        try:
            registros = sorted(registros, key=lambda r: r.get("date", ""), reverse=True)
        except Exception:
            pass

        for rec in registros:
            if len(xg_values) >= n_partidos:
                break
            campo_equipo = "home" if como_local else "away"
            campo_xg     = "xg_home" if como_local else "xg_away"
            nombre_rec = str(rec.get(campo_equipo, "")).lower().strip()
            # Matching flexible
            if nombre_rec == norm:
                pass
            elif norm in nombre_rec or nombre_rec in norm:
                if len(min(norm, nombre_rec, key=len)) < 4:
                    continue
            else:
                continue
            xg = rec.get(campo_xg)
            if xg is not None:
                try:
                    xg_values.append(float(xg))
                except (TypeError, ValueError):
                    pass

    if not xg_values:
        return None
    return sum(xg_values) / len(xg_values)


def invalidar_cache() -> None:
    _cargar_understat.cache_clear()
    _cargar_fbref.cache_clear()
    try:
        from motor.xg_estimativo import invalidar_cache as _invalidar_estimativo
        _invalidar_estimativo()
    except Exception:
        pass


class EstimadorXG:
    """Interfaz orientada a objeto para mantener compatibilidad con el motor."""

    def obtener_equipo(
        self,
        equipo: str,
        liga: str,
        como_local: bool = True,
        n_partidos: int = 10,
    ) -> Optional[float]:
        return obtener_xg_equipo(equipo, liga, como_local, n_partidos)

    def mezclar_lambda(
        self,
        lambda_dc: float,
        equipo: str,
        liga: str,
        como_local: bool = True,
        peso_xg: float = _PESO_XG,
    ) -> float:
        return blend_xg_lambda(lambda_dc, equipo, liga, como_local, peso_xg)

    def invalidar_cache(self) -> None:
        invalidar_cache()
