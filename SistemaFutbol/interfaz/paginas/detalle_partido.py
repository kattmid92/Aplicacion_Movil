"""
Página de detalle de partido del Sistema Probabilístico de Fútbol v3.0.

Análisis profundo de un partido seleccionado:
- Probabilidades de TODOS los mercados (1X2, BTTS, Over/Under múltiple)
- Pesos BMA actuales (Dixon-Coles, Poisson Bivariado, Modelo B)
- Componentes del Risk Engine (riesgo datos, riesgo modelo, error final)
- Heatmap Plotly 11×11 del marcador exacto
- Features clave del partido (Elo, fatiga, H2H, altitud, árbitro)
"""

from __future__ import annotations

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

_PARTIDOS_DEMO = [
    "Real Madrid — Barcelona",
    "Atletico — Sevilla",
    "Valencia — Villarreal",
    "Betis — Getafe",
    "Osasuna — Celta",
]


# ─────────────────────────────────────────────
# Generación de datos de demostración
# ─────────────────────────────────────────────

@st.cache_data(ttl=300, show_spinner=False)
def _datos_partido_demo(partido: str) -> dict:
    """
    Genera predicciones y features de demostración para un partido.

    Retorna dict con mercados, pesos_bma, riesgo y features.
    """
    seed = hash(partido) % (2**32)
    rng  = np.random.default_rng(seed)

    p_l = float(rng.uniform(0.35, 0.60))
    p_v = float(rng.uniform(0.15, 0.35))
    p_e = 1.0 - p_l - p_v
    p_e = max(p_e, 0.05)
    total = p_l + p_e + p_v
    p_l /= total; p_e /= total; p_v /= total

    # Matriz de marcadores exactos (Poisson independiente aproximado)
    lambda_l = -np.log(1.0 - p_l) * 1.5 + 0.8
    lambda_v = -np.log(1.0 - p_v) * 1.5 + 0.6
    max_g = 10
    matriz = np.zeros((max_g + 1, max_g + 1))
    for gl in range(max_g + 1):
        for gv in range(max_g + 1):
            from math import exp, factorial
            prob = (exp(-lambda_l) * lambda_l**gl / factorial(gl) *
                    exp(-lambda_v) * lambda_v**gv / factorial(gv))
            matriz[gl, gv] = prob
    matriz /= matriz.sum()

    # Pesos BMA
    w_dc  = float(rng.uniform(0.30, 0.50))
    w_bvp = float(rng.uniform(0.20, 0.40))
    w_b   = 1.0 - w_dc - w_bvp
    w_b   = max(w_b, 0.05)
    total_w = w_dc + w_bvp + w_b
    w_dc /= total_w; w_bvp /= total_w; w_b /= total_w

    # Riesgo
    r_datos  = float(rng.uniform(0.1, 0.7))
    r_modelo = float(rng.uniform(2.0, 20.0))
    error_mc = float(rng.uniform(1.0, 5.0))
    error_f  = float(np.sqrt(r_datos**2 * 400 + r_modelo**2 + error_mc**2))
    bandera  = "VERDE" if error_f <= 12.0 else ("AMARILLO" if error_f <= 20.0 else "ROJO")

    return {
        "mercados": {
            "1 (Local)":          round(p_l, 3),
            "X (Empate)":         round(p_e, 3),
            "2 (Visitante)":      round(p_v, 3),
            "Over 1.5 goles":     round(float(rng.uniform(0.65, 0.90)), 3),
            "Over 2.5 goles":     round(float(rng.uniform(0.45, 0.70)), 3),
            "Over 3.5 goles":     round(float(rng.uniform(0.20, 0.45)), 3),
            "BTTS (Ambos marcan)":round(float(rng.uniform(0.35, 0.65)), 3),
            "Gana local + Over 2.5": round(p_l * 0.65, 3),
        },
        "pesos_bma": {
            "Dixon-Coles":        round(w_dc, 3),
            "Poisson Bivariado":  round(w_bvp, 3),
            "Modelo B (PyMC)":    round(w_b, 3),
        },
        "riesgo": {
            "riesgo_datos":       round(r_datos, 3),
            "riesgo_modelo_pp":   round(r_modelo, 2),
            "error_mc_pp":        round(error_mc, 2),
            "error_final_pp":     round(error_f, 2),
            "bandera":            bandera,
        },
        "features": {
            "Elo local":          int(rng.integers(1400, 1900)),
            "Elo visitante":      int(rng.integers(1300, 1800)),
            "Fatiga local":       round(float(rng.uniform(0.0, 0.8)), 2),
            "Fatiga visitante":   round(float(rng.uniform(0.0, 0.8)), 2),
            "H2H victorias local": int(rng.integers(0, 10)),
            "H2H empates":        int(rng.integers(0, 6)),
            "Altitud (m)":        int(rng.integers(0, 800)),
            "Incertidumbre árbitro": round(float(rng.uniform(0.1, 0.9)), 2),
        },
        "matriz_marcadores": matriz,
    }


