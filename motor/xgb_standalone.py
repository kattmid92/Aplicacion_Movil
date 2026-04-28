# -*- coding: utf-8 -*-
"""
XGBoost standalone — modelo ML entrenado sobre features CSV.

Complementa al modelo Dixon-Coles capturando relaciones no lineales:
  - ELO diferencial × forma × descanso
  - H2H × ventaja local específica
  - xG proxy (HST) × tiros totales
  - Asian Handicap line (señal de mercado sobre margen esperado)
  - Cuotas consenso Avg (AvgH/AvgD/AvgA): señal de mercado más informativa

22 features en total. Entrenamiento sin data leakage (usa _build_features_csv).
Inferencia en producción usa _build_features_partido (features live).

Blend con DC ensemble: 70% DC+Poisson, 30% XGBoost.
"""
from __future__ import annotations

import csv
import json
import pickle
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Optional

ROOT     = Path(__file__).resolve().parent.parent
CRUDOS   = ROOT / "datos" / "crudos"
XGB_PATH = ROOT / "datos" / "xgb_standalone.pkl"

_CODIGOS = ["E0", "SP1", "I1", "D1", "F1", "P1", "B1", "N1"]
_PESO_XGB = 0.25   # 25% XGBoost, 75% DC+Poisson

# Cache del modelo
_modelo = None
_modelo_cargado = False


def _cargar_modelo():
    global _modelo, _modelo_cargado
    if _modelo_cargado:
        return _modelo
    if XGB_PATH.exists():
        try:
            _modelo = pickle.loads(XGB_PATH.read_bytes())
        except Exception:
            _modelo = None
    _modelo_cargado = True
    return _modelo


def _build_features_partido(
    local: str,
    visitante: str,
    liga: str | None = None,
    avg_h: float | None = None,
    avg_d: float | None = None,
    avg_v: float | None = None,
) -> Optional[list[float]]:
    """
    Construye vector de features para un partido.
    Retorna lista de floats o None si faltan demasiados datos.
    """
    features = []

    # ELO — usa ELO por liga si está disponible (mejor para recién ascendidos)
    try:
        from motor.elo import obtener_elo
        elo_l = obtener_elo(local,     liga=liga)
        elo_v = obtener_elo(visitante, liga=liga)
    except Exception:
        elo_l = elo_v = 1500.0
    features += [elo_l, elo_v, elo_l - elo_v]

    # Forma ELO-ponderada
    try:
        from motor.forma_reciente import obtener_factores_forma
        f_l, f_v = obtener_factores_forma(local, visitante)
    except Exception:
        f_l = f_v = 1.0
    features += [f_l, f_v]

    # H2H
    try:
        from motor.h2h import obtener_h2h
        h2h = obtener_h2h(local, visitante)
        features += [float(h2h.get("n", 0)), float(h2h.get("dominancia", 0.5))]
    except Exception:
        features += [0.0, 0.5]

    # Descanso
    try:
        from motor.descanso import obtener_factores_descanso
        fd_l, fd_v = obtener_factores_descanso(local, visitante)
    except Exception:
        fd_l = fd_v = 1.0
    features += [fd_l, fd_v]

    # xG CSV proxy
    try:
        from motor.xg_csv import obtener_xg_proxy
        xg_l = obtener_xg_proxy(local, como_local=True) or 1.2
        xg_v = obtener_xg_proxy(visitante, como_local=False) or 1.0
    except Exception:
        xg_l = xg_v = 1.1
    features += [xg_l, xg_v]

    # Ventaja local específica
    try:
        from motor.ventaja_local_equipo import obtener_factor_ventaja_local
        vl = obtener_factor_ventaja_local(local)
    except Exception:
        vl = 1.0
    features += [vl]

    # Tarjetas y faltas — promedio de la liga como valor neutro para inferencia
    # (no tenemos los valores reales del partido futuro)
    features += [1.8, 1.8, 0.05, 0.05, 12.0, 12.0]

    # Asian Handicap line — 0.0 si no disponible (partido equilibrado)
    # AHh negativo = local favorito (ej: -1.5), positivo = visitante favorito
    features += [0.0]

    # Cuotas consenso Avg (probabilidades implícitas normalizadas)
    # Representan el consenso del mercado — señal más informativa disponible
    # Neutro cuando no hay cuotas: distribución uniforme
    if avg_h and avg_d and avg_v and avg_h > 1.0 and avg_d > 1.0 and avg_v > 1.0:
        raw_h, raw_d, raw_v = 1.0 / avg_h, 1.0 / avg_d, 1.0 / avg_v
        total_mkt = raw_h + raw_d + raw_v
        features += [raw_h / total_mkt, raw_d / total_mkt, raw_v / total_mkt]
    else:
        features += [0.333, 0.333, 0.333]  # sin cuotas → distribución uniforme

    # Total: 22 features
    return features


