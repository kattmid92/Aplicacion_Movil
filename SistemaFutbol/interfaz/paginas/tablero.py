"""
Tablero principal del Sistema Probabilístico de Fútbol v3.0.

Vista central de la jornada:
- Selector de liga y fecha
- Tabla de partidos con P(1), P(X), P(2), Over/Under, BTTS y cuotas
- Bandera de riesgo coloreada (VERDE / AMARILLO / ROJO)
- KPIs: total partidos, distribución de banderas, estado de deriva
- Mini-diagrama de fiabilidad del último mes (calibración visual)
- Exportación a CSV de la jornada completa
"""

from __future__ import annotations

import datetime
from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

# ─────────────────────────────────────────────
# Constantes de paleta
# ─────────────────────────────────────────────
_VERDE    = "#2E8B57"
_AMARILLO = "#E8A317"
_ROJO     = "#C0392B"
_AZUL     = "#1B3A5C"

_COLOR_BANDERA = {"VERDE": _VERDE, "AMARILLO": _AMARILLO, "ROJO": _ROJO}
_EMOJI_BANDERA = {"VERDE": "🟢", "AMARILLO": "🟡", "ROJO": "🔴"}

_LIGAS_DISPONIBLES = [
    "Premier League (ENG)",
    "La Liga (ESP)",
    "Bundesliga (GER)",
    "Serie A (ITA)",
    "Ligue 1 (FRA)",
]


# ─────────────────────────────────────────────
# Datos de demostración
# ─────────────────────────────────────────────

@st.cache_data(ttl=300, show_spinner=False)
def _datos_demo_jornada(liga: str, fecha: datetime.date) -> pd.DataFrame:
    """
    Genera datos de demostración para la jornada seleccionada.

    Retorna DataFrame con columnas:
        partido, p_local, p_empate, p_visitante, over25, btts,
        cuota_1, cuota_x, cuota_2, bandera, error_pp
    """
    rng = np.random.default_rng(hash(f"{liga}{fecha}") % (2**32))

    partidos = [
        ("Real Madrid", "Barcelona"),
        ("Atletico", "Sevilla"),
        ("Valencia", "Villarreal"),
        ("Betis", "Getafe"),
        ("Osasuna", "Celta"),
    ]
    filas = []
    for local, visitante in partidos:
        p_l = float(rng.uniform(0.30, 0.65))
        p_v = float(rng.uniform(0.15, 0.40))
        p_e = float(1.0 - p_l - p_v)
        p_e = max(p_e, 0.05)
        total = p_l + p_e + p_v
        p_l /= total; p_e /= total; p_v /= total

        error = float(rng.uniform(4.0, 30.0))
        bandera = "VERDE" if error <= 12.0 else ("AMARILLO" if error <= 20.0 else "ROJO")

        # Cuotas con margen ~7%
        cuota_1 = round(1.0 / (p_l * 1.07), 2)
        cuota_x = round(1.0 / (p_e * 1.07), 2)
        cuota_2 = round(1.0 / (p_v * 1.07), 2)

        filas.append({
            "partido":       f"{local} — {visitante}",
            "p_local":       round(p_l, 3),
            "p_empate":      round(p_e, 3),
            "p_visitante":   round(p_v, 3),
            "over25":        round(float(rng.uniform(0.40, 0.75)), 3),
            "btts":          round(float(rng.uniform(0.35, 0.65)), 3),
            "cuota_1":       cuota_1,
            "cuota_x":       cuota_x,
            "cuota_2":       cuota_2,
            "bandera":       bandera,
            "error_pp":      round(error, 1),
        })
    return pd.DataFrame(filas)


@st.cache_data(ttl=600, show_spinner=False)
def _datos_demo_fiabilidad() -> dict[str, list[float]]:
    """Genera datos de demostración para el diagrama de fiabilidad."""
    rng = np.random.default_rng(99)
    centros = [0.05 + 0.1 * i for i in range(10)]
    # Calibración ligeramente imperfecta
    frec_obs = [min(1.0, max(0.0, c + float(rng.uniform(-0.04, 0.04)))) for c in centros]
    return {"centros": centros, "frec_obs": frec_obs}


# ─────────────────────────────────────────────
# Componentes UI
# ─────────────────────────────────────────────

def _mostrar_filtros_lateral() -> tuple[str, datetime.date]:
    """
    Renderiza filtros de liga y fecha en la barra lateral.

    Retorna:
        Tupla (liga seleccionada, fecha seleccionada).
    """
    with st.sidebar:
        st.markdown(f"### Filtros Tablero")
        liga = st.selectbox("Liga", _LIGAS_DISPONIBLES, key="tb_liga")
        fecha = st.date_input(
            "Fecha",
            value=datetime.date.today(),
            key="tb_fecha",
        )
    return liga, fecha