# ─────────────────────────────────────────────
# Gráficos
# ─────────────────────────────────────────────

def grafico_heatmap_marcadores(
    matriz_probs: np.ndarray,
    local: str = "Local",
    visitante: str = "Visitante",
    max_g: int = 6,
) -> go.Figure:
    """
    Genera heatmap de probabilidades de marcador exacto (max_g × max_g).

    Parámetros:
        matriz_probs: Array (N×N) con probabilidades por marcador.
        local:        Nombre del equipo local (etiqueta eje Y).
        visitante:    Nombre del equipo visitante (etiqueta eje X).
        max_g:        Número máximo de goles a mostrar por eje.

    Retorna:
        Figura Plotly con heatmap interactivo.
    """
    sub = matriz_probs[:max_g + 1, :max_g + 1]
    # Renormalizar recorte
    sub = sub / sub.sum() if sub.sum() > 0 else sub

    etiquetas = [str(i) for i in range(max_g + 1)]
    texto = [[f"{sub[gl, gv]:.1%}" for gv in range(max_g + 1)]
             for gl in range(max_g + 1)]

    fig = go.Figure(go.Heatmap(
        z=sub.tolist(),
        x=etiquetas,
        y=etiquetas,
        text=texto,
        texttemplate="%{text}",
        colorscale=[
            [0.0, "#ffffff"],
            [0.3, "#b7e4c7"],
            [0.6, "#2E8B57"],
            [1.0, "#1B3A5C"],
        ],
        showscale=True,
        hoverongaps=False,
    ))
    fig.update_layout(
        title=dict(text=f"Marcador exacto — {local} (Y) vs {visitante} (X)", font=dict(size=13)),
        xaxis=dict(title=f"Goles {visitante}", tickfont=dict(size=11)),
        yaxis=dict(title=f"Goles {local}", tickfont=dict(size=11), autorange="reversed"),
        height=400,
        margin=dict(l=50, r=10, t=45, b=40),
    )
    return fig


def _grafico_pesos_bma(pesos: dict[str, float]) -> go.Figure:
    """Gráfico de barras horizontales con pesos BMA."""
    nombres = list(pesos.keys())
    valores = [pesos[n] * 100 for n in nombres]
    colores = [_AZUL, _VERDE, _AMARILLO]

    fig = go.Figure(go.Bar(
        x=valores, y=nombres,
        orientation="h",
        marker_color=colores[:len(nombres)],
        text=[f"{v:.1f}%" for v in valores],
        textposition="outside",
    ))
    fig.update_layout(
        title="Pesos BMA actuales",
        xaxis=dict(title="Peso (%)", range=[0, 110]),
        height=200,
        margin=dict(l=130, r=50, t=35, b=30),
        plot_bgcolor="white",
    )
    return fig


def _grafico_mercados(mercados: dict[str, float]) -> go.Figure:
    """Gráfico de barras con probabilidades por mercado."""
    nombres = list(mercados.keys())
    valores = [mercados[n] * 100 for n in nombres]
    colores = [_VERDE if v >= 50 else (_AMARILLO if v >= 30 else _ROJO) for v in valores]

    fig = go.Figure(go.Bar(
        y=nombres, x=valores,
        orientation="h",
        marker_color=colores,
        text=[f"{v:.1f}%" for v in valores],
        textposition="outside",
    ))
    fig.update_layout(
        title="Probabilidades por mercado",
        xaxis=dict(title="Probabilidad (%)", range=[0, 115]),
        height=350,
        margin=dict(l=180, r=60, t=35, b=30),
        plot_bgcolor="white",
    )
    return fig


