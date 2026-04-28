"""
Panel En Vivo (In-Play) del Sistema Probabilístico de Fútbol v3.0.

Actualiza probabilidades durante partidos en curso:
- Selector de partido activo
- Inputs: minuto de juego, goles local, goles visitante, tarjetas rojas
- Validación de entradas en la propia GUI
- Botón Recalcular → nuevas probabilidades 1X2 y bandera de riesgo
- Historial de snapshots con líneas temporales por resultado
"""

from __future__ import annotations

import datetime
from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

# ─────────────────────────────────────────────
# Constantes
# ─────────────────────────────────────────────
_VERDE    = "#2E8B57"
_AMARILLO = "#E8A317"
_ROJO     = "#C0392B"
_AZUL     = "#1B3A5C"

_PARTIDOS_EN_VIVO = [
    "Real Madrid — Barcelona",
    "Atletico — Sevilla",
    "Valencia — Villarreal",
]

_EMOJI_BANDERA = {"VERDE": "🟢", "AMARILLO": "🟡", "ROJO": "🔴"}


# ─────────────────────────────────────────────
# Lógica de recalibración en vivo (simplificada)
# ─────────────────────────────────────────────

def actualizar_probabilidades_inplay(
    partido_id: str,
    minuto: int,
    goles_local: int,
    goles_visitante: int,
    expulsiones_local: int = 0,
    expulsiones_visitante: int = 0,
) -> dict[str, Any]:
    """
    Recalcula probabilidades dado el estado actual del partido en vivo.

    Aplica factores heurísticos sobre la predicción pre-partido:
    - Factor goles: ventaja/desventaja ajusta p_local hacia 1 o 0
    - Factor tiempo: conforme avanza el minuto se reduce la incertidumbre
    - Factor roja: ajuste por expulsiones en cada bando

    Parámetros:
        partido_id:           Identificador del partido.
        minuto:               Minuto de juego actual (0–120).
        goles_local:          Goles marcados por el local.
        goles_visitante:      Goles marcados por el visitante.
        expulsiones_local:    Expulsiones acumuladas del local.
        expulsiones_visitante:Expulsiones acumuladas del visitante.

    Retorna:
        Dict con prob_local, prob_empate, prob_visitante, bandera, error_pp, minuto.
    """
    seed = hash(partido_id) % (2**32)
    rng  = np.random.default_rng(seed)

    # Probabilidades base pre-partido (demo determinista)
    p_l0 = float(rng.uniform(0.35, 0.60))
    p_v0 = float(rng.uniform(0.15, 0.35))
    p_e0 = max(1.0 - p_l0 - p_v0, 0.05)
    total = p_l0 + p_e0 + p_v0
    p_l0 /= total; p_e0 /= total; p_v0 /= total

    # Tiempo normalizado (0=inicio, 1=fin)
    t = float(min(minuto, 90)) / 90.0

    # Diferencia de goles y factores
    diff        = goles_local - goles_visitante
    factor_gol  = float(np.tanh(diff * 1.2) * 0.40)
    factor_roja = float((expulsiones_visitante - expulsiones_local) * 0.10)

    p_l = float(np.clip(p_l0 + (factor_gol + factor_roja) * t, 0.01, 0.97))
    p_v = float(np.clip(p_v0 - (factor_gol + factor_roja) * t, 0.01, 0.97))
    p_e = max(1.0 - p_l - p_v, 0.01)
    total = p_l + p_e + p_v
    p_l /= total; p_e /= total; p_v /= total

    # Error disminuye conforme el partido avanza (más información disponible)
    error = max(2.0, 18.0 * (1.0 - t))
    bandera = "VERDE" if error <= 12.0 else ("AMARILLO" if error <= 20.0 else "ROJO")

    return {
        "prob_local":     round(float(p_l), 3),
        "prob_empate":    round(float(p_e), 3),
        "prob_visitante": round(float(p_v), 3),
        "bandera":        bandera,
        "error_pp":       round(error, 1),
        "minuto":         minuto,
    }


# ─────────────────────────────────────────────
# Historial de snapshots en session_state
# ─────────────────────────────────────────────

