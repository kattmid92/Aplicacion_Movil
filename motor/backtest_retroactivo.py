# -*- coding: utf-8 -*-
"""
Backtest retroactivo — alimenta resultados_historico.jsonl con toda la data disponible.

Fuentes:
  1. datos/historico_cerrado + datos/incremental/*.csv  — CSVs Football-Data: Premier, La Liga, Serie A, Bundesliga,
                           Ligue 1, Eredivisie, Primeira Liga, Pro League Bélgica,
                           Liga1 Perú, Champions, Copa Libertadores, etc.
  2. datos/cache/api_football_historico/*.json — Fixtures API-Football: Champions, Europa, Libertadores, etc.

Para cada partido completado aplica predictor_avanzado (DC-MLE) y guarda el resultado.
Es idempotente: omite fixture_ids ya presentes en el log (salvo force=True).
"""
from __future__ import annotations

import csv
from fnmatch import fnmatch
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from motor.rutas_datos import iter_cache_api_football, iter_csv_api_football, iter_csv_football_data

ROOT         = Path(__file__).resolve().parent.parent
TRACKING_DIR = ROOT / "datos" / "tracking"
RESULTS_LOG  = TRACKING_DIR / "resultados_historico.jsonl"

# ── Mapeo nombre-de-liga → patrón de archivos en crudos/ ─────────────────────
_CSV_LIGAS: dict[str, list[str]] = {
    "Premier League (Inglaterra)":   ["E0_*.csv"],
    "La Liga (España)":              ["SP1_*.csv"],
    "Bundesliga (Alemania)":         ["D1_*.csv"],
    "Serie A (Italia)":              ["I1_*.csv"],
    "Ligue 1 (Francia)":             ["F1_*.csv"],
    "Eredivisie (Paises Bajos)":     ["N1_*.csv"],
    "Primeira Liga (Portugal)":      ["P1_*.csv"],
    "Jupiler Pro League (Belgica)":  ["B1_*.csv"],
    "Liga 1 (Perú)":                 ["Liga1_Peru_historico.csv"],
    "Champions League":              ["Champions_League_historico.csv"],
    "Copa Libertadores":             ["Copa_Libertadores_historico.csv"],
    "Copa Sudamericana":             ["Copa_Sudamericana_historico.csv"],
    "Copa América":                  ["Copa_America_historico.csv"],
    "Mundial":                       ["Mundial_historico.csv"],
}

# ── Mapeo prefijo de cache_api/ → nombre de liga ─────────────────────────────
_CACHE_API_LIGAS: dict[str, str] = {
    "Champions_League":   "Champions League",
    "Europa_League":      "Europa League",
    "Copa_Libertadores":  "Copa Libertadores",
    "Copa_Sudamericana":  "Copa Sudamericana",
    "Copa_America":       "Copa América",
    "Mundial":            "Mundial",
    "Liga1_Peru":         "Liga 1 (Perú)",
}

_CACHE_API_ESTADOS = {"FT", "AET", "PEN"}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _ids_existentes() -> set[str]:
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


def _brier_1x2(pl: float, pe: float, pv: float, resultado: str) -> float:
    y1 = 1.0 if resultado == "1" else 0.0
    yx = 1.0 if resultado == "x" else 0.0
    y2 = 1.0 if resultado == "2" else 0.0
    return round(((pl - y1)**2 + (pe - yx)**2 + (pv - y2)**2) / 3, 6)