# ─────────────────────────────────────────────
# Componentes Risk Engine
# ─────────────────────────────────────────────

def _mostrar_risk_engine(riesgo: dict) -> None:
    """Renderiza los componentes del Risk Engine con métricas y semáforo."""
    bandera  = riesgo["bandera"]
    color_bg = {"VERDE": "#e8f5e9", "AMARILLO": "#fff8e1", "ROJO": "#ffebee"}.get(bandera, "white")
    emoji    = {"VERDE": "🟢", "AMARILLO": "🟡", "ROJO": "🔴"}.get(bandera, "")

    st.markdown(
        f"<div style='background:{color_bg};padding:12px;border-radius:8px;'>"
        f"<b>{emoji} Bandera de riesgo: {bandera}</b>"
        f"</div>",
        unsafe_allow_html=True,
    )
    st.write("")

    cols = st.columns(4)
    cols[0].metric("Riesgo datos",   f"{riesgo['riesgo_datos']:.2f}")
    cols[1].metric("Riesgo modelo",  f"{riesgo['riesgo_modelo_pp']:.1f} pp")
    cols[2].metric("Error MC",       f"{riesgo['error_mc_pp']:.1f} pp")
    cols[3].metric("Error final",    f"{riesgo['error_final_pp']:.1f} pp")


# ─────────────────────────────────────────────
# Funciones públicas
# ─────────────────────────────────────────────

def mostrar_detalle_partido(partido_id: str | None = None) -> None:
    """
    Renderiza la página de detalle para un partido específico.

    Parámetros:
        partido_id: Identificador del partido (si None, muestra selector).
    """
    st.markdown(
        f"<h1 style='color:{_AZUL}'>🔍 Detalle de Partido</h1>",
        unsafe_allow_html=True,
    )

    # Selector de partido en sidebar
    with st.sidebar:
        st.markdown("### Seleccionar partido")
        seleccion = st.selectbox("Partido", _PARTIDOS_DEMO, key="det_partido")

    equipo_local, equipo_visitante = seleccion.split(" — ")
    datos = _datos_partido_demo(seleccion)

    st.markdown(
        f"<h3 style='text-align:center;color:{_AZUL}'>"
        f"⚽ {equipo_local} vs {equipo_visitante}"
        f"</h3>",
        unsafe_allow_html=True,
    )
    st.markdown("---")

    # ── Fila 1: Mercados + Heatmap ──
    col_merc, col_heat = st.columns([1, 1])

    with col_merc:
        st.plotly_chart(
            _grafico_mercados(datos["mercados"]),
            use_container_width=True,
        )

    with col_heat:
        fig_heat = grafico_heatmap_marcadores(
            datos["matriz_marcadores"],
            local=equipo_local,
            visitante=equipo_visitante,
        )
        st.plotly_chart(fig_heat, use_container_width=True)

    st.markdown("---")

    # ── Fila 2: Pesos BMA + Risk Engine ──
    col_bma, col_risk = st.columns([1, 1])

    with col_bma:
        st.plotly_chart(
            _grafico_pesos_bma(datos["pesos_bma"]),
            use_container_width=True,
        )

    with col_risk:
        st.markdown("#### ⚙️ Risk Engine")
        _mostrar_risk_engine(datos["riesgo"])

    st.markdown("---")

    # ── Fila 3: Features del partido ──
    st.markdown("#### 📋 Features del partido")
    df_feat = pd.DataFrame(
        {"Feature": list(datos["features"].keys()),
         "Valor":   list(datos["features"].values())}
    )
    st.dataframe(df_feat, use_container_width=True, hide_index=True)

    st.caption("⚠️ Datos de demostración. Conecta la base de datos para datos reales.")
