# -*- coding: utf-8 -*-
"""Modelo estimativo de xG desde tiros, tiros a puerta y corners."""
from __future__ import annotations

import csv
import pickle
from functools import lru_cache
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
CRUDOS = ROOT / "datos" / "crudos"
MODEL_PATH = ROOT / "datos" / "xg_estimativo.pkl"
_CODIGOS = ["E0", "SP1", "I1", "D1", "F1", "P1", "B1", "N1"]


def _safe_float(value, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _proxy_xg(hst: float, shots: float, corners: float) -> float:
    xg = 0.23 * hst + 0.035 * max(0.0, shots - hst) + 0.025 * corners
    return round(max(0.10, min(4.0, xg)), 4)


def _filas_csv() -> list[dict]:
    filas: list[dict] = []
    for codigo in _CODIGOS:
        for ruta in sorted(CRUDOS.glob(f"{codigo}_*.csv")):
            try:
                with ruta.open(encoding="latin-1", newline="") as f:
                    filas.extend(csv.DictReader(f))
            except Exception:
                continue
    return filas


def _dataset_entrenamiento() -> tuple[list[list[float]], list[float]]:
    X: list[list[float]] = []
    y: list[float] = []
    for row in _filas_csv():
        hs = _safe_float(row.get("HS"))
        as_ = _safe_float(row.get("AS"))
        hst = _safe_float(row.get("HST"))
        ast = _safe_float(row.get("AST"))
        hc = _safe_float(row.get("HC"))
        ac = _safe_float(row.get("AC"))
        if hst == 0 and ast == 0 and hs == 0 and as_ == 0:
            continue
        X.append([hst, ast, hs, as_, hc, ac])
        y.append(_proxy_xg(hst, hs, hc))
        X.append([ast, hst, as_, hs, ac, hc])
        y.append(_proxy_xg(ast, as_, ac))
    return X, y


def entrenar(min_muestras: int = 500) -> dict:
    try:
        import numpy as np
        from sklearn.ensemble import GradientBoostingRegressor
        from sklearn.metrics import mean_absolute_error, r2_score
        from sklearn.model_selection import train_test_split
    except Exception as exc:
        return {"error": f"dependencias sklearn/numpy no disponibles: {exc}"}

    X, y = _dataset_entrenamiento()
    if len(X) < min_muestras:
        return {"error": f"muestras insuficientes para xG estimativo: {len(X)}"}

    X_np = np.array(X, dtype=float)
    y_np = np.array(y, dtype=float)
    X_train, X_test, y_train, y_test = train_test_split(
        X_np, y_np, test_size=0.20, random_state=42
    )
    modelo = GradientBoostingRegressor(
        n_estimators=120,
        max_depth=3,
        learning_rate=0.05,
        subsample=0.85,
        random_state=42,
    )
    modelo.fit(X_train, y_train)
    pred = modelo.predict(X_test)
    r2 = float(r2_score(y_test, pred))
    mae = float(mean_absolute_error(y_test, pred))

    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    MODEL_PATH.write_bytes(pickle.dumps({
        "modelo": modelo,
        "features": ["HST", "AST", "HS", "AS", "HC", "AC"],
        "r2": r2,
        "mae": mae,
    }))
    _cargar_modelo.cache_clear()
    return {"n": len(X), "r2": round(r2, 4), "mae": round(mae, 4), "path": str(MODEL_PATH)}


@lru_cache(maxsize=1)
def _cargar_modelo() -> Optional[dict]:
    if not MODEL_PATH.exists():
        return None
    try:
        return pickle.loads(MODEL_PATH.read_bytes())
    except Exception:
        return None


def estimar_xg(hst: float, ast: float, hs: float, as_: float, hc: float, ac: float) -> tuple[float, float]:
    payload = _cargar_modelo()
    if payload and payload.get("modelo"):
        try:
            modelo = payload["modelo"]
            pred = modelo.predict([
                [hst, ast, hs, as_, hc, ac],
                [ast, hst, as_, hs, ac, hc],
            ])
            return round(max(0.10, min(4.0, float(pred[0]))), 4), round(max(0.10, min(4.0, float(pred[1]))), 4)
        except Exception:
            pass
    return _proxy_xg(hst, hs, hc), _proxy_xg(ast, as_, ac)


@lru_cache(maxsize=1)
def _stats_por_equipo() -> dict[str, list[dict]]:
    datos: dict[str, list[dict]] = {}
    for row in _filas_csv():
        home = str(row.get("HomeTeam") or "").strip()
        away = str(row.get("AwayTeam") or "").strip()
        if not home or not away:
            continue
        hs = _safe_float(row.get("HS"))
        as_ = _safe_float(row.get("AS"))
        hst = _safe_float(row.get("HST"))
        ast = _safe_float(row.get("AST"))
        hc = _safe_float(row.get("HC"))
        ac = _safe_float(row.get("AC"))
        xg_l, xg_v = _proxy_xg(hst, hs, hc), _proxy_xg(ast, as_, ac)
        datos.setdefault(home.lower(), []).append({"como_local": True, "xg": xg_l})
        datos.setdefault(away.lower(), []).append({"como_local": False, "xg": xg_v})
    return datos


def estimar_equipo(equipo: str, como_local: bool = True, n: int = 10) -> Optional[float]:
    norm = equipo.lower().strip()
    datos = _stats_por_equipo()
    registros = datos.get(norm)
    if registros is None:
        for nombre, items in datos.items():
            if (norm in nombre or nombre in norm) and len(min(norm, nombre, key=len)) >= 5:
                registros = items
                break
    if not registros:
        return None
    filtrados = [r for r in registros if r["como_local"] is como_local]
    if len(filtrados) < 3:
        filtrados = registros
    if len(filtrados) < 3:
        return None
    muestra = filtrados[-n:]
    return round(sum(r["xg"] for r in muestra) / len(muestra), 4)


def metricas_guardadas() -> dict:
    payload = _cargar_modelo() or {}
    return {k: payload.get(k) for k in ("r2", "mae") if k in payload}


def invalidar_cache() -> None:
    _cargar_modelo.cache_clear()
    _stats_por_equipo.cache_clear()
