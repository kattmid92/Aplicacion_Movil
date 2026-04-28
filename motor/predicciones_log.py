# -*- coding: utf-8 -*-
"""
Registro append-only de predicciones antes de que ocurran los partidos.
Se llama cada vez que el scraper guarda fixtures frescos.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

TRACKING_DIR = Path(__file__).resolve().parent.parent / "datos" / "tracking"
LOG_PATH = TRACKING_DIR / "predicciones_log.jsonl"


def _ids_existentes() -> set[str]:
    if not LOG_PATH.exists():
        return set()
    ids: set[str] = set()
    for line in LOG_PATH.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                ids.add(str(json.loads(line).get("fixture_id", "")))
            except Exception:
                pass
    return ids


def registrar_predicciones(partidos: list[dict]) -> int:
    """
    Guarda predicciones de partidos futuros con prediccion_disponible=True.
    Es idempotente: no duplica fixture_ids ya registrados.
    Retorna el número de nuevas predicciones guardadas.
    """
    TRACKING_DIR.mkdir(parents=True, exist_ok=True)
    existentes = _ids_existentes()
    nuevos = 0
    ahora = datetime.now(timezone.utc).isoformat()

    with LOG_PATH.open("a", encoding="utf-8") as f:
        for p in partidos:
            if not p.get("prediccion_disponible"):
                continue
            fid = str(p.get("fixture_id") or "")
            if not fid or fid in existentes:
                continue
            registro = {
                "fixture_id":        fid,
                "liga":              p.get("liga"),
                "fecha":             str(p.get("fecha", ""))[:10],
                "hora":              str(p.get("hora", ""))[:5],
                "local":             p.get("local"),
                "visitante":         p.get("visitante"),
                "pl":                p.get("pl"),
                "pe":                p.get("pe"),
                "pv":                p.get("pv"),
                "over25":            p.get("over25"),
                "btts":              p.get("btts"),
                "lambda_local":      p.get("lambda_local"),
                "lambda_visitante":  p.get("lambda_visitante"),
                "confianza":         p.get("confianza"),
                "origen_prob":       p.get("origen_prob"),
                "logged_at":         ahora,
            }
            f.write(json.dumps(registro, ensure_ascii=False) + "\n")
            existentes.add(fid)
            nuevos += 1

    return nuevos


def total_registros() -> int:
    if not LOG_PATH.exists():
        return 0
    return sum(1 for l in LOG_PATH.read_text(encoding="utf-8").splitlines() if l.strip())
