from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st

from motor.value_betting import analizar_partido


def _float_or_none(valor) -> float | None:
    try:
        if valor is None or valor in ("", "N/A"):
            return None
        if pd.isna(valor):
            return None
        return float(valor)
    except (TypeError, ValueError):
        return None


def _bandera_riesgo(partido: dict) -> str:
    directa = str(partido.get("bandera") or partido.get("riesgo") or "").upper()
    if directa in {"VERDE", "AMARILLO", "ROJO"}:
        bandera = directa
    else:
        confianza = str(partido.get("confianza") or "baja").lower()
        bandera = {"alta": "VERDE", "media": "AMARILLO", "baja": "ROJO"}.get(confianza, "AMARILLO")
    emoji = {"VERDE": "🟢", "AMARILLO": "🟡", "ROJO": "🔴"}[bandera]
    return f"{emoji} {bandera}"


def _cuota(partido: dict, *keys: str) -> float | None:
    for key in keys:
        valor = _float_or_none(partido.get(key))
        if valor and valor > 1.0:
            return valor
    return None


def _picks_partido(partido: dict, umbral_ev: float) -> list[dict]:
    pl = _float_or_none(partido.get("pl")) or 0.0
    pe = _float_or_none(partido.get("pe")) or 0.0
    pv = _float_or_none(partido.get("pv")) or 0.0
    over25 = _float_or_none(partido.get("over25")) or 0.0
    btts = _float_or_none(partido.get("btts")) or 0.0

    return analizar_partido(
        pl, pe, pv, over25, btts,
        cuota_l=_cuota(partido, "cuota_local", "cuota_1", "AvgH"),
        cuota_e=_cuota(partido, "cuota_empate", "cuota_x", "AvgD"),
        cuota_v=_cuota(partido, "cuota_visitante", "cuota_2", "AvgA"),
        cuota_over25=_cuota(partido, "avg_over25", "cuota_over25", "cuota_over_25", "Avg>2.5"),
        cuota_under25=_cuota(partido, "avg_under25", "cuota_under25", "cuota_under_25", "Avg<2.5"),
        umbral_ev=umbral_ev,
    )


@st.cache_data(ttl=240, show_spinner=False)
def _cargar_partidos(desde: str, hasta: str) -> list[dict]:
    from motor.fixtures_restantes import cargar_fixtures_restantes

    return cargar_fixtures_restantes(desde=desde, hasta=hasta, limite=5000)


def _construir_tabla(partidos: list[dict], umbral_ev: float) -> pd.DataFrame:
    filas = []
    for partido in partidos:
        picks = _picks_partido(partido, umbral_ev)
        if not picks:
            continue
        nombre_partido = f"{partido.get('local', 'Local')} vs {partido.get('visitante', 'Visitante')}"
        for pick in picks:
            filas.append({
                "fecha": str(partido.get("fecha_lima") or partido.get("fecha") or "")[:10],
                "liga": partido.get("liga") or "",
                "partido": nombre_partido,
                "mercado": pick["mercado"],
                "prob_modelo": f"{float(pick['prob']) * 100:.1f}%",
                "cuota": f"{float(pick['cuota']):.2f}",
                "EV%": f"{float(pick['ev']) * 100:.1f}%",
                "EV_num": float(pick["ev"]),
                "bandera riesgo": _bandera_riesgo(partido),
            })
    if not filas:
        return pd.DataFrame(columns=["fecha", "liga", "partido", "mercado", "prob_modelo", "cuota", "EV%", "bandera riesgo"])
    df = pd.DataFrame(filas).sort_values("EV_num", ascending=False)
    return df.drop(columns=["EV_num"])


def _style_value_rows(df: pd.DataFrame):
    def _row_style(row):
        riesgo = str(row.get("bandera riesgo") or "")
        if "🔴" in riesgo:
            color = "background-color: #2a1010"
        elif "🟡" in riesgo:
            color = "background-color: #261b05"
        else:
            color = "background-color: #0c2117"
        return [color] * len(row)

    return df.style.apply(_row_style, axis=1)


def mostrar_value_picks() -> None:
    st.title("💎 Value Picks")
    st.caption("Partidos donde la probabilidad del modelo supera el precio del mercado.")

    hoy = dt.date.today()
    with st.sidebar:
        st.markdown("---")
        st.markdown("**Filtros Value**")
        dias = st.slider("Dias hacia adelante", min_value=1, max_value=30, value=14)
        ev_min_pct = st.slider("EV minimo", min_value=0.0, max_value=20.0, value=3.0, step=0.5)

    hasta = hoy + dt.timedelta(days=dias - 1)
    partidos = _cargar_partidos(hoy.isoformat(), hasta.isoformat())
    df = _construir_tabla(partidos, ev_min_pct / 100.0)

    ligas = ["Todas"] + sorted(df["liga"].dropna().unique().tolist()) if not df.empty else ["Todas"]
    liga_sel = st.selectbox("Liga", ligas, key="value_liga")
    if liga_sel != "Todas" and not df.empty:
        df = df[df["liga"] == liga_sel]

    col1, col2, col3 = st.columns(3)
    col1.metric("Picks EV+", len(df))
    col2.metric("Partidos revisados", len(partidos))
    col3.metric("Rango", f"{dias} dias")

    if df.empty:
        st.info("No hay picks con EV por encima del umbral seleccionado.")
        return

    st.dataframe(_style_value_rows(df), use_container_width=True, hide_index=True)
    st.caption("EV positivo no garantiza resultado; solo indica diferencia entre modelo y cuota disponible.")
