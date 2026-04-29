# -*- coding: utf-8 -*-
"""
Modelo estimativo de xG — entrenado con xG REAL de Understat.

Cruza los CSVs de football-data.co.uk (features: HST, AST, HS, AS, HC, AC,
FTHG, FTAG) con los JSON de Understat (target: xG real por equipo por partido).

Cuando no hay JSON de Understat disponibles, usa un proxy mejorado basado
en la relación empírica tiros_a_puerta → goles como fallback de entrenamiento.

Para ligas sin xG real (ej: Liga 1 Perú), el modelo generaliza desde las
5 ligas europeas con datos reales.
"""
from __future__ import annotations

import csv
import json
import pickle
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
CRUDOS = ROOT / "datos" / "crudos"
MODEL_PATH = ROOT / "datos" / "xg_estimativo.pkl"

_CODIGOS_CON_XG = {"E0": "EPL", "SP1": "La_liga", "I1": "Serie_A",
                   "D1": "Bundesliga", "F1": "Ligue_1"}
_CODIGOS_TODOS = ["E0", "SP1", "I1", "D1", "F1", "P1", "B1", "N1"]



def _safe_float(value, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _proxy_xg_mejorado(fthg: float, ftag: float, hst: float, ast: float,
                       hs: float, as_: float, hc: float, ac: float) -> tuple[float, float]:
    """Proxy mejorado: usa goles reales como ancla + tiros como señal."""
    xg_l = 0.55 * fthg + 0.28 * hst + 0.03 * max(0, hs - hst) + 0.02 * hc
    xg_v = 0.55 * ftag + 0.28 * ast + 0.03 * max(0, as_ - ast) + 0.02 * ac
    return round(max(0.05, min(5.0, xg_l)), 4), round(max(0.05, min(5.0, xg_v)), 4)


def _cargar_understat_xg() -> dict[str, dict[str, float]]:
    """
    Carga xG real de Understat por (equipo, fecha) → xG.
    Retorna dict con clave "equipo_lower|YYYY-MM-DD" → xG float.
    """
    lookup: dict[str, float] = {}
    for codigo_csv, codigo_us in _CODIGOS_CON_XG.items():
        for anio in range(2018, 2026):
            ruta = CRUDOS / f"understat_{codigo_us}_{anio}.json"
            if not ruta.exists():
                continue
            try:
                datos = json.loads(ruta.read_text(encoding="utf-8"))
            except Exception:
                continue
            for equipo_nombre, info in datos.items():
                historial = info.get("history", [])
                for partido in historial:
                    fecha = str(partido.get("date", ""))[:10]
                    xg = _safe_float(partido.get("xG"))
                    es_local = partido.get("h_a") == "h"
                    key = f"{equipo_nombre.lower().strip()}|{fecha}|{'h' if es_local else 'a'}"
                    if xg > 0:
                        lookup[key] = xg
    return lookup


def _filas_csv(codigos: list[str] | None = None) -> list[dict]:
    codigos = codigos or _CODIGOS_TODOS
    filas: list[dict] = []
    for codigo in codigos:
        for ruta in sorted(CRUDOS.glob(f"{codigo}_*.csv")):
            try:
                with ruta.open(encoding="latin-1", newline="") as f:
                    for row in csv.DictReader(f):
                        row["_codigo"] = codigo
                        filas.append(row)
            except Exception:
                continue
    return filas


def _parsear_fecha(fecha_str: str) -> str:
    """Convierte fecha del CSV a YYYY-MM-DD."""
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d"):
        try:
            return datetime.strptime(fecha_str.strip(), fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def _normalizar_nombre(nombre: str) -> str:
    return nombre.lower().strip()


def _dataset_entrenamiento() -> tuple[list[list[float]], list[float], int, int]:
    """
    Construye dataset cruzando CSV features con xG real de Understat.
    Retorna (X, y, n_real, n_proxy):
      - n_real: muestras con xG real de Understat
      - n_proxy: muestras con proxy (fallback)
    """
    lookup_xg = _cargar_understat_xg()
    tiene_understat = len(lookup_xg) > 0
    X: list[list[float]] = []
    y: list[float] = []
    n_real = 0
    n_proxy = 0
    codigos = list(_CODIGOS_CON_XG.keys()) if tiene_understat else _CODIGOS_TODOS
    for row in _filas_csv(codigos):
        home = str(row.get("HomeTeam") or "").strip()
        away = str(row.get("AwayTeam") or "").strip()
        fecha_str = str(row.get("Date") or "").strip()
        if not (home and away and fecha_str):
            continue
        fecha = _parsear_fecha(fecha_str)
        if not fecha:
            continue
        hs = _safe_float(row.get("HS"))
        as_ = _safe_float(row.get("AS"))
        hst = _safe_float(row.get("HST"))
        ast = _safe_float(row.get("AST"))
        hc = _safe_float(row.get("HC"))
        ac = _safe_float(row.get("AC"))
        fthg = _safe_float(row.get("FTHG"))
        ftag = _safe_float(row.get("FTAG"))
        if hst == 0 and ast == 0 and hs == 0 and as_ == 0:
            continue

        features_home = [hst, hs, hc, fthg, ast, as_, ac, ftag]
        features_away = [ast, as_, ac, ftag, hst, hs, hc, fthg]
        if tiene_understat:
            key_h = f"{_normalizar_nombre(home)}|{fecha}|h"
            key_a = f"{_normalizar_nombre(away)}|{fecha}|a"
            xg_h = lookup_xg.get(key_h)
            xg_a = lookup_xg.get(key_a)
            if xg_h is not None:
                X.append(features_home)
                y.append(xg_h)
                n_real += 1
            if xg_a is not None:
                X.append(features_away)
                y.append(xg_a)
                n_real += 1
        else:
            xg_h_proxy, xg_a_proxy = _proxy_xg_mejorado(
                fthg, ftag, hst, ast, hs, as_, hc, ac)
            X.append(features_home)
            y.append(xg_h_proxy)
            X.append(features_away)
            y.append(xg_a_proxy)
            n_proxy += 2
    return X, y, n_real, n_proxy


def entrenar(min_muestras: int = 500) -> dict:
    try:
        import numpy as np
        from sklearn.ensemble import GradientBoostingRegressor
        from sklearn.metrics import mean_absolute_error, r2_score
        from sklearn.model_selection import train_test_split
    except Exception as exc:
        return {"error": f"dependencias no disponibles: {exc}"}
    X, y, n_real, n_proxy = _dataset_entrenamiento()
    if len(X) < min_muestras:
        return {"error": f"muestras insuficientes: {len(X)}"}
    X_np = np.array(X, dtype=float)
    y_np = np.array(y, dtype=float)
    X_train, X_test, y_train, y_test = train_test_split(
        X_np, y_np, test_size=0.20, random_state=42)
    modelo = GradientBoostingRegressor(
        n_estimators=200, max_depth=4, learning_rate=0.05,
        subsample=0.85, random_state=42)
    modelo.fit(X_train, y_train)
    pred = modelo.predict(X_test)
    r2 = float(r2_score(y_test, pred))
    mae = float(mean_absolute_error(y_test, pred))
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    MODEL_PATH.write_bytes(pickle.dumps({
        "modelo": modelo,
        "features": ["shots_on_target", "shots", "corners", "goals",
                      "opp_shots_on_target", "opp_shots", "opp_corners", "opp_goals"],
        "r2": r2, "mae": mae, "n_real": n_real, "n_proxy": n_proxy,
    }))
    _cargar_modelo.cache_clear()
    return {"n": len(X), "n_real": n_real, "n_proxy": n_proxy,
            "r2": round(r2, 4), "mae": round(mae, 4), "path": str(MODEL_PATH)}


@lru_cache(maxsize=1)
def _cargar_modelo() -> Optional[dict]:
    if not MODEL_PATH.exists():
        return None
    try:
        return pickle.loads(MODEL_PATH.read_bytes())
    except Exception:
        return None


def estimar_xg(hst: float, ast: float, hs: float, as_: float,
               hc: float, ac: float,
               fthg: float = 0.0, ftag: float = 0.0) -> tuple[float, float]:
    """Estima xG usando el modelo entrenado. Incluye goles como feature contextual."""
    payload = _cargar_modelo()
    if payload and payload.get("modelo"):
        try:
            modelo = payload["modelo"]
            pred = modelo.predict([
                [hst, hs, hc, fthg, ast, as_, ac, ftag],
                [ast, as_, ac, ftag, hst, hs, hc, fthg],
            ])
            return (round(max(0.05, min(5.0, float(pred[0]))), 4),
                    round(max(0.05, min(5.0, float(pred[1]))), 4))
        except Exception:
            pass
    xg_l = max(0.10, min(4.0, 0.23 * hst + 0.035 * max(0, hs - hst) + 0.025 * hc))
    xg_v = max(0.10, min(4.0, 0.23 * ast + 0.035 * max(0, as_ - ast) + 0.025 * ac))
    return round(xg_l, 4), round(xg_v, 4)


@lru_cache(maxsize=1)
def _stats_por_equipo() -> dict[str, list[dict]]:
    datos: dict[str, list[dict]] = {}
    for row in _filas_csv():
        home = str(row.get("HomeTeam") or "").strip()
        away = str(row.get("AwayTeam") or "").strip()
        if not home or not away:
            continue
        hst = _safe_float(row.get("HST"))
        ast = _safe_float(row.get("AST"))
        hs = _safe_float(row.get("HS"))
        as_ = _safe_float(row.get("AS"))
        hc = _safe_float(row.get("HC"))
        ac = _safe_float(row.get("AC"))
        fthg = _safe_float(row.get("FTHG"))
        ftag = _safe_float(row.get("FTAG"))
        xg_l, xg_v = estimar_xg(hst, ast, hs, as_, hc, ac, fthg, ftag)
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
    return {k: payload.get(k) for k in ("r2", "mae", "n_real", "n_proxy") if k in payload}


def invalidar_cache() -> None:
    _cargar_modelo.cache_clear()
    _stats_por_equipo.cache_clear()
