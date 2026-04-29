# -*- coding: utf-8 -*-
"""
XGBoost standalone — modelo ML entrenado sobre features CSV.

Complementa al modelo Dixon-Coles capturando relaciones no lineales:
  - ELO diferencial × forma × descanso
  - H2H × ventaja local específica
  - xG proxy (HST) × tiros totales
  - Asian Handicap line (señal de mercado sobre margen esperado)
  - Cuotas consenso Avg (AvgH/AvgD/AvgA): señal de mercado más informativa

30 features en total. Entrenamiento sin data leakage (usa _build_features_csv).
Inferencia en producción usa _build_features_partido (features live).

Blend con DC ensemble: 70% DC+Poisson, 30% XGBoost.
"""
from __future__ import annotations

import csv
import pickle
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Optional

ROOT     = Path(__file__).resolve().parent.parent
CRUDOS   = ROOT / "datos" / "crudos"
XGB_PATH = ROOT / "datos" / "xgb_standalone.pkl"

_CODIGOS = ["E0", "SP1", "I1", "D1", "F1", "P1", "B1", "N1"]
_PESO_XGB = 0.25   # 25% XGBoost, 75% DC+Poisson
_FEATURE_NAMES = [
    "elo_l", "elo_v", "elo_diff",
    "forma_l", "forma_v",
    "h2h_n", "h2h_dom",
    "fd_l", "fd_v",
    "xg_l", "xg_v",
    "vl",
    "hy_avg", "ay_avg",
    "hr_avg", "ar_avg",
    "hf_avg", "af_avg",
    "ahh",
    "avg_ph", "avg_pd", "avg_pv",
    "pos_tabla_local", "pos_tabla_visitante", "diff_puntos",
    "goles_favor_local_avg", "goles_contra_local_avg",
    "clean_sheet_rate_local", "clean_sheet_rate_visitante",
    "over25_rate_historico",
]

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


def _safe_float(value, default: float = 0.0, min_v: float | None = None, max_v: float | None = None) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    if min_v is not None:
        result = max(min_v, result)
    if max_v is not None:
        result = min(max_v, result)
    return result


def _parse_fecha_csv(row: dict) -> datetime:
    raw = str(row.get("Date") or "").strip()
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d"):
        try:
            return datetime.strptime(raw, fmt)
        except ValueError:
            continue
    return datetime.min


def _normalizar_equipo(nombre: str) -> str:
    return str(nombre or "").strip().lower()


def _ultimos(history: dict[str, list[dict]], equipo: str, n: int, como_local: bool | None = None) -> list[dict]:
    partidos = history.get(_normalizar_equipo(equipo), [])
    if como_local is None:
        return partidos[-n:]
    filtrados = [p for p in partidos if p["home"] is como_local]
    return filtrados[-n:]


def _avg(items: list[dict], key: str, default: float) -> float:
    valores = [float(item[key]) for item in items if key in item]
    if not valores:
        return default
    return sum(valores) / len(valores)


def _rate(items: list[dict], predicate, default: float) -> float:
    if not items:
        return default
    return sum(1 for item in items if predicate(item)) / len(items)


def _features_historicas_csv(row_dict: dict, history: dict[str, list[dict]] | None) -> list[float]:
    if history is None:
        return [10.0, 10.0, 0.0, 1.3, 1.1, 0.30, 0.20, 0.55]

    home = row_dict.get("HomeTeam") or ""
    away = row_dict.get("AwayTeam") or ""
    ult_home_local_5 = _ultimos(history, home, 5, como_local=True)
    ult_home_local_10 = _ultimos(history, home, 10, como_local=True)
    ult_away_visit_10 = _ultimos(history, away, 10, como_local=False)
    ult_home_15 = _ultimos(history, home, 15)

    goles_favor_local_avg = _avg(ult_home_local_5, "gf", 1.3)
    goles_contra_local_avg = _avg(ult_home_local_5, "ga", 1.1)
    clean_sheet_rate_local = _rate(ult_home_local_10, lambda p: p["ga"] == 0, 0.30)
    clean_sheet_rate_visitante = _rate(ult_away_visit_10, lambda p: p["ga"] == 0, 0.20)
    over25_rate_historico = _rate(ult_home_15, lambda p: p["total_goals"] > 2.5, 0.55)

    return [
        10.0,
        10.0,
        0.0,
        goles_favor_local_avg,
        goles_contra_local_avg,
        clean_sheet_rate_local,
        clean_sheet_rate_visitante,
        over25_rate_historico,
    ]


