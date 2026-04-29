# -*- coding: utf-8 -*-
"""
Predictor avanzado — pipeline principal de predicción en vivo.

Mejoras sobre el Poisson simplificado:
  1. Dixon-Coles con parámetros MLE entrenados sobre 10 años con decay temporal
     (581 equipos, half-life=365 días)
  2. Ensemble Dixon-Coles + Poisson Bivariado (65/35 cuando ambos disponibles)
  3. Blend con cuotas de mercado reales (Bet365/Avg) cuando están disponibles
  4. Ajuste de forma reciente (últimos 5 partidos de cada equipo)
  5. Normalización de alias de equipos
  6. Fallback graceful para equipos desconocidos

Referencia blend cuotas: Štrumbelj & Šikonja (2010), Pinnacle market efficiency.
"""
from __future__ import annotations

import json
import logging
import math
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
_LOGGER = logging.getLogger(__name__)

_DC_PATH  = ROOT / "datos" / "parametros_dixon_coles.json"
_POI_PATH = ROOT / "datos" / "parametros_poisson.json"

# Peso del mercado en el blend (literatura: 30–40% para mercados líquidos)
_PESO_MERCADO = 0.38

# Peso del Poisson en el ensemble interno DC+Poisson
_PESO_POISSON = 0.30   # 70% DC + 30% Poisson

# Máximo de goles en la matriz de probabilidades
_MAX_G = 10

# Aliases de normalización de nombres de equipos (variantes → nombre canónico)
_ALIASES: dict[str, str] = {
    # Alemania
    "bayer munchen": "Bayern Munich",
    "fc bayern": "Bayern Munich",
    "fc bayern munich": "Bayern Munich",
    "borussia m.gladbach": "M'gladbach",
    "b. monchengladbach": "M'gladbach",
    "rb leipzig": "RB Leipzig",
    "red bull leipzig": "RB Leipzig",
    "bayer leverkusen": "Leverkusen",
    # España
    "atletico de madrid": "Atletico Madrid",
    "atletico madrid": "Atletico Madrid",
    "real sociedad": "Sociedad",
    "athletic club": "Athletic Club",
    "athletic bilbao": "Athletic Club",
    "rcd mallorca": "Mallorca",
    "rcd espanyol": "Espanyol",
    "deportivo alaves": "Alaves",
    # Inglaterra
    "manchester city": "Man City",
    "manchester united": "Man United",
    "man utd": "Man United",
    "tottenham hotspur": "Tottenham",
    "tottenham": "Tottenham",
    "spurs": "Tottenham",
    "west bromwich albion": "West Brom",
    "west brom": "West Brom",
    "sheffield united": "Sheffield United",
    "sheffield utd": "Sheffield United",
    "brighton & hove albion": "Brighton",
    "brighton and hove albion": "Brighton",
    "queens park rangers": "QPR",
    "wolverhampton": "Wolves",
    "wolverhampton wanderers": "Wolves",
    "newcastle united": "Newcastle",
    "nottingham forest": "Nott'm Forest",
    "nottm forest": "Nott'm Forest",
    # Italia
    "inter milan": "Inter",
    "internazionale": "Inter",
    "ac milan": "Milan",
    "as roma": "Roma",
    "ss lazio": "Lazio",
    "hellas verona": "Verona",
    "udinese calcio": "Udinese",
    # Francia
    "paris saint-germain": "Paris SG",
    "paris saint germain": "Paris SG",
    "psg": "Paris SG",
    "olympique de marseille": "Marseille",
    "olympique lyonnais": "Lyon",
    "as saint-etienne": "St Etienne",
    "as monaco": "Monaco",
    # Portugal
    "sporting cp": "Sp Lisbon",
    "sporting lisbon": "Sp Lisbon",
    "sporting clube de portugal": "Sp Lisbon",
    "sl benfica": "Benfica",
    "fc porto": "Porto",
    "vitoria sc": "Vitoria SC",
    "vitoria guimaraes": "Vitoria SC",
    # Países Bajos
    "ajax amsterdam": "Ajax",
    "psv eindhoven": "PSV Eindhoven",
    "feyenoord rotterdam": "Feyenoord",
    "az alkmaar": "AZ Alkmaar",
    # Bélgica
    "club brugge": "Club Brugge",
    "rsc anderlecht": "Anderlecht",
    "krc genk": "Genk",
    "union saint-gilloise": "Union Saint Gilloise",
    "st. gilloise": "Union Saint Gilloise",
    "union sg": "Union Saint Gilloise",
}


