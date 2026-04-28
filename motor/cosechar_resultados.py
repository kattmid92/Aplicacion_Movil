# -*- coding: utf-8 -*-
"""
Cosechador de resultados reales desde ESPN.

Descarga partidos completados de los últimos N días, los empareja con
las predicciones del log y guarda el registro de aciertos/fallos.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path

import httpx

from actualizar_fixtures_restantes import (
    ESPN_LIGAS,
    ESPN_SCOREBOARD_URL,
    _competidores_espn,
    _dt_espn,
    _nombre_equipo,
    _normalizar_texto,
    _utc_now,
)

TRACKING_DIR = Path(__file__).resolve().parent.parent / "datos" / "tracking"
PRED_LOG     = TRACKING_DIR / "predicciones_log.jsonl"
RESULTS_LOG  = TRACKING_DIR / "resultados_historico.jsonl"


# ── Helpers de carga ──────────────────────────────────────────────────────────

def _cargar_pred_log() -> dict[str, dict]:
    if not PRED_LOG.exists():
        return {}
    out: dict[str, dict] = {}
    for line in PRED_LOG.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                r = json.loads(line)
                out[str(r.get("fixture_id", ""))] = r
            except Exception:
                pass
    return out


def _ids_cosechados() -> set[str]:
    if not RESULTS_LOG.exists():
        return set()
    ids: set[str] = set()
    for line in RESULTS_LOG.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                ids.add(str(json.loads(line).get("fixture_id", "")))
            except Exception:
                pass
    return ids


def _similitud(a: str, b: str) -> float:
    return SequenceMatcher(None, _normalizar_texto(a), _normalizar_texto(b)).ratio()


def _buscar_pred(pred_dict: dict, liga: str, local: str, visitante: str, fecha: str) -> dict | None:
    """Fuzzy-match por liga + fecha + equipos cuando no hay fixture_id exacto."""
    for pred in pred_dict.values():
        if str(pred.get("fecha", ""))[:10] != fecha[:10]:
            continue
        if _normalizar_texto(str(pred.get("liga", ""))) != _normalizar_texto(liga):
            continue
        if (_similitud(str(pred.get("local", "")), local) >= 0.80
                and _similitud(str(pred.get("visitante", "")), visitante) >= 0.80):
            return pred
    return None


def _brier_1x2(pl: float, pe: float, pv: float, resultado: str) -> float:
    y1 = 1.0 if resultado == "1" else 0.0
    yx = 1.0 if resultado == "x" else 0.0
    y2 = 1.0 if resultado == "2" else 0.0
    return round(((pl - y1)**2 + (pe - yx)**2 + (pv - y2)**2) / 3, 6)


# ── Función principal ─────────────────────────────────────────────────────────

def cosechar_resultados(
    dias_atras: int = 30,
    timeout: float = 25.0,
    progress_cb=None,
) -> dict:
    """
    Descarga resultados completados de ESPN y cruza con predicciones del log.
    progress_cb(pct, msg) se llama opcionalmente para mostrar progreso.
    """
    TRACKING_DIR.mkdir(parents=True, exist_ok=True)
    pred_dict   = _cargar_pred_log()
    ya_cosechados = _ids_cosechados()

    hoy   = datetime.now(timezone.utc).date()
    desde = hoy - timedelta(days=dias_atras)
    fechas_param = f"{desde:%Y%m%d}-{hoy:%Y%m%d}"

    total_ligas   = len(ESPN_LIGAS)
    nuevos        = 0
    revisados     = 0
    sin_prediccion= 0

    ligas_items = list(ESPN_LIGAS.items())

    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        for idx, (codigo, meta) in enumerate(ligas_items):
            if progress_cb:
                pct = int(idx / total_ligas * 90)
                progress_cb(pct, f"ESPN {codigo} ({idx+1}/{total_ligas})…")

            try:
                resp = client.get(
                    ESPN_SCOREBOARD_URL.format(codigo=codigo),
                    params={"dates": fechas_param, "limit": 1000},
                    headers={"User-Agent": "Mozilla/5.0"},
                )
                if resp.status_code == 404:
                    continue
                resp.raise_for_status()
                data = resp.json()
            except Exception:
                continue

            for evento in data.get("events") or []:
                status = evento.get("status", {}).get("type", {})
                # Solo completados
                if not (bool(status.get("completed")) or status.get("state") == "post"):
                    continue

                comps = _competidores_espn(evento)
                if not comps:
                    continue
                local_c, visit_c = comps
                local_nom  = _nombre_equipo(local_c)
                visit_nom  = _nombre_equipo(visit_c)
                if not local_nom or not visit_nom:
                    continue

                try:
                    _, _, fecha_lima, _ = _dt_espn(str(evento.get("date")))
                except Exception:
                    continue

                fid = f"espn:{codigo}:{evento.get('id')}"
                revisados += 1

                if fid in ya_cosechados:
                    continue

                # Marcador
                try:
                    gl = float(local_c.get("score") or 0)
                    gv = float(visit_c.get("score") or 0)
                except Exception:
                    continue

                # Buscar predicción: primero por ID exacto, luego fuzzy
                pred = pred_dict.get(fid) or _buscar_pred(
                    pred_dict, meta["liga"], local_nom, visit_nom, fecha_lima
                )
                if pred is None:
                    sin_prediccion += 1
                    continue

                # Resultado real
                if gl > gv:
                    resultado = "1"
                elif gl == gv:
                    resultado = "x"
                else:
                    resultado = "2"

                goles_total  = gl + gv
                over25_real  = goles_total > 2.5
                btts_real    = gl > 0 and gv > 0

                pl  = float(pred.get("pl")  or 0)
                pe  = float(pred.get("pe")  or 0)
                pv  = float(pred.get("pv")  or 0)
                ou  = float(pred.get("over25") or 0)
                bt  = float(pred.get("btts")   or 0)

                # Predicho dominante
                pred_1x2 = max({"1": pl, "x": pe, "2": pv}.items(), key=lambda x: x[1])[0]
                prob_real = {"1": pl, "x": pe, "2": pv}[resultado]

                registro = {
                    "fixture_id":        fid,
                    "pred_fixture_id":   pred.get("fixture_id"),
                    "liga":              meta["liga"],
                    "fecha":             fecha_lima,
                    "local":             local_nom,
                    "visitante":         visit_nom,
                    "goles_local":       gl,
                    "goles_visitante":   gv,
                    "goles_total":       goles_total,
                    "resultado_real":    resultado,
                    "predicho_1x2":      pred_1x2,
                    "acierto_1x2":       pred_1x2 == resultado,
                    "pl":   pl, "pe": pe, "pv": pv,
                    "prob_resultado_real": round(prob_real, 4),
                    "brier_1x2":         _brier_1x2(pl, pe, pv, resultado),
                    "over25_pred":       ou,
                    "over25_real":       over25_real,
                    "acierto_ou":        (ou >= 0.5) == over25_real,
                    "btts_pred":         bt,
                    "btts_real":         btts_real,
                    "acierto_btts":      (bt >= 0.5) == btts_real,
                    "confianza":         pred.get("confianza"),
                    "origen_prob":       pred.get("origen_prob"),
                    "harvested_at":      _utc_now().isoformat(),
                }

                with RESULTS_LOG.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(registro, ensure_ascii=False) + "\n")

                ya_cosechados.add(fid)
                nuevos += 1

    if progress_cb:
        progress_cb(100, "Cosecha completada")

    return {
        "partidos_revisados":    revisados,
        "nuevos_resultados":     nuevos,
        "sin_prediccion":        sin_prediccion,
        "total_predicciones_log": len(pred_dict),
        "total_resultados_log":   len(ya_cosechados),
        "dias_cubiertos":        dias_atras,
    }


def total_resultados() -> int:
    if not RESULTS_LOG.exists():
        return 0
    return sum(1 for l in RESULTS_LOG.read_text(encoding="utf-8").splitlines() if l.strip())