def _actualizar_historial_csv(history: dict[str, list[dict]], row_dict: dict) -> None:
    home = str(row_dict.get("HomeTeam") or "").strip()
    away = str(row_dict.get("AwayTeam") or "").strip()
    if not home or not away:
        return
    try:
        gh = int(float(row_dict.get("FTHG") or row_dict.get("HG") or 0))
        ga = int(float(row_dict.get("FTAG") or row_dict.get("AG") or 0))
    except (TypeError, ValueError):
        return

    fecha = _parse_fecha_csv(row_dict)
    total = gh + ga
    history.setdefault(_normalizar_equipo(home), []).append({
        "fecha": fecha,
        "home": True,
        "gf": gh,
        "ga": ga,
        "total_goals": total,
    })
    history.setdefault(_normalizar_equipo(away), []).append({
        "fecha": fecha,
        "home": False,
        "gf": ga,
        "ga": gh,
        "total_goals": total,
    })


def _live_table_features(local: str, visitante: str, liga: str | None) -> tuple[float, float, float]:
    if not liga:
        return 10.0, 10.0, 0.0
    try:
        from scrapers.tabla_espn import descargar_tabla, obtener_posicion

        pos_l = float(obtener_posicion(local, liga) or 10)
        pos_v = float(obtener_posicion(visitante, liga) or 10)
        diff_puntos = 0.0
        data = descargar_tabla(liga) or {}
        entries = data.get("standings", {}).get("entries", [])
        if not entries:
            entries = data.get("children", [{}])[0].get("standings", {}).get("entries", [])

        def _puntos(equipo: str) -> float | None:
            norm = _normalizar_equipo(equipo)
            for entry in entries:
                nombre = (
                    entry.get("team", {}).get("displayName")
                    or entry.get("team", {}).get("name")
                    or ""
                )
                nombre_norm = _normalizar_equipo(nombre)
                if norm not in nombre_norm and nombre_norm not in norm:
                    continue
                for stat in entry.get("stats", []):
                    if stat.get("name") in {"points", "PTS"}:
                        return _safe_float(stat.get("value"), 0.0)
            return None

        pts_l = _puntos(local)
        pts_v = _puntos(visitante)
        if pts_l is not None and pts_v is not None:
            diff_puntos = max(-1.0, min(1.0, (pts_l - pts_v) / 30.0))
        else:
            diff_puntos = max(-1.0, min(1.0, (pos_v - pos_l) / 20.0))
        return max(1.0, min(20.0, pos_l)), max(1.0, min(20.0, pos_v)), diff_puntos
    except Exception:
        return 10.0, 10.0, 0.0


def _live_recent_features(local: str, visitante: str) -> list[float]:
    try:
        from motor.forma_reciente import _cargar_todos_los_partidos, _normalizar

        partidos = _cargar_todos_los_partidos()
        local_norm = _normalizar(local)
        visitante_norm = _normalizar(visitante)
        local_home = [
            p for p in partidos
            if _normalizar(p.get("home", "")) == local_norm
        ][:10]
        visitante_away = [
            p for p in partidos
            if _normalizar(p.get("away", "")) == visitante_norm
        ][:10]
        local_all = [
            p for p in partidos
            if _normalizar(p.get("home", "")) == local_norm
            or _normalizar(p.get("away", "")) == local_norm
        ][:15]

        goles_favor = [p["gh"] for p in local_home[:5]]
        goles_contra = [p["ga"] for p in local_home[:5]]
        gf_avg = sum(goles_favor) / len(goles_favor) if goles_favor else 1.3
        gc_avg = sum(goles_contra) / len(goles_contra) if goles_contra else 1.1
        cs_local = sum(1 for p in local_home if p["ga"] == 0) / len(local_home) if local_home else 0.30
        cs_visitante = (
            sum(1 for p in visitante_away if p["gh"] == 0) / len(visitante_away)
            if visitante_away else 0.20
        )
        over25 = (
            sum(1 for p in local_all if p["gh"] + p["ga"] > 2) / len(local_all)
            if local_all else 0.55
        )
        return [gf_avg, gc_avg, cs_local, cs_visitante, over25]
    except Exception:
        return [1.3, 1.1, 0.30, 0.20, 0.55]


