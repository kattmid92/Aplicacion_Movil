# -*- coding: utf-8 -*-
"""
Calibrador de probabilidades por grupo de liga.

Entrena temperature scaling separado para 4 grupos de ligas:
  - top5: Premier, La Liga, Bundesliga, Serie A, Ligue 1
  - europa_sec: Championship, Eredivisie, Primeira Liga, Jupiler Pro League
  - sudamerica: Brasileirao, Libertadores, Sudamericana, Liga 1 Perú
  - otras: MLS, Mundial, Copa América, etc.

Cada grupo tiene su propio temperatura T que corrige la sobreconfianza.
"""
from __future__ import annotations

import json
import math
import pickle
from pathlib import Path
from typing import Optional

ROOT        = Path(__file__).resolve().parent.parent
RESULTS_LOG = ROOT / "datos" / "tracking" / "resultados_historico.jsonl"
CAL_PATH    = ROOT / "datos" / "calibrador_por_liga.pkl"

# Agrupación de ligas
_GRUPOS: dict[str, list[str]] = {
    "top5": [
        "Premier League", "Premier League (Inglaterra)",
        "La Liga", "La Liga (España)",
        "Bundesliga", "Bundesliga (Alemania)",
        "Serie A", "Serie A (Italia)",
        "Ligue 1", "Ligue 1 (Francia)",
        "Champions League",
    ],
    "europa_sec": [
        "Championship", "Championship (Inglaterra)",
        "Eredivisie", "Eredivisie (Paises Bajos)",
        "Primeira Liga", "Primeira Liga (Portugal)",
        "Jupiler Pro League", "Jupiler Pro League (Belgica)",
        "La Liga 2", "La Liga 2 (España)",
        "Bundesliga 2", "Bundesliga 2 (Alemania)",
        "Serie B", "Ligue 2",
        "Europa League", "Conference League",
        "Premiership (Escocia)",
    ],
    "sudamerica": [
        "Brasileirao", "Brasileirao (Brasil)",
        "Copa Libertadores", "Copa Sudamericana",
        "Liga 1 (Perú)", "Liga 1 (Peru)",
        "Primera Division (Argentina)",
        "Primera Division (Chile)", "Primera Division (Uruguay)",
        "Primera A (Colombia)", "Liga Pro (Ecuador)",
        "MLS (Estados Unidos)", "Liga MX (Mexico)",
        "Copa América", "Copa America",
    ],
}

_TEMPERATURAS_DEFAULT: dict[str, float] = {
    "top5":       0.90,
    "europa_sec": 0.95,
    "sudamerica": 1.00,
    "otras":      1.00,
}

# Cache en memoria
_temperaturas: dict[str, float] = {}
_cargado: bool = False


def _grupo_de_liga(liga: str) -> str:
    liga_low = liga.lower()
    for grupo, ligas in _GRUPOS.items():
        for l in ligas:
            if l.lower() == liga_low or l.lower() in liga_low or liga_low in l.lower():
                return grupo
    return "otras"


def _cargar() -> None:
    global _temperaturas, _cargado
    if _cargado:
        return
    if CAL_PATH.exists():
        try:
            data = pickle.loads(CAL_PATH.read_bytes())
            _temperaturas = data.get("temperaturas", {})
        except Exception:
            _temperaturas = {}
    if not _temperaturas:
        _temperaturas = dict(_TEMPERATURAS_DEFAULT)
    _cargado = True


def _softmax_temp(pl: float, pe: float, pv: float, T: float) -> tuple[float, float, float]:
    eps = 1e-9
    ll = math.log(max(pl, eps)) / T
    le = math.log(max(pe, eps)) / T
    lv = math.log(max(pv, eps)) / T
    m = max(ll, le, lv)
    el, ee, ev = math.exp(ll - m), math.exp(le - m), math.exp(lv - m)
    t = el + ee + ev
    return el / t, ee / t, ev / t


def calibrar(pl: float, pe: float, pv: float, liga: str = "") -> tuple[float, float, float]:
    """
    Aplica calibración por grupo de liga.
    Si la liga no se reconoce, usa temperatura global (1.0 = sin cambio).
    """
    _cargar()
    grupo = _grupo_de_liga(liga)
    T = _temperaturas.get(grupo, 1.0)
    if abs(T - 1.0) < 0.01:
        return pl, pe, pv
    return _softmax_temp(pl, pe, pv, T)


def entrenar(min_registros: int = 200) -> dict:
    """
    Entrena temperature scaling separado para cada grupo de liga.
    Lee resultados_historico.jsonl.
    """
    from scipy.optimize import minimize_scalar  # type: ignore

    if not RESULTS_LOG.exists():
        return {"error": "No hay historial de resultados"}

    # Agrupar resultados
    grupos_data: dict[str, list[tuple[float, float, float, str]]] = {
        g: [] for g in list(_GRUPOS.keys()) + ["otras"]
    }

    for line in RESULTS_LOG.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            r = json.loads(line)
            pl = float(r.get("pl", 0))
            pe = float(r.get("pe", 0))
            pv = float(r.get("pv", 0))
            res = str(r.get("resultado_real", ""))
            liga = str(r.get("liga", ""))
            if not (pl > 0 and pe > 0 and pv > 0 and res in ("1", "x", "2")):
                continue
            grupo = _grupo_de_liga(liga)
            grupos_data[grupo].append((pl, pe, pv, res))
        except Exception:
            continue

    nuevas_temperaturas = {}
    reporte = {}

    for grupo, datos in grupos_data.items():
        if len(datos) < min_registros:
            nuevas_temperaturas[grupo] = _TEMPERATURAS_DEFAULT.get(grupo, 1.0)
            reporte[grupo] = {"n": len(datos), "T": nuevas_temperaturas[grupo], "status": "default (pocos datos)"}
            continue

        def nll(T):
            total = 0.0
            for pl, pe, pv, res in datos:
                cl, ce, cv = _softmax_temp(pl, pe, pv, T)
                p = cl if res == "1" else (ce if res == "x" else cv)
                total -= math.log(max(p, 1e-9))
            return total / len(datos)

        result = minimize_scalar(nll, bounds=(0.5, 2.0), method="bounded")
        T_opt = round(float(result.x), 4)
        nuevas_temperaturas[grupo] = T_opt
        reporte[grupo] = {"n": len(datos), "T": T_opt, "nll": round(result.fun, 6), "status": "entrenado"}

    global _temperaturas, _cargado
    _temperaturas = nuevas_temperaturas
    _cargado = True

    ROOT.joinpath("datos").mkdir(exist_ok=True)
    CAL_PATH.write_bytes(pickle.dumps({"temperaturas": nuevas_temperaturas}))

    return {"temperaturas": nuevas_temperaturas, "detalle": reporte}


def invalidar_cache() -> None:
    global _cargado
    _cargado = False
    _temperaturas.clear()
