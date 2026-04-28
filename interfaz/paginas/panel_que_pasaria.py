"""Panel What-If con seguimiento de simulaciones."""

from __future__ import annotations

import datetime as _dt
from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from motor.simulaciones_tracker import actualizar_ejecucion, crear_ejecucion, finalizar_ejecucion

_VERDE = "#2E8B57"
_AMARILLO = "#E8A317"
_ROJO = "#C0392B"
_AZUL = "#1B3A5C"

_PARTIDOS_DEMO = [
    "Real Madrid vs Barcelona",
    "Man City vs Liverpool",
    "Bayern Munich vs Borussia Dortmund",
    "PSG vs Olympique Marsella",
    "Alianza Lima vs Universitario",
    "Flamengo vs River Plate",
]


@st.cache_data(ttl=120, show_spinner=False)
def _partidos_hoy_reales() -> list[dict[str, Any]]:
    try:
        from motor.api_football import obtener_partidos_por_fecha

        hoy = (_dt.datetime.now(_dt.UTC) - _dt.timedelta(hours=5)).date().isoformat()
        return obtener_partidos_por_fecha(hoy)
    except Exception:
        return []


def _obtener_opciones_partido() -> tuple[list[str], dict[str, dict[str, Any]], bool]:
    partidos_api = _partidos_hoy_reales()
    if partidos_api:
        opciones: list[str] = []
        mapa: dict[str, dict[str, Any]] = {}
        for p in partidos_api:
            etiqueta = f"{p['local']} vs {p['visitante']} | {p['liga']} ({p['hora']})"
            opciones.append(etiqueta)
            mapa[etiqueta] = p
        return opciones, mapa, True

    mapa_demo: dict[str, dict[str, Any]] = {}
    for partido in _PARTIDOS_DEMO:
        local, visitante = partido.split(" vs ")
        mapa_demo[partido] = {
            "local": local,
            "visitante": visitante,
            "liga": "Demo",
            "hora": "--:--",
        }
    return list(_PARTIDOS_DEMO), mapa_demo, False


def _prediccion_base(partido: str) -> dict[str, float]:
    rng = np.random.default_rng(hash(partido) % (2**32))
    p_l = float(rng.uniform(0.35, 0.60))
    p_v = float(rng.uniform(0.15, 0.35))
    p_e = max(1.0 - p_l - p_v, 0.05)
    total = p_l + p_e + p_v
    return {
        "p_local": round(p_l / total, 3),
        "p_empate": round(p_e / total, 3),
        "p_visitante": round(p_v / total, 3),
        "over25": round(float(rng.uniform(0.45, 0.65)), 3),
        "btts": round(float(rng.uniform(0.40, 0.60)), 3),
    }


def _simular_hipotetico(
    base: dict[str, float],
    delta_elo_local: float,
    delta_xg_local: float,
    delta_fatiga_local: float,
    ventaja_local_activa: bool,
    modelos_activos: list[str],
) -> dict[str, float]:
    ajuste = (
        delta_elo_local * 0.0005
        + delta_xg_local * 0.08
        - delta_fatiga_local * 0.20
        + (0.0 if ventaja_local_activa else -0.06)
        + (0.0 if "Modelo B" in modelos_activos else -0.01)
    )

    p_l = float(np.clip(base["p_local"] + ajuste, 0.01, 0.95))
    p_v = float(np.clip(base["p_visitante"] - ajuste * 0.7, 0.01, 0.95))
    p_e = max(1.0 - p_l - p_v, 0.01)
    total = p_l + p_e + p_v

    over_ajuste = delta_xg_local * 0.06
    btts_ajuste = delta_xg_local * 0.04

    return {
        "p_local": round(p_l / total, 3),
        "p_empate": round(p_e / total, 3),
        "p_visitante": round(p_v / total, 3),
        "over25": round(float(np.clip(base["over25"] + over_ajuste, 0.01, 0.99)), 3),
        "btts": round(float(np.clip(base["btts"] + btts_ajuste, 0.01, 0.99)), 3),
    }


