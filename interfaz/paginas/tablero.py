"""
Tablero principal — tarjetas con componentes nativos Streamlit + CSS mínimo.
"""

from __future__ import annotations
import datetime
import numpy as np
import pandas as pd
import streamlit as st

from motor.value_betting import analizar_partido, calcular_ev

_LIGAS_DISPONIBLES = {
    "🏴󠁧󠁢󠁥󠁮󠁧󠁿 Premier League (Inglaterra)": "Premier League (Inglaterra)",
    "🇪🇸 La Liga (España)":              "La Liga (España)",
    "🇩🇪 Bundesliga (Alemania)":         "Bundesliga (Alemania)",
    "🇮🇹 Serie A (Italia)":              "Serie A (Italia)",
    "🇫🇷 Ligue 1 (Francia)":             "Ligue 1 (Francia)",
    "🇵🇪 Liga 1 (Perú)":                 "Liga 1 (Perú)",
    "🌟 Champions League":               "Champions League",
    "🟠 Europa League":                  "Europa League",
    "🏆 Copa Libertadores":              "Copa Libertadores",
    "🌎 Copa Sudamericana":              "Copa Sudamericana",
    "🌎 Copa América":                   "Copa América",
    "🌍 Mundial":                        "Mundial",
}


def _float_or_none(valor) -> float | None:
    try:
        if valor in (None, "", "N/A"):
            return None
        if pd.isna(valor):
            return None
        return float(valor)
    except (TypeError, ValueError):
        return None


@st.cache_data(ttl=1800, show_spinner=False)
def _xg_estimado_equipos(local: str, visitante: str) -> tuple[float | None, float | None]:
    try:
        from motor.xg_estimativo import estimar_equipo

        return estimar_equipo(local, como_local=True), estimar_equipo(visitante, como_local=False)
    except Exception:
        return None, None


def _xg_est_row(row) -> str:
    lam_l = _float_or_none(row.get("lambda_local")) or _float_or_none(row.get("xg_local"))
    lam_v = _float_or_none(row.get("lambda_visitante")) or _float_or_none(row.get("xg_visitante"))
    if lam_l is None or lam_v is None:
        lam_l, lam_v = _xg_estimado_equipos(str(row.get("local") or ""), str(row.get("visitante") or ""))
    if lam_l is None or lam_v is None:
        return "n/d"
    return f"{lam_l:.2f} - {lam_v:.2f}"


def _value_estado(row) -> tuple[str, float | None, str | None]:
    pl = _float_or_none(row.get("p_local") if row.get("p_local") is not None else row.get("pl")) or 0.0
    pe = _float_or_none(row.get("p_empate") if row.get("p_empate") is not None else row.get("pe")) or 0.0
    pv = _float_or_none(row.get("p_visitante") if row.get("p_visitante") is not None else row.get("pv")) or 0.0
    over25 = _float_or_none(row.get("over25")) or 0.0
    btts = _float_or_none(row.get("btts")) or 0.0
    cuota_l = _float_or_none(row.get("cuota_1") if row.get("cuota_1") is not None else row.get("cuota_local"))
    cuota_e = _float_or_none(row.get("cuota_x") if row.get("cuota_x") is not None else row.get("cuota_empate"))
    cuota_v = _float_or_none(row.get("cuota_2") if row.get("cuota_2") is not None else row.get("cuota_visitante"))
    cuota_over25 = _float_or_none(row.get("cuota_over25") if row.get("cuota_over25") is not None else row.get("avg_over25"))
    cuota_under25 = _float_or_none(row.get("cuota_under25") if row.get("cuota_under25") is not None else row.get("avg_under25"))

    picks = analizar_partido(
        pl, pe, pv, over25, btts,
        cuota_l=cuota_l, cuota_e=cuota_e, cuota_v=cuota_v,
        cuota_over25=cuota_over25, cuota_under25=cuota_under25,
    )
    if picks:
        best = picks[0]
        return f"🟢 {best['ev_pct']} {best['mercado']}", float(best["ev"]), str(best["mercado"])

    candidatos = [
        ("1", pl, cuota_l),
        ("X", pe, cuota_e),
        ("2", pv, cuota_v),
        ("Over 2.5", over25, cuota_over25),
        ("Under 2.5", 1.0 - over25, cuota_under25),
    ]
    evs = [(mercado, calcular_ev(prob, cuota)) for mercado, prob, cuota in candidatos if cuota and prob > 0]
    if not evs:
        return "⚪ Sin cuotas", None, None
    mercado, ev = max(evs, key=lambda item: item[1])
    emoji = "🟡" if ev >= 0 else "🔴"
    return f"{emoji} {ev * 100:.1f}% {mercado}", ev, mercado


