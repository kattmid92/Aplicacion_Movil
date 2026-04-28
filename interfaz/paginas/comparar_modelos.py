"""
Página de comparación de modelos del Sistema Probabilístico de Fútbol v3.0.

Compara el rendimiento de cada modelo del ensemble BMA:
- Tabla de pesos BMA actuales por liga y mercado
- Barras de rendimiento relativo (Brier Score por modelo)
- Histórico de pesos BMA en el tiempo (área apilada)
- Diagnósticos del Modelo B (PyMC v5): R-hat, ESS, divergencias
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
import streamlit as st

# ─────────────────────────────────────────────
# Constantes
# ─────────────────────────────────────────────
_VERDE    = "#2E8B57"
_AMARILLO = "#E8A317"
_ROJO     = "#C0392B"
_AZUL     = "#1B3A5C"

_MODELOS  = ["Dixon-Coles", "Poisson Bivariado", "Modelo B (PyMC)"]
_LIGAS    = [
    "Premier League (Inglaterra)",
    "La Liga (España)",
    "Bundesliga (Alemania)",
    "Serie A (Italia)",
    "Ligue 1 (Francia)",
    "Liga 1 (Perú)",
    "Champions League",
    "Europa League",
    "Copa Libertadores",
    "Copa Sudamericana",
    "Copa América",
    "Mundial",
]
_MERCADOS = ["1X2 Local", "1X2 Empate", "1X2 Visitante", "Más de 2.5", "Ambos marcan"]


# ─────────────────────────────────────────────
# Datos de demostración
# ─────────────────────────────────────────────

@st.cache_data(ttl=600, show_spinner=False)
def _pesos_actuales_demo() -> pd.DataFrame:
    """Genera tabla de pesos BMA actuales por liga y mercado."""
    rng = np.random.default_rng(77)
    filas = []
    for liga in _LIGAS:
        for mercado in _MERCADOS:
            w = rng.dirichlet([2.0, 1.5, 1.0])  # pesos con suma=1
            w = np.maximum(w, 0.05)
            w /= w.sum()
            filas.append({
                "Liga":    liga,
                "Mercado": mercado,
                "Dixon-Coles":       round(float(w[0]), 3),
                "Poisson Bivariado": round(float(w[1]), 3),
                "Modelo B (PyMC)":   round(float(w[2]), 3),
            })
    return pd.DataFrame(filas)


@st.cache_data(ttl=600, show_spinner=False)
def _metricas_por_modelo_demo(liga: str) -> pd.DataFrame:
    """Genera métricas de rendimiento por modelo para la liga dada."""
    rng = np.random.default_rng(hash(liga) % (2**32) + 10)
    filas = []
    for modelo in _MODELOS:
        brier_base = float(rng.uniform(0.18, 0.24))
        filas.append({
            "Modelo":    modelo,
            "Brier":     round(brier_base, 4),
            "Log Loss":  round(float(rng.uniform(0.78, 0.93)), 4),
            "ECE":       round(float(rng.uniform(0.015, 0.040)), 4),
            "Peso medio":round(float(rng.uniform(0.15, 0.50)), 3),
        })
    return pd.DataFrame(filas)


@st.cache_data(ttl=600, show_spinner=False)
def _historico_pesos_demo(liga: str, n: int = 20) -> pd.DataFrame:
    """Genera histórico de pesos BMA en el tiempo."""
    rng = np.random.default_rng(hash(liga) % (2**32) + 20)
    filas = []
    w = rng.dirichlet([2.0, 1.5, 1.0])
    for semana in range(1, n + 1):
        w += rng.uniform(-0.03, 0.03, 3)
        w  = np.maximum(w, 0.05)
        w /= w.sum()
        filas.append({
            "Semana":            semana,
            "Dixon-Coles":       round(float(w[0]), 3),
            "Poisson Bivariado": round(float(w[1]), 3),
            "Modelo B (PyMC)":   round(float(w[2]), 3),
        })
    return pd.DataFrame(filas)


@st.cache_data(ttl=600, show_spinner=False)
def _diagnosticos_modelo_b_demo() -> pd.DataFrame:
    """Genera diagnósticos del Modelo B: R-hat, ESS, divergencias."""
    rng = np.random.default_rng(55)
    parametros = [
        "ataque_local_media", "ataque_visitante_media",
        "defensa_local_media", "defensa_visitante_media",
        "factor_local", "rho_correlacion",
        "Z_intensidad_media", "Q_disciplina_media",
    ]
    filas = []
    for param in parametros:
        r_hat = float(rng.uniform(1.000, 1.012))
        ess   = int(rng.integers(800, 4000))
        div   = int(rng.integers(0, 3))
        ok    = r_hat < 1.05 and ess > 400 and div == 0
        filas.append({
            "Parámetro":    param,
            "R-hat":        round(r_hat, 4),
            "ESS":          ess,
            "Divergencias": div,
            "Estado":       "✅ OK" if ok else "⚠️ ALERTA",
        })
    return pd.DataFrame(filas)


# ─────────────────────────────────────────────
# Gráficos
# ─────────────────────────────────────────────

def grafico_evolucion_pesos(df_pesos: pd.DataFrame) -> go.Figure:
    """
    Genera gráfico de área apilada con evolución de pesos BMA en el tiempo.

    Parámetros:
        df_pesos: DataFrame con columnas Semana, Dixon-Coles,
                  Poisson Bivariado, Modelo B (PyMC).

    Retorna:
        Figura Plotly.
    """
    colores_area = [_AZUL, _VERDE, _AMARILLO]
    fig = go.Figure()

    for modelo, color in zip(_MODELOS, colores_area):
        fig.add_trace(go.Scatter(
            x=df_pesos["Semana"],
            y=df_pesos[modelo] * 100,
            name=modelo,
            mode="lines",
            stackgroup="one",
            line=dict(color=color, width=1),
        ))

    fig.update_layout(
        title="Evolución histórica de pesos BMA",
        xaxis_title="Semana",
        yaxis_title="Peso (%)",
        height=320,
        margin=dict(l=40, r=20, t=40, b=40),
        plot_bgcolor="white",
        legend=dict(orientation="h", yanchor="bottom", y=1.02),
    )
    fig.update_yaxes(range=[0, 100])
    return fig


def tabla_metricas_comparativa(df_metricas: pd.DataFrame) -> None:
    """
    Renderiza tabla comparativa de métricas con resaltado del mejor modelo.

    Parámetros:
        df_metricas: DataFrame con métricas por modelo.
    """
    def _resaltar_mejor(col: pd.Series) -> list[str]:
        if col.name not in ("Brier", "Log Loss", "ECE"):
            return [""] * len(col)
        idx_min = col.idxmin()
        return [f"background-color:{_VERDE}33;font-weight:bold" if i == idx_min else ""
                for i in col.index]

    styled = df_metricas.style.apply(_resaltar_mejor)
    st.dataframe(styled, use_container_width=True, hide_index=True)


def _grafico_barras_brier(df_met: pd.DataFrame) -> go.Figure:
    """Gráfico de barras con Brier Score por modelo."""
    fig = go.Figure(go.Bar(
        x=df_met["Modelo"],
        y=df_met["Brier"] * 100,
        marker_color=[_AZUL, _VERDE, _AMARILLO],
        text=[f"{v:.2f}%" for v in df_met["Brier"] * 100],
        textposition="outside",
    ))
    fig.add_hline(
        y=23.0, line_dash="dash",
        line_color=_ROJO,
        annotation_text="Umbral 0.23",
    )
    fig.update_layout(
        title="Brier Score por modelo (menor = mejor)",
        yaxis_title="Brier Score × 100",
        height=300,
        margin=dict(l=40, r=20, t=40, b=40),
        plot_bgcolor="white",
        showlegend=False,
    )
    return fig


def _tabla_diagnosticos(df_diag: pd.DataFrame) -> None:
    """Renderiza tabla de diagnósticos con resaltado por estado."""
    def _color_estado(val: str) -> str:
        if "OK" in val:     return f"color:{_VERDE};font-weight:bold"
        if "ALERTA" in val: return f"color:{_AMARILLO};font-weight:bold"
        return ""

    styled = df_diag.style.map(_color_estado, subset=["Estado"])
    st.dataframe(styled, use_container_width=True, hide_index=True)


# ─────────────────────────────────────────────
# Función principal
# ─────────────────────────────────────────────

def mostrar_comparar_modelos() -> None:
    """
    Renderiza la página de comparación de rendimiento entre modelos.
    Carga métricas históricas y diagnósticos desde la base de datos (o demo).
    """
    st.markdown(
        f"<h1 style='color:{_AZUL}'>⚖️ Comparación de Modelos</h1>",
        unsafe_allow_html=True,
    )

    # Sidebar: filtro liga
    with st.sidebar:
        st.markdown("### 🎯 Filtros")
        liga = st.selectbox("🏆 Liga", _LIGAS, key="cm_liga")

    # ── Pesos actuales ──
    st.markdown("#### 📊 Pesos BMA actuales por liga y mercado")
    df_pesos = _pesos_actuales_demo()
    df_liga  = df_pesos[df_pesos["Liga"] == liga].drop(columns=["Liga"])

    def _estilo_pesos(col: pd.Series) -> list[str]:
        if col.name not in _MODELOS:
            return [""] * len(col)
        return [
            f"background-color:{_AZUL}33" if v == col.max() else ""
            for v in col
        ]

    st.dataframe(
        df_liga.style.apply(_estilo_pesos).format({m: "{:.1%}" for m in _MODELOS}),
        use_container_width=True,
        hide_index=True,
    )

    st.markdown("---")

    # ── Métricas comparativas ──
    col1, col2 = st.columns([1, 1])
    df_met = _metricas_por_modelo_demo(liga)

    with col1:
        st.markdown("#### 🏆 Rendimiento por modelo")
        tabla_metricas_comparativa(df_met)

    with col2:
        st.plotly_chart(_grafico_barras_brier(df_met), use_container_width=True)

    st.markdown("---")

    # ── Histórico de pesos ──
    st.markdown("#### 📈 Evolución histórica de pesos BMA")
    df_hist = _historico_pesos_demo(liga)
    st.plotly_chart(grafico_evolucion_pesos(df_hist), use_container_width=True)

    st.markdown("---")

    # ── Diagnósticos Modelo B ──
    st.markdown("#### 🔬 Diagnósticos Modelo B (PyMC v5)")
    st.caption("R-hat < 1.05 y ESS > 400 son indicadores de convergencia aceptable.")
    df_diag = _diagnosticos_modelo_b_demo()
    _tabla_diagnosticos(df_diag)

    # Resumen de convergencia
    n_ok     = int((df_diag["Estado"] == "✅ OK").sum())
    n_alerta = len(df_diag) - n_ok
    col_a, col_b = st.columns(2)
    col_a.metric("✅ Parámetros OK",    n_ok)
    col_b.metric("⚠️ Parámetros alerta", n_alerta)

    st.caption("⚠️ Datos de demostración. Conecta la base de datos para diagnósticos reales.")