def _grafico_comparacion(base: dict[str, float], hip: dict[str, float]) -> go.Figure:
    etiquetas = ["P(Local)", "P(Empate)", "P(Visitante)", "Over 2.5", "BTTS"]
    claves = ["p_local", "p_empate", "p_visitante", "over25", "btts"]

    vals_base = [base[k] * 100 for k in claves]
    vals_hip = [hip[k] * 100 for k in claves]

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            name="Escenario base",
            x=etiquetas,
            y=vals_base,
            marker_color="#2b7fff",
            opacity=0.86,
        )
    )
    fig.add_trace(
        go.Bar(
            name="Escenario hipotetico",
            x=etiquetas,
            y=vals_hip,
            marker_color="#00c853",
            opacity=0.86,
        )
    )
    fig.update_layout(
        title="Comparacion Base vs Hipotetico",
        yaxis_title="Probabilidad (%)",
        barmode="group",
        height=360,
        margin=dict(l=40, r=20, t=44, b=40),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", yanchor="bottom", y=1.02),
    )
    return fig


def _tabla_diferencias(base: dict[str, float], hip: dict[str, float]) -> pd.DataFrame:
    nombres = {
        "p_local": "P(Local)",
        "p_empate": "P(Empate)",
        "p_visitante": "P(Visitante)",
        "over25": "Over 2.5",
        "btts": "BTTS",
    }
    filas = []
    for clave, nombre in nombres.items():
        diff_pp = (hip[clave] - base[clave]) * 100
        filas.append(
            {
                "Mercado": nombre,
                "Base": f"{base[clave]:.1%}",
                "Hipotetico": f"{hip[clave]:.1%}",
                "Delta (pp)": f"{diff_pp:+.1f}",
                "_diff_abs": abs(diff_pp),
            }
        )
    df = pd.DataFrame(filas).sort_values("_diff_abs", ascending=False)
    return df.drop(columns=["_diff_abs"]).reset_index(drop=True)


def mostrar_controles_escenario() -> dict[str, Any]:
    with st.sidebar:
        st.markdown("### Parametros hipoteticos")

        delta_elo = st.slider(
            "Delta Elo local",
            min_value=-300,
            max_value=300,
            value=0,
            step=10,
            key="qp_elo",
        )
        delta_xg = st.slider(
            "Delta xG local",
            min_value=-1.0,
            max_value=1.0,
            value=0.0,
            step=0.1,
            key="qp_xg",
        )
        delta_fatiga = st.slider(
            "Delta fatiga local",
            min_value=-0.5,
            max_value=0.5,
            value=0.0,
            step=0.05,
            key="qp_fatiga",
        )

        st.markdown("---")
        st.markdown("**Features activas**")
        ventaja_local = st.toggle("Ventaja de campo", value=True, key="qp_ventaja")

        st.markdown("---")
        st.markdown("**Modelos del ensemble**")
        modelos: list[str] = []
        if st.checkbox("Dixon-Coles", value=True, key="qp_dc"):
            modelos.append("Dixon-Coles")
        if st.checkbox("Poisson Bivariado", value=True, key="qp_bvp"):
            modelos.append("Poisson Bivariado")
        if st.checkbox("Modelo B", value=True, key="qp_b"):
            modelos.append("Modelo B")

    return {
        "delta_elo": delta_elo,
        "delta_xg": delta_xg,
        "delta_fatiga": delta_fatiga,
        "ventaja_local": ventaja_local,
        "modelos_activos": modelos,
    }


def mostrar_comparacion_escenarios(base: dict[str, float], hipotetico: dict[str, float]) -> None:
    col1, col2 = st.columns(2)

    with col1:
        st.markdown("#### Escenario base")
        for nombre, clave in [
            ("P(Local)", "p_local"),
            ("P(Empate)", "p_empate"),
            ("P(Visitante)", "p_visitante"),
            ("Over 2.5", "over25"),
            ("BTTS", "btts"),
        ]:
            st.metric(nombre, f"{base[clave]:.1%}")

    with col2:
        st.markdown("#### Escenario hipotetico")
        for nombre, clave in [
            ("P(Local)", "p_local"),
            ("P(Empate)", "p_empate"),
            ("P(Visitante)", "p_visitante"),
            ("Over 2.5", "over25"),
            ("BTTS", "btts"),
        ]:
            delta = (hipotetico[clave] - base[clave]) * 100
            st.metric(nombre, f"{hipotetico[clave]:.1%}", delta=f"{delta:+.1f} pp")


