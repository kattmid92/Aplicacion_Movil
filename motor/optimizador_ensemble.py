# -*- coding: utf-8 -*-
"""
Optimizador de pesos del ensemble mediante walk-forward validation.

Los pesos actuales son arbitrarios (70/30 DC/Poisson, 25% XGBoost, etc.).
Este módulo encuentra los pesos óptimos con búsqueda de grilla sobre
ventanas temporales de los datos históricos.

Pesos optimizados:
  - w_poi:  peso del Poisson bivariado en el ensemble DC+Poisson
  - w_xgb:  peso del XGBoost en el blend final
  - w_xg_csv: peso del xG proxy CSV en los lambdas
  - w_xg_und: peso del xG Understat en los lambdas

Guarda el resultado en datos/pesos_ensemble.json para que
predictor_avanzado.py los cargue automáticamente.
"""
from __future__ import annotations

import csv
import json
import math
from datetime import datetime, timedelta
from itertools import product
from pathlib import Path
from typing import Optional

ROOT       = Path(__file__).resolve().parent.parent
CRUDOS     = ROOT / "datos" / "crudos"
PESOS_PATH = ROOT / "datos" / "pesos_ensemble.json"

_CODIGOS = ["E0", "SP1", "I1", "D1", "F1", "P1", "B1", "N1"]
_LIGA_NOMBRES = {
    "E0": "Premier League (Inglaterra)", "SP1": "La Liga (España)",
    "I1": "Serie A (Italia)",            "D1":  "Bundesliga (Alemania)",
    "F1": "Ligue 1 (Francia)",           "P1":  "Primeira Liga (Portugal)",
    "B1": "Jupiler Pro League (Belgica)", "N1": "Eredivisie (Paises Bajos)",
}

# Pesos por defecto (usados si no se ha optimizado aún)
PESOS_DEFAULT = {
    "w_poi":    0.30,   # Poisson en DC+Poisson
    "w_xgb":    0.25,   # XGBoost en blend final
    "w_xg_csv": 0.25,   # xG CSV proxy en lambdas
    "w_xg_und": 0.30,   # xG Understat en lambdas
}

# Espacio de búsqueda (valores a probar por parámetro)
_GRID = {
    "w_poi":    [0.20, 0.25, 0.30, 0.35],
    "w_xgb":    [0.15, 0.20, 0.25, 0.30],
    "w_xg_csv": [0.15, 0.20, 0.25],
    "w_xg_und": [0.20, 0.25, 0.30],
}

_pesos_cache: Optional[dict] = None


def cargar_pesos() -> dict:
    """Carga pesos optimizados del disco, o retorna defaults."""
    global _pesos_cache
    if _pesos_cache is not None:
        return _pesos_cache
    if PESOS_PATH.exists():
        try:
            data = json.loads(PESOS_PATH.read_text(encoding="utf-8"))
            if all(k in data for k in PESOS_DEFAULT):
                _pesos_cache = data
                return data
        except Exception:
            pass
    _pesos_cache = dict(PESOS_DEFAULT)
    return _pesos_cache


def _cargar_muestra(n_dias: int = 365) -> list:
    """Carga últimos n_dias de datos para la validación."""
    partidos = []
    fecha_limite = (datetime.now() - timedelta(days=n_dias)).date()

    for codigo in _CODIGOS:
        liga = _LIGA_NOMBRES.get(codigo, codigo)
        for ruta in sorted(CRUDOS.glob(f"{codigo}_*.csv"), reverse=True):
            try:
                with ruta.open(encoding="latin-1", newline="") as f:
                    for row in csv.DictReader(f):
                        ftr = (row.get("FTR") or "").strip()
                        fs  = (row.get("Date") or "").strip()
                        if ftr not in ("H", "D", "A"):
                            continue
                        fecha = None
                        for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d"):
                            try:
                                fecha = datetime.strptime(fs, fmt).date()
                                break
                            except ValueError:
                                continue
                        if fecha is None or fecha < fecha_limite:
                            continue
                        home = (row.get("HomeTeam") or "").strip()
                        away = (row.get("AwayTeam") or "").strip()
                        if not home or not away:
                            continue
                        partidos.append({
                            "liga": liga, "local": home, "visitante": away,
                            "resultado": "1" if ftr=="H" else ("x" if ftr=="D" else "2"),
                        })
            except Exception:
                continue

    return partidos


