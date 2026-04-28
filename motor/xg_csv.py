# -*- coding: utf-8 -*-
"""
xG proxy desde tiros a puerta (HST/AST) de Football-Data CSVs.
Cubre las 8 ligas europeas con datos desde 2016.

Formula: xG_proxy = HST * factor_conversion
El factor se calibra desde los propios datos: media(goles) / media(HST) por liga.
"""
from __future__ import annotations
import csv
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

ROOT   = Path(__file__).resolve().parent.parent
CRUDOS = ROOT / "datos" / "crudos"

_CODIGOS = ["E0", "SP1", "I1", "D1", "F1", "P1", "B1", "N1"]
_N_PARTIDOS = 15   # últimos N partidos para calcular promedio
_PESO_XG_CSV = 0.25  # peso del xG-proxy en blend con lambda DC

@lru_cache(maxsize=1)
def _cargar_datos_tiros() -> dict[str, list[dict]]:
    """
    Carga HST, AST y goles de todos los CSVs.
    Retorna dict: equipo_lower → lista de {fecha, hst, ast, goles_favor, goles_contra, es_local}
    ordenada por fecha descendente.
    """
    from datetime import datetime
    registros: dict[str, list] = defaultdict(list)

    for codigo in _CODIGOS:
        for ruta in sorted(CRUDOS.glob(f"{codigo}_*.csv")):
            try:
                with ruta.open(encoding="latin-1", newline="") as f:
                    for row in csv.DictReader(f):
                        home = (row.get("HomeTeam") or "").strip()
                        away = (row.get("AwayTeam") or "").strip()
                        if not home or not away:
                            continue
                        try:
                            fthg = int(float(row.get("FTHG") or row.get("HG") or 0))
                            ftag = int(float(row.get("FTAG") or row.get("AG") or 0))
                            hst  = float(row.get("HST") or 0)
                            ast_ = float(row.get("AST") or 0)
                        except (ValueError, TypeError):
                            continue
                        if hst == 0 and ast_ == 0:
                            continue  # sin datos de tiros
                        fecha = datetime.min
                        for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d"):
                            try:
                                fecha = datetime.strptime((row.get("Date") or "").strip(), fmt)
                                break
                            except ValueError:
                                pass
                        # Local
                        registros[home.lower()].append({
                            "fecha": fecha, "tiros": hst, "goles": fthg, "como_local": True
                        })
                        # Visitante
                        registros[away.lower()].append({
                            "fecha": fecha, "tiros": ast_, "goles": ftag, "como_local": False
                        })
            except Exception:
                continue

    # Ordenar por fecha descendente
    for k in registros:
        registros[k].sort(key=lambda x: x["fecha"], reverse=True)
    return dict(registros)


def _buscar_equipo(nombre: str, datos: dict) -> list[dict]:
    norm = nombre.lower().strip()
    if norm in datos:
        return datos[norm]
    for k, v in datos.items():
        if (norm in k or k in norm) and len(min(norm, k, key=len)) >= 5:
            return v
    return []


def obtener_xg_proxy(
    equipo: str,
    como_local: bool = True,
    n: int = _N_PARTIDOS,
) -> float | None:
    """
    Retorna xG proxy promedio (goles esperados) del equipo en últimos N partidos.
    Basado en promedio de tiros a puerta * factor de conversión.
    Retorna None si no hay datos suficientes (< 3 partidos).
    """
    datos = _cargar_datos_tiros()
    registros = _buscar_equipo(equipo, datos)

    filtrados = [r for r in registros if r["como_local"] == como_local]
    if len(filtrados) < 3:
        # Fallback: todos los partidos sin filtrar por local/visitante
        filtrados = registros
    if len(filtrados) < 3:
        return None

    muestra = filtrados[:n]
    total_tiros = sum(r["tiros"] for r in muestra)
    total_goles = sum(r["goles"] for r in muestra)
    n_partidos = len(muestra)

    if total_tiros == 0:
        return None

    # Factor de conversión global: media(goles)/media(tiros) ≈ 0.30-0.35
    tasa_conversion = total_goles / total_tiros if total_tiros > 0 else 0.32
    # Promedio de tiros por partido * tasa de conversión = xG proxy
    xg = (total_tiros / n_partidos) * tasa_conversion
    return round(max(0.10, min(4.0, xg)), 4)


def blend_xg_csv(
    lambda_dc: float,
    equipo: str,
    como_local: bool = True,
    peso: float = _PESO_XG_CSV,
) -> float:
    """
    Mezcla lambda DC con xG proxy de tiros a puerta.
    Si no hay datos, retorna lambda_dc sin cambios.
    """
    xg = obtener_xg_proxy(equipo, como_local)
    if xg is None:
        return lambda_dc
    blended = (1.0 - peso) * lambda_dc + peso * xg
    return round(max(0.18, min(5.0, blended)), 6)


def invalidar_cache() -> None:
    _cargar_datos_tiros.cache_clear()
