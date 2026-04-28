"""
Vista de Backtest del Sistema Probabilístico de Fútbol v3.0.

Visualiza resultados del backtest walk-forward con bootstrap IC:
- Tabla de métricas (Brier, Log Loss, ECE, ROI, %VERDE) con IC 95%
- Diagrama de fiabilidad Plotly (calibración visual)
- Evolución del Brier Score por jornada
- Histograma de Error_final con líneas verticales VERDE/AMARILLO/ROJO
- Semáforo de promoción a producción (¿Puede promover? Sí / No)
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

_LIGAS = [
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


# ─────────────────────────────────────────────
# Datos de demostración
# ─────────────────────────────────────────────

@st.cache_data(ttl=600, show_spinner=False)
def _metricas_demo(liga: str) -> dict:
    """
    Genera métricas de backtest de demostración con bootstrap IC.

    Retorna dict {nombre_métrica: {estimacion_puntual, ic_inferior, ic_superior}}.
    """
    rng = np.random.default_rng(hash(liga) % (2**32))

    def _ic(media: float, std: float) -> dict:
        return {
            "estimacion_puntual": round(media, 4),
            "ic_inferior":        round(media - 1.96 * std, 4),
            "ic_superior":        round(media + 1.96 * std, 4),
        }

    return {
        "brier":     _ic(float(rng.uniform(0.17, 0.22)), 0.012),
        "log_loss":  _ic(float(rng.uniform(0.78, 0.92)), 0.030),
        "ece":       _ic(float(rng.uniform(0.018, 0.035)), 0.005),
        "roi":       _ic(float(rng.uniform(-0.03, 0.02)), 0.015),
        "pct_verde": _ic(float(rng.uniform(0.52, 0.72)), 0.040),
    }


@st.cache_data(ttl=600, show_spinner=False)
def _serie_brier_demo(liga: str, n_jornadas: int = 30) -> list[dict]:
    """Genera serie temporal de Brier Score por jornada."""
    rng = np.random.default_rng(hash(liga) % (2**32) + 1)
    base = float(rng.uniform(0.18, 0.22))
    jornadas = []
    valor_actual = base
    for j in range(1, n_jornadas + 1):
        valor_actual += float(rng.uniform(-0.008, 0.008))
        valor_actual = float(np.clip(valor_actual, 0.12, 0.32))
        jornadas.append({"jornada": j, "brier": round(valor_actual, 4)})
    return jornadas


@st.cache_data(ttl=600, show_spinner=False)
def _errores_demo(liga: str, n: int = 200) -> list[float]:
    """Genera distribución de Error_final pp para histograma."""
    rng = np.random.default_rng(hash(liga) % (2**32) + 2)
    # Mezcla de gaussianas (partidos fáciles y difíciles)
    ez = list(rng.normal(8.0, 3.0, n // 2))
    dificiles = list(rng.normal(18.0, 4.0, n // 2))
    return [float(np.clip(v, 0.5, 45.0)) for v in ez + dificiles]


@st.cache_data(ttl=600, show_spinner=False)
def _fiabilidad_demo(liga: str) -> dict:
    """Genera datos del diagrama de fiabilidad."""
    rng = np.random.default_rng(hash(liga) % (2**32) + 3)
    centros  = [0.05 + 0.10 * i for i in range(10)]
    frec_obs = [float(np.clip(c + rng.uniform(-0.05, 0.05), 0.0, 1.0)) for c in centros]
    conteos  = [int(rng.integers(10, 80)) for _ in centros]
    return {"centros": centros, "frec_obs": frec_obs, "conteos": conteos}


# ─────────────────────────────────────────────
# Gráficos
# ─────────────────────────────────────────────

def grafico_acumulacion_pnl(df_resultados: pd.DataFrame) -> go.Figure:
    """
    Genera gráfico de acumulación de P&L con intervalos de confianza bootstrap.

    Parámetros:
        df_resultados: DataFrame con columnas jornada, pnl_medio, ic_inf, ic_sup.

    Retorna:
        Figura Plotly.
    """
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=df_resultados["jornada"],
        y=df_resultados["pnl_medio"].cumsum(),
        mode="lines",
        name="P&L acumulado",
        line=dict(color=_AZUL, width=2),
    ))
    fig.update_layout(
        title="Acumulación de P&L",
        xaxis_title="Jornada",
        yaxis_title="P&L acumulado",
        height=300,
        margin=dict(l=40, r=20, t=40, b=40),
        plot_bgcolor="white",
    )
    return fig


def grafico_calibracion(
    probabilidades: list[float],
    resultados: list[int],
    n_bins: int = 10,
) -> go.Figure:
    """
    Genera reliability diagram para visualizar la calibración del modelo.

    Parámetros:
        probabilidades: Lista de probabilidades predichas [0, 1].
        resultados:     Lista de resultados reales binarios {0, 1}.
        n_bins:         Número de bins de probabilidad.

    Retorna:
        Figura Plotly.
    """
    p = np.array(probabilidades)
    r = np.array(resultados)
    bordes   = np.linspace(0.0, 1.0, n_bins + 1)
    centros  = [(bordes[i] + bordes[i + 1]) / 2 for i in range(n_bins)]
    frec_obs = []
    conteos  = []
    for i in range(n_bins):
        mask = (p >= bordes[i]) & (p < bordes[i + 1])
        if mask.sum() > 0:
            frec_obs.append(float(r[mask].mean()))
            conteos.append(int(mask.sum()))
        else:
            frec_obs.append(float("nan"))
            conteos.append(0)

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=[0, 1], y=[0, 1],
        mode="lines", name="Calibración perfecta",
        line=dict(dash="dash", color="gray", width=1),
        showlegend=False,
    ))
    fig.add_trace(go.Scatter(
        x=centros, y=frec_obs,
        mode="lines+markers",
        name="Ensemble",
        marker=dict(color=_AZUL, size=8),
        line=dict(color=_AZUL, width=2),
    ))
    fig.update_layout(
        title="Diagrama de fiabilidad",
        xaxis=dict(title="Prob. predicha", range=[0, 1], showgrid=True, gridcolor="#eee"),
        yaxis=dict(title="Frec. observada", range=[0, 1], showgrid=True, gridcolor="#eee"),
        height=320, margin=dict(l=40, r=20, t=40, b=40),
        plot_bgcolor="white",
    )
    return fig


def _grafico_brier_jornadas(serie: list[dict]) -> go.Figure:
    """Gráfico de línea con Brier Score por jornada."""
    jornadas = [d["jornada"] for d in serie]
    brieres  = [d["brier"]   for d in serie]

    fig = go.Figure()
    fig.add_hline(y=0.23, line_dash="dash", line_color=_ROJO, annotation_text="Umbral 0.23")
    fig.add_trace(go.Scatter(
        x=jornadas, y=brieres,
        mode="lines+markers",
        name="Brier Score",
        line=dict(color=_AZUL, width=2),
        marker=dict(size=5),
    ))
    fig.update_layout(
        title="Evolución Brier Score por jornada",
        xaxis_title="Jornada",
        yaxis_title="Brier Score",
        height=300,
        margin=dict(l=40, r=20, t=40, b=40),
        plot_bgcolor="white",
    )
    fig.update_xaxes(showgrid=True, gridcolor="#eeeeee")
    fig.update_yaxes(showgrid=True, gridcolor="#eeeeee")
    return fig


def _grafico_histograma_errores(errores: list[float]) -> go.Figure:
    """Histograma de Error_final con líneas de umbral VERDE/AMARILLO/ROJO."""
    fig = go.Figure()
    fig.add_trace(go.Histogram(
        x=errores,
        nbinsx=30,
        marker_color=_AZUL,
        opacity=0.75,
        name="Error final (pp)",
    ))
    # Líneas de umbral
    for umbral, color, etiqueta in [
        (12.0, _VERDE,    "VERDE ≤ 12"),
        (20.0, _AMARILLO, "AMARILLO ≤ 20"),
    ]:
        fig.add_vline(
            x=umbral,
            line_dash="dash",
            line_color=color,
            annotation_text=etiqueta,
            annotation_position="top right",
        )
    fig.update_layout(
        title="Distribución de Error_final (pp)",
        xaxis_title="Error final (pp)",
        yaxis_title="Frecuencia",
        height=300,
        margin=dict(l=40, r=20, t=40, b=40),
        plot_bgcolor="white",
        showlegend=False,
    )
    return fig


def _semaforo_promocion(metricas: dict) -> None:
    """
    Muestra semáforo de promoción a producción según criterios de backtest.

    Criterios (IC 95%):
        brier.ic_superior  < 0.23
        log_loss.ic_superior < 0.95
        ece.ic_superior    < 0.04
        roi.ic_inferior    > -0.02
        pct_verde.ic_inferior > 0.50
    """
    criterios = {
        "brier":     ("ic_superior", "<",  0.23),
        "log_loss":  ("ic_superior", "<",  0.95),
        "ece":       ("ic_superior", "<",  0.04),
        "roi":       ("ic_inferior", ">", -0.02),
        "pct_verde": ("ic_inferior", ">",  0.50),
    }

    fallos = []
    for clave, (lado, op, umbral) in criterios.items():
        if clave not in metricas:
            continue
        valor = metricas[clave].get(lado, None)
        if valor is None:
            continue
        falla = (op == "<" and valor >= umbral) or (op == ">" and valor <= umbral)
        if falla:
            fallos.append(f"{clave}.{lado} = {valor:.4f} (criterio: {op}{umbral})")

    puede = len(fallos) == 0
    color = _VERDE if puede else _ROJO
    emoji = "✅" if puede else "❌"
    texto = "Puede promover a producción" if puede else "No cumple criterios de promoción"

    st.markdown(
        f"<div style='background:{color}22;border-left:5px solid {color};"
        f"padding:14px;border-radius:6px;'>"
        f"<h3 style='color:{color};margin:0'>{emoji} {texto}</h3>"
        f"</div>",
        unsafe_allow_html=True,
    )
    if fallos:
        st.markdown("**Criterios incumplidos:**")
        for f in fallos:
            st.markdown(f"- {f}")


def _tabla_metricas(metricas: dict) -> None:
    """Renderiza tabla de métricas con IC bootstrap."""
    _nombres = {
        "brier":     "Brier Score 1X2",
        "log_loss":  "Log Loss",
        "ece":       "ECE",
        "roi":       "ROI simulado",
        "pct_verde": "% VERDE",
    }
    filas = []
    for clave, meta in metricas.items():
        puntual = meta["estimacion_puntual"]
        inf     = meta["ic_inferior"]
        sup     = meta["ic_superior"]
        filas.append({
            "Métrica":   _nombres.get(clave, clave),
            "Estimación": f"{puntual:.4f}",
            "IC 95% inf": f"{inf:.4f}",
            "IC 95% sup": f"{sup:.4f}",
        })

    df = pd.DataFrame(filas)
    st.dataframe(df, use_container_width=True, hide_index=True)


# ─────────────────────────────────────────────
# Función principal
# ─────────────────────────────────────────────

def mostrar_vista_backtest() -> None:
    """
    Renderiza la vista completa de resultados de backtest walk-forward.
    Carga resultados desde la base de datos o genera datos demo si no hay datos.
    """
    st.markdown(
        f"<h1 style='color:{_AZUL}'>📈 Resultados de Backtest</h1>",
        unsafe_allow_html=True,
    )

    # Sidebar: filtros
    with st.sidebar:
        st.markdown("### 🎯 Filtros")
        liga = st.selectbox("🏆 Liga", _LIGAS, key="bt_liga")

    metricas = _metricas_demo(liga)
    serie    = _serie_brier_demo(liga)
    errores  = _errores_demo(liga)
    fiab     = _fiabilidad_demo(liga)

    # ── Semáforo de promoción ──
    _semaforo_promocion(metricas)
    st.markdown("---")

    # ── Tabla de métricas ──
    st.markdown("#### 📋 Métricas con Intervalos de Confianza Bootstrap (IC 95%)")
    _tabla_metricas(metricas)
    st.markdown("---")

    # ── Gráficos (2 columnas) ──
    col1, col2 = st.columns(2)
    with col1:
        st.plotly_chart(_grafico_brier_jornadas(serie), use_container_width=True)

    with col2:
        fig_cal = grafico_calibracion(
            probabilidades=fiab["centros"],
            resultados=[round(v) for v in fiab["frec_obs"]],
        )
        st.plotly_chart(fig_cal, use_container_width=True)

    # ── Histograma error_final ──
    st.plotly_chart(_grafico_histograma_errores(errores), use_container_width=True)

    st.caption("⚠️ Datos de demostración. Conecta la base de datos para resultados reales del backtest.")