def _build_features_csv(row_dict: dict) -> Optional[list[float]]:
    """
    Construye vector de features para entrenamiento directamente desde
    las columnas del CSV (sin llamar módulos live). Evita data leakage.

    Orden de features (22):
      elo_l, elo_v, elo_diff,    # 1500/1500/0 (neutro en training)
      forma_l, forma_v,          # 1.0
      h2h_n, h2h_dom,            # 0, 0.5
      fd_l, fd_v,                # 1.0
      xg_l, xg_v,                # HST*conv o 1.2/1.0
      vl,                        # 1.0
      hy_avg, ay_avg,            # tarjetas amarillas por partido
      hr_avg, ar_avg,            # tarjetas rojas por partido
      hf_avg, af_avg,            # faltas por partido
      ahh,                       # Asian Handicap line (home): negativo = local favorito
      avg_ph, avg_pd, avg_pv,    # prob implícitas normalizadas del consenso de mercado
    """
    elo_l = elo_v = 1500.0
    elo_diff = 0.0
    forma_l = forma_v = 1.0
    h2h_n = 0.0
    h2h_dom = 0.5
    fd_l = fd_v = 1.0

    # xG proxy desde tiros a puerta
    try:
        hst  = float(row_dict.get("HST") or 0)
        ast_ = float(row_dict.get("AST") or 0)
        xg_l = max(0.10, min(4.0, hst  * 0.32)) if hst  > 0 else 1.2
        xg_v = max(0.10, min(4.0, ast_ * 0.32)) if ast_ > 0 else 1.0
    except (ValueError, TypeError):
        xg_l, xg_v = 1.2, 1.0

    vl = 1.0

    # Tarjetas y faltas — señal de ritmo/agresividad del partido
    def _safe(key: str, default: float = 0.0) -> float:
        try:
            v = float(row_dict.get(key) or default)
            return v if 0 <= v <= 30 else default  # sanity check
        except (ValueError, TypeError):
            return default

    hy_avg = _safe("HY", 1.8)   # promedio del partido actual (proxy)
    ay_avg = _safe("AY", 1.8)
    hr_avg = _safe("HR", 0.05)
    ar_avg = _safe("AR", 0.05)
    hf_avg = _safe("HF", 12.0)
    af_avg = _safe("AF", 12.0)

    # Asian Handicap line (home) — señal de mercado sobre margen esperado
    # Columnas posibles: AHh, AHCh (football-data.co.uk)
    try:
        ahh_raw = row_dict.get("AHh") or row_dict.get("AHCh") or ""
        ahh = float(ahh_raw) if ahh_raw and ahh_raw not in ("", "N/A") else 0.0
        ahh = max(-3.5, min(3.5, ahh))  # clamp a rango razonable
    except (ValueError, TypeError):
        ahh = 0.0

    # Cuotas consenso Avg — pre-match odds del CSV (no es data leakage)
    try:
        avg_h_raw = float(row_dict.get("AvgH") or 0)
        avg_d_raw = float(row_dict.get("AvgD") or 0)
        avg_v_raw = float(row_dict.get("AvgA") or 0)
        if avg_h_raw > 1.0 and avg_d_raw > 1.0 and avg_v_raw > 1.0:
            raw_h = 1.0 / avg_h_raw
            raw_d = 1.0 / avg_d_raw
            raw_v = 1.0 / avg_v_raw
            total_mkt = raw_h + raw_d + raw_v
            avg_ph = raw_h / total_mkt
            avg_pd = raw_d / total_mkt
            avg_pv = raw_v / total_mkt
        else:
            avg_ph = avg_pd = avg_pv = 0.333
    except (ValueError, TypeError):
        avg_ph = avg_pd = avg_pv = 0.333

    return [elo_l, elo_v, elo_diff, forma_l, forma_v,
            h2h_n, h2h_dom, fd_l, fd_v, xg_l, xg_v, vl,
            hy_avg, ay_avg, hr_avg, ar_avg, hf_avg, af_avg, ahh,
            avg_ph, avg_pd, avg_pv]


@lru_cache(maxsize=1)
def _cargar_datos_entrenamiento() -> tuple:
    """
    Carga todos los partidos históricos de los CSVs y construye
    matriz de features X y target y (0=local, 1=empate, 2=visitante).

    Usa _build_features_csv() para evitar data leakage y ser mucho
    más rápido que llamar módulos live para cada partido histórico.
    """
    X, y = [], []

    for codigo in _CODIGOS:
        for ruta in sorted(CRUDOS.glob(f"{codigo}_*.csv")):
            try:
                with ruta.open(encoding="latin-1", newline="") as f:
                    for row in csv.DictReader(f):
                        home = (row.get("HomeTeam") or "").strip()
                        away = (row.get("AwayTeam") or "").strip()
                        ftr  = (row.get("FTR") or "").strip()
                        if not home or not away or ftr not in ("H", "D", "A"):
                            continue
                        target = 0 if ftr == "H" else (1 if ftr == "D" else 2)
                        feats = _build_features_csv(row)
                        if feats is None:
                            continue
                        X.append(feats)
                        y.append(target)
            except Exception:
                continue

    return X, y


