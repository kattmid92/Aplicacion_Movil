# -*- coding: utf-8 -*-
"""
Modelo condicional Half-Time → Full-Time.

Entrena P(FT_resultado | HT_resultado, diferencia_de_goles_HT)
desde los CSVs históricos de Football-Data.

En partidos en vivo al descanso, esto da probabilidades mucho más
precisas que el modelo Poisson estático:

  P(FT=local | HT=local, HT=1-0) = 0.78  (muy distinto del 55% previo)
  P(FT=local | HT=empate, HT=0-0) = 0.41
  P(FT=local | HT=visitante, HT=0-1) = 0.14

Se usa en inplay.py cuando estado_detalle == "Half Time".
"""
from __future__ import annotations

import csv
import json
import pickle
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Optional

ROOT      = Path(__file__).resolve().parent.parent
CRUDOS    = ROOT / "datos" / "crudos"
MODEL_PATH = ROOT / "datos" / "modelo_ht.pkl"

_CODIGOS = ["E0", "SP1", "I1", "D1", "F1", "P1", "B1", "N1"]
_MIN_MUESTRAS = 30   # mínimo por celda para ser confiable


@lru_cache(maxsize=1)
def _cargar_tabla() -> dict:
    """
    Carga tabla de transición HT → FT desde disco.
    Si no existe, la entrena en el momento.
    """
    if MODEL_PATH.exists():
        try:
            return pickle.loads(MODEL_PATH.read_bytes())
        except Exception:
            pass
    return entrenar()


def _clave_ht(htr: str, diff_ht: int) -> str:
    """
    Clave de la tabla: combinación de resultado HT y diferencia de goles.
    diff_ht = goles_local_ht - goles_visitante_ht, clamp en [-2, 2]
    """
    diff = max(-2, min(2, diff_ht))
    return f"{htr}_{diff:+d}"


def entrenar() -> dict:
    """
    Construye la tabla de transición HT → FT desde CSVs históricos.
    Guarda en datos/modelo_ht.pkl y retorna la tabla.
    """
    # tabla[clave] = {"H": n, "D": n, "A": n, "total": n}
    tabla: dict[str, dict] = defaultdict(lambda: {"H": 0, "D": 0, "A": 0, "total": 0})

    for codigo in _CODIGOS:
        for ruta in sorted(CRUDOS.glob(f"{codigo}_*.csv")):
            try:
                with ruta.open(encoding="latin-1", newline="") as f:
                    for row in csv.DictReader(f):
                        htr = (row.get("HTR") or "").strip()
                        ftr = (row.get("FTR") or "").strip()
                        if htr not in ("H", "D", "A") or ftr not in ("H", "D", "A"):
                            continue
                        try:
                            hthg = int(float(row.get("HTHG") or 0))
                            htag = int(float(row.get("HTAG") or 0))
                        except (ValueError, TypeError):
                            continue
                        clave = _clave_ht(htr, hthg - htag)
                        tabla[clave][ftr]   += 1
                        tabla[clave]["total"] += 1
            except Exception:
                continue

    # Convertir a probabilidades
    probs: dict[str, dict] = {}
    for clave, conteos in tabla.items():
        n = conteos["total"]
        if n < _MIN_MUESTRAS:
            continue
        probs[clave] = {
            "pl": round(conteos["H"] / n, 4),
            "pe": round(conteos["D"] / n, 4),
            "pv": round(conteos["A"] / n, 4),
            "n":  n,
        }

    # Guardar
    try:
        ROOT.joinpath("datos").mkdir(exist_ok=True)
        MODEL_PATH.write_bytes(pickle.dumps(probs))
    except Exception:
        pass

    return probs


def predecir_desde_ht(
    htr:            str,
    goles_local_ht: int,
    goles_visit_ht: int,
    lambda_local:   float = 1.5,
    lambda_visit:   float = 1.2,
    peso_tabla:     float = 0.70,
) -> Optional[dict]:
    """
    Predice resultado FT dado el estado al descanso.

    Args:
        htr:            Resultado HT: "H", "D" o "A".
        goles_local_ht: Goles local al descanso.
        goles_visit_ht: Goles visitante al descanso.
        lambda_local:   Lambda original del partido completo.
        lambda_visit:   Lambda original del visitante.
        peso_tabla:     Peso de la tabla histórica vs inplay Poisson (default 70%).

    Returns:
        Dict con pl, pe, pv calibrados con contexto de HT, o None si sin datos.
    """
    if htr not in ("H", "D", "A"):
        return None

    tabla = _cargar_tabla()
    diff  = goles_local_ht - goles_visit_ht
    clave = _clave_ht(htr, diff)

    # Buscar en tabla con fallback a diff menos específico
    info = tabla.get(clave)
    if info is None:
        # Fallback: misma clave sin considerar diff exacto
        clave_base = f"{htr}_+0" if diff >= 0 else f"{htr}_-1"
        info = tabla.get(clave_base)

    if info is None:
        return None

    pl_tabla = info["pl"]
    pe_tabla = info["pe"]
    pv_tabla = info["pv"]

    # Blend con Poisson inplay (segunda parte)
    try:
        from motor.inplay import predecir_inplay
        ip = predecir_inplay(
            goles_local_ht, goles_visit_ht, 45,
            lambda_local, lambda_visit, "Half Time",
        )
        if ip:
            pl_ip = ip["pl"]
            pe_ip = ip["pe"]
            pv_ip = ip["pv"]
            w = peso_tabla
            pl = w * pl_tabla + (1-w) * pl_ip
            pe = w * pe_tabla + (1-w) * pe_ip
            pv = w * pv_tabla + (1-w) * pv_ip
            t  = pl + pe + pv
            if t > 0:
                pl, pe, pv = pl/t, pe/t, pv/t
        else:
            pl, pe, pv = pl_tabla, pe_tabla, pv_tabla
    except Exception:
        pl, pe, pv = pl_tabla, pe_tabla, pv_tabla

    return {
        "pl":    round(pl, 6),
        "pe":    round(pe, 6),
        "pv":    round(pv, 6),
        "n_ht":  info["n"],
        "clave": clave,
        "fuente": "modelo_ht",
    }


def invalidar_cache() -> None:
    _cargar_tabla.cache_clear()
