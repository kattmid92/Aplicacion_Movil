# -*- coding: utf-8 -*-
"""
Motor de cálculo de métricas de backtest en vivo.
Lee resultados_historico.jsonl y genera backtest_resumen.json.
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

TRACKING_DIR = Path(__file__).resolve().parent.parent / "datos" / "tracking"
RESULTS_LOG  = TRACKING_DIR / "resultados_historico.jsonl"
OUTPUT_PATH  = Path(__file__).resolve().parent.parent / "datos" / "procesados" / "backtest_resumen.json"


def _cargar_registros() -> list[dict]:
    if not RESULTS_LOG.exists():
        return []
    out: list[dict] = []
    for line in RESULTS_LOG.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                out.append(json.loads(line))
            except Exception:
                pass
    return out


def _metricas(items: list[dict]) -> dict:
    n = len(items)
    if n == 0:
        return {
            "total": 0, "aciertos_1x2": 0, "pct_1x2": 0.0,
            "aciertos_ou": 0, "pct_ou": 0.0,
            "aciertos_btts": 0, "pct_btts": 0.0,
            "brier_medio": 0.0, "prob_media_acertados": 0.0,
        }
    a1x2 = sum(1 for r in items if r.get("acierto_1x2"))
    aou  = sum(1 for r in items if r.get("acierto_ou"))
    abt  = sum(1 for r in items if r.get("acierto_btts"))
    brier = sum(r.get("brier_1x2", 0.0) for r in items) / n
    prob_ok = [r.get("prob_resultado_real", 0.0) for r in items if r.get("acierto_1x2")]
    return {
        "total":               n,
        "aciertos_1x2":        a1x2,
        "pct_1x2":             round(a1x2 / n * 100, 1),
        "aciertos_ou":         aou,
        "pct_ou":              round(aou / n * 100, 1),
        "aciertos_btts":       abt,
        "pct_btts":            round(abt / n * 100, 1),
        "brier_medio":         round(brier, 4),
        "prob_media_acertados": round(sum(prob_ok) / len(prob_ok) * 100, 1) if prob_ok else 0.0,
    }


def calcular_backtest(dias: int = 30) -> dict:
    todos = _cargar_registros()
    if not todos:
        return {}

    # Si la ventana es muy grande (≥9000 días) o no hay datos en la ventana, usar todo
    if dias >= 9000:
        recientes = todos
    else:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=dias)).date().isoformat()
        recientes = [r for r in todos if str(r.get("fecha", "")) >= cutoff]
        if not recientes:
            recientes = todos  # fallback: si la ventana está vacía, usar todo

    # ── Por nivel de confianza ────────────────────────────────────────────
    por_confianza: dict[str, dict] = {}
    for conf in ("alta", "media", "baja"):
        sub = [r for r in recientes if str(r.get("confianza", "")).lower() == conf]
        por_confianza[conf] = _metricas(sub)

    # ── Por liga (top 15 con más partidos) ────────────────────────────────
    ligas_map: dict[str, list[dict]] = defaultdict(list)
    for r in recientes:
        ligas_map[str(r.get("liga", "—"))].append(r)
    por_liga = {
        liga: _metricas(items)
        for liga, items in sorted(ligas_map.items(), key=lambda x: -len(x[1]))[:15]
    }

    # ── Calibración: prob máxima predicha vs tasa real de acierto ─────────
    buckets = [(50, 60), (60, 70), (70, 80), (80, 90), (90, 100)]
    calibracion = []
    for lo, hi in buckets:
        sub = [
            r for r in recientes
            if lo <= max(r.get("pl", 0), r.get("pe", 0), r.get("pv", 0)) * 100 < hi
        ]
        if sub:
            tasa = sum(1 for r in sub if r.get("acierto_1x2")) / len(sub) * 100
            calibracion.append({
                "rango":          f"{lo}–{hi}%",
                "total":          len(sub),
                "aciertos":       sum(1 for r in sub if r.get("acierto_1x2")),
                "tasa_real":      round(tasa, 1),
                "tasa_esperada":  (lo + hi) / 2,
                "diferencia":     round(tasa - (lo + hi) / 2, 1),
            })

    # ── Sorpresas (alta confianza, resultado incorrecto) ──────────────────
    sorpresas = sorted(
        [r for r in recientes if not r.get("acierto_1x2")
         and max(r.get("pl", 0), r.get("pe", 0), r.get("pv", 0)) >= 0.70],
        key=lambda r: -max(r.get("pl", 0), r.get("pe", 0), r.get("pv", 0)),
    )[:12]
    sorpresas_clean = [
        {k: r[k] for k in ("liga","fecha","local","visitante","resultado_real",
                            "predicho_1x2","pl","pe","pv","confianza","prob_resultado_real")
         if k in r}
        for r in sorpresas
    ]

    # ── Aciertos difíciles (baja confianza, resultado correcto) ──────────
    aciertos_dificiles = sorted(
        [r for r in recientes if r.get("acierto_1x2")
         and max(r.get("pl", 0), r.get("pe", 0), r.get("pv", 0)) < 0.60],
        key=lambda r: max(r.get("pl", 0), r.get("pe", 0), r.get("pv", 0)),
    )[:8]

    # ── Serie temporal: accuracy por fecha (últimos 60 días) ─────────────
    por_fecha: dict[str, list[dict]] = defaultdict(list)
    for r in todos[-500:]:
        f = str(r.get("fecha", ""))[:10]
        if f:
            por_fecha[f].append(r)
    serie_temporal = [
        {
            "fecha":    f,
            "total":    len(rs),
            "aciertos": sum(1 for r in rs if r.get("acierto_1x2")),
            "pct":      round(sum(1 for r in rs if r.get("acierto_1x2")) / len(rs) * 100, 1),
        }
        for f, rs in sorted(por_fecha.items())[-60:]
    ]

    # ── Resultado más frecuente predicho vs real ──────────────────────────
    dist_pred  = {"1": 0, "x": 0, "2": 0}
    dist_real  = {"1": 0, "x": 0, "2": 0}
    for r in recientes:
        p = r.get("predicho_1x2", "")
        rv = r.get("resultado_real", "")
        if p in dist_pred:  dist_pred[p]  += 1
        if rv in dist_real: dist_real[rv] += 1

    # ── Por año ───────────────────────────────────────────────────────────
    años_map: dict[str, list[dict]] = defaultdict(list)
    for r in todos:
        año = str(r.get("fecha", ""))[:4]
        if año.isdigit():
            años_map[año].append(r)
    por_año = {
        año: _metricas(items)
        for año, items in sorted(años_map.items())
    }

    # ── Por origen del predictor ──────────────────────────────────────────
    origen_map: dict[str, list[dict]] = defaultdict(list)
    for r in todos:
        origen = str(r.get("origen_prob", "desconocido"))
        origen_simple = "dc_mle" if "dc" in origen.lower() else "poisson_historico"
        origen_map[origen_simple].append(r)
    por_origen = {k: _metricas(v) for k, v in origen_map.items()}

    resumen = {
        "calculado_en":      datetime.now(timezone.utc).isoformat(),
        "dias_ventana":      dias,
        "global_30d":        _metricas(recientes),
        "global_total":      _metricas(todos),
        "por_confianza":     por_confianza,
        "por_liga":          por_liga,
        "calibracion":       calibracion,
        "sorpresas":         sorpresas_clean,
        "aciertos_dificiles": [
            {k: r[k] for k in ("liga","fecha","local","visitante","resultado_real","pl","pe","pv") if k in r}
            for r in aciertos_dificiles
        ],
        "serie_temporal":    serie_temporal,
        "distribucion_pred": dist_pred,
        "distribucion_real": dist_real,
        "por_año":           por_año,
        "por_origen":        por_origen,
        # compat legacy
        "aciertos": _metricas(recientes)["aciertos_1x2"],
        "total":    _metricas(recientes)["total"],
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        json.dumps(resumen, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return resumen