# ── Carga de parámetros ───────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def _params_dc() -> dict:
    if not _DC_PATH.exists():
        return {}
    try:
        return json.loads(_DC_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


@lru_cache(maxsize=1)
def _params_poi() -> dict:
    if not _POI_PATH.exists():
        return {}
    try:
        return json.loads(_POI_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


# ── Normalización de nombres ──────────────────────────────────────────────────

def _normalizar(nombre: str) -> str:
    return nombre.lower().strip()


def _resolver_alias(nombre: str) -> str:
    """Resuelve alias: devuelve el nombre canónico si existe, sino el original."""
    norm = _normalizar(nombre)
    return _ALIASES.get(norm, nombre)


def _lookup(nombre: str, tabla: dict) -> Optional[float]:
    """Busca nombre en tabla con: exacto → alias → lower → None."""
    if nombre in tabla:
        return float(tabla[nombre])
    # Intentar alias
    alias = _resolver_alias(nombre)
    if alias != nombre and alias in tabla:
        return float(tabla[alias])
    # Búsqueda case-insensitive
    norm = _normalizar(nombre)
    for k, v in tabla.items():
        if _normalizar(k) == norm:
            return float(v)
    # Búsqueda parcial (equipo en subcadena)
    for k, v in tabla.items():
        if norm in _normalizar(k) or _normalizar(k) in norm:
            if len(min(norm, _normalizar(k), key=len)) >= 5:  # mínimo 5 chars
                return float(v)
    return None


# ── Helpers matemáticos ───────────────────────────────────────────────────────

def _pmf_poisson(k: int, lam: float) -> float:
    if lam <= 0:
        return 1.0 if k == 0 else 0.0
    return math.exp(-lam) * (lam ** k) / math.factorial(k)


def _tau_dc(gh: int, ga: int, lh: float, la: float, rho: float) -> float:
    """Factor de corrección Dixon-Coles para scores bajos."""
    if gh == 0 and ga == 0:
        return 1 - lh * la * rho
    if gh == 0 and ga == 1:
        return 1 + lh * rho
    if gh == 1 and ga == 0:
        return 1 + la * rho
    if gh == 1 and ga == 1:
        return 1 - rho
    return 1.0


def _matriz_dc(lh: float, la: float, rho: float) -> list[list[float]]:
    """Matriz de probabilidades de marcadores con corrección Dixon-Coles."""
    mat = []
    for i in range(_MAX_G + 1):
        fila = []
        for j in range(_MAX_G + 1):
            p = _pmf_poisson(i, lh) * _pmf_poisson(j, la)
            p *= _tau_dc(i, j, lh, la, rho)
            fila.append(max(p, 0.0))
        mat.append(fila)
    total = sum(p for fila in mat for p in fila)
    if total > 0:
        mat = [[p / total for p in fila] for fila in mat]
    return mat


def _probs_de_matriz(mat: list[list[float]]) -> tuple[float, float, float, float, float]:
    """Extrae p_local, p_empate, p_visitante, over25, btts de la matriz."""
    pl = pe = pv = over25 = btts = 0.0
    for i, fila in enumerate(mat):
        for j, p in enumerate(fila):
            if i > j:
                pl += p
            elif i == j:
                pe += p
            else:
                pv += p
            if i + j > 2.5:
                over25 += p
            if i >= 1 and j >= 1:
                btts += p
    return pl, pe, pv, over25, btts


# ── Lambdas DC ────────────────────────────────────────────────────────────────

def _lambdas_dc(home: str, away: str, dc: dict) -> tuple[float, float, bool, bool]:
    """
    Calcula lambdas con parámetros Dixon-Coles.
    Returns: (lh, la, home_encontrado, away_encontrado)
    """
    ataque  = dc.get("ataque", {})
    defensa = dc.get("defensa", {})
    gamma   = float(dc.get("ventaja_local", 0.20))

    alpha_h = _lookup(home, ataque)
    beta_h  = _lookup(home, defensa)
    alpha_a = _lookup(away, ataque)
    beta_a  = _lookup(away, defensa)

    home_ok = alpha_h is not None
    away_ok = alpha_a is not None

    alpha_h = alpha_h if alpha_h is not None else 0.0
    beta_h  = beta_h  if beta_h  is not None else 0.0
    alpha_a = alpha_a if alpha_a is not None else 0.0
    beta_a  = beta_a  if beta_a  is not None else 0.0

    lh = math.exp(alpha_h - beta_a + gamma)
    la = math.exp(alpha_a - beta_h)

    lh = max(0.18, min(5.0, lh))
    la = max(0.14, min(4.5, la))
    return lh, la, home_ok, away_ok


# ── Lambdas Poisson ───────────────────────────────────────────────────────────

def _lambdas_poi(home: str, away: str, poi: dict) -> Optional[tuple[float, float]]:
    """Calcula lambdas con parámetros Poisson bivariado."""
    atq  = poi.get("tasa_ataque", {})
    dfs  = poi.get("tasa_defensa", {})
    vent = float(poi.get("ventaja_local", 0.30))
    med  = float(poi.get("media_global", 1.5))

    a_h = _lookup(home, atq)
    d_h = _lookup(home, dfs)
    a_a = _lookup(away, atq)
    d_a = _lookup(away, dfs)

    if a_h is None and a_a is None:
        return None

    a_h = a_h if a_h is not None else med
    d_a = d_a if d_a is not None else med
    a_a = a_a if a_a is not None else med
    d_h = d_h if d_h is not None else med

    # Formula Poisson: lambda_local = media_global * (atq_h/med) * (def_a/med) * (1 + vent/med)
    lh = med * (a_h / med) * (d_a / med) * (1.0 + vent / med)
    la = med * (a_a / med) * (d_h / med)

    lh = max(0.18, min(5.0, lh))
    la = max(0.14, min(4.5, la))
    return lh, la


# ── Blend con cuotas de mercado ───────────────────────────────────────────────

def _blend_mercado(
    pl: float, pe: float, pv: float,
    cuota_l: Optional[float], cuota_e: Optional[float], cuota_v: Optional[float],
    peso: float = _PESO_MERCADO,
) -> tuple[float, float, float]:
    if not (cuota_l and cuota_e and cuota_v):
        return pl, pe, pv
    try:
        ql, qe, qv = float(cuota_l), float(cuota_e), float(cuota_v)
        if ql <= 1 or qe <= 1 or qv <= 1:
            return pl, pe, pv
        raw_l, raw_e, raw_v = 1/ql, 1/qe, 1/qv
        total = raw_l + raw_e + raw_v
        if total <= 0:
            return pl, pe, pv
        ml, me, mv = raw_l / total, raw_e / total, raw_v / total
    except Exception:
        return pl, pe, pv

    bl = (1 - peso) * pl + peso * ml
    be = (1 - peso) * pe + peso * me
    bv = (1 - peso) * pv + peso * mv
    t  = bl + be + bv
    return bl / t, be / t, bv / t


# ── Ensemble interno DC + Poisson ─────────────────────────────────────────────

def _ensemble_dc_poi(
    pl_dc: float, pe_dc: float, pv_dc: float,
    lh_dc: float, la_dc: float,
    home: str, away: str, poi: dict,
    peso_poi: float = _PESO_POISSON,
) -> tuple[float, float, float]:
    """
    Mezcla DC con Poisson bivariado para mayor robustez.
    Solo aplica cuando Poisson tiene datos para al menos uno de los equipos.
    """
    if not poi or peso_poi <= 0:
        return pl_dc, pe_dc, pv_dc

    lambdas = _lambdas_poi(home, away, poi)
    if not lambdas:
        return pl_dc, pe_dc, pv_dc

    lh_p, la_p = lambdas
    # Poisson simple (sin corrección Dixon-Coles para el blend)
    mat_p = []
    for i in range(_MAX_G + 1):
        fila = [_pmf_poisson(i, lh_p) * _pmf_poisson(j, la_p) for j in range(_MAX_G + 1)]
        mat_p.append(fila)
    total = sum(p for fila in mat_p for p in fila)
    if total > 0:
        mat_p = [[p / total for p in fila] for fila in mat_p]

    pl_p = pe_p = pv_p = 0.0
    for i, fila in enumerate(mat_p):
        for j, p in enumerate(fila):
            if i > j:
                pl_p += p
            elif i == j:
                pe_p += p
            else:
                pv_p += p

    # Blend
    w_dc = 1.0 - peso_poi
    bl = w_dc * pl_dc + peso_poi * pl_p
    be = w_dc * pe_dc + peso_poi * pe_p
    bv = w_dc * pv_dc + peso_poi * pv_p
    t  = bl + be + bv
    if t <= 0:
        return pl_dc, pe_dc, pv_dc
    return bl / t, be / t, bv / t


# ── Función principal ─────────────────────────────────────────────────────────

def predecir(
    liga:       str,
    local:      str,
    visitante:  str,
    cuota_l:    Optional[float] = None,
    cuota_e:    Optional[float] = None,
    cuota_v:    Optional[float] = None,
    aplicar_forma: bool = True,
    fixture_id: Optional[str] = None,
    arbitro:    Optional[str] = None,
    ciudad:     Optional[str] = None,
    fecha_utc:  Optional[datetime] = None,
    **kwargs,   # cuota_over25, cuota_under25, _pesos_override
) -> Optional[dict]:
    """
    Genera predicción 1X2 + mercados secundarios.

    Pipeline completo (16 pasos):
      1.  DC-MLE (581 equipos, decay 365d) → lambdas base
      2.  Forma reciente ELO-ponderada (últimos 5 partidos, ±9%)
      2b. Blend xG Understat (top 5 ligas europeas, 30%)
      2c. Blend xG CSV proxy HST/AST (todas las ligas, 25%)
      2d. Fatiga / días de descanso (±9%)
      2e. Alineaciones ESPN (cuando fixture_id disponible)
      2f. Factor árbitro (over_rate / home_bias, ±3%)
      2g. Ventaja local específica por equipo (±4%)
      2h. Altitud (visitante −8%/1000m sobre 1800m)
      2i. Clima Open-Meteo (lluvia/viento, hasta −12%)
      3.  Matriz Dixon-Coles con corrección rho
      4.  Ensemble DC + Poisson bivariado (70/30)
      4b. Blend XGBoost standalone (75/25 si modelo entrenado)
      5.  Blend cuotas de mercado (38% peso mercado)
      5b. Ajuste H2H (±5%, mín. 3 partidos)
      5c. Factor motivación tabla de posiciones ESPN
      6.  Calibración por grupo de liga (temperature scaling)
      7.  Nivel de confianza

    Parámetros opcionales nuevos:
      arbitro   — nombre del árbitro (para ajuste de lambda)
      ciudad    — ciudad del estadio (para altitud y clima)
      fecha_utc — datetime UTC del partido (para clima)

    Returns:
        Dict con pl, pe, pv, over25, btts, lambda_local, lambda_visitante,
        confianza, origen_prob y metadatos. None si no hay datos suficientes.
    """
    dc  = _params_dc()
    poi = _params_poi()

    # ── Paso 1: lambdas DC ────────────────────────────────────────────────────
    lh = la = None
    rho = 0.0
    origen = "dc_mle"
    home_ok = away_ok = False

    if dc:
        lh, la, home_ok, away_ok = _lambdas_dc(local, visitante, dc)
        rho = float(dc.get("rho", 0.0))

    # Fallback total: Poisson histórico
    if lh is None or la is None:
        if poi:
            lambdas = _lambdas_poi(local, visitante, poi)
            if lambdas:
                lh, la = lambdas
                rho = 0.0
                origen = "poisson_fallback"
        if lh is None or la is None:
            try:
                from motor.api_football import _prediccion_desde_historico
                return _prediccion_desde_historico(liga, local, visitante)
            except Exception:
                return None

    # ── Paso 2: forma reciente ────────────────────────────────────────────────
    origen_forma = ""
    if aplicar_forma:
        try:
            from motor.forma_reciente import obtener_factores_forma
            f_l, f_v = obtener_factores_forma(local, visitante, n=5)
            if f_l != 1.0 or f_v != 1.0:
                lh = max(0.18, min(5.0, lh * f_l))
                la = max(0.14, min(4.5, la * f_v))
                origen_forma = "_forma"
        except Exception:
            pass

    # ── Paso 2b: xG blend (Understat) ────────────────────────────────────────
    if aplicar_forma:
        try:
            from motor.estimador_xg import blend_xg_lambda
            lh = blend_xg_lambda(lh, local,     liga, como_local=True)
            la = blend_xg_lambda(la, visitante, liga, como_local=False)
        except Exception:
            pass

    # ── Paso 2c: fatiga / días de descanso ───────────────────────────────────
    if aplicar_forma:
        try:
            from motor.descanso import obtener_factores_descanso
            fd_l, fd_v = obtener_factores_descanso(local, visitante)
            lh = max(0.18, min(5.0, lh * fd_l))
            la = max(0.14, min(4.5, la * fd_v))
        except Exception:
            pass

    # ── Paso 2d: alineaciones ESPN ───────────────────────────────────────────
    if aplicar_forma and fixture_id:
        try:
            from motor.scraper_alineaciones import obtener_factor_alineacion
            fa_l, fa_v = obtener_factor_alineacion(fixture_id)
            lh = max(0.18, min(5.0, lh * fa_l))
            la = max(0.14, min(4.5, la * fa_v))
        except Exception:
            pass

    # ── Paso 2e: xG proxy CSV (HST/AST) ──────────────────────────────────────
    if aplicar_forma:
        try:
            from motor.xg_csv import blend_xg_csv
            lh = blend_xg_csv(lh, local,     como_local=True)
            la = blend_xg_csv(la, visitante, como_local=False)
        except Exception:
            pass

    # ── Paso 2e2: córners proxy (HC/AC) ──────────────────────────────────────
    if aplicar_forma:
        try:
            from motor.corners import blend_corners
            lh = blend_corners(lh, local,     como_local=True)
            la = blend_corners(la, visitante, como_local=False)
        except Exception:
            pass

    # ── Paso 2e3: forma específica local/visitante ────────────────────────────
    if aplicar_forma:
        try:
            from motor.racha_especifica import obtener_factores_racha
            fr_l, fr_v = obtener_factores_racha(local, visitante)
            if fr_l != 1.0 or fr_v != 1.0:
                lh = max(0.18, min(5.0, lh * fr_l))
                la = max(0.14, min(4.5, la * fr_v))
        except Exception:
            pass

    # ── Paso 2e3b: clean sheets defensivo ────────────────────────────────────
    if aplicar_forma:
        try:
            from motor.racha_especifica import obtener_factor_cs_defensivo
            # Si local tiene alta tasa CS en casa → reduce la (rival ataca menos)
            f_cs_l = obtener_factor_cs_defensivo(local,     como_local=True)
            # Si visitante tiene alta tasa CS fuera → reduce lh
            f_cs_v = obtener_factor_cs_defensivo(visitante, como_local=False)
            lh = max(0.18, min(5.0, lh * f_cs_v))
            la = max(0.14, min(4.5, la * f_cs_l))
        except Exception:
            pass

    # ── Paso 2e4: halftime factor (over/under calibration) ────────────────────
    if aplicar_forma:
        try:
            from motor.halftime import ajustar_lambda_ht
            lh = ajustar_lambda_ht(lh, local,     como_local=True)
            la = ajustar_lambda_ht(la, visitante, como_local=False)
        except Exception:
            pass

    # ── Paso 2e5: importancia jugadores (alineaciones ESPN) ──────────────────
    if aplicar_forma and fixture_id:
        try:
            from motor.importancia_jugadores import obtener_factores_importancia
            fi_l, fi_v = obtener_factores_importancia(local, visitante, fixture_id)
            lh = max(0.18, min(5.0, lh * fi_l))
            la = max(0.14, min(4.5, la * fi_v))
        except Exception:
            pass

    # ── Paso 2f: factor árbitro ───────────────────────────────────────────────
    _factor_arb_lambda = 1.0
    _factor_arb_home   = 1.0
    if aplicar_forma and arbitro:
        try:
            from motor.arbitro import obtener_factor_arbitro
            arb = obtener_factor_arbitro(arbitro)
            _factor_arb_lambda = arb.get("factor_lambda", 1.0)
            _factor_arb_home   = arb.get("factor_home",   1.0)
            lh = max(0.18, min(5.0, lh * _factor_arb_lambda * _factor_arb_home))
            la = max(0.14, min(4.5, la * _factor_arb_lambda))
        except Exception:
            pass

    # ── Paso 2g: ventaja local específica por equipo ──────────────────────────
    if aplicar_forma:
        try:
            from motor.ventaja_local_equipo import obtener_factor_ventaja_local
            f_vl = obtener_factor_ventaja_local(local)
            lh = max(0.18, min(5.0, lh * f_vl))
        except Exception:
            pass

    # ── Paso 2h: altitud ──────────────────────────────────────────────────────
    if ciudad:
        try:
            from motor.altitud import obtener_factores_altitud
            f_alt_l, f_alt_v = obtener_factores_altitud(local, visitante, ciudad)
            lh = max(0.18, min(5.0, lh * f_alt_l))
            la = max(0.14, min(4.5, la * f_alt_v))
        except Exception:
            pass

    # ── Paso 2i: clima Open-Meteo ─────────────────────────────────────────────
    if aplicar_forma:
        try:
            from scrapers.clima import obtener_factor_clima_liga
            f_clima_l, f_clima_v = obtener_factor_clima_liga(liga, fecha_utc)
            lh = max(0.18, min(5.0, lh * f_clima_l))
            la = max(0.14, min(4.5, la * f_clima_v))
        except Exception:
            pass

    # ── Paso 3: matriz DC ─────────────────────────────────────────────────────
    mat = _matriz_dc(lh, la, rho)
    pl, pe, pv, over25, btts = _probs_de_matriz(mat)
    t = pl + pe + pv
    if t <= 0:
        return None
    pl, pe, pv = pl / t, pe / t, pv / t

    # ── Paso 4: ensemble DC + Poisson ─────────────────────────────────────────
    if poi and (home_ok or away_ok):
        pl, pe, pv = _ensemble_dc_poi(pl, pe, pv, lh, la, local, visitante, poi)
        if origen == "dc_mle":
            origen = "dc_poi_ensemble"

    # ── Paso 4b: blend XGBoost standalone ────────────────────────────────────
    try:
        from motor.xgb_standalone import blend_con_dc
        from motor.optimizador_ensemble import cargar_pesos
        pesos_override = kwargs.get("_pesos_override")
        pesos = pesos_override if pesos_override else cargar_pesos()
        w_xgb = float(pesos.get("w_xgb", 0.25))
        pl, pe, pv = blend_con_dc(pl, pe, pv, local, visitante,
                                   peso_xgb=w_xgb, liga=liga,
                                   avg_h=cuota_l, avg_d=cuota_e, avg_v=cuota_v,
                                   ahh=kwargs.get("ahh") or kwargs.get("AHh") or kwargs.get("AHCh"))
        origen += "_xgb"
    except Exception:
        pass

    # ── Paso 5: blend cuotas de mercado ──────────────────────────────────────
    tiene_cuotas = bool(cuota_l and cuota_e and cuota_v)
    pl, pe, pv = _blend_mercado(pl, pe, pv, cuota_l, cuota_e, cuota_v)

    # Paso 5d: Asian Handicap como senal adicional de dominio esperado.
    ahh_valor = kwargs.get("ahh") or kwargs.get("AHh") or kwargs.get("AHCh")
    try:
        ahh = float(ahh_valor) if ahh_valor not in (None, "", "N/A") else None
    except (TypeError, ValueError):
        ahh = None
    if ahh is not None:
        ajuste_l = 1.0
        ajuste_v = 1.0
        if ahh < -1.5:
            ajuste_l = 1.03
        elif ahh > 1.0:
            ajuste_v = 1.03
        if ajuste_l != 1.0 or ajuste_v != 1.0:
            lh = max(0.18, min(5.0, lh * min(1.05, max(0.95, ajuste_l))))
            la = max(0.14, min(4.5, la * min(1.05, max(0.95, ajuste_v))))
            mat = _matriz_dc(lh, la, rho)
            pl, pe, pv, over25, btts = _probs_de_matriz(mat)
            t = pl + pe + pv
            if t > 0:
                pl, pe, pv = pl / t, pe / t, pv / t
                pl, pe, pv = _blend_mercado(pl, pe, pv, cuota_l, cuota_e, cuota_v)
            _LOGGER.debug(
                "Paso 5d: AH=%s -> ajuste local %.1f%%, visitante %.1f%%",
                ahh,
                (ajuste_l - 1.0) * 100.0,
                (ajuste_v - 1.0) * 100.0,
            )

    # ── Paso 5b: ajuste H2H ──────────────────────────────────────────────────
    h2h_info = {"n": 0, "factor_local": 1.0, "factor_visitante": 1.0}
    try:
        from motor.h2h import obtener_h2h
        h2h_info = obtener_h2h(local, visitante)
        if h2h_info["n"] >= 3:  # solo aplicar con suficiente historial
            pl = pl * h2h_info["factor_local"]
            pv = pv * h2h_info["factor_visitante"]
            t = pl + pe + pv
            pl, pe, pv = pl/t, pe/t, pv/t
    except Exception:
        pass

    # ── Paso 5c: factor motivación tabla de posiciones ESPN ───────────────────
    if aplicar_forma:
        try:
            from scrapers.tabla_espn import obtener_factor_posicion
            f_pos_l, f_pos_v = obtener_factor_posicion(local, visitante, liga)
            pl = pl * f_pos_l
            pv = pv * f_pos_v
            t  = pl + pe + pv
            pl, pe, pv = pl/t, pe/t, pv/t
        except Exception:
            pass

    # ── Paso 6: calibración por grupo de liga ─────────────────────────────────
    try:
        from motor.calibrador_liga import calibrar
        pl, pe, pv = calibrar(pl, pe, pv, liga)
    except Exception:
        pass

    # ── Paso 6b: over/under blend con mercado ─────────────────────────────────
    cuota_over25  = kwargs.get("cuota_over25")
    cuota_under25 = kwargs.get("cuota_under25")
    try:
        from motor.over_under_market import blend_over25_mercado, ajustar_btts
        over25 = blend_over25_mercado(over25, cuota_over25, cuota_under25)
        btts   = ajustar_btts(btts, local, visitante)
    except Exception:
        pass

    # ── Paso 6d: corrección de empates ───────────────────────────────────────
    try:
        from motor.correccion_empate import corregir_empate
        cuota_avg_d = kwargs.get("cuota_avg_d") or cuota_e
        pl, pe, pv = corregir_empate(pl, pe, pv, liga=liga, cuota_avg_d=cuota_avg_d)
    except Exception:
        pass

    # ── Paso 6c: top scores más probables (matriz DC) ─────────────────────────
    top_scores = []
    try:
        scores_prob = []
        for i, fila in enumerate(mat):
            for j, p in enumerate(fila):
                if p > 0.003:   # descartar scores < 0.3% de probabilidad
                    scores_prob.append((i, j, round(p, 4)))
        scores_prob.sort(key=lambda x: x[2], reverse=True)
        top_scores = [
            {"local": g_l, "visitante": g_v, "prob": prob}
            for g_l, g_v, prob in scores_prob[:5]
        ]
    except Exception:
        pass

    # ── Paso 7: nivel de confianza ────────────────────────────────────────────
    # ── Paso 7b: value betting ────────────────────────────────────────────────
    value_picks = []
    try:
        from motor.value_betting import analizar_partido as _analizar_vb
        value_picks = _analizar_vb(
            pl, pe, pv, over25, btts,
            cuota_l=cuota_l, cuota_e=cuota_e, cuota_v=cuota_v,
            cuota_over25=kwargs.get("cuota_over25"),
            cuota_under25=kwargs.get("cuota_under25"),
        )
    except Exception:
        pass
    max_p = max(pl, pe, pv)
    if tiene_cuotas:
        confianza = "alta" if max_p >= 0.55 else ("media" if max_p >= 0.44 else "baja")
    else:
        confianza = "alta" if max_p >= 0.60 else ("media" if max_p >= 0.48 else "baja")

    origen_final = origen + ("_mercado" if tiene_cuotas else "") + origen_forma

    return {
        "pl":               round(pl,     6),
        "pe":               round(pe,     6),
        "pv":               round(pv,     6),
        "over25":           round(over25, 6),
        "btts":             round(btts,   6),
        "lambda_local":     round(lh,     6),
        "lambda_visitante": round(la,     6),
        "confianza":        confianza,
        "origen_prob":      origen_final,
        "h2h_n":            h2h_info.get("n", 0),
        "h2h_dom":          h2h_info.get("dominancia", 0.5),
        "top_scores":       top_scores,
        "value_picks":      value_picks,
    }


def recargar_parametros() -> None:
    """Invalida la caché de parámetros para forzar recarga tras reentrenamiento."""
    _params_dc.cache_clear()
    _params_poi.cache_clear()
    try:
        from motor.forma_reciente import invalidar_cache
        invalidar_cache()
    except Exception:
        pass
    try:
        from motor.elo import invalidar_cache as _ic
        _ic()
    except Exception:
        pass
    try:
        from motor.h2h import invalidar_cache as _ic2
        _ic2()
    except Exception:
        pass
    try:
        from motor.descanso import invalidar_cache as _ic3
        _ic3()
    except Exception:
        pass
    try:
        from motor.estimador_xg import invalidar_cache as _ic4
        _ic4()
    except Exception:
        pass
    try:
        from motor.xg_csv import invalidar_cache as _ic5
        _ic5()
    except Exception:
        pass
    try:
        from motor.arbitro import invalidar_cache as _ic6
        _ic6()
    except Exception:
        pass
    try:
        from motor.ventaja_local_equipo import invalidar_cache as _ic7
        _ic7()
    except Exception:
        pass
    try:
        from motor.xgb_standalone import invalidar_cache as _ic8
        _ic8()
    except Exception:
        pass
    try:
        from motor.calibrador_liga import invalidar_cache as _ic9
        _ic9()
    except Exception:
        pass
    try:
        from motor.corners import invalidar_cache as _ic10
        _ic10()
    except Exception:
        pass
    try:
        from motor.racha_especifica import invalidar_cache as _ic11
        _ic11()
    except Exception:
        pass
    try:
        from motor.halftime import invalidar_cache as _ic12
        _ic12()
    except Exception:
        pass
    try:
        from motor.over_under_market import invalidar_cache as _ic13
        _ic13()
    except Exception:
        pass
    try:
        from motor.modelo_ht import invalidar_cache as _ic14
        _ic14()
    except Exception:
        pass
    try:
        from motor.optimizador_ensemble import invalidar_cache as _ic15
        _ic15()
    except Exception:
        pass
    try:
        from motor.importancia_jugadores import invalidar_cache as _ic16
        _ic16()
    except Exception:
        pass
    try:
        from motor.correccion_empate import invalidar_cache as _ic17
        _ic17()
    except Exception:
        pass