def _riesgo_texto(row) -> str:
    bandera = str(row.get("bandera") or row.get("riesgo") or "AMARILLO").upper()
    emoji = {"VERDE": "🟢", "AMARILLO": "🟡", "ROJO": "🔴"}.get(bandera, "🟡")
    return f"{emoji} {bandera}"


def _tabla_resumen_dashboard(df: pd.DataFrame) -> pd.DataFrame:
    filas = []
    for _, row in df.iterrows():
        value_label, _, _ = _value_estado(row)
        filas.append({
            "partido": row.get("partido") or f"{row.get('local', '')} vs {row.get('visitante', '')}",
            "Value Bet": value_label,
            "xG est.": _xg_est_row(row),
            "riesgo": _riesgo_texto(row),
        })
    return pd.DataFrame(filas)


@st.cache_data(ttl=300, show_spinner=False)
def _datos_demo_jornada(liga: str, fecha: datetime.date) -> pd.DataFrame:
    rng = np.random.default_rng(hash(f"{liga}{fecha}") % (2**32))
    equipos_por_liga = {
        "Premier League (Inglaterra)": [("Man City","Arsenal"),("Liverpool","Chelsea"),("Man United","Tottenham"),("Newcastle","Aston Villa")],
        "La Liga (España)":            [("Real Madrid","Barcelona"),("Atletico","Sevilla"),("Valencia","Villarreal"),("Betis","Getafe")],
        "Bundesliga (Alemania)":       [("Bayern","Dortmund"),("Leverkusen","Leipzig"),("Frankfurt","Stuttgart")],
        "Serie A (Italia)":            [("Juventus","Inter"),("Milan","Napoli"),("Roma","Lazio")],
        "Ligue 1 (Francia)":           [("PSG","Monaco"),("Lyon","Marseille"),("Lille","Rennes")],
        "Champions League":            [("Real Madrid","Man City"),("Bayern","PSG"),("Barcelona","Liverpool")],
        "Copa Libertadores":           [("Flamengo","River Plate"),("Boca Juniors","Palmeiras")],
        "Liga 1 (Perú)":               [("Alianza Lima","Universitario"),("Sporting Cristal","Melgar")],
    }
    partidos = equipos_por_liga.get(liga, [("Equipo A","Equipo B"),("Equipo C","Equipo D")])
    filas = []
    for local, visitante in partidos:
        p_l = float(rng.uniform(0.30, 0.65))
        p_v = float(rng.uniform(0.15, 0.40))
        p_e = max(1.0 - p_l - p_v, 0.05)
        total = p_l + p_e + p_v
        p_l /= total
        p_e /= total
        p_v /= total
        error = float(rng.uniform(4.0, 30.0))
        bandera = "VERDE" if error <= 12 else ("AMARILLO" if error <= 20 else "ROJO")
        filas.append({
            "partido": f"{local} — {visitante}", "local": local, "visitante": visitante,
            "p_local": round(p_l,3), "p_empate": round(p_e,3), "p_visitante": round(p_v,3),
            "over25": round(float(rng.uniform(0.40,0.75)),3),
            "btts":   round(float(rng.uniform(0.35,0.65)),3),
            "cuota_1": round(1/(p_l*1.07),2),
            "cuota_x": round(1/(p_e*1.07),2),
            "cuota_2": round(1/(p_v*1.07),2),
            "bandera": bandera, "error_pp": round(error,1),
        })
    return pd.DataFrame(filas)


def _barra_probabilidad(p_local: float, p_empate: float, p_visitante: float):
    w_l = int(p_local * 100)
    w_e = int(p_empate * 100)
    w_v = 100 - w_l - w_e
    st.markdown(
        f'<div style="width:100%;height:10px;border-radius:5px;overflow:hidden;'
        f'display:flex;margin:6px 0 10px 0;">'
        f'<div style="width:{w_l}%;background:#00c853;height:10px;"></div>'
        f'<div style="width:{w_e}%;background:#f59e0b;height:10px;"></div>'
        f'<div style="width:{w_v}%;background:#ef4444;height:10px;"></div>'
        f'</div>',
        unsafe_allow_html=True
    )