def _clave_historial(partido: str) -> str:
    """Retorna la clave de session_state para el historial del partido."""
    return f"ev_historial_{partido.replace(' ', '_')}"


def _obtener_historial(partido: str) -> list[dict]:
    """Recupera el historial de snapshots desde session_state."""
    clave = _clave_historial(partido)
    if clave not in st.session_state:
        st.session_state[clave] = []
    return st.session_state[clave]  # type: ignore[return-value]


def _agregar_snapshot(partido: str, snap: dict) -> None:
    """Agrega un snapshot al historial y actualiza session_state."""
    historial = _obtener_historial(partido)
    snap["marca_tiempo"] = datetime.datetime.now().strftime("%H:%M:%S")
    historial.append(snap)
    st.session_state[_clave_historial(partido)] = historial


# ─────────────────────────────────────────────
# Gráficos
# ─────────────────────────────────────────────

def _grafico_evolucion(
    historial: list[dict],
    equipo_l: str,
    equipo_v: str,
) -> go.Figure:
    """Genera gráfico de líneas con evolución temporal de probabilidades."""
    minutos   = [h["minuto"] for h in historial]
    p_locales = [h["prob_local"] * 100 for h in historial]
    p_empates = [h["prob_empate"] * 100 for h in historial]
    p_visit   = [h["prob_visitante"] * 100 for h in historial]

    fig = go.Figure()
    for nombre, valores, color in [
        (f"P({equipo_l})", p_locales, _VERDE),
        ("P(Empate)",       p_empates, _AMARILLO),
        (f"P({equipo_v})", p_visit,   _ROJO),
    ]:
        fig.add_trace(go.Scatter(
            x=minutos, y=valores,
            name=nombre,
            mode="lines+markers",
            line=dict(color=color, width=2),
            marker=dict(size=6),
        ))

    fig.update_layout(
        title="Evolución de probabilidades en el partido",
        xaxis=dict(title="Minuto", range=[0, 95], showgrid=True, gridcolor="#eeeeee"),
        yaxis=dict(title="Prob. (%)", range=[0, 105], showgrid=True, gridcolor="#eeeeee"),
        height=320,
        margin=dict(l=40, r=20, t=40, b=40),
        plot_bgcolor="white",
        legend=dict(orientation="h", yanchor="bottom", y=1.02),
    )
    return fig


# ─────────────────────────────────────────────
# Función principal
# ─────────────────────────────────────────────