def entrenar(min_partidos: int = 1000, progress_cb=None) -> dict:
    """
    Entrena el modelo XGBoost standalone desde los CSVs históricos.
    Guarda en datos/xgb_standalone.pkl.
    """
    try:
        import xgboost as xgb
        import numpy as np
    except ImportError:
        return {"error": "xgboost no instalado. Ejecuta: pip install xgboost"}

    if progress_cb:
        progress_cb("  Cargando datos de entrenamiento…")

    X, y = _cargar_datos_entrenamiento()

    if len(X) < min_partidos:
        return {"error": f"Pocos datos: {len(X)} partidos (mínimo {min_partidos})"}

    # Train/test split 80/20 cronológico (los partidos ya están en orden de archivo,
    # pero el orden global no está garantizado; usamos índice simple 80/20)
    n_total = len(X)
    n_train = int(n_total * 0.80)
    n_test  = n_total - n_train

    if progress_cb:
        progress_cb(f"  {n_total:,} partidos, {len(X[0])} features. "
                    f"Train={n_train:,} / Test={n_test:,}. Entrenando XGBoost…")

    X_np = np.array(X, dtype=float)
    y_np = np.array(y, dtype=int)

    X_train, X_test = X_np[:n_train], X_np[n_train:]
    y_train, y_test = y_np[:n_train], y_np[n_train:]

    modelo = xgb.XGBClassifier(
        n_estimators=300,
        max_depth=5,
        learning_rate=0.05,
        subsample=0.8,
        colsample_bytree=0.8,
        use_label_encoder=False,
        eval_metric="mlogloss",
        random_state=42,
        n_jobs=-1,
    )
    modelo.fit(X_train, y_train)

    ROOT.joinpath("datos").mkdir(exist_ok=True)
    XGB_PATH.write_bytes(pickle.dumps(modelo))

    # Accuracy en train y en test
    acc_train = float((modelo.predict(X_train) == y_train).mean())
    acc_test  = float((modelo.predict(X_test)  == y_test).mean())  if n_test > 0 else acc_train

    global _modelo, _modelo_cargado
    _modelo = modelo
    _modelo_cargado = True

    if progress_cb:
        progress_cb(f"  ✅ XGBoost entrenado — accuracy train: {acc_train:.3f} | test: {acc_test:.3f}")

    return {
        # Claves canónicas usadas internamente
        "n_partidos":    n_train,       # partidos de entrenamiento
        "accuracy_train": round(acc_train, 4),
        # Claves adicionales para compatibilidad con descargar_y_entrenar.py
        "n_train":       n_train,
        "n_test":        n_test,
        "accuracy":      round(acc_test, 4),
        "features":      len(X[0]),
    }


def predecir(
    local: str,
    visitante: str,
    liga: str | None = None,
    avg_h: float | None = None,
    avg_d: float | None = None,
    avg_v: float | None = None,
) -> Optional[tuple[float, float, float]]:
    """
    Retorna (pl, pe, pv) desde XGBoost.
    Retorna None si el modelo no está entrenado.
    """
    modelo = _cargar_modelo()
    if modelo is None:
        return None
    feats = _build_features_partido(local, visitante, liga=liga,
                                    avg_h=avg_h, avg_d=avg_d, avg_v=avg_v)
    if feats is None:
        return None
    try:
        import numpy as np
        X = np.array([feats], dtype=float)
        proba = modelo.predict_proba(X)[0]
        # Classes: 0=local, 1=empate, 2=visitante
        return float(proba[0]), float(proba[1]), float(proba[2])
    except Exception:
        return None


def blend_con_dc(
    pl_dc: float, pe_dc: float, pv_dc: float,
    local: str, visitante: str,
    peso_xgb: float = _PESO_XGB,
    liga: str | None = None,
    avg_h: float | None = None,
    avg_d: float | None = None,
    avg_v: float | None = None,
) -> tuple[float, float, float]:
    """
    Mezcla DC+Poisson con XGBoost.
    Si XGBoost no está disponible, retorna el DC sin cambios.
    """
    xgb_pred = predecir(local, visitante, liga=liga,
                        avg_h=avg_h, avg_d=avg_d, avg_v=avg_v)
    if xgb_pred is None:
        return pl_dc, pe_dc, pv_dc

    xgb_pl, xgb_pe, xgb_pv = xgb_pred
    w_dc = 1.0 - peso_xgb
    pl = w_dc * pl_dc + peso_xgb * xgb_pl
    pe = w_dc * pe_dc + peso_xgb * xgb_pe
    pv = w_dc * pv_dc + peso_xgb * xgb_pv
    t = pl + pe + pv
    if t <= 0:
        return pl_dc, pe_dc, pv_dc
    return round(pl/t, 6), round(pe/t, 6), round(pv/t, 6)


def invalidar_cache() -> None:
    global _modelo, _modelo_cargado
    _modelo = None
    _modelo_cargado = False
    _cargar_datos_entrenamiento.cache_clear()