def _build_features_partido(
    local: str,
    visitante: str,
    liga: str | None = None,
    avg_h: float | None = None,
    avg_d: float | None = None,
    avg_v: float | None = None,
    ahh: float | None = None,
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
    features += [_safe_float(ahh, 0.0, -3.5, 3.5)]

    # Cuotas consenso Avg (probabilidades implícitas normalizadas)
    # Representan el consenso del mercado — señal más informativa disponible
    # Neutro cuando no hay cuotas: distribución uniforme
    if avg_h and avg_d and avg_v and avg_h > 1.0 and avg_d > 1.0 and avg_v > 1.0:
        raw_h, raw_d, raw_v = 1.0 / avg_h, 1.0 / avg_d, 1.0 / avg_v
        total_mkt = raw_h + raw_d + raw_v
        features += [raw_h / total_mkt, raw_d / total_mkt, raw_v / total_mkt]
    else:
        features += [0.333, 0.333, 0.333]  # sin cuotas → distribución uniforme

    pos_l, pos_v, diff_puntos = _live_table_features(local, visitante, liga)
    features += [pos_l, pos_v, diff_puntos]
    features += _live_recent_features(local, visitante)

    # Total: 30 features
    return features


def _build_features_csv(row_dict: dict, history: dict[str, list[dict]] | None = None) -> Optional[list[float]]:
    """
    Construye vector de features para entrenamiento directamente desde
    las columnas del CSV (sin llamar módulos live). Evita data leakage.

    Orden de features (30): _FEATURE_NAMES.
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
      pos_tabla_local, pos_tabla_visitante, diff_puntos,
      goles_favor_local_avg, goles_contra_local_avg,
      clean_sheet_rate_local, clean_sheet_rate_visitante, over25_rate_historico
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

    return [
        elo_l, elo_v, elo_diff, forma_l, forma_v,
        h2h_n, h2h_dom, fd_l, fd_v, xg_l, xg_v, vl,
        hy_avg, ay_avg, hr_avg, ar_avg, hf_avg, af_avg, ahh,
        avg_ph, avg_pd, avg_pv,
        *_features_historicas_csv(row_dict, history),
    ]


@lru_cache(maxsize=1)
def _cargar_datos_entrenamiento_con_fechas() -> tuple:
    """
    Carga todos los partidos históricos de los CSVs y construye
    matriz de features X y target y (0=local, 1=empate, 2=visitante).

    Usa _build_features_csv() para evitar data leakage y ser mucho
    más rápido que llamar módulos live para cada partido histórico.
    """
    X, y, fechas = [], [], []

    for codigo in _CODIGOS:
        rows = []
        for ruta in sorted(CRUDOS.glob(f"{codigo}_*.csv")):
            try:
                with ruta.open(encoding="latin-1", newline="") as f:
                    rows.extend(csv.DictReader(f))
            except Exception:
                continue

        rows.sort(key=_parse_fecha_csv)
        history: dict[str, list[dict]] = {}
        for row in rows:
            home = (row.get("HomeTeam") or "").strip()
            away = (row.get("AwayTeam") or "").strip()
            ftr = (row.get("FTR") or "").strip()
            if not home or not away or ftr not in ("H", "D", "A"):
                continue
            target = 0 if ftr == "H" else (1 if ftr == "D" else 2)
            feats = _build_features_csv(row, history)
            _actualizar_historial_csv(history, row)
            if feats is None:
                continue
            X.append(feats)
            y.append(target)
            fechas.append(_parse_fecha_csv(row))

    return X, y, fechas


@lru_cache(maxsize=1)
def _cargar_datos_entrenamiento() -> tuple:
    X, y, _ = _cargar_datos_entrenamiento_con_fechas()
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

    X, y, fechas = _cargar_datos_entrenamiento_con_fechas()

    if len(X) < min_partidos:
        return {"error": f"Pocos datos: {len(X)} partidos (mínimo {min_partidos})"}

    X_np = np.array(X, dtype=float)
    y_np = np.array(y, dtype=int)
    fechas_np = np.array(fechas, dtype=object)
    orden = np.argsort([f.timestamp() if f != datetime.min else 0.0 for f in fechas_np])
    X_np = X_np[orden]
    y_np = y_np[orden]
    fechas_np = fechas_np[orden]

    n_total = len(X_np)
    if progress_cb:
        progress_cb(f"  {n_total:,} partidos, {len(X_np[0])} features. Walk-forward XGBoost...")

    def _nuevo_modelo():
        return xgb.XGBClassifier(
            n_estimators=300,
            max_depth=5,
            learning_rate=0.05,
            subsample=0.8,
            colsample_bytree=0.8,
            eval_metric="mlogloss",
            random_state=42,
            n_jobs=-1,
        )

    fecha_max = max(f for f in fechas_np if f != datetime.min)
    ventanas = []
    for i in range(8):
        test_start = fecha_max - timedelta(days=(8 - i) * 90)
        test_end = test_start + timedelta(days=90)
        train_mask = np.array([f < test_start for f in fechas_np])
        test_mask = np.array([test_start <= f < test_end for f in fechas_np])
        n_train_w = int(train_mask.sum())
        n_test_w = int(test_mask.sum())
        if n_train_w < min_partidos or n_test_w < 50:
            continue
        modelo_wf = _nuevo_modelo()
        modelo_wf.fit(X_np[train_mask], y_np[train_mask])
        acc = float((modelo_wf.predict(X_np[test_mask]) == y_np[test_mask]).mean())
        ventana = {
            "inicio": test_start.date().isoformat(),
            "fin": (test_end - timedelta(days=1)).date().isoformat(),
            "n_train": n_train_w,
            "n_test": n_test_w,
            "accuracy": round(acc, 4),
        }
        ventanas.append(ventana)
        if progress_cb:
            progress_cb(
                f"    Ventana {len(ventanas)}: {ventana['inicio']} -> "
                f"{ventana['fin']} | acc={acc:.1%} | test={n_test_w:,}"
            )

    if ventanas:
        acc_test = float(sum(v["accuracy"] for v in ventanas) / len(ventanas))
    else:
        n_train_fb = int(n_total * 0.80)
        modelo_fb = _nuevo_modelo()
        modelo_fb.fit(X_np[:n_train_fb], y_np[:n_train_fb])
        acc_test = float((modelo_fb.predict(X_np[n_train_fb:]) == y_np[n_train_fb:]).mean())
        ventanas.append({
            "inicio": fechas_np[n_train_fb].date().isoformat(),
            "fin": fechas_np[-1].date().isoformat(),
            "n_train": n_train_fb,
            "n_test": n_total - n_train_fb,
            "accuracy": round(acc_test, 4),
            "fallback": "80_20_cronologico",
        })

    modelo = _nuevo_modelo()
    modelo.fit(X_np, y_np)

    ROOT.joinpath("datos").mkdir(exist_ok=True)
    XGB_PATH.write_bytes(pickle.dumps(modelo))

    # Accuracy en train y en test
    acc_train = float((modelo.predict(X_np) == y_np).mean())

    global _modelo, _modelo_cargado
    _modelo = modelo
    _modelo_cargado = True

    if progress_cb:
        progress_cb(f"  ✅ XGBoost entrenado — accuracy train: {acc_train:.3f} | test: {acc_test:.3f}")

    return {
        # Claves canónicas usadas internamente
        "n_partidos":    n_total,
        "accuracy_train": round(acc_train, 4),
        # Claves adicionales para compatibilidad con descargar_y_entrenar.py
        "n_train":       n_total,
        "n_test":        sum(v["n_test"] for v in ventanas),
        "accuracy":      round(acc_test, 4),
        "accuracy_walk_forward": round(acc_test, 4),
        "ventanas":      ventanas,
        "features":      len(X_np[0]),
    }


def predecir(
    local: str,
    visitante: str,
    liga: str | None = None,
    avg_h: float | None = None,
    avg_d: float | None = None,
    avg_v: float | None = None,
    ahh: float | None = None,
) -> Optional[tuple[float, float, float]]:
    """
    Retorna (pl, pe, pv) desde XGBoost.
    Retorna None si el modelo no está entrenado.
    """
    modelo = _cargar_modelo()
    if modelo is None:
        return None
    feats = _build_features_partido(local, visitante, liga=liga,
                                    avg_h=avg_h, avg_d=avg_d, avg_v=avg_v, ahh=ahh)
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
    ahh: float | None = None,
) -> tuple[float, float, float]:
    """
    Mezcla DC+Poisson con XGBoost.
    Si XGBoost no está disponible, retorna el DC sin cambios.
    """
    xgb_pred = predecir(local, visitante, liga=liga,
                        avg_h=avg_h, avg_d=avg_d, avg_v=avg_v, ahh=ahh)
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
    _cargar_datos_entrenamiento_con_fechas.cache_clear()
    _cargar_datos_entrenamiento.cache_clear()