def _registro(fid: str, liga: str, fecha: str, home: str, away: str,
              gl: float, gv: float, pred: dict, ahora: str) -> dict:
    pl = float(pred["pl"])
    pe = float(pred["pe"])
    pv = float(pred["pv"])
    ou = float(pred["over25"])
    bt = float(pred["btts"])

    if gl > gv:
        resultado = "1"
    elif gl == gv:
        resultado = "x"
    else:
        resultado = "2"

    goles_total = gl + gv
    over25_real = goles_total > 2.5
    btts_real   = gl > 0 and gv > 0
    pred_1x2    = max({"1": pl, "x": pe, "2": pv}.items(), key=lambda x: x[1])[0]
    prob_real   = {"1": pl, "x": pe, "2": pv}[resultado]

    return {
        "fixture_id":          fid,
        "pred_fixture_id":     fid,
        "liga":                liga,
        "fecha":               fecha,
        "local":               home,
        "visitante":           away,
        "goles_local":         gl,
        "goles_visitante":     gv,
        "goles_total":         goles_total,
        "resultado_real":      resultado,
        "predicho_1x2":        pred_1x2,
        "acierto_1x2":         pred_1x2 == resultado,
        "pl": pl, "pe": pe, "pv": pv,
        "prob_resultado_real":  round(prob_real, 4),
        "brier_1x2":           _brier_1x2(pl, pe, pv, resultado),
        "over25_pred":         ou,
        "over25_real":         over25_real,
        "acierto_ou":          (ou >= 0.5) == over25_real,
        "btts_pred":           bt,
        "btts_real":           btts_real,
        "acierto_btts":        (bt >= 0.5) == btts_real,
        "confianza":           pred.get("confianza", "baja"),
        "origen_prob":         pred.get("origen_prob", "retroactivo_dc"),
        "harvested_at":        ahora,
    }


