
"""Ingenieria de caracteristicas del Sistema Probabilistico de Futbol v3.0."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from math import asin, cos, radians, sin, sqrt
from typing import Any

import numpy as np
import pandas as pd
from loguru import logger
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from motor.base_datos import EstadisticaPartido, Partido


@dataclass(frozen=True)
class Params:
    vida_def: float
    vida_grandes: float
    vida_medianas: float
    vida_pequenas: float
    k_elo: float
    rating_base: float
    rd_max: float
    c_descanso: float
    c_7d: float
    c_14d: float
    dias_ref: float
    alt_div: float
    xg_peso: float
    goles_peso: float
    xg_min: int
    forma5: int
    forma10: int
    h2h_min: int
    h2h_anios: int
    k_contraccion: float
    viaje_div_km: float
    d7_max: float
    d14_max: float
    viaje_factor: float
    ligas_grandes: tuple[str, ...]
    ligas_medianas: tuple[str, ...]
    ligas_pequenas: tuple[str, ...]


def clamp01(x: float) -> float:
    return float(max(0.0, min(1.0, x)))


def _num(v: Any, default: float) -> float:
    try:
        if v is None:
            return float(default)
        f = float(v)
        if np.isnan(f):
            return float(default)
        return f
    except Exception:
        return float(default)


def _get(dic: dict[str, Any], *keys: str, default: Any = None) -> Any:
    for k in keys:
        if k in dic:
            return dic[k]
    return default


def _ts_utc(v: Any) -> pd.Timestamp:
    t = pd.Timestamp(v)
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


def _cfg(config: dict[str, Any]) -> Params:
    f = config.get("features", {})
    vida = f.get("vida_media_dias", {})
    elo = f.get("elo", {})
    fat = f.get("fatiga", {})
    alt = f.get("altitud", {})
    xg = f.get("xg", {})
    mom = f.get("momento", {})
    h2h = f.get("h2h", {})
    dc = config.get("dixon_coles", {})
    cal = f.get("calendario", {})
    lig = f.get("clasificacion_ligas", {})
    return Params(
        vida_def=_num(vida.get("defecto", 60), 60),
        vida_grandes=_num(vida.get("ligas_grandes", 60), 60),
        vida_medianas=_num(vida.get("ligas_medianas", 45), 45),
        vida_pequenas=_num(_get(vida, "ligas_pequenas", "ligas_pequeñas", default=35), 35),
        k_elo=_num(elo.get("factor_k", 32), 32),
        rating_base=_num(elo.get("rating_base", 1500), 1500),
        rd_max=_num(elo.get("rd_max", 350), 350),
        c_descanso=_num(fat.get("coef_descanso", 0.5), 0.5),
        c_7d=_num(fat.get("coef_7d", 0.3), 0.3),
        c_14d=_num(fat.get("coef_14d", 0.2), 0.2),
        dias_ref=_num(fat.get("dias_referencia", 7.0), 7.0),
        alt_div=_num(alt.get("divisor", 1500.0), 1500.0),
        xg_peso=_num(xg.get("peso_xg", 0.65), 0.65),
        goles_peso=_num(xg.get("peso_goles", 0.35), 0.35),
        xg_min=int(xg.get("partidos_minimos_xg", 5)),
        forma5=int(mom.get("ventana_corta", 5)),
        forma10=int(mom.get("ventana_larga", 10)),
        h2h_min=int(h2h.get("partidos_minimos", 3)),
        h2h_anios=int(_get(h2h, "anios_maximo", "años_maximo", default=5)),
        k_contraccion=_num(_get(f, "k_contraccion", default=dc.get("k_contraccion", 5)), 5),
        viaje_div_km=_num(cal.get("divisor_viaje_km", 3000.0), 3000.0),
        d7_max=_num(cal.get("max_partidos_7d", 3.0), 3.0),
        d14_max=_num(cal.get("max_partidos_14d", 5.0), 5.0),
        viaje_factor=_num(cal.get("factor_viaje", 0.3), 0.3),
        ligas_grandes=tuple(lig.get("grandes", ("ENG_PL", "ESP_D1", "ITA_A", "GER_D1", "FRA_D1"))),
        ligas_medianas=tuple(lig.get("medianas", ("POR_D1", "NED_D1", "BEL_D1", "BRA_A"))),
        ligas_pequenas=tuple(_get(lig, "pequenas", "pequeñas", default=("ARG_A", "MEX_A", "USA_MLS"))),
    )


def _vida_media(comp: str, p: Params) -> float:
    if comp in p.ligas_grandes:
        return p.vida_grandes
    if comp in p.ligas_medianas:
        return p.vida_medianas
    if comp in p.ligas_pequenas:
        return p.vida_pequenas
    return p.vida_def


def _pesos(fechas: pd.Series, corte: pd.Timestamp, vida: float) -> np.ndarray:
    if len(fechas) == 0:
        return np.array([], dtype=float)
    if vida <= 0:
        return np.ones(len(fechas), dtype=float)
    delta = (corte - fechas).dt.total_seconds().to_numpy(dtype=float) / 86400.0
    delta = np.maximum(delta, 0.0)
    return np.exp(-np.log(2.0) * delta / float(vida))


def _wmean(values: np.ndarray, w: np.ndarray) -> tuple[float, float]:
    if values.size == 0 or w.size == 0:
        return np.nan, 0.0
    m = ~np.isnan(values)
    if not np.any(m):
        return np.nan, 0.0
    v = values[m]
    p = w[m]
    s = float(np.sum(p))
    if s <= 0:
        return np.nan, 0.0
    return float(np.sum(v * p) / s), s


def _contraer(theta: float, media: float, n: int, k: float) -> tuple[float, float]:
    w = max(int(n), 0) / (max(int(n), 0) + max(float(k), 1e-9))
    t = _num(theta, media)
    m = _num(media, t)
    return float(w * t + (1.0 - w) * m), float(w)


def _haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)
    a = sin(dlat / 2.0) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2.0) ** 2
    return float(6371.0 * 2.0 * asin(sqrt(a)))


def _coords(config: dict[str, Any]) -> dict[str, tuple[float, float]]:
    out: dict[str, tuple[float, float]] = {}
    for c in (config.get("features", {}), config):
        for k in ("estadios", "coordenadas_estadios", "estadios_coordenadas", "geo_estadios"):
            mapa = c.get(k)
            if not isinstance(mapa, dict):
                continue
            for key, val in mapa.items():
                if not isinstance(val, dict):
                    continue
                lat = _get(val, "lat", "latitude", "y", default=None)
                lon = _get(val, "lon", "lng", "longitude", "x", default=None)
                if lat is None or lon is None:
                    continue
                try:
                    out[str(key)] = (float(lat), float(lon))
                except Exception:
                    pass
    return out


def _hist_liga(sesion: Session, comp: str, corte: pd.Timestamp) -> pd.DataFrame:
    stmt = (
        select(Partido, EstadisticaPartido)
        .outerjoin(EstadisticaPartido, EstadisticaPartido.partido_id == Partido.id)
        .where(and_(Partido.competicion_id == comp, Partido.fecha_utc < corte.to_pydatetime()))
        .order_by(Partido.fecha_utc.asc(), Partido.id.asc())
    )
    rows = sesion.execute(stmt).all()
    data = []
    for p, e in rows:
        data.append({
            "partido_id": p.id,
            "fecha_utc": p.fecha_utc,
            "equipo_local_id": p.equipo_local_id,
            "equipo_visitante_id": p.equipo_visitante_id,
            "goles_local": p.goles_local,
            "goles_visitante": p.goles_visitante,
            "corners_local": getattr(e, "corners_local", None),
            "corners_visitante": getattr(e, "corners_visitante", None),
            "amarillas_local": getattr(e, "amarillas_local", None),
            "amarillas_visitante": getattr(e, "amarillas_visitante", None),
            "rojas_local": getattr(e, "rojas_local", None),
            "rojas_visitante": getattr(e, "rojas_visitante", None),
            "faltas_local": getattr(e, "faltas_local", None),
            "faltas_visitante": getattr(e, "faltas_visitante", None),
            "xg_local": getattr(e, "xg_local", None),
            "xg_visitante": getattr(e, "xg_visitante", None),
            "arbitro": getattr(e, "arbitro", None),
            "estadio": getattr(e, "estadio", None),
            "altitud_m": getattr(e, "altitud_m", None),
        })
    if not data:
        return pd.DataFrame(columns=["fecha_utc"])
    df = pd.DataFrame(data)
    df["fecha_utc"] = pd.to_datetime(df["fecha_utc"], utc=True, errors="coerce")
    for c in ["goles_local", "goles_visitante", "corners_local", "corners_visitante", "amarillas_local", "amarillas_visitante", "rojas_local", "rojas_visitante", "faltas_local", "faltas_visitante", "xg_local", "xg_visitante", "altitud_m"]:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def _h2h_df(sesion: Session, local: str, visitante: str, corte: pd.Timestamp, anios: int) -> pd.DataFrame:
    desde = corte - pd.Timedelta(days=max(int(anios), 1) * 365)
    stmt = (
        select(Partido)
        .where(
            and_(
                Partido.fecha_utc < corte.to_pydatetime(),
                Partido.fecha_utc >= desde.to_pydatetime(),
                or_(
                    and_(Partido.equipo_local_id == local, Partido.equipo_visitante_id == visitante),
                    and_(Partido.equipo_local_id == visitante, Partido.equipo_visitante_id == local),
                ),
            )
        )
        .order_by(Partido.fecha_utc.desc(), Partido.id.desc())
    )
    rows = sesion.scalars(stmt).all()
    return pd.DataFrame([
        {
            "fecha_utc": r.fecha_utc,
            "equipo_local_id": r.equipo_local_id,
            "equipo_visitante_id": r.equipo_visitante_id,
            "goles_local": r.goles_local,
            "goles_visitante": r.goles_visitante,
        }
        for r in rows
    ])


def _hist_equipo(df: pd.DataFrame, equipo: str, rol: str = "ambos") -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame()
    mloc = df["equipo_local_id"] == equipo
    mvis = df["equipo_visitante_id"] == equipo
    mask = mloc if rol == "local" else (mvis if rol == "visitante" else (mloc | mvis))
    t = df.loc[mask].copy()
    if t.empty:
        return t
    el = t["equipo_local_id"] == equipo
    gl = t["goles_local"].to_numpy(dtype=float, copy=False)
    gv = t["goles_visitante"].to_numpy(dtype=float, copy=False)
    t["goles_favor"] = np.where(el, gl, gv)
    t["goles_contra"] = np.where(el, gv, gl)
    xgl = t["xg_local"].to_numpy(dtype=float, copy=False)
    xgv = t["xg_visitante"].to_numpy(dtype=float, copy=False)
    t["xg_favor"] = np.where(el, xgl, xgv)
    t["xg_contra"] = np.where(el, xgv, xgl)
    cl = t["corners_local"].to_numpy(dtype=float, copy=False)
    cv = t["corners_visitante"].to_numpy(dtype=float, copy=False)
    t["corners_favor"] = np.where(el, cl, cv)
    t["corners_contra"] = np.where(el, cv, cl)
    tl = t["amarillas_local"].fillna(0).to_numpy(dtype=float, copy=False) + t["rojas_local"].fillna(0).to_numpy(dtype=float, copy=False)
    tv = t["amarillas_visitante"].fillna(0).to_numpy(dtype=float, copy=False) + t["rojas_visitante"].fillna(0).to_numpy(dtype=float, copy=False)
    t["tarjetas_favor"] = np.where(el, tl, tv)
    t["tarjetas_contra"] = np.where(el, tv, tl)
    fl = t["faltas_local"].to_numpy(dtype=float, copy=False)
    fv = t["faltas_visitante"].to_numpy(dtype=float, copy=False)
    t["faltas_favor"] = np.where(el, fl, fv)
    t["faltas_contra"] = np.where(el, fv, fl)
    gana = np.where(el, gl > gv, gv > gl)
    empate = gl == gv
    t["puntos"] = np.where(gana, 3.0, np.where(empate, 1.0, 0.0))
    return t.sort_values("fecha_utc")

def _medias_liga(df: pd.DataFrame) -> dict[str, float]:
    if df.empty:
        return {
            "goles_local": 1.2,
            "goles_visitante": 1.0,
            "xg_local": 1.2,
            "xg_visitante": 1.0,
            "corners_local": 5.0,
            "corners_visitante": 4.0,
            "tarjetas_eq": 2.5,
            "faltas_eq": 12.0,
            "victoria_local": 0.45,
            "goles_total": 2.2,
            "tarjetas_partido": 5.0,
            "altitud_media": 0.0,
        }
    tarjetas = df["amarillas_local"].fillna(0) + df["amarillas_visitante"].fillna(0) + df["rojas_local"].fillna(0) + df["rojas_visitante"].fillna(0)
    return {
        "goles_local": _num(df["goles_local"].mean(), 1.2),
        "goles_visitante": _num(df["goles_visitante"].mean(), 1.0),
        "xg_local": _num(df["xg_local"].mean(), _num(df["goles_local"].mean(), 1.2)),
        "xg_visitante": _num(df["xg_visitante"].mean(), _num(df["goles_visitante"].mean(), 1.0)),
        "corners_local": _num(df["corners_local"].mean(), 5.0),
        "corners_visitante": _num(df["corners_visitante"].mean(), 4.0),
        "tarjetas_eq": _num(tarjetas.mean() / 2.0, 2.5),
        "faltas_eq": _num((df["faltas_local"].fillna(0) + df["faltas_visitante"].fillna(0)).mean() / 2.0, 12.0),
        "victoria_local": _num((df["goles_local"] > df["goles_visitante"]).mean(), 0.45),
        "goles_total": _num((df["goles_local"] + df["goles_visitante"]).mean(), 2.2),
        "tarjetas_partido": _num(tarjetas.mean(), 5.0),
        "altitud_media": _num(df["altitud_m"].mean(), 0.0),
    }


def _fatiga(hist: pd.DataFrame, corte: pd.Timestamp, p: Params) -> dict[str, float]:
    if hist.empty:
        return {"dias_descanso": 30.0, "partidos_7d": 0, "partidos_14d": 0, "fatiga": 0.0}
    fechas = pd.to_datetime(hist["fecha_utc"], utc=True, errors="coerce").dropna()
    if fechas.empty:
        return {"dias_descanso": 30.0, "partidos_7d": 0, "partidos_14d": 0, "fatiga": 0.0}
    dias_descanso = max((corte - fechas.max()).total_seconds() / 86400.0, 0.0)
    p7 = int(((fechas >= (corte - pd.Timedelta(days=7))) & (fechas < corte)).sum())
    p14 = int(((fechas >= (corte - pd.Timedelta(days=14))) & (fechas < corte)).sum())
    f_descanso = clamp01(1.0 - dias_descanso / max(p.dias_ref, 1e-9))
    f7 = clamp01(p7 / max(p.d7_max, 1e-9))
    f14 = clamp01(p14 / max(p.d14_max, 1e-9))
    fat = clamp01(p.c_descanso * f_descanso + p.c_7d * f7 + p.c_14d * f14)
    return {"dias_descanso": float(dias_descanso), "partidos_7d": p7, "partidos_14d": p14, "fatiga": fat}


def _elo(df: pd.DataFrame, local: str, visitante: str, p: Params) -> dict[str, float]:
    r: dict[str, float] = {}
    n: dict[str, int] = {}
    if not df.empty:
        for row in df.sort_values(["fecha_utc", "partido_id"]).itertuples(index=False):
            l = str(row.equipo_local_id)
            v = str(row.equipo_visitante_id)
            rl = r.get(l, p.rating_base)
            rv = r.get(v, p.rating_base)
            exp_l = 1.0 / (1.0 + 10.0 ** ((rv - rl) / 400.0))
            real = 1.0 if row.goles_local > row.goles_visitante else (0.0 if row.goles_local < row.goles_visitante else 0.5)
            d = p.k_elo * (real - exp_l)
            r[l] = rl + d
            r[v] = rv - d
            n[l] = n.get(l, 0) + 1
            n[v] = n.get(v, 0) + 1
    el = float(r.get(local, p.rating_base))
    ev = float(r.get(visitante, p.rating_base))
    rdl = float(p.rd_max / np.sqrt(1.0 + n.get(local, 0)))
    rdv = float(p.rd_max / np.sqrt(1.0 + n.get(visitante, 0)))
    srd = rdl + rdv
    return {
        "elo_local": el,
        "elo_visitante": ev,
        "diferencia_elo": el - ev,
        "rd_local": rdl,
        "rd_visitante": rdv,
        "suma_rd": srd,
        "rd_max": float(p.rd_max),
        "RD_norm": clamp01(srd / max(2.0 * p.rd_max, 1e-9)),
    }


def _rolling(hist: pd.DataFrame, corte: pd.Timestamp, vida: float, media: dict[str, float], rol: str, p: Params) -> dict[str, float]:
    if hist.empty:
        return {
            "n": 0,
            "suma_pesos": 0.0,
            "ataque": media["goles_local"] if rol == "local" else media["goles_visitante"],
            "defensa": media["goles_visitante"] if rol == "local" else media["goles_local"],
            "indice": 1.0,
            "corners_favor": media["corners_local"] if rol == "local" else media["corners_visitante"],
            "corners_contra": media["corners_visitante"] if rol == "local" else media["corners_local"],
            "tarjetas_favor": media["tarjetas_eq"],
            "tarjetas_contra": media["tarjetas_eq"],
            "faltas_favor": media["faltas_eq"],
            "faltas_contra": media["faltas_eq"],
            "w_contraccion": 0.0,
        }
    w = _pesos(hist["fecha_utc"], corte, vida)
    n = len(hist)
    ataque_raw, sp = _wmean(hist["goles_favor"].to_numpy(dtype=float, copy=False), w)
    defensa_raw, _ = _wmean(hist["goles_contra"].to_numpy(dtype=float, copy=False), w)
    cfor_raw, _ = _wmean(hist["corners_favor"].to_numpy(dtype=float, copy=False), w)
    ccon_raw, _ = _wmean(hist["corners_contra"].to_numpy(dtype=float, copy=False), w)
    tfor_raw, _ = _wmean(hist["tarjetas_favor"].to_numpy(dtype=float, copy=False), w)
    tcon_raw, _ = _wmean(hist["tarjetas_contra"].to_numpy(dtype=float, copy=False), w)
    ffor_raw, _ = _wmean(hist["faltas_favor"].to_numpy(dtype=float, copy=False), w)
    fcon_raw, _ = _wmean(hist["faltas_contra"].to_numpy(dtype=float, copy=False), w)
    m_att = media["goles_local"] if rol == "local" else media["goles_visitante"]
    m_def = media["goles_visitante"] if rol == "local" else media["goles_local"]
    a, wc = _contraer(ataque_raw, m_att, n, p.k_contraccion)
    d, _ = _contraer(defensa_raw, m_def, n, p.k_contraccion)
    cfor, _ = _contraer(cfor_raw, media["corners_local"] if rol == "local" else media["corners_visitante"], n, p.k_contraccion)
    ccon, _ = _contraer(ccon_raw, media["corners_visitante"] if rol == "local" else media["corners_local"], n, p.k_contraccion)
    tfor, _ = _contraer(tfor_raw, media["tarjetas_eq"], n, p.k_contraccion)
    tcon, _ = _contraer(tcon_raw, media["tarjetas_eq"], n, p.k_contraccion)
    ffor, _ = _contraer(ffor_raw, media["faltas_eq"], n, p.k_contraccion)
    fcon, _ = _contraer(fcon_raw, media["faltas_eq"], n, p.k_contraccion)
    return {
        "n": int(n),
        "suma_pesos": float(sp),
        "ataque": float(a),
        "defensa": float(d),
        "indice": float(a / max(m_att, 1e-9)),
        "corners_favor": float(cfor),
        "corners_contra": float(ccon),
        "tarjetas_favor": float(tfor),
        "tarjetas_contra": float(tcon),
        "faltas_favor": float(ffor),
        "faltas_contra": float(fcon),
        "w_contraccion": float(wc),
    }


def _xg(hist: pd.DataFrame, corte: pd.Timestamp, vida: float, media: dict[str, float], rol: str, p: Params, xg_ok: bool) -> dict[str, Any]:
    if hist.empty:
        m_for = media["goles_local"] if rol == "local" else media["goles_visitante"]
        m_against = media["goles_visitante"] if rol == "local" else media["goles_local"]
        return {"xG_a_favor": m_for, "xG_en_contra": m_against, "sobrerendimiento_xG": 0.0, "indice_ataque_xG": 1.0, "fallback": True}
    w = _pesos(hist["fecha_utc"], corte, vida)
    gf, _ = _wmean(hist["goles_favor"].to_numpy(dtype=float, copy=False), w)
    ga, _ = _wmean(hist["goles_contra"].to_numpy(dtype=float, copy=False), w)
    xf, _ = _wmean(hist["xg_favor"].to_numpy(dtype=float, copy=False), w)
    xa, _ = _wmean(hist["xg_contra"].to_numpy(dtype=float, copy=False), w)
    liga = media["xg_local"] if rol == "local" else media["xg_visitante"]
    fb = (not xg_ok) or np.isnan(xf)
    if fb:
        att = _num(gf, liga)
        deff = _num(ga, media["xg_local"])
        idx = att / max((media["goles_local"] if rol == "local" else media["goles_visitante"]), 1e-9)
        return {"xG_a_favor": float(att), "xG_en_contra": float(deff), "sobrerendimiento_xG": 0.0, "indice_ataque_xG": float(idx), "fallback": True}
    att = _num(xf, liga)
    deff = _num(xa, media["xg_local"])
    g = _num(gf, att)
    idx = (p.xg_peso * att + p.goles_peso * g) / max(liga, 1e-9)
    return {"xG_a_favor": float(att), "xG_en_contra": float(deff), "sobrerendimiento_xG": float(g - att), "indice_ataque_xG": float(idx), "fallback": False}


def _momento(hist: pd.DataFrame, p: Params) -> dict[str, float]:
    if hist.empty:
        return {"forma_5": 0.5, "forma_10": 0.5, "tendencia": 0.0}
    pts = hist["puntos"].to_numpy(dtype=float, copy=False)
    f5_raw = float(np.sum(pts[-p.forma5 :]) / max(3.0 * p.forma5, 1e-9))
    f10_raw = float(np.sum(pts[-p.forma10 :]) / max(3.0 * p.forma10, 1e-9))
    f5, _ = _contraer(f5_raw, 0.5, min(len(pts), p.forma5), p.k_contraccion)
    f10, _ = _contraer(f10_raw, 0.5, min(len(pts), p.forma10), p.k_contraccion)
    return {"forma_5": clamp01(f5), "forma_10": clamp01(f10), "tendencia": float(f5 - f10)}


def _h2h_feats(df: pd.DataFrame, local: str, p: Params, media: dict[str, float]) -> dict[str, Any]:
    n = len(df)
    if n < p.h2h_min:
        return {"h2h_disponible": False, "n_enfrentamientos_h2h": int(n), "tasa_victoria_h2h": media["victoria_local"], "promedio_goles_h2h": media["goles_total"]}
    wins = 0
    for r in df.itertuples(index=False):
        if r.equipo_local_id == local and r.goles_local > r.goles_visitante:
            wins += 1
        elif r.equipo_visitante_id == local and r.goles_visitante > r.goles_local:
            wins += 1
    g = (pd.to_numeric(df["goles_local"], errors="coerce").fillna(0) + pd.to_numeric(df["goles_visitante"], errors="coerce").fillna(0)).mean()
    return {"h2h_disponible": True, "n_enfrentamientos_h2h": int(n), "tasa_victoria_h2h": float(wins / max(n, 1)), "promedio_goles_h2h": _num(g, media["goles_total"])}


def _severidad_arbitro(df: pd.DataFrame, arbitro: str | None, media: dict[str, float], p: Params) -> dict[str, float]:
    if df.empty or not arbitro:
        return {"severidad_arbitro": media["tarjetas_partido"], "partidos_arbitro_30": 0}
    x = df[df["arbitro"] == arbitro].sort_values("fecha_utc", ascending=False).head(30)
    if x.empty:
        return {"severidad_arbitro": media["tarjetas_partido"], "partidos_arbitro_30": 0}
    tarjetas = x["amarillas_local"].fillna(0) + x["amarillas_visitante"].fillna(0) + x["rojas_local"].fillna(0) + x["rojas_visitante"].fillna(0)
    sev, _ = _contraer(_num(tarjetas.mean(), media["tarjetas_partido"]), media["tarjetas_partido"], len(x), p.k_contraccion)
    return {"severidad_arbitro": float(sev), "partidos_arbitro_30": int(len(x))}

def calcular_features_partido(partido_id: int, sesion: Session, config: dict[str, Any]) -> dict[str, Any]:
    """Calcula TODOS los features para un partido y retorna un dict."""
    p = _cfg(config)
    partido = sesion.get(Partido, partido_id)
    if partido is None:
        raise ValueError(f"No existe partido_id={partido_id}")

    fecha = _ts_utc(partido.fecha_utc)
    vida = _vida_media(str(partido.competicion_id), p)
    hist = _hist_liga(sesion, str(partido.competicion_id), fecha)
    media = _medias_liga(hist)

    local = str(partido.equipo_local_id)
    visitante = str(partido.equipo_visitante_id)

    hloc = _hist_equipo(hist, local, "local")
    hvis = _hist_equipo(hist, visitante, "visitante")
    hloc_all = _hist_equipo(hist, local, "ambos")
    hvis_all = _hist_equipo(hist, visitante, "ambos")

    roll_local = _rolling(hloc, fecha, vida, media, "local", p)
    roll_visit = _rolling(hvis, fecha, vida, media, "visitante", p)
    elo = _elo(hist, local, visitante, p)
    fat_local = _fatiga(hloc_all, fecha, p)
    fat_visit = _fatiga(hvis_all, fecha, p)

    xg_ok = int(hist["xg_local"].notna().sum()) >= p.xg_min and int(hist["xg_visitante"].notna().sum()) >= p.xg_min
    xg_local = _xg(hloc, fecha, vida, media, "local", p, xg_ok)
    xg_visit = _xg(hvis, fecha, vida, media, "visitante", p, xg_ok)

    mom_local = _momento(hloc_all, p)
    mom_visit = _momento(hvis_all, p)

    h2h_df = _h2h_df(sesion, local, visitante, fecha, p.h2h_anios)
    h2h = _h2h_feats(h2h_df, local, p, media)

    est = partido.estadisticas
    alt_loc = _num(getattr(est, "altitud_m", None), np.nan)
    if np.isnan(alt_loc):
        home_loc = hist[hist["equipo_local_id"] == local]
        alt_loc = _num(home_loc["altitud_m"].mean(), media["altitud_media"])
    home_vis = hist[hist["equipo_local_id"] == visitante]
    alt_vis = _num(home_vis["altitud_m"].mean(), media["altitud_media"])
    choque_alt = clamp01(abs(alt_loc - alt_vis) / max(p.alt_div, 1e-9))

    coordenadas = _coords(config)
    e_local = getattr(est, "estadio", None)
    p_loc = coordenadas.get(str(e_local)) or coordenadas.get(local)
    p_vis = coordenadas.get(visitante)
    dist = _haversine(p_loc[0], p_loc[1], p_vis[0], p_vis[1]) if (p_loc and p_vis) else 0.0
    factor_viaje = clamp01(dist / max(p.viaje_div_km, 1e-9))

    dens_local = fat_local["partidos_7d"] * (1.0 + p.viaje_factor * 0.0)
    dens_visit = fat_visit["partidos_7d"] * (1.0 + p.viaje_factor * factor_viaje)

    sev = _severidad_arbitro(hist, getattr(est, "arbitro", None), media, p)

    out: dict[str, Any] = {
        "partido_id": int(partido_id),
        "competicion_id": str(partido.competicion_id),
        "equipo_local_id": local,
        "equipo_visitante_id": visitante,
        "fecha_partido_utc": fecha.isoformat(),
        "n_partidos_historial_liga": int(len(hist)),
        "vida_media_dias": float(vida),
        "k_contraccion": float(p.k_contraccion),

        "n_partidos_local_rol": int(roll_local["n"]),
        "n_partidos_visitante_rol": int(roll_visit["n"]),
        "suma_pesos_recencia_local": float(roll_local["suma_pesos"]),
        "suma_pesos_recencia_visitante": float(roll_visit["suma_pesos"]),
        "fuerza_ataque_local": float(roll_local["ataque"]),
        "debilidad_defensa_local": float(roll_local["defensa"]),
        "indice_ataque_local": float(roll_local["indice"]),
        "fuerza_ataque_visitante": float(roll_visit["ataque"]),
        "debilidad_defensa_visitante": float(roll_visit["defensa"]),
        "indice_ataque_visitante": float(roll_visit["indice"]),
        "promedio_liga_goles_local": float(media["goles_local"]),
        "promedio_liga_goles_visitante": float(media["goles_visitante"]),
        "w_contraccion_local": float(roll_local["w_contraccion"]),
        "w_contraccion_visitante": float(roll_visit["w_contraccion"]),

        "elo_local": float(elo["elo_local"]),
        "elo_visitante": float(elo["elo_visitante"]),
        "diferencia_elo": float(elo["diferencia_elo"]),
        "rd_local": float(elo["rd_local"]),
        "rd_visitante": float(elo["rd_visitante"]),
        "suma_rd": float(elo["suma_rd"]),
        "rd_max": float(elo["rd_max"]),
        "RD_norm": float(elo["RD_norm"]),

        "dias_descanso_local": float(fat_local["dias_descanso"]),
        "dias_descanso_visitante": float(fat_visit["dias_descanso"]),
        "partidos_7_dias_local": int(fat_local["partidos_7d"]),
        "partidos_7_dias_visitante": int(fat_visit["partidos_7d"]),
        "partidos_14_dias_local": int(fat_local["partidos_14d"]),
        "partidos_14_dias_visitante": int(fat_visit["partidos_14d"]),
        "fatiga_local": float(fat_local["fatiga"]),
        "fatiga_visitante": float(fat_visit["fatiga"]),
        "fatiga_max": float(max(fat_local["fatiga"], fat_visit["fatiga"])),
        "fatiga_diferencia": float(fat_local["fatiga"] - fat_visit["fatiga"]),

        "altitud_local_m": float(alt_loc),
        "altitud_visitante_m": float(alt_vis),
        "choque_altitud": float(choque_alt),

        "xg_disponible_liga": bool(xg_ok),
        "xg_fallback_local": bool(xg_local["fallback"]),
        "xg_fallback_visitante": bool(xg_visit["fallback"]),
        "xG_a_favor_local": float(xg_local["xG_a_favor"]),
        "xG_en_contra_local": float(xg_local["xG_en_contra"]),
        "xG_a_favor_visitante": float(xg_visit["xG_a_favor"]),
        "xG_en_contra_visitante": float(xg_visit["xG_en_contra"]),
        "sobrerendimiento_xG_local": float(xg_local["sobrerendimiento_xG"]),
        "sobrerendimiento_xG_visitante": float(xg_visit["sobrerendimiento_xG"]),
        "indice_ataque_xG_local": float(xg_local["indice_ataque_xG"]),
        "indice_ataque_xG_visitante": float(xg_visit["indice_ataque_xG"]),

        "forma_5_local": float(mom_local["forma_5"]),
        "forma_10_local": float(mom_local["forma_10"]),
        "tendencia_forma_local": float(mom_local["tendencia"]),
        "forma_5_visitante": float(mom_visit["forma_5"]),
        "forma_10_visitante": float(mom_visit["forma_10"]),
        "tendencia_forma_visitante": float(mom_visit["tendencia"]),

        "h2h_disponible": bool(h2h["h2h_disponible"]),
        "n_enfrentamientos_h2h": int(h2h["n_enfrentamientos_h2h"]),
        "tasa_victoria_h2h": float(h2h["tasa_victoria_h2h"]),
        "promedio_goles_h2h": float(h2h["promedio_goles_h2h"]),

        "distancia_viaje_km": float(dist),
        "factor_viaje": float(factor_viaje),
        "densidad_calendario_7d_local": float(dens_local),
        "densidad_calendario_7d_visitante": float(dens_visit),
        "densidad_calendario_7d_diff": float(dens_local - dens_visit),

        "corners_favor_local": float(roll_local["corners_favor"]),
        "corners_contra_local": float(roll_local["corners_contra"]),
        "corners_favor_visitante": float(roll_visit["corners_favor"]),
        "corners_contra_visitante": float(roll_visit["corners_contra"]),
        "tarjetas_favor_local": float(roll_local["tarjetas_favor"]),
        "tarjetas_contra_local": float(roll_local["tarjetas_contra"]),
        "tarjetas_favor_visitante": float(roll_visit["tarjetas_favor"]),
        "tarjetas_contra_visitante": float(roll_visit["tarjetas_contra"]),
        "faltas_favor_local": float(roll_local["faltas_favor"]),
        "faltas_contra_local": float(roll_local["faltas_contra"]),
        "faltas_favor_visitante": float(roll_visit["faltas_favor"]),
        "faltas_contra_visitante": float(roll_visit["faltas_contra"]),
        "severidad_arbitro": float(sev["severidad_arbitro"]),
        "partidos_arbitro_30": int(sev["partidos_arbitro_30"]),
    }

    logger.debug("Features calculadas para partido_id={} con {} variables.", partido_id, len(out))
    return out


def calcular_features_lote(partido_ids: list[int], sesion: Session, config: dict[str, Any]) -> pd.DataFrame:
    """Calcula features para multiples partidos."""
    if not partido_ids:
        logger.warning("calcular_features_lote recibido vacio")
        return pd.DataFrame()
    rows: list[dict[str, Any]] = []
    for pid in partido_ids:
        try:
            rows.append(calcular_features_partido(pid, sesion, config))
        except Exception as exc:
            logger.exception("Error en partido_id={}: {}", pid, exc)
    return pd.DataFrame(rows)

class IngenieriaFeatures:
    """Capa de compatibilidad orientada a objetos para el modulo de features."""

    def __init__(self, config: dict[str, Any]):
        self.config = config
        self._p = _cfg(config)

    def calcular_features_partido(self, partido_id: int, sesion: Session) -> dict[str, Any]:
        return calcular_features_partido(partido_id, sesion, self.config)

    def calcular_features_lote(self, partido_ids: list[int], sesion: Session) -> pd.DataFrame:
        return calcular_features_lote(partido_ids, sesion, self.config)

    def calcular_elo(self, df_partidos: pd.DataFrame) -> pd.DataFrame:
        """Compatibilidad: agrega elo_local/elo_visitante sobre DataFrame."""
        if df_partidos.empty:
            return df_partidos.copy()
        df = df_partidos.copy()
        if "fecha_utc" not in df.columns and "fecha" in df.columns:
            df["fecha_utc"] = df["fecha"]
        if "equipo_local_id" not in df.columns and "local" in df.columns:
            df["equipo_local_id"] = df["local"]
        if "equipo_visitante_id" not in df.columns and "visitante" in df.columns:
            df["equipo_visitante_id"] = df["visitante"]
        if "goles_local" not in df.columns:
            df["goles_local"] = np.nan
        if "goles_visitante" not in df.columns:
            df["goles_visitante"] = np.nan
        df["fecha_utc"] = pd.to_datetime(df["fecha_utc"], utc=True, errors="coerce")
        df = df.sort_values("fecha_utc").reset_index(drop=True)
        ratings: dict[str, float] = {}
        elo_local: list[float] = []
        elo_visit: list[float] = []
        for row in df.itertuples(index=False):
            loc = str(row.equipo_local_id)
            vis = str(row.equipo_visitante_id)
            rloc = ratings.get(loc, self._p.rating_base)
            rvis = ratings.get(vis, self._p.rating_base)
            elo_local.append(float(rloc))
            elo_visit.append(float(rvis))
            if np.isnan(row.goles_local) or np.isnan(row.goles_visitante):
                continue
            esperado = 1.0 / (1.0 + 10.0 ** ((rvis - rloc) / 400.0))
            real = 1.0 if row.goles_local > row.goles_visitante else (0.0 if row.goles_local < row.goles_visitante else 0.5)
            delta = self._p.k_elo * (real - esperado)
            ratings[loc] = rloc + delta
            ratings[vis] = rvis - delta
        df["elo_local"] = elo_local
        df["elo_visitante"] = elo_visit
        df["diferencia_elo"] = df["elo_local"] - df["elo_visitante"]
        return df

    def calcular_fatiga(self, equipo: str, fecha: datetime, df_partidos: pd.DataFrame) -> float:
        if df_partidos.empty:
            return 0.0
        df = df_partidos.copy()
        if "fecha_utc" not in df.columns and "fecha" in df.columns:
            df["fecha_utc"] = df["fecha"]
        if "equipo_local_id" not in df.columns and "local" in df.columns:
            df["equipo_local_id"] = df["local"]
        if "equipo_visitante_id" not in df.columns and "visitante" in df.columns:
            df["equipo_visitante_id"] = df["visitante"]
        df["fecha_utc"] = pd.to_datetime(df["fecha_utc"], utc=True, errors="coerce")
        hist = _hist_equipo(df[df["fecha_utc"] < _ts_utc(fecha)], equipo, "ambos")
        return float(_fatiga(hist, _ts_utc(fecha), self._p)["fatiga"])

    def calcular_xg_ponderado(self, equipo: str, fecha_corte: datetime, df_partidos: pd.DataFrame) -> dict[str, float]:
        if df_partidos.empty:
            return {"xg_ataque": 1.0, "xg_defensa": 1.0}
        df = df_partidos.copy()
        if "fecha_utc" not in df.columns and "fecha" in df.columns:
            df["fecha_utc"] = df["fecha"]
        if "equipo_local_id" not in df.columns and "local" in df.columns:
            df["equipo_local_id"] = df["local"]
        if "equipo_visitante_id" not in df.columns and "visitante" in df.columns:
            df["equipo_visitante_id"] = df["visitante"]
        for c in ("goles_local", "goles_visitante", "xg_local", "xg_visitante"):
            if c not in df.columns:
                df[c] = np.nan
        df["fecha_utc"] = pd.to_datetime(df["fecha_utc"], utc=True, errors="coerce")
        corte = _ts_utc(fecha_corte)
        dfa = df[df["fecha_utc"] < corte]
        media = _medias_liga(dfa)
        hist = _hist_equipo(dfa, equipo, "ambos")
        x = _xg(hist, corte, self._p.vida_def, media, "local", self._p, True)
        return {"xg_ataque": float(x["xG_a_favor"]), "xg_defensa": float(x["xG_en_contra"])}

    def calcular_momento(self, equipo: str, fecha_corte: datetime, df_partidos: pd.DataFrame) -> dict[str, float]:
        if df_partidos.empty:
            return {"momento_corto": 0.5, "momento_largo": 0.5}
        df = df_partidos.copy()
        if "fecha_utc" not in df.columns and "fecha" in df.columns:
            df["fecha_utc"] = df["fecha"]
        if "equipo_local_id" not in df.columns and "local" in df.columns:
            df["equipo_local_id"] = df["local"]
        if "equipo_visitante_id" not in df.columns and "visitante" in df.columns:
            df["equipo_visitante_id"] = df["visitante"]
        if "goles_local" not in df.columns:
            df["goles_local"] = np.nan
        if "goles_visitante" not in df.columns:
            df["goles_visitante"] = np.nan
        df["fecha_utc"] = pd.to_datetime(df["fecha_utc"], utc=True, errors="coerce")
        h = _hist_equipo(df[df["fecha_utc"] < _ts_utc(fecha_corte)], equipo, "ambos")
        m = _momento(h, self._p)
        return {"momento_corto": float(m["forma_5"]), "momento_largo": float(m["forma_10"]), "tendencia": float(m["tendencia"])}

    def calcular_h2h(self, local: str, visitante: str, fecha_corte: datetime, df_partidos: pd.DataFrame) -> dict:
        if df_partidos.empty:
            return {"victoria_local": 0.5, "promedio_goles": 2.2, "disponible": 0}
        df = df_partidos.copy()
        if "fecha_utc" not in df.columns and "fecha" in df.columns:
            df["fecha_utc"] = df["fecha"]
        if "equipo_local_id" not in df.columns and "local" in df.columns:
            df["equipo_local_id"] = df["local"]
        if "equipo_visitante_id" not in df.columns and "visitante" in df.columns:
            df["equipo_visitante_id"] = df["visitante"]
        if "goles_local" not in df.columns:
            df["goles_local"] = np.nan
        if "goles_visitante" not in df.columns:
            df["goles_visitante"] = np.nan
        df["fecha_utc"] = pd.to_datetime(df["fecha_utc"], utc=True, errors="coerce")
        corte = _ts_utc(fecha_corte)
        desde = corte - pd.Timedelta(days=max(self._p.h2h_anios, 1) * 365)
        mask = (
            (df["fecha_utc"] < corte)
            & (df["fecha_utc"] >= desde)
            & (((df["equipo_local_id"] == local) & (df["equipo_visitante_id"] == visitante)) | ((df["equipo_local_id"] == visitante) & (df["equipo_visitante_id"] == local)))
        )
        out = _h2h_feats(df.loc[mask], local, self._p, _medias_liga(df[df["fecha_utc"] < corte]))
        return {"victoria_local": float(out["tasa_victoria_h2h"]), "promedio_goles": float(out["promedio_goles_h2h"]), "disponible": int(bool(out["h2h_disponible"]))}


if __name__ == "__main__":
    """
    CLI para calcular y almacenar features de todos los partidos en la base de datos.

    Uso:
        python -m motor.features
        python -m motor.features --liga ENG_PL
    """
    import argparse
    import yaml
    from motor.base_datos import obtener_motor, obtener_sesion, Partido
    from motor.almacen_features import AlmacenFeatures

    parser = argparse.ArgumentParser(description="Calculador de features del sistema de fútbol v3.0")
    parser.add_argument("--liga", default=None, help="Liga a procesar (ej: ENG_PL). Si se omite, procesa todas.")
    args = parser.parse_args()

    with open("config.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    motor_db = obtener_motor(cfg)
    FabricaSesion = obtener_sesion(motor_db)
    ing = IngenieriaFeatures(cfg)

    with FabricaSesion() as sesion:
        almacen = AlmacenFeatures(cfg, sesion)
        consulta = sesion.query(Partido)
        if args.liga:
            consulta = consulta.filter(Partido.competicion_id == args.liga)
        partidos = consulta.all()

        if not partidos:
            logger.info("No se encontraron partidos en la base de datos.")
        else:
            ids = [p.id for p in partidos]
            logger.info(f"Calculando features para {len(ids)} partidos" + (f" de {args.liga}" if args.liga else "") + "...")
            df_feats = calcular_features_lote(ids, sesion, cfg)
            n_guardadas = 0
            for _, fila in df_feats.iterrows():
                pid = int(fila.get("partido_id", 0))
                if pid == 0:
                    continue
                dict_feats = fila.drop(labels=["partido_id"], errors="ignore").to_dict()
                almacen.guardar_features(pid, dict_feats)
                n_guardadas += 1
            sesion.commit()
            logger.info(f"Features calculadas y almacenadas: {n_guardadas} registros.")