def _kpis(df: pd.DataFrame) -> None:
    """Renderiza KPIs de la jornada: total, distribución banderas, deriva."""
    total     = len(df)
    n_verde   = int((df["bandera"] == "VERDE").sum())
    n_amarillo = int((df["bandera"] == "AMARILLO").sum())
    n_rojo    = int((df["bandera"] == "ROJO").sum())

    cols = st.columns(5)
    cols[0].metric("Total partidos",  total)
    cols[1].metric(
        "🟢 VERDE",
        n_verde,
        delta=f"{100*n_verde/max(total,1):.0f}%",
        delta_color="normal",
    )
    cols[2].metric(
        "🟡 AMARILLO",
        n_amarillo,
        delta=f"{100*n_amarillo/max(total,1):.0f}%",
        delta_color="off",
    )
    cols[3].metric(
        "🔴 ROJO",
        n_rojo,
        delta=f"{100*n_rojo/max(total,1):.0f}%",
        delta_color="inverse",
    )
    cols[4].metric("Estado deriva", "SIN DERIVA")


def _tabla_predicciones(df: pd.DataFrame) -> None:
    """
    Renderiza la tabla de predicciones con colores por bandera.

    Parámetros:
        df: DataFrame con predicciones de la jornada.
    """
    # Añadir emoji bandera como primera columna visual
    df_vis = df.copy()
    df_vis.insert(0, "🚦", df_vis["bandera"].map(_EMOJI_BANDERA))
    df_vis = df_vis.drop(columns=["bandera"])
    df_vis.columns = [
        "🚦", "Partido",
        "P(1)", "P(X)", "P(2)",
        "O/U 2.5", "BTTS",
        "Cuota 1", "Cuota X", "Cuota 2",
        "Error (pp)",
    ]

    # Destacar filas por bandera con estilo condicional
    def _colorear_fila(row: pd.Series) -> list[str]:
        bandera_orig = df.iloc[row.name]["bandera"]
        color_bg = {
            "VERDE":    "background-color: #e8f5e9",
            "AMARILLO": "background-color: #fff8e1",
            "ROJO":     "background-color: #ffebee",
        }.get(bandera_orig, "")
        return [color_bg] * len(row)

    styled = df_vis.style.apply(_colorear_fila, axis=1).format({
        "P(1)": "{:.1%}",
        "P(X)": "{:.1%}",
        "P(2)": "{:.1%}",
        "O/U 2.5": "{:.1%}",
        "BTTS": "{:.1%}",
        "Cuota 1": "{:.2f}",
        "Cuota X": "{:.2f}",
        "Cuota 2": "{:.2f}",
    })

    st.dataframe(styled, use_container_width=True, hide_index=True)


def _mini_fiabilidad() -> None:
    """Renderiza mini diagrama de fiabilidad del último mes."""
    datos = _datos_demo_fiabilidad()
    centros = datos["centros"]
    frec_obs = datos["frec_obs"]

    fig = go.Figure()
    # Línea perfecta
    fig.add_trace(go.Scatter(
        x=[0, 1], y=[0, 1],
        mode="lines",
        line=dict(dash="dash", color="gray", width=1),
        name="Calibración perfecta",
        showlegend=False,
    ))
    # Calibración del ensemble
    fig.add_trace(go.Scatter(
        x=centros, y=frec_obs,
        mode="lines+markers",
        marker=dict(color=_AZUL, size=7),
        line=dict(color=_AZUL, width=2),
        name="Ensemble",
    ))
    fig.update_layout(
        title="Calibración último mes",
        xaxis_title="Prob. predicha",
        yaxis_title="Frec. observada",
        height=280,
        margin=dict(l=30, r=10, t=35, b=30),
        plot_bgcolor="white",
        font=dict(size=11),
    )
    fig.update_xaxes(range=[0, 1], showgrid=True, gridcolor="#eeeeee")
    fig.update_yaxes(range=[0, 1], showgrid=True, gridcolor="#eeeeee")
    st.plotly_chart(fig, use_container_width=True)


def mostrar_tabla_predicciones(df_predicciones: pd.DataFrame) -> None:
    """
    Renderiza la tabla interactiva de predicciones con colores por bandera.

    Parámetros:
        df_predicciones: DataFrame con predicciones y metadatos de cada partido.
    """
    _tabla_predicciones(df_predicciones)


def mostrar_filtros() -> tuple[str, datetime.date]:
    """Renderiza los filtros de liga, fecha y bandera en la barra lateral."""
    return _mostrar_filtros_lateral()


def mostrar_tablero() -> None:
    """
    Renderiza la página del tablero principal con predicciones de jornada.
    Función principal llamada desde app_streamlit.py.
    """
    st.markdown(
        f"<h1 style='color:{_AZUL}'>📊 Tablero de Predicciones</h1>",
        unsafe_allow_html=True,
    )

    liga, fecha = _mostrar_filtros_lateral()

    df = _datos_demo_jornada(liga, fecha)

    # KPIs superiores
    _kpis(df)
    st.markdown("---")

    # Dos columnas: tabla + diagrama
    col_tabla, col_graf = st.columns([2, 1])

    with col_tabla:
        st.markdown(f"#### Jornada — {fecha.strftime('%d/%m/%Y')} · {liga}")
        _tabla_predicciones(df)

        # Exportación CSV
        csv = df.to_csv(index=False).encode("utf-8")
        st.download_button(
            label="⬇️ Exportar CSV",
            data=csv,
            file_name=f"jornada_{fecha}_{liga.split()[0]}.csv",
            mime="text/csv",
        )

    with col_graf:
        _mini_fiabilidad()

    st.caption(
        "⚠️ Datos de demostración. Conecta la base de datos para predicciones reales."
    )