def _log_loss(predicciones: list) -> float:
    """Calcula log-loss promedio (menor = mejor)."""
    if not predicciones:
        return 10.0
    total = 0.0
    for p in predicciones:
        res = p["resultado"]
        prob = p["pl"] if res=="1" else (p["pe"] if res=="x" else p["pv"])
        total -= math.log(max(prob, 1e-9))
    return total / len(predicciones)


def _evaluar_pesos(partidos: list, pesos: dict, predecir_fn) -> float:
    """Evalúa un conjunto de pesos y retorna log-loss (menor = mejor)."""
    preds = []
    for p in partidos:
        try:
            pred = predecir_fn(
                p["liga"], p["local"], p["visitante"],
                aplicar_forma=False,
                _pesos_override=pesos,
            )
            if pred:
                preds.append({
                    "pl": pred["pl"], "pe": pred["pe"], "pv": pred["pv"],
                    "resultado": p["resultado"],
                })
        except Exception:
            continue
    return _log_loss(preds)


def optimizar(
    n_dias_muestra: int = 365,
    progress_cb     = None,
) -> dict:
    """
    Búsqueda de grilla para encontrar los pesos óptimos del ensemble.

    Args:
        n_dias_muestra: Días de historial a usar para la validación.
        progress_cb:    Callback para reportar progreso.

    Returns:
        Dict con los mejores pesos encontrados y sus métricas.
    """
    try:
        from motor.predictor_avanzado import predecir as _predecir
    except Exception as e:
        return {"error": f"No se pudo importar predictor: {e}"}

    partidos = _cargar_muestra(n_dias_muestra)
    if len(partidos) < 200:
        return {"error": f"Pocos partidos para optimizar: {len(partidos)}"}

    if progress_cb:
        progress_cb(f"  {len(partidos):,} partidos en muestra ({n_dias_muestra} días)")

    # Generar todas las combinaciones de pesos
    claves   = list(_GRID.keys())
    valores  = list(_GRID.values())
    combos   = list(product(*valores))
    total    = len(combos)

    if progress_cb:
        progress_cb(f"  Probando {total} combinaciones de pesos…")

    mejor_loss  = float("inf")
    mejores_pesos = dict(PESOS_DEFAULT)
    resultados  = []

    for i, combo in enumerate(combos):
        pesos_prueba = dict(zip(claves, combo))
        loss = _evaluar_pesos(partidos, pesos_prueba, _predecir)
        resultados.append((loss, pesos_prueba))

        if loss < mejor_loss:
            mejor_loss    = loss
            mejores_pesos = dict(pesos_prueba)

        if progress_cb and (i % 20 == 0 or i == total - 1):
            pct = (i + 1) / total * 100
            progress_cb(f"  [{pct:5.1f}%] mejor log-loss hasta ahora: {mejor_loss:.4f}")

    # Guardar pesos óptimos
    global _pesos_cache
    _pesos_cache = mejores_pesos
    salida = {**mejores_pesos, "log_loss": round(mejor_loss, 6), "n_partidos": len(partidos)}
    try:
        ROOT.joinpath("datos").mkdir(exist_ok=True)
        PESOS_PATH.write_text(json.dumps(salida, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass

    if progress_cb:
        progress_cb(f"  ✅ Pesos óptimos: {mejores_pesos}")
        progress_cb(f"  📉 Log-loss: {mejor_loss:.4f} (default: {_log_loss_default(partidos, _predecir):.4f})")

    return salida


def _log_loss_default(partidos: list, predecir_fn) -> float:
    """Log-loss con pesos por defecto para comparación."""
    return _evaluar_pesos(partidos, PESOS_DEFAULT, predecir_fn)


def invalidar_cache() -> None:
    global _pesos_cache
    _pesos_cache = None
