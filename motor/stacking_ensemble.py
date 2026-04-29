# -*- coding: utf-8 -*-
"""
Stacking ensemble — meta-learner sobre predicciones de modelos base.

En vez de blend lineal (DC 70% + Poi 30% + XGB 25%), entrena un
LogisticRegression sobre las probabilidades de cada modelo como features.
Esto permite que el meta-learner aprenda pesos no-lineales y por contexto.
"""
from __future__ import annotations

import pickle
from functools import lru_cache
from pathlib import Path
from typing import Optional

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
STACKING_PATH = ROOT / "datos" / "stacking_meta.pkl"


@lru_cache(maxsize=1)
def _cargar_meta() -> Optional[dict]:
    if not STACKING_PATH.exists():
        return None
    try:
        return pickle.loads(STACKING_PATH.read_bytes())
    except Exception:
        return None


def blend_stacking(
    pl_dc: float, pe_dc: float, pv_dc: float,
    pl_poi: float, pe_poi: float, pv_poi: float,
    pl_xgb: float, pe_xgb: float, pv_xgb: float,
) -> tuple[float, float, float]:
    """
    Combina las predicciones de los 3 modelos base usando el meta-learner.
    Si no hay meta-learner entrenado, hace blend lineal como fallback.
    """
    meta = _cargar_meta()
    if meta and meta.get("modelo"):
        try:
            modelo = meta["modelo"]
            X = np.array([[pl_dc, pe_dc, pv_dc,
                           pl_poi, pe_poi, pv_poi,
                           pl_xgb, pe_xgb, pv_xgb]])
            probs = modelo.predict_proba(X)[0]
            return float(probs[0]), float(probs[1]), float(probs[2])
        except Exception:
            pass
    # Fallback: blend lineal original
    pl = 0.50 * pl_dc + 0.25 * pl_poi + 0.25 * pl_xgb
    pe = 0.50 * pe_dc + 0.25 * pe_poi + 0.25 * pe_xgb
    pv = 0.50 * pv_dc + 0.25 * pv_poi + 0.25 * pv_xgb
    t = pl + pe + pv
    return pl / t, pe / t, pv / t


def entrenar_meta(
    predicciones: list[dict],
    min_muestras: int = 500,
) -> dict:
    """
    Entrena el meta-learner sobre predicciones históricas.
    
    predicciones: lista de dicts con keys:
        pl_dc, pe_dc, pv_dc, pl_poi, pe_poi, pv_poi,
        pl_xgb, pe_xgb, pv_xgb, resultado (0=H, 1=D, 2=A)
    """
    if len(predicciones) < min_muestras:
        return {"error": f"Solo {len(predicciones)} muestras, necesito {min_muestras}"}
    
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import accuracy_score, log_loss
    from sklearn.model_selection import train_test_split
    
    X = np.array([[p["pl_dc"], p["pe_dc"], p["pv_dc"],
                   p["pl_poi"], p["pe_poi"], p["pv_poi"],
                   p["pl_xgb"], p["pe_xgb"], p["pv_xgb"]]
                  for p in predicciones])
    y = np.array([p["resultado"] for p in predicciones])
    
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42)
    
    modelo = LogisticRegression(
        multi_class="multinomial", solver="lbfgs",
        C=1.0, max_iter=1000, random_state=42)
    modelo.fit(X_train, y_train)
    
    y_pred = modelo.predict(X_test)
    y_proba = modelo.predict_proba(X_test)
    acc = accuracy_score(y_test, y_pred)
    ll = log_loss(y_test, y_proba)
    
    STACKING_PATH.parent.mkdir(parents=True, exist_ok=True)
    STACKING_PATH.write_bytes(pickle.dumps({
        "modelo": modelo, "accuracy": acc, "log_loss": ll}))
    _cargar_meta.cache_clear()
    return {"accuracy": round(acc, 4), "log_loss": round(ll, 4), "n": len(predicciones)}


def invalidar_cache() -> None:
    _cargar_meta.cache_clear()
