"""
Panel What-If (¿Qué pasaría si?) del Sistema Probabilístico de Fútbol v3.0.

Simulador interactivo de escenarios hipotéticos:
- Sliders para modificar parámetros: Elo, xG, fatiga, altitud, ventaja local
- Toggles para activar/desactivar features individuales y modelos del ensemble
- Botón Simular → predicción original vs hipotética lado a lado
- Tabla de diferencias en puntos porcentuales (pp) por mercado
- Gráfico comparativo de barras con sensibilidad de parámetros
"""

from __future__ import annotations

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

_PARTIDOS_DEMO = [
    "Real Madrid — Barcelona",
    "Atletico — Sevilla",
    "Valencia — Villarreal",
    "Betis — Getafe",
]


# ─────────────────────────────────────────────
# Lógica de simulación simplificada
# ─────────────────────────────────────────────

def _prediccion_base(partido: str) -> dict[str, float]:
    """Genera predicción base determinista de demostración."""
    rng = np.random.default_rng(hash(partido) % (2**32))
    p_l = float(rng.uniform(0.35, 0.60))
    p_v = float(rng.uniform(0.15, 0.35))
    p_e = max(1.0 - p_l - p_v, 0.05)
    total = p_l + p_e + p_v
    return {
        "p_local":     round(p_l / total, 3),
        "p_empate":    round(p_e / total, 3),
        "p_visitante": round(p_v / total, 3),
        "over25":      round(float(rng.uniform(0.45, 0.65)), 3),
        "btts":        round(float(rng.uniform(0.40, 0.60)), 3),
    }


def _simular_hipotetico(
    base: dict[str, float],
    delta_elo_local: float,
    delta_xg_local: float,
    delta_fatiga_local: float,
    ventaja_local_activa: bool,
    modelos_activos: list[str],
) -> dict[str, float]:
    """
    Genera predicción hipotética aplicando modificaciones sobre el escenario base.

    Las modificaciones ajustan la probabilidad local con factores heurísticos:
    - Elo: 100 puntos ≈ +5 pp prob local
    - xG: +0.5 goles ≈ +4 pp prob local
    - Fatiga: 0.1 adicional ≈ -2 pp prob local
    - Sin ventaja local: -6 pp prob local
    - Sin Modelo B: pequeña penalización en incertidumbre

    Parámetros:
        base:                Predicción original.
        delta_elo_local:     Variación Elo del local respecto al base.
        delta_xg_local:      Variación xG de ataque del local.
        delta_fatiga_local:  Variación de fatiga del local.
        ventaja_local_activa:Toggle de ventaja de campo.
        modelos_activos:     Modelos del ensemble incluidos.

    Retorna:
        Dict con las mismas claves que 'base' pero con valores modificados.
    """
    ajuste = (
        delta_elo_local * 0.0005        # 100 elo → +0.05
        + delta_xg_local * 0.08         # 0.5 xg → +0.04
        - delta_fatiga_local * 0.20     # 0.1 fatiga → -0.02
        + (0.0 if ventaja_local_activa else -0.06)
        + (0.0 if "Modelo B (PyMC)" in modelos_activos else -0.01)
    )

    p_l = float(np.clip(base["p_local"] + ajuste, 0.01, 0.95))
    p_v = float(np.clip(base["p_visitante"] - ajuste * 0.7, 0.01, 0.95))
    p_e = max(1.0 - p_l - p_v, 0.01)
    total = p_l + p_e + p_v

    over_ajuste = delta_xg_local * 0.06
    btts_ajuste = delta_xg_local * 0.04

    return {
        "p_local":     round(p_l / total, 3),
        "p_empate":    round(p_e / total, 3),
        "p_visitante": round(p_v / total, 3),
        "over25":      round(float(np.clip(base["over25"] + over_ajuste, 0.01, 0.99)), 3),
        "btts":        round(float(np.clip(base["btts"] + btts_ajuste, 0.01, 0.99)), 3),
    }


# ─────────────────────────────────────────────
# Gráficos
# ─────────────────────────────────────────────