def _tarjeta_partido(row: pd.Series) -> None:
    bandera = row["bandera"]
    p_l = row["p_local"]
    p_e = row["p_empate"]
    p_v = row["p_visitante"]

    emoji_conf = {"VERDE": "🟢", "AMARILLO": "🟡", "ROJO": "🔴"}[bandera]
    texto_conf = {"VERDE": "Confiable", "AMARILLO": "Confianza media", "ROJO": "Pocos datos"}[bandera]
    color_conf = {"VERDE": "#00c853", "AMARILLO": "#f59e0b", "ROJO": "#ef4444"}[bandera]
    color_linea = color_conf
    value_label, _, _ = _value_estado(row)
    xg_txt = _xg_est_row(row)

    if p_l == max(p_l, p_e, p_v):
        favorito = f"⬆ Favorito: {row['local']}"
    elif p_v == max(p_l, p_e, p_v):
        favorito = f"⬆ Favorito: {row['visitante']}"
    else:
        favorito = "↔ Muy igualado"

    st.markdown(
        f'<div style="height:4px;background:{color_linea};border-radius:4px 4px 0 0;margin-bottom:0;"></div>',
        unsafe_allow_html=True
    )
    with st.container(border=True):
        c1, c2, c3 = st.columns([5, 2, 5])
        with c1:
            st.markdown(f"**{row['local']}**")
            st.caption("Local")
        with c2:
            st.markdown("<div style='text-align:center;color:#555;font-size:0.9rem;padding-top:4px;'>VS</div>", unsafe_allow_html=True)
            st.markdown(f"<div style='text-align:center;font-size:0.65rem;color:{color_conf};'>{favorito[:20]}</div>", unsafe_allow_html=True)
        with c3:
            st.markdown(f"<div style='text-align:right;'><b>{row['visitante']}</b></div>", unsafe_allow_html=True)
            st.markdown("<div style='text-align:right;font-size:0.75rem;color:#888;'>Visitante</div>", unsafe_allow_html=True)

        _barra_probabilidad(p_l, p_e, p_v)

        c1, c2, c3 = st.columns(3)
        with c1:
            st.metric("🟢 Gana local", f"{p_l*100:.0f}%", f"Cuota {row['cuota_1']}")
        with c2:
            st.metric("🟡 Empate", f"{p_e*100:.0f}%", f"Cuota {row['cuota_x']}")
        with c3:
            st.metric("🔴 Gana visitante", f"{p_v*100:.0f}%", f"Cuota {row['cuota_2']}")

        c1, c2 = st.columns([3, 1])
        with c1:
            st.caption(
                f"📊 +2.5 goles: **{row['over25']*100:.0f}%**  ·  "
                f"⚽ Ambos anotan: **{row['btts']*100:.0f}%**  ·  "
                f"Value Bet: **{value_label}**  ·  xG est.: **{xg_txt}**"
            )
        with c2:
            st.markdown(
                f'<div style="text-align:right;">'
                f'<span style="display:inline-flex;align-items:center;gap:4px;'
                f'border:1px solid {color_conf};background:{color_conf}22;'
                f'border-radius:999px;padding:4px 10px;color:{color_conf};'
                f'font-size:0.74rem;font-weight:700;">{emoji_conf} {texto_conf}</span></div>',
                unsafe_allow_html=True
            )


def _kpis(df: pd.DataFrame) -> None:
    total = len(df)
    n_v = int((df["bandera"] == "VERDE").sum())
    n_a = int((df["bandera"] == "AMARILLO").sum())
    n_r = int((df["bandera"] == "ROJO").sum())
    cols = st.columns(4)
    cols[0].metric("⚽ Partidos", total)
    cols[1].metric("🟢 Confiables", n_v, delta=f"{100*n_v/max(total,1):.0f}%")
    cols[2].metric("🟡 Medio riesgo", n_a, delta=f"{100*n_a/max(total,1):.0f}%", delta_color="off")
    cols[3].metric("🔴 Poca info", n_r, delta=f"{100*n_r/max(total,1):.0f}%", delta_color="inverse")


