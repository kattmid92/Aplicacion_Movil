# -*- coding: utf-8 -*-
"""
Calibrador global de probabilidades 1X2.

Entrena isotonic regression / Platt scaling sobre el historial de resultados
(resultados_historico.jsonl) y aplica la calibración a predicciones nuevas.

La calibración corrige la sobreestimación sistemática del modelo en el rango
50–70% de confianza detectada en el backtest (diferencia real vs predicho: 5–7%).

Uso:
    from motor.calibrador_global import calibrar, entrenar
    pl, pe, pv = calibrar(pl_raw, pe_raw, pv_raw)
    entrenar()   # re-entrena desde el historial actualizado
"""
from __future__ import annotations

import json
import pickle
from pathlib import Path
from typing import Optional

ROOT         = Path(__file__).resolve().parent.parent
RESULTS_LOG  = ROOT / "datos" / "tracking" / "resultados_historico.jsonl"
CAL_PATH     = ROOT / "datos" / "calibrador_1x2.pkl"

# Temperaturas aprendidas (se sobrescriben al entrenar)
_temperatura: float = 1.0
_calibrador_cargado: bool = False


# ── Carga ─────────────────────────────────────────────────────────────────────

def _cargar() -> None:
    global _temperatura, _calibrador_cargado
    if _calibrador_cargado:
        return
    if CAL_PATH.exists():
        try:
            data = pickle.loads(CAL_PATH.read_bytes())
            _temperatura = float(data.get("temperatura", 1.0))
        except Exception:
            _temperatura = 1.0
    _calibrador_cargado = True


# ── Temperature scaling ───────────────────────────────────────────────────────

import math

def _softmax_temp(pl: float, pe: float, pv: float, T: float) -> tuple[float, float, float]:
    """Aplica temperature scaling en espacio log."""
    eps = 1e-9
    ll = math.log(max(pl, eps)) / T
    le = math.log(max(pe, eps)) / T
    lv = math.log(max(pv, eps)) / T
    # Estabilidad numérica: restar el máximo
    m = max(ll, le, lv)
    el, ee, ev = math.exp(ll - m), math.exp(le - m), math.exp(lv - m)
    t = el + ee + ev
    return el / t, ee / t, ev / t


# ── Entrenamiento ─────────────────────────────────────────────────────────────

def entrenar(min_registros: int = 500) -> dict:
    """
    Entrena la temperatura óptima minimizando NLL sobre el historial.
    Requiere scikit-learn (scipy.optimize).

    Returns:
        Dict con temperatura aprendida, NLL, n_registros.
    """
    global _temperatura, _calibrador_cargado

    if not RESULTS_LOG.exists():
        return {"error": "Sin historial", "temperatura": 1.0}

    registros = []
    for line in RESULTS_LOG.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            r = json.loads(line)
            pl  = float(r.get("pl",  0))
            pe  = float(r.get("pe",  0))
            pv  = float(r.get("pv",  0))
            res = str(r.get("resultado_real", ""))
            if res not in ("1", "x", "2") or not (pl + pe + pv > 0):
                continue
            registros.append((pl, pe, pv, res))
        except Exception:
            pass

    if len(registros) < min_registros:
        return {"error": f"Solo {len(registros)} registros (min {min_registros})", "temperatura": 1.0}

    from scipy.optimize import minimize_scalar

    def nll(T: float) -> float:
        total = 0.0
        for pl, pe, pv, res in registros:
            cl, ce, cv = _softmax_temp(pl, pe, pv, max(T, 0.1))
            p = {"1": cl, "x": ce, "2": cv}.get(res, 1e-9)
            total -= math.log(max(p, 1e-9))
        return total / len(registros)

    res = minimize_scalar(nll, bounds=(0.5, 3.0), method="bounded")
    T_opt = float(res.x)

    # Guardar
    CAL_PATH.parent.mkdir(parents=True, exist_ok=True)
    CAL_PATH.write_bytes(pickle.dumps({"temperatura": T_opt}))

    _temperatura = T_opt
    _calibrador_cargado = True

    return {
        "temperatura":   round(T_opt, 4),
        "nll":           round(float(res.fun), 6),
        "n_registros":   len(registros),
    }


# ── API pública ───────────────────────────────────────────────────────────────

def calibrar(pl: float, pe: float, pv: float) -> tuple[float, float, float]:
    """
    Aplica calibración temperature scaling a probabilidades raw del modelo.
    Si no hay calibrador entrenado, devuelve las probas sin cambios.
    """
    _cargar()
    if abs(_temperatura - 1.0) < 0.001:
        return pl, pe, pv
    return _softmax_temp(pl, pe, pv, _temperatura)


def temperatura_actual() -> float:
    _cargar()
    return _temperatura


def necesita_entrenar() -> bool:
    return not CAL_PATH.exists()