def _grafico_comparacion(
    base: dict[str, float],
    hip: dict[str, float],
) -> go.Figure:
    """Gráfico de barras agrupadas: predicción base vs hipotética."""
    etiquetas = ["P(Local)", "P(Empate)", "P(Visit.)", "Over 2.5", "BTTS"]
    claves    = ["p_local", "p_empate", "p_visitante", "over25", "btts"]

    vals_base = [base[k] * 100 for k in claves]
    vals_hip  = [hip[k] * 100  for k in claves]

    fig = go.Figure()
    fig.add_trace(go.Bar(
        name="Escenario base",
        x=etiquetas,
        y=vals_base,
        marker_color=_AZUL,
        opacity=0.8,
    ))
    fig.add_trace(go.Bar(
        name="Escenario hipotético",
        x=etiquetas,
        y=vals_hip,
        marker_color=_AMARILLO,
        opacity=0.8,
    ))
    fig.update_layout(
        title="Comparación: Base vs Hipotético",
        yaxis_title="Probabilidad (%)",
        barmode="group",
        height=360,
        margin=dict(l=40, r=20, t=40, b=40),
        plot_bgcolor="white",
        legend=dict(orientation="h", yanchor="bottom", y=1.02),
    )
    return fig


def _tabla_diferencias(
    base: dict[str, float],
    hip: dict[str, float],
) -> pd.DataFrame:
    """
    Genera tabla de diferencias en pp entre escenario base e hipotético.

    Parámetros:
        base: Dict de probabilidades del escenario base.
        hip:  Dict de probabilidades del escenario hipotético.

    Retorna:
        DataFrame con columnas Mercado, Base, Hipotético, Diferencia (pp).
    """
    _nombres = {
        "p_local":     "P(Local)",
        "p_empate":    "P(Empate)",
        "p_visitante": "P(Visitante)",
        "over25":      "Over 2.5",
        "btts":        "BTTS",
    }
    filas = []
    for clave, nombre in _nombres.items():
        diff_pp = (hip[clave] - base[clave]) * 100
        filas.append({
            "Mercado":         nombre,
            "Base":            f"{base[clave]:.1%}",
            "Hipotético":      f"{hip[clave]:.1%}",
            "Δ (pp)":          f"{diff_pp:+.1f}",
            "_diff_abs":       abs(diff_pp),
        })
    df = pd.DataFrame(filas).sort_values("_diff_abs", ascending=False)
    return df.drop(columns=["_diff_abs"]).reset_index(drop=True)


# ─────────────────────────────────────────────
# Controles de escenario (sidebar)
# ─────────────────────────────────────────────

def mostrar_controles_escenario() -> dict:
    """
    Renderiza los controles interactivos para definir el escenario hipotético.

    Retorna:
        Diccionario con todos los valores de las modificaciones seleccionadas.
    """
    with st.sidebar:
        st.markdown("### 🔧 Parámetros hipotéticos")

        delta_elo = st.slider(
            "Δ Elo local",
            min_value=-300, max_value=300, value=0, step=10,
            help="Cambio en puntuación Elo del equipo local",
            key="qp_elo",
        )
        delta_xg = st.slider(
            "Δ xG local",
            min_value=-1.0, max_value=1.0, value=0.0, step=0.1,
            help="Cambio en xG de ataque del equipo local",
            key="qp_xg",
        )
        delta_fatiga = st.slider(
            "Δ Fatiga local",
            min_value=-0.5, max_value=0.5, value=0.0, step=0.05,
            help="Cambio en índice de fatiga del local (positivo = más cansado)",
            key="qp_fatiga",
        )

        st.markdown("---")
        st.markdown("**Features activas**")
        ventaja_local = st.toggle("Ventaja de campo", value=True, key="qp_ventaja")

        st.markdown("---")
        st.markdown("**Modelos del ensemble**")
        modelos = []
        if st.checkbox("Dixon-Coles",       value=True, key="qp_dc"):  modelos.append("Dixon-Coles")
        if st.checkbox("Poisson Bivariado", value=True, key="qp_bvp"): modelos.append("Poisson Bivariado")
        if st.checkbox("Modelo B (PyMC)",   value=True, key="qp_b"):   modelos.append("Modelo B (PyMC)")

    return {
        "delta_elo":          delta_elo,
        "delta_xg":           delta_xg,
        "delta_fatiga":       delta_fatiga,
        "ventaja_local":      ventaja_local,
        "modelos_activos":    modelos,
    }