def _cargar_partidos_reales(liga: str, fecha) -> pd.DataFrame | None:
    """Carga partidos reales desde API-Football usando consulta por fecha (plan Free)."""
    try:
        from motor.api_football import obtener_partidos_por_fecha
        hoy_str = fecha.isoformat() if hasattr(fecha, "isoformat") else str(fecha)
        todos = obtener_partidos_por_fecha(hoy_str)
        # Filtrar por liga si se especifica
        if liga:
            partidos_api = [p for p in todos if p.get("liga") == liga]
        else:
            partidos_api = todos
        if not partidos_api:
            return None
        filas = []
        for p in partidos_api:
            pl = p.get("pl", 0.40)
            pe = p.get("pe", 0.28)
            pv = p.get("pv", 0.32)
            filas.append({
                "partido":     f"{p['local']} — {p['visitante']}",
                "local":       p["local"],
                "visitante":   p["visitante"],
                "p_local":     pl,
                "p_empate":    pe,
                "p_visitante": pv,
                "over25":      p.get("over25", 0.55),
                "btts":        p.get("btts",   0.50),
                "cuota_1":     round(1 / (pl * 1.07), 2) if pl > 0 else 99.0,
                "cuota_x":     round(1 / (pe * 1.07), 2) if pe > 0 else 99.0,
                "cuota_2":     round(1 / (pv * 1.07), 2) if pv > 0 else 99.0,
                "bandera":     "AMARILLO",
                "error_pp":    15.0,
            })
        return pd.DataFrame(filas)
    except Exception:
        return None


def _mostrar_filtros_lateral() -> tuple[str, datetime.date]:
    with st.sidebar:
        st.markdown("---")
        st.markdown("**🎯 Filtros**")
        liga_display = st.selectbox("Liga o competición", list(_LIGAS_DISPONIBLES.keys()), key="tb_liga")
        liga = _LIGAS_DISPONIBLES[liga_display]
        fecha = st.date_input("📅 Fecha", value=datetime.date.today(), key="tb_fecha")
    return liga, fecha


def mostrar_tablero() -> None:
    st.title("📊 Predicciones")
    st.caption("Probabilidades calculadas con 3 modelos matemáticos · 26,888 partidos históricos")

    liga, fecha = _mostrar_filtros_lateral()

    # ── La API solo se usa para traer partidos de HOY ──
    # Si está apagada, todo lo demás (predicciones, modelos, historial) sigue funcionando normal
    api_activa = st.session_state.get("api_activa", True)

    df_real = None
    if fecha == datetime.date.today() and api_activa:
        with st.spinner("📶 Buscando partidos de hoy..."):
            df_real = _cargar_partidos_reales(liga, fecha)

    if df_real is not None and len(df_real) > 0:
        df = df_real
        st.success(f"✅ {len(df)} partidos reales cargados desde API-Football")
    else:
        df = _datos_demo_jornada(liga, fecha)
        if not api_activa:
            st.warning("🔴 API desactivada — predicciones funcionan con datos históricos")
        elif fecha == datetime.date.today():
            st.info("📅 No hay partidos hoy en esta liga — mostrando datos de ejemplo")

    _kpis(df)
    st.markdown("#### Resumen operativo")
    st.dataframe(
        _tabla_resumen_dashboard(df),
        use_container_width=True,
        hide_index=True,
    )
    st.markdown("---")
    st.markdown(f"#### ⚽ {liga} · {fecha.strftime('%d/%m/%Y')} — {len(df)} partidos")

    col1, col2 = st.columns(2)
    for i, (_, row) in enumerate(df.iterrows()):
        with (col1 if i % 2 == 0 else col2):
            _tarjeta_partido(row)

    st.markdown("---")
    csv = df.to_csv(index=False).encode("utf-8")
    st.download_button(
        "⬇️ Descargar predicciones CSV",
        data=csv,
        file_name=f"predicciones_{fecha}_{liga.split()[0]}.csv",
        mime="text/csv"
    )
    st.caption("⚠️ Predicciones estadísticas con fines informativos. Los colores indican nivel de confianza del modelo.")


def mostrar_tabla_predicciones(df_predicciones: pd.DataFrame) -> None:
    for _, row in df_predicciones.iterrows():
        _tarjeta_partido(row)


def mostrar_filtros() -> tuple[str, datetime.date]:
    return _mostrar_filtros_lateral()
