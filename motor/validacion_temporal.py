# -*- coding: utf-8 -*-
"""
Walk-forward validation del predictor.

Divide los datos históricos en ventanas deslizantes y mide:
  - Accuracy 1X2
  - Brier Score (calibración)
  - Log-loss (confianza)

Herramienta de diagnóstico — no afecta predicciones en vivo.
"""
from __future__ import annotations
import csv
import json
import math
from datetime import datetime, timedelta
from pathlib import Path

ROOT    = Path(__file__).resolve().parent.parent
CRUDOS  = ROOT / "datos" / "crudos"
OUT_VAL = ROOT / "datos" / "validacion_temporal.json"

_CODIGOS = ["E0", "SP1", "I1", "D1", "F1", "P1", "B1", "N1"]
_LIGA_NOMBRES = {
    "E0": "Premier League (Inglaterra)", "SP1": "La Liga (España)",
    "I1": "Serie A (Italia)",            "D1":  "Bundesliga (Alemania)",
    "F1": "Ligue 1 (Francia)",           "P1":  "Primeira Liga (Portugal)",
    "B1": "Jupiler Pro League (Belgica)", "N1": "Eredivisie (Paises Bajos)",
}


def _cargar_historico() -> list:
    partidos = []
    for codigo in _CODIGOS:
        liga = _LIGA_NOMBRES.get(codigo, codigo)
        for ruta in sorted(CRUDOS.glob(f"{codigo}_*.csv")):
            try:
                with ruta.open(encoding="latin-1", newline="") as f:
                    for row in csv.DictReader(f):
                        home = (row.get("HomeTeam") or "").strip()
                        away = (row.get("AwayTeam") or "").strip()
                        ftr  = (row.get("FTR") or "").strip()
                        fs   = (row.get("Date") or "").strip()
                        if not home or not away or ftr not in ("H", "D", "A"):
                            continue
                        fecha = None
                        for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d"):
                            try:
                                fecha = datetime.strptime(fs, fmt).date()
                                break
                            except ValueError:
                                continue
                        if fecha is None:
                            continue
                        partidos.append({
                            "fecha": fecha, "liga": liga,
                            "local": home, "visitante": away,
                            "resultado": "1" if ftr == "H" else ("x" if ftr == "D" else "2"),
                        })
            except Exception:
                continue
    partidos.sort(key=lambda p: p["fecha"])
    return partidos


def _metricas(predicciones: list) -> dict:
    if not predicciones:
        return {"accuracy_1x2": 0.0, "brier_score": 1.0, "log_loss": 10.0, "n_partidos": 0}
    n = len(predicciones)
    correcto = 0
    brier = log_l = 0.0
    for p in predicciones:
        pl, pe, pv, res = p["pl"], p["pe"], p["pv"], p["resultado"]
        pred_max = max((("1", pl), ("x", pe), ("2", pv)), key=lambda x: x[1])[0]
        if pred_max == res:
            correcto += 1
        i1 = 1.0 if res == "1" else 0.0
        ix = 1.0 if res == "x" else 0.0
        i2 = 1.0 if res == "2" else 0.0
        brier  += (pl-i1)**2 + (pe-ix)**2 + (pv-i2)**2
        p_real  = pl if res == "1" else (pe if res == "x" else pv)
        log_l  -= math.log(max(p_real, 1e-9))
    return {
        "accuracy_1x2": round(correcto/n, 4),
        "brier_score":  round(brier/n, 4),
        "log_loss":     round(log_l/n, 4),
        "n_partidos":   n,
    }


def validar(n_ventanas: int = 10, dias_validacion: int = 90, progress_cb=None) -> dict:
    partidos = _cargar_historico()
    if not partidos:
        return {"error": "No hay datos históricos"}
    try:
        from motor.predictor_avanzado import predecir as _predecir
    except Exception as e:
        return {"error": f"No se pudo importar predictor: {e}"}

    fecha_max = partidos[-1]["fecha"]
    ventanas  = []

    for i in range(n_ventanas):
        v_hasta = fecha_max - timedelta(days=i * dias_validacion)
        v_desde = v_hasta   - timedelta(days=dias_validacion)
        muestra = [p for p in partidos if v_desde <= p["fecha"] < v_hasta]
        if not muestra:
            continue
        preds = []
        for partido in muestra:
            try:
                pred = _predecir(
                    partido["liga"], partido["local"], partido["visitante"],
                    aplicar_forma=False,
                )
                if pred:
                    preds.append({
                        "pl": pred["pl"], "pe": pred["pe"], "pv": pred["pv"],
                        "resultado": partido["resultado"],
                    })
            except Exception:
                continue
        if preds:
            met = _metricas(preds)
            ventanas.append({"ventana": i+1, "desde": v_desde.isoformat(),
                             "hasta": v_hasta.isoformat(), **met})
        if progress_cb:
            acc = ventanas[-1]["accuracy_1x2"] if ventanas else 0
            progress_cb(f"  Ventana {i+1}/{n_ventanas} — acc: {acc:.1%}")

    if not ventanas:
        return {"error": "Ninguna ventana tuvo predicciones"}

    # Global en las últimas n_ventanas * dias
    todas = []
    limite = fecha_max - timedelta(days=n_ventanas * dias_validacion)
    for p in [x for x in partidos if x["fecha"] >= limite]:
        try:
            pred = _predecir(p["liga"], p["local"], p["visitante"], aplicar_forma=False)
            if pred:
                todas.append({"pl": pred["pl"], "pe": pred["pe"], "pv": pred["pv"],
                              "resultado": p["resultado"]})
        except Exception:
            continue

    resultado = {
        "ventanas": ventanas,
        "global": _metricas(todas),
        "config": {"n_ventanas": n_ventanas, "dias_validacion": dias_validacion},
    }
    try:
        OUT_VAL.parent.mkdir(parents=True, exist_ok=True)
        OUT_VAL.write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass
    return resultado


def comparar_capas(n_partidos_test: int = 2000) -> dict:
    partidos = _cargar_historico()[-n_partidos_test:]
    try:
        from motor.predictor_avanzado import predecir as _predecir
    except Exception as e:
        return {"error": str(e)}
    sin_forma, con_forma = [], []
    for p in partidos:
        for usar, lista in [(False, sin_forma), (True, con_forma)]:
            try:
                pred = _predecir(p["liga"], p["local"], p["visitante"], aplicar_forma=usar)
                if pred:
                    lista.append({"pl": pred["pl"], "pe": pred["pe"], "pv": pred["pv"],
                                  "resultado": p["resultado"]})
            except Exception:
                continue
    return {"sin_forma": _metricas(sin_forma), "con_forma": _metricas(con_forma), "n_muestra": len(partidos)}