def mostrar_panel_envivo() -> None:
    """
    Renderiza el panel de predicciones en vivo.
    Usa st.session_state para mantener el historial de snapshots.
    """
    st.markdown(
        f"<h1 style='color:{_AZUL}'>⚡ Panel En Vivo</h1>",
        unsafe_allow_html=True,
    )

    # Cargar partidos en vivo reales
    with st.spinner("📶 Buscando partidos en vivo..."):
        try:
            from motor.api_football import obtener_partidos_en_vivo
            partidos_vivos = obtener_partidos_en_vivo()
            if partidos_vivos:
                opciones_vivo = [p["partido"] for p in partidos_vivos]
                datos_vivos   = {p["partido"]: p for p in partidos_vivos}
            else:
                opciones_vivo = _PARTIDOS_EN_VIVO
                datos_vivos   = {}
        except Exception:
            opciones_vivo = _PARTIDOS_EN_VIVO
            datos_vivos   = {}

    # Sidebar: selector de partido
    with st.sidebar:
        st.markdown("### ⚽ Partido activo")
        if datos_vivos:
            st.success(f"✅ {len(opciones_vivo)} partidos en vivo ahora")
        else:
            st.info("📅 Sin partidos en vivo — usando demo")
        partido = st.selectbox("Partido", opciones_vivo, key="ev_partido")

    equipo_l, equipo_v = partido.split(" — ")

    # Pre-rellenar con datos reales si el partido está en vivo
    datos_partido = datos_vivos.get(partido, {})
    min_default  = int(datos_partido.get("minuto", 45))
    gl_default   = int(datos_partido.get("goles_local", 0))
    gv_default   = int(datos_partido.get("goles_visitante", 0))
    estado_real  = datos_partido.get("estado", "")

    st.markdown(
        f"<h3 style='text-align:center;color:{_AZUL}'>"
        f"⚽ {equipo_l} vs {equipo_v}</h3>",
        unsafe_allow_html=True,
    )
    if estado_real:
        st.markdown(f"<p style='text-align:center;color:gray'>{estado_real}</p>", unsafe_allow_html=True)
    st.markdown("---")

    # ── Inputs de estado del partido ──
    col1, col2, col3 = st.columns(3)

    with col1:
        minuto = st.slider("⏱️ Minuto de juego", min_value=0, max_value=120, value=min_default, step=1, key="ev_min")

    with col2:
        st.markdown(f"**🟦 {equipo_l} (Local)**")
        goles_l = st.number_input("⚽ Goles anotados", min_value=0, max_value=20, value=gl_default, step=1, key="ev_gl")
        rojas_l = st.number_input("🟥 Expulsiones", min_value=0, max_value=11, value=0, step=1, key="ev_rl")

    with col3:
        st.markdown(f"**🟥 {equipo_v} (Visitante)**")
        goles_v = st.number_input("⚽ Goles anotados", min_value=0, max_value=20, value=gv_default, step=1, key="ev_gv")
        rojas_v = st.number_input("🟥 Expulsiones", min_value=0, max_value=11, value=0, step=1, key="ev_rv")

    # ── Validación ──
    if rojas_l + rojas_v > 4:
        st.warning("⚠️ Más de 4 expulsiones en total — verifica el dato.")
    if goles_l + goles_v > 15:
        st.warning("⚠️ Más de 15 goles totales — verifica el marcador.")

    # ── Botón Recalcular ──
    if st.button("🔄 Actualizar probabilidades en vivo", type="primary", use_container_width=True):
        snap = actualizar_probabilidades_inplay(
            partido_id=partido,
            minuto=int(minuto),
            goles_local=int(goles_l),
            goles_visitante=int(goles_v),
            expulsiones_local=int(rojas_l),
            expulsiones_visitante=int(rojas_v),
        )
        _agregar_snapshot(partido, snap)
        st.rerun()

    st.markdown("---")

    # ── Visualización del historial ──
    historial = _obtener_historial(partido)

    if historial:
        ultimo  = historial[-1]
        bandera = ultimo["bandera"]
        emoji   = _EMOJI_BANDERA.get(bandera, "")

        st.markdown(f"#### Probabilidades actuales — Min. {ultimo['minuto']} {emoji} {bandera}")
        c1, c2, c3 = st.columns(3)
        c1.metric(f"P({equipo_l})", f"{ultimo['prob_local']:.1%}")
        c2.metric("P(Empate)",      f"{ultimo['prob_empate']:.1%}")
        c3.metric(f"P({equipo_v})", f"{ultimo['prob_visitante']:.1%}")

        st.markdown("---")

        if len(historial) >= 2:
            st.markdown("#### 📈 Evolución de probabilidades")
            st.plotly_chart(
                _grafico_evolucion(historial, equipo_l, equipo_v),
                use_container_width=True,
            )

        # Historial tabular
        st.markdown("#### 📋 Historial de snapshots")
        df_hist = pd.DataFrame([
            {
                "Hora":            h["marca_tiempo"],
                "Min.":            h["minuto"],
                f"P({equipo_l})":  f"{h['prob_local']:.1%}",
                "P(X)":            f"{h['prob_empate']:.1%}",
                f"P({equipo_v})":  f"{h['prob_visitante']:.1%}",
                "Bandera":         h["bandera"],
                "Error (pp)":      h["error_pp"],
            }
            for h in reversed(historial)  # más reciente primero
        ])
        st.dataframe(df_hist, use_container_width=True, hide_index=True)

    else:
        st.info("💡 Introduce los datos del partido y pulsa **Actualizar** para ver las probabilidades en tiempo real.")

    st.caption("⚠️ Recalibración heurística. Conecta la API en vivo para datos reales del partido.")