def mostrar_comparacion_escenarios(base: dict, hipotetico: dict) -> None:
    """
    Muestra comparación visual entre el escenario base y el hipotético.

    Parámetros:
        base:       Predicciones del escenario original.
        hipotetico: Predicciones del escenario modificado.
    """
    col1, col2 = st.columns(2)

    with col1:
        st.markdown("#### 📌 Escenario base")
        for nombre, clave in [("P(Local)", "p_local"), ("P(Empate)", "p_empate"),
                               ("P(Visit.)", "p_visitante"), ("Over 2.5", "over25"), ("BTTS", "btts")]:
            st.metric(nombre, f"{base[clave]:.1%}")

    with col2:
        st.markdown("#### 🔮 Escenario hipotético")
        for nombre, clave in [("P(Local)", "p_local"), ("P(Empate)", "p_empate"),
                               ("P(Visit.)", "p_visitante"), ("Over 2.5", "over25"), ("BTTS", "btts")]:
            delta = (hipotetico[clave] - base[clave]) * 100
            st.metric(nombre, f"{hipotetico[clave]:.1%}", delta=f"{delta:+.1f} pp")


# ─────────────────────────────────────────────
# Función principal
# ─────────────────────────────────────────────

def mostrar_panel_que_pasaria() -> None:
    """
    Renderiza el panel interactivo de simulación what-if.
    Incluye controles interactivos y comparación visual de escenarios.
    """
    st.markdown(
        f"<h1 style='color:{_AZUL}'>🔮 ¿Qué Pasaría Si...?</h1>",
        unsafe_allow_html=True,
    )

    # Controles en sidebar
    controles = mostrar_controles_escenario()

    # Selector de partido en sidebar
    with st.sidebar:
        st.markdown("---")
        st.markdown("### Partido")
        partido = st.selectbox("Partido", _PARTIDOS_DEMO, key="qp_partido")

    equipo_l, equipo_v = partido.split(" — ")

    st.markdown(
        f"<h3 style='text-align:center;color:{_AZUL}'>"
        f"⚽ {equipo_l} vs {equipo_v}</h3>",
        unsafe_allow_html=True,
    )

    # Mostrar parámetros aplicados
    col1, col2, col3 = st.columns(3)
    col1.metric("Δ Elo local",  f"{controles['delta_elo']:+d}")
    col2.metric("Δ xG local",   f"{controles['delta_xg']:+.1f}")
    col3.metric("Δ Fatiga",     f"{controles['delta_fatiga']:+.2f}")

    st.markdown("---")

    # Botón Simular
    if st.button("⚡ Simular escenario hipotético", type="primary", use_container_width=True):
        st.session_state["qp_simular"] = True

    if st.session_state.get("qp_simular", False):
        if not controles["modelos_activos"]:
            st.error("❌ Debes activar al menos un modelo del ensemble.")
        else:
            base = _prediccion_base(partido)
            hip  = _simular_hipotetico(
                base=base,
                delta_elo_local=controles["delta_elo"],
                delta_xg_local=controles["delta_xg"],
                delta_fatiga_local=controles["delta_fatiga"],
                ventaja_local_activa=controles["ventaja_local"],
                modelos_activos=controles["modelos_activos"],
            )

            mostrar_comparacion_escenarios(base, hip)

            st.markdown("---")
            st.plotly_chart(_grafico_comparacion(base, hip), use_container_width=True)

            st.markdown("#### 📋 Tabla de diferencias")
            df_diff = _tabla_diferencias(base, hip)

            def _colorear_delta(val: str) -> str:
                try:
                    v = float(val.replace("+", ""))
                    if v > 2:   return "color: green; font-weight: bold"
                    if v < -2:  return "color: red; font-weight: bold"
                except ValueError:
                    pass
                return ""

            styled = df_diff.style.map(_colorear_delta, subset=["Δ (pp)"])
            st.dataframe(styled, use_container_width=True, hide_index=True)
    else:
        st.info("Ajusta los parámetros en la barra lateral y pulsa **Simular**.")

    st.caption("⚠️ Simulación heurística de demostración. Integra los modelos reales para producción.")