def _hero_header(equipo_l: str, equipo_v: str) -> None:
    st.markdown(
        """
        <div style='height:10px;'></div>
        <div style='background:linear-gradient(120deg,#11263f 0%,#0c3148 55%,#0e3d2f 100%);
                    border:1px solid #1e2a3a;border-radius:16px;padding:18px 20px;margin-bottom:12px;'>
          <div style='font-size:1.34rem;font-weight:800;color:#ffffff;'>Simulador What-If</div>
          <div style='font-size:0.90rem;color:#a9b8d0;margin-top:6px;'>
            Ajusta variables y compara el impacto del escenario en tiempo real.
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.markdown(
        f"<h3 style='text-align:center;color:{_AZUL};margin-top:2px;margin-bottom:10px;'>"
        f"{equipo_l} vs {equipo_v}</h3>",
        unsafe_allow_html=True,
    )


def mostrar_panel_que_pasaria() -> None:
    controles = mostrar_controles_escenario()
    opciones, mapa_partidos, usando_api = _obtener_opciones_partido()

    with st.sidebar:
        st.markdown("---")
        st.markdown("### Partido")
        if usando_api:
            st.success(f"{len(opciones)} partidos disponibles")
        else:
            st.info("Sin partidos de API. Mostrando modo demo.")
        partido = st.selectbox("Partido", opciones, key="qp_partido")

    partido_sel = mapa_partidos.get(partido, {})
    equipo_l = partido_sel.get("local", "Local")
    equipo_v = partido_sel.get("visitante", "Visitante")

    _hero_header(equipo_l, equipo_v)

    col1, col2, col3 = st.columns(3)
    col1.metric("Delta Elo local", f"{controles['delta_elo']:+d}")
    col2.metric("Delta xG local", f"{controles['delta_xg']:+.1f}")
    col3.metric("Delta fatiga", f"{controles['delta_fatiga']:+.2f}")

    st.markdown("---")

    if st.button("Simular escenario hipotetico", type="primary", use_container_width=True):
        if not controles["modelos_activos"]:
            st.error("Debes activar al menos un modelo del ensemble.")
        else:
            parametros = {
                "partido": partido,
                "equipo_local": equipo_l,
                "equipo_visitante": equipo_v,
                "controles": controles,
            }
            run_id = crear_ejecucion(
                "what_if",
                nombre="Simulador What-If",
                parametros=parametros,
            )
            try:
                actualizar_ejecucion(run_id, progreso=20, mensaje="Generando escenario base")
                base = _prediccion_base(partido)

                actualizar_ejecucion(run_id, progreso=60, mensaje="Calculando escenario hipotetico")
                hip = _simular_hipotetico(
                    base=base,
                    delta_elo_local=controles["delta_elo"],
                    delta_xg_local=controles["delta_xg"],
                    delta_fatiga_local=controles["delta_fatiga"],
                    ventaja_local_activa=controles["ventaja_local"],
                    modelos_activos=controles["modelos_activos"],
                )

                actualizar_ejecucion(run_id, progreso=85, mensaje="Consolidando resultados")
                df_diff = _tabla_diferencias(base, hip)
                resultado = {
                    "partido": partido,
                    "run_id": run_id,
                    "base": base,
                    "hipotetico": hip,
                    "top_deltas": df_diff.head(10).to_dict(orient="records"),
                }
                finalizar_ejecucion(
                    run_id,
                    estado="completada",
                    mensaje="Simulacion completada",
                    resultado=resultado,
                )
                st.session_state["qp_resultado"] = {
                    "run_id": run_id,
                    "base": base,
                    "hip": hip,
                    "df_diff": df_diff.to_dict(orient="records"),
                }
                st.success(f"Simulacion registrada (ID #{run_id})")
            except Exception as ex:
                finalizar_ejecucion(
                    run_id,
                    estado="fallida",
                    mensaje="Simulacion con error",
                    error=str(ex),
                )
                st.error(f"Error durante la simulacion: {ex}")

    resultado_ui = st.session_state.get("qp_resultado")
    if resultado_ui:
        base = resultado_ui.get("base", {})
        hip = resultado_ui.get("hip", {})
        df_diff = pd.DataFrame(resultado_ui.get("df_diff", []))

        mostrar_comparacion_escenarios(base, hip)
        st.markdown("---")
        st.plotly_chart(_grafico_comparacion(base, hip), use_container_width=True)

        st.markdown("#### Tabla de diferencias")
        if not df_diff.empty:
            def _colorear_delta(val: str) -> str:
                try:
                    v = float(str(val).replace("+", ""))
                    if v > 2:
                        return "color: #00c853; font-weight: bold"
                    if v < -2:
                        return "color: #ef4444; font-weight: bold"
                except ValueError:
                    pass
                return ""

            styled = df_diff.style.map(_colorear_delta, subset=["Delta (pp)"])
            st.dataframe(styled, use_container_width=True, hide_index=True)
    else:
        st.info("Ajusta parametros en la barra lateral y pulsa Simular.")

    st.caption("Simulador heuristico para analisis rapido de escenarios.")