def _parse_fecha_csv(valor: str) -> str:
    """Normaliza fechas DD/MM/YYYY o YYYY-MM-DD a YYYY-MM-DD."""
    valor = (valor or "").strip()
    if not valor:
        return ""
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%m/%d/%Y", "%d/%m/%y"):
        try:
            from datetime import datetime as _dt
            return _dt.strptime(valor, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return valor[:10]


# ── Procesadores ─────────────────────────────────────────────────────────────

def _procesar_csvs(predecir, ya_existentes: set[str], f_out, ahora: str) -> tuple[int, int, int]:
    nuevos = revisados = sin_pred = 0

    for liga, patrones in _CSV_LIGAS.items():
        archivos: list[Path] = []
        disponibles = iter_csv_football_data() + iter_csv_api_football()
        for patron in patrones:
            archivos.extend(sorted(p for p in disponibles if fnmatch(p.name, patron)))

        for archivo in archivos:
            try:
                with archivo.open(encoding="utf-8", errors="ignore", newline="") as fp:
                    for row in csv.DictReader(fp):
                        # Detectar esquema Football-Data vs historico propio
                        if "HomeTeam" in row:
                            home = (row.get("HomeTeam") or "").strip()
                            away = (row.get("AwayTeam") or "").strip()
                            fthg = row.get("FTHG", "").strip()
                            ftag = row.get("FTAG", "").strip()
                            fecha_raw = row.get("Date", "").strip()
                        elif "equipo_local_id" in row:
                            home = (row.get("equipo_local_id") or "").strip()
                            away = (row.get("equipo_visitante_id") or "").strip()
                            fthg = row.get("goles_local", "").strip()
                            ftag = row.get("goles_visitante", "").strip()
                            fecha_raw = row.get("fecha_utc", "").strip()
                        else:
                            continue

                        if not home or not away or not fthg or not ftag:
                            continue
                        try:
                            gl, gv = float(fthg), float(ftag)
                        except ValueError:
                            continue

                        fecha = _parse_fecha_csv(fecha_raw)
                        fid = f"retroactivo:csv:{archivo.stem}:{fecha}:{home}:{away}"
                        revisados += 1

                        if fid in ya_existentes:
                            continue

                        try:
                            pred = predecir(liga, home, away)
                        except Exception:
                            pred = None

                        if not pred:
                            sin_pred += 1
                            continue

                        rec = _registro(fid, liga, fecha, home, away, gl, gv, pred, ahora)
                        f_out.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        ya_existentes.add(fid)
                        nuevos += 1
            except Exception:
                continue

    return nuevos, revisados, sin_pred


def _procesar_cache_api(predecir, ya_existentes: set[str], f_out, ahora: str) -> tuple[int, int, int]:
    nuevos = revisados = sin_pred = 0

    for archivo in iter_cache_api_football():
        stem = archivo.stem
        liga = None
        for prefijo, nombre in _CACHE_API_LIGAS.items():
            if stem.startswith(prefijo):
                liga = nombre
                break
        if not liga:
            continue

        try:
            items = json.loads(archivo.read_text(encoding="utf-8"))
        except Exception:
            continue

        for item in items:
            estado = item.get("fixture", {}).get("status", {}).get("short", "")
            if estado not in _CACHE_API_ESTADOS:
                continue

            home = item.get("teams", {}).get("home", {}).get("name", "")
            away = item.get("teams", {}).get("away", {}).get("name", "")
            fecha = str(item.get("fixture", {}).get("date", ""))[:10]
            fid   = f"retroactivo:api:{item.get('fixture', {}).get('id', '')}"
            revisados += 1

            if fid in ya_existentes:
                continue

            try:
                gl = float(item.get("goals", {}).get("home") or 0)
                gv = float(item.get("goals", {}).get("away") or 0)
            except Exception:
                continue

            try:
                pred = predecir(liga, home, away)
            except Exception:
                pred = None

            if not pred:
                sin_pred += 1
                continue

            rec = _registro(fid, liga, fecha, home, away, gl, gv, pred, ahora)
            f_out.write(json.dumps(rec, ensure_ascii=False) + "\n")
            ya_existentes.add(fid)
            nuevos += 1

    return nuevos, revisados, sin_pred


# ── Función principal ─────────────────────────────────────────────────────────

def poblar_historico(progress_cb=None, force: bool = False) -> dict:
    """
    Procesa CSVs históricos + cache_api y puebla resultados_historico.jsonl.

    Args:
        force: Si True, borra el log existente y reprocesa todo desde cero
               usando el predictor Dixon-Coles actualizado.
    """
    motor_dir = str(ROOT / "motor")
    if motor_dir not in sys.path:
        sys.path.insert(0, motor_dir)

    # Usar DC-MLE sin ajuste de forma (evita data leakage en retroactivo)
    # La forma reciente se aplica solo en predicciones en vivo (aplicar_forma=True por defecto)
    def predecir(liga: str, local: str, visitante: str):
        try:
            from motor.predictor_avanzado import predecir as dc_predecir
            resultado = dc_predecir(
                liga=liga, local=local, visitante=visitante,
                aplicar_forma=False,  # sin forma en retroactivo: data leakage
            )
            if resultado:
                return resultado
        except Exception:
            pass
        try:
            from motor.api_football import _prediccion_desde_historico
            return _prediccion_desde_historico(liga, local, visitante)
        except Exception:
            return None

    if force and RESULTS_LOG.exists():
        RESULTS_LOG.unlink()
        if progress_cb:
            progress_cb(2, "Log borrado — reprocesando con predictor DC-MLE…")

    TRACKING_DIR.mkdir(parents=True, exist_ok=True)
    ya_existentes = _ids_existentes()
    ahora = datetime.now(timezone.utc).isoformat()

    nuevos = revisados = sin_pred = 0

    with RESULTS_LOG.open("a", encoding="utf-8") as f_out:

        if progress_cb:
            progress_cb(5, "Procesando CSVs históricos (29 000+ partidos)…")

        n, r, s = _procesar_csvs(predecir, ya_existentes, f_out, ahora)
        nuevos   += n
        revisados+= r
        sin_pred += s

        if progress_cb:
            progress_cb(75, f"CSVs: {n} nuevos de {r} revisados. Procesando cache API…")

        n, r, s = _procesar_cache_api(predecir, ya_existentes, f_out, ahora)
        nuevos   += n
        revisados+= r
        sin_pred += s

    if progress_cb:
        progress_cb(100, f"Completado — {nuevos} registros nuevos")

    return {
        "nuevos":         nuevos,
        "revisados":      revisados,
        "sin_prediccion": sin_pred,
        "total_log":      len(ya_existentes),
    }
