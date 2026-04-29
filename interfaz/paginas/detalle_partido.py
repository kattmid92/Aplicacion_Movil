"""
Pagina de detalle de partido conectada a la API FastAPI.
"""

from __future__ import annotations

from math import exp, factorial

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from interfaz.api_client import obtener_partidos_hoy_api, obtener_prediccion_api, obtener_proximos_api

_VERDE = "#18C37E"
_AMARILLO = "#F59E0B"
_ROJO = "#EF4444"
_AZUL = "#38BDF8"

_PARTIDOS_DEMO = [
    {"id": "demo-1", "local": "Real Madrid", "visitante": "Barcelona", "liga": "Demo", "fecha": "-", "hora": "--:--", "estado": "demo", "confianza": "media"},
    {"id": "demo-2", "local": "Atletico", "visitante": "Sevilla", "liga": "Demo", "fecha": "-", "hora": "--:--", "estado": "demo", "confianza": "media"},
]


@st.cache_data(ttl=180, show_spinner=False)
def _partidos_disponibles() -> tuple[list[dict], bool]:
    try:
        partidos = obtener_proximos_api()
        if partidos:
            return partidos, True
    except Exception:
        pass

    try:
        partidos = obtener_partidos_hoy_api()
        if partidos:
            return partidos, True
    except Exception:
        pass

    return _PARTIDOS_DEMO, False


def _etiqueta_partido(partido: dict) -> str:
    return (
        f"{partido.get('local', 'Local')} vs {partido.get('visitante', 'Visitante')} "
        f"· {partido.get('liga', 'Liga')} · {partido.get('fecha', '-')} {partido.get('hora', '--:--')}"
    )


def _matriz_poisson(lambda_local: float, lambda_visitante: float, max_goles: int = 6) -> np.ndarray:
    matriz = np.zeros((max_goles + 1, max_goles + 1))
    lambda_local = max(lambda_local, 0.05)
    lambda_visitante = max(lambda_visitante, 0.05)

    for gl in range(max_goles + 1):
        for gv in range(max_goles + 1):
            matriz[gl, gv] = (
                exp(-lambda_local)
                * lambda_local**gl
                / factorial(gl)
                * exp(-lambda_visitante)
                * lambda_visitante**gv
                / factorial(gv)
            )

    suma = matriz.sum()
    return matriz / suma if suma > 0 else matriz


def _safe_float(valor, default: float = 0.0) -> float:
    try:
        if valor in (None, "", "N/A"):
            return default
        return float(valor)
    except (TypeError, ValueError):
        return default


def _prob_mercado_1x2(uno_x_dos: dict) -> list[float] | None:
    cuotas = [
        _safe_float(uno_x_dos.get("cuota_1")),
        _safe_float(uno_x_dos.get("cuota_x")),
        _safe_float(uno_x_dos.get("cuota_2")),
    ]
    if any(c <= 1.0 for c in cuotas):
        return None
    raw = [1.0 / c for c in cuotas]
    total = sum(raw)
    return [v / total for v in raw] if total > 0 else None


def _mostrar_modelo_vs_mercado(detalle: dict, local: str, visitante: str) -> None:
    uno_x_dos = detalle.get("mercados", {}).get("1X2", {})
    probs_modelo = [
        _safe_float(uno_x_dos.get("p_local")),
        _safe_float(uno_x_dos.get("p_empate")),
        _safe_float(uno_x_dos.get("p_visitante")),
    ]
    probs_mercado = _prob_mercado_1x2(uno_x_dos)
    if probs_mercado is None:
        st.info("Sin cuotas de mercado suficientes para comparar.")
        return

    df = pd.DataFrame({
        "mercado": [f"1 {local}", "X Empate", f"2 {visitante}"],
        "prob_modelo": [f"{p * 100:.1f}%" for p in probs_modelo],
        "prob_mercado": [f"{p * 100:.1f}%" for p in probs_mercado],
        "diferencia_pp": [round((m - q) * 100, 1) for m, q in zip(probs_modelo, probs_mercado)],
    })
    st.dataframe(df, use_container_width=True, hide_index=True)


def _top_scores_df(detalle: dict) -> pd.DataFrame:
    top_scores = detalle.get("top_scores") or detalle.get("modelo_detalle", {}).get("top_scores") or []
    filas = []
    for item in top_scores[:5]:
        gl = item.get("local")
        gv = item.get("visitante")
        prob = _safe_float(item.get("prob"))
        filas.append({"marcador": f"{gl}-{gv}", "probabilidad_%": round(prob * 100, 2)})

    if not filas:
        modelo = detalle.get("modelo_detalle", {})
        matriz = _matriz_poisson(
            _safe_float(modelo.get("lambda_local"), 1.2),
            _safe_float(modelo.get("lambda_visitante"), 1.0),
        )
        scores = []
        for gl in range(matriz.shape[0]):
            for gv in range(matriz.shape[1]):
                scores.append((gl, gv, float(matriz[gl, gv])))
        scores.sort(key=lambda item: item[2], reverse=True)
        filas = [
            {"marcador": f"{gl}-{gv}", "probabilidad_%": round(prob * 100, 2)}
            for gl, gv, prob in scores[:5]
        ]

    return pd.DataFrame(filas)


def _mostrar_top_scores(detalle: dict) -> None:
    df = _top_scores_df(detalle)
    if df.empty:
        st.info("No hay marcadores probables disponibles.")
        return
    st.bar_chart(df.set_index("marcador")["probabilidad_%"])
    st.dataframe(df, use_container_width=True, hide_index=True)


def _xgb_features_df(detalle: dict, local: str, visitante: str) -> pd.DataFrame:
    try:
        from motor.xgb_standalone import _FEATURE_NAMES, _build_features_partido

        uno_x_dos = detalle.get("mercados", {}).get("1X2", {})
        liga = detalle.get("partido", {}).get("liga")
        vector = _build_features_partido(
            local,
            visitante,
            liga=liga,
            avg_h=_safe_float(uno_x_dos.get("cuota_1")) or None,
            avg_d=_safe_float(uno_x_dos.get("cuota_x")) or None,
            avg_v=_safe_float(uno_x_dos.get("cuota_2")) or None,
        )
        if not vector:
            return pd.DataFrame()
        return pd.DataFrame({
            "feature": list(_FEATURE_NAMES[:len(vector)]),
            "valor": [round(float(v), 6) for v in vector],
        })
    except Exception:
        return pd.DataFrame()


def _mostrar_features_xgb(detalle: dict, local: str, visitante: str) -> None:
    with st.expander("30 features XGBoost", expanded=False):
        df = _xgb_features_df(detalle, local, visitante)
        if df.empty:
            st.info("No se pudo construir el vector XGBoost para este partido.")
            return
        st.dataframe(df, use_container_width=True, hide_index=True)


def _value_picks_desde_detalle(detalle: dict) -> list[dict]:
    existentes = detalle.get("value_picks") or detalle.get("mercados", {}).get("value_picks") or []
    if existentes:
        return existentes
    try:
        from motor.value_betting import analizar_partido

        mercados = detalle.get("mercados", {})
        uno_x_dos = mercados.get("1X2", {})
        over_under = mercados.get("over_under", {})
        return analizar_partido(
            _safe_float(uno_x_dos.get("p_local")),
            _safe_float(uno_x_dos.get("p_empate")),
            _safe_float(uno_x_dos.get("p_visitante")),
            _safe_float(over_under.get("over_25")),
            _safe_float(mercados.get("btts")),
            cuota_l=_safe_float(uno_x_dos.get("cuota_1")) or None,
            cuota_e=_safe_float(uno_x_dos.get("cuota_x")) or None,
            cuota_v=_safe_float(uno_x_dos.get("cuota_2")) or None,
            cuota_over25=_safe_float(mercados.get("cuota_over25")) or None,
            cuota_under25=_safe_float(mercados.get("cuota_under25")) or None,
        )
    except Exception:
        return []


def _mostrar_value_highlight(detalle: dict) -> None:
    picks = _value_picks_desde_detalle(detalle)
    if not picks:
        return
    filas = []
    for pick in picks:
        filas.append({
            "mercado": pick.get("mercado"),
            "prob_modelo": f"{_safe_float(pick.get('prob')) * 100:.1f}%",
            "cuota": f"{_safe_float(pick.get('cuota')):.2f}",
            "EV": pick.get("ev_pct") or f"{_safe_float(pick.get('ev')) * 100:.1f}%",
        })
    st.success(f"{len(filas)} value bet detectado(s) con EV positivo.")
    st.dataframe(pd.DataFrame(filas), use_container_width=True, hide_index=True)


def _detalle_demo(partido: dict) -> dict:
    local = str(partido.get("local", "Local"))
    visitante = str(partido.get("visitante", "Visitante"))
    return {
        "partido": {
            "liga": partido.get("liga", "Demo"),
            "local": local,
            "visitante": visitante,
            "fecha": partido.get("fecha", "-"),
            "hora": partido.get("hora", "--:--"),
            "estado": "demo",
            "minuto": 0,
        },
        "mercados": {
            "1X2": {
                "p_local": 0.49,
                "p_empate": 0.27,
                "p_visitante": 0.24,
                "cuota_1": 2.02,
                "cuota_x": 3.61,
                "cuota_2": 4.11,
                "ev_local": -0.01,
                "ev_empate": -0.03,
                "ev_visitante": -0.01,
            },
            "over_under": {
                "over_15": 0.74,
                "over_25": 0.52,
                "over_35": 0.29,
            },
            "btts": 0.47,
            "mercados_secundarios": {},
        },
        "modelo_detalle": {
            "lambda_local": 1.48,
            "lambda_visitante": 1.05,
            "confianza": "media",
            "origen_prob": "demo",
        },
        "riesgo": {
            "error_final_pp": None,
            "bandera": "AMARILLO",
            "descripcion": "Vista demo: backend no disponible.",
        },
        "cuotas_reales": False,
        "nota": "Datos demo.",
    }


@st.cache_data(ttl=180, show_spinner=False)
def _cargar_detalle(partido_id: str, partido: dict, usando_api: bool) -> dict:
    if not usando_api or str(partido_id).startswith("demo-"):
        return _detalle_demo(partido)

    try:
        return obtener_prediccion_api(partido_id)
    except Exception:
        return _detalle_demo(partido)


def _grafico_mercados(detalle: dict) -> go.Figure:
    mercados = detalle.get("mercados", {})
    uno_x_dos = mercados.get("1X2", {})
    over_under = mercados.get("over_under", {})
    items = [
        ("1 Local", float(uno_x_dos.get("p_local", 0.0))),
        ("X Empate", float(uno_x_dos.get("p_empate", 0.0))),
        ("2 Visitante", float(uno_x_dos.get("p_visitante", 0.0))),
        ("Over 1.5", float(over_under.get("over_15", 0.0))),
        ("Over 2.5", float(over_under.get("over_25", 0.0))),
        ("Over 3.5", float(over_under.get("over_35", 0.0))),
        ("BTTS", float(mercados.get("btts", 0.0))),
    ]

    nombres = [nombre for nombre, _ in items]
    valores = [valor * 100 for _, valor in items]
    colores = [
        _VERDE if valor >= 55 else (_AMARILLO if valor >= 35 else _ROJO)
        for valor in valores
    ]

    fig = go.Figure(
        go.Bar(
            y=nombres,
            x=valores,
            orientation="h",
            marker_color=colores,
            text=[f"{valor:.1f}%" for valor in valores],
            textposition="outside",
        )
    )
    fig.update_layout(
        title="Mercados principales",
        xaxis=dict(title="Probabilidad (%)", range=[0, 110]),
        height=360,
        margin=dict(l=150, r=50, t=40, b=30),
        plot_bgcolor="white",
    )
    return fig


def _grafico_heatmap(detalle: dict, local: str, visitante: str) -> go.Figure:
    modelo = detalle.get("modelo_detalle", {})
    matriz = _matriz_poisson(
        float(modelo.get("lambda_local", 1.2)),
        float(modelo.get("lambda_visitante", 1.0)),
    )
    etiquetas = [str(i) for i in range(matriz.shape[0])]
    texto = [[f"{matriz[gl, gv]:.1%}" for gv in range(matriz.shape[1])] for gl in range(matriz.shape[0])]

    fig = go.Figure(
        go.Heatmap(
            z=matriz.tolist(),
            x=etiquetas,
            y=etiquetas,
            text=texto,
            texttemplate="%{text}",
            colorscale=[
                [0.0, "#ffffff"],
                [0.3, "#c8f1db"],
                [0.6, "#18C37E"],
                [1.0, "#0B2131"],
            ],
            showscale=True,
            hoverongaps=False,
        )
    )
    fig.update_layout(
        title=f"Marcador exacto aproximado · {local} (Y) vs {visitante} (X)",
        xaxis=dict(title=f"Goles {visitante}"),
        yaxis=dict(title=f"Goles {local}", autorange="reversed"),
        height=400,
        margin=dict(l=50, r=10, t=45, b=40),
    )
    return fig


def _mostrar_riesgo(detalle: dict) -> None:
    riesgo = detalle.get("riesgo", {})
    bandera = str(riesgo.get("bandera", "AMARILLO")).upper()
    descripcion = str(riesgo.get("descripcion", "Sin descripcion"))
    color_bg = {"VERDE": "#e8f8f0", "AMARILLO": "#fff8e8", "ROJO": "#fdeceb"}.get(bandera, "#fff8e8")
    icono = {"VERDE": "🟢", "AMARILLO": "🟡", "ROJO": "🔴"}.get(bandera, "🟡")

    st.markdown(
        f"<div style='background:{color_bg};padding:12px;border-radius:10px;'>"
        f"<b>{icono} Riesgo {bandera}</b><br>{descripcion}"
        f"</div>",
        unsafe_allow_html=True,
    )

    error_final = riesgo.get("error_final_pp")
    col1, col2 = st.columns(2)
    with col1:
        st.metric("Bandera", bandera)
    with col2:
        st.metric("Error final", "n/d" if error_final is None else f"{float(error_final):.1f} pp")


def _barra_probabilidad_h(etiqueta: str, p_over: float, color: str) -> None:
    porcentaje = int(max(min(p_over, 1.0), 0.0) * 100)
    st.markdown(
        f"<div style='margin:6px 0;'>"
        f"<span style='font-size:0.82rem;color:#d1d5db;'>{etiqueta}</span>"
        f"<div style='display:flex;align-items:center;gap:8px;margin-top:2px;'>"
        f"<div style='flex:1;height:12px;border-radius:6px;background:#1f2937;overflow:hidden;'>"
        f"<div style='width:{porcentaje}%;height:100%;background:{color};border-radius:6px;'></div>"
        f"</div>"
        f"<span style='font-size:0.8rem;color:{color};width:48px;'>{porcentaje}%</span>"
        f"</div></div>",
        unsafe_allow_html=True,
    )


def _mostrar_mercados_secundarios(detalle: dict) -> None:
    mercados = detalle.get("mercados", {})
    secundarios = mercados.get("mercados_secundarios", {})
    if not secundarios:
        st.info("No hay mercados secundarios disponibles para este partido.")
        return

    col1, col2, col3 = st.columns(3)

    with col1:
        st.markdown("**Córners**")
        st.metric("μ total", f"{float(secundarios.get('mu_corners_total', 0.0)):.1f}")
        _barra_probabilidad_h("Over 9.5", float(secundarios.get("corners_over_9_5", 0.0)), _AZUL)
        _barra_probabilidad_h("Over 10.5", float(secundarios.get("corners_over_10_5", 0.0)), _AZUL)

    with col2:
        st.markdown("**Tarjetas**")
        st.metric("μ total", f"{float(secundarios.get('mu_tarjetas_total', 0.0)):.1f}")
        _barra_probabilidad_h("Over 3.5", float(secundarios.get("tarjetas_over_3_5", 0.0)), _AMARILLO)
        _barra_probabilidad_h("Over 4.5", float(secundarios.get("tarjetas_over_4_5", 0.0)), _AMARILLO)

    with col3:
        st.markdown("**Faltas / árbitro**")
        st.metric("μ faltas", f"{float(secundarios.get('mu_faltas_total', 0.0)):.1f}")
        st.metric("Severidad árbitro", f"{float(secundarios.get('severidad_arbitro', 0.0)):.2f}")
        st.caption(f"Muestras árbitro: {int(secundarios.get('arbitro_muestras', 0) or 0)}")


def _mostrar_ev(detalle: dict, local: str, visitante: str) -> None:
    uno_x_dos = detalle.get("mercados", {}).get("1X2", {})

    items = [
        (local, _safe_float(uno_x_dos.get("cuota_1")), _safe_float(uno_x_dos.get("ev_local"))),
        ("Empate", _safe_float(uno_x_dos.get("cuota_x")), _safe_float(uno_x_dos.get("ev_empate"))),
        (visitante, _safe_float(uno_x_dos.get("cuota_2")), _safe_float(uno_x_dos.get("ev_visitante"))),
    ]

    cols = st.columns(3)
    for col, (nombre, cuota, ev) in zip(cols, items):
        color = _VERDE if ev > 0 else _ROJO
        signo = "+" if ev >= 0 else ""
        col.markdown(
            f"<div style='background:#111827;border-radius:10px;padding:14px;text-align:center;'>"
            f"<div style='font-size:0.85rem;color:#9ca3af;'>{nombre}</div>"
            f"<div style='font-size:1.4rem;font-weight:700;color:#fff;margin:6px 0;'>{cuota:.2f}</div>"
            f"<div style='font-size:1rem;font-weight:600;color:{color};'>EV {signo}{ev*100:.1f}%</div>"
            f"</div>",
            unsafe_allow_html=True,
        )

    if not bool(detalle.get("cuotas_reales", False)):
        st.caption("Cuotas sintéticas derivadas del modelo. No provienen de mercado real.")
    _mostrar_value_highlight(detalle)


def _mostrar_diagnostico(detalle: dict) -> None:
    modelo = detalle.get("modelo_detalle", {})
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Lambda local", f"{float(modelo.get('lambda_local', 0.0)):.2f}")
    col2.metric("Lambda visita", f"{float(modelo.get('lambda_visitante', 0.0)):.2f}")
    col3.metric("Confianza", str(modelo.get("confianza", "media")).upper())
    col4.metric("Origen", str(modelo.get("origen_prob", "modelo")).replace("_", " "))


def mostrar_detalle_partido(partido_id: str | None = None) -> None:
    st.markdown(
        f"<h1 style='color:{_AZUL}'>Detalle de Partido</h1>",
        unsafe_allow_html=True,
    )

    partidos, usando_api = _partidos_disponibles()
    mapa_partidos = {str(partido.get("id", "")): partido for partido in partidos}
    opciones = {str(partido.get("id", "")): _etiqueta_partido(partido) for partido in partidos}

    if not opciones:
        st.warning("No hay partidos disponibles para analizar.")
        return

    partido_id_actual = partido_id if partido_id in opciones else next(iter(opciones))

    with st.sidebar:
        st.markdown("### Seleccionar partido")
        if usando_api:
            st.success(f"{len(opciones)} partidos cargados desde FastAPI")
        else:
            st.info("Backend no disponible. Mostrando demo.")

        seleccion = st.selectbox(
            "Partido",
            options=list(opciones.keys()),
            format_func=lambda item: opciones[item],
            index=list(opciones.keys()).index(partido_id_actual),
            key="det_partido",
        )

    partido_sel = mapa_partidos.get(seleccion, {})
    detalle = _cargar_detalle(seleccion, partido_sel, usando_api)

    partido_info = detalle.get("partido", {})
    local = str(partido_info.get("local", partido_sel.get("local", "Local")))
    visitante = str(partido_info.get("visitante", partido_sel.get("visitante", "Visitante")))

    st.markdown(
        f"<h3 style='text-align:center;color:{_AZUL}'>"
        f"{local} vs {visitante}"
        f"</h3>",
        unsafe_allow_html=True,
    )
    st.caption(
        f"{partido_info.get('liga', partido_sel.get('liga', 'Liga'))} · "
        f"{partido_info.get('fecha', partido_sel.get('fecha', '-'))} "
        f"{partido_info.get('hora', partido_sel.get('hora', '--:--'))} · "
        f"estado {partido_info.get('estado', partido_sel.get('estado', '-'))}"
    )

    st.markdown("---")

    col_mercados, col_heatmap = st.columns(2)
    with col_mercados:
        st.plotly_chart(_grafico_mercados(detalle), use_container_width=True)
    with col_heatmap:
        st.plotly_chart(_grafico_heatmap(detalle, local, visitante), use_container_width=True)

    st.markdown("---")
    st.markdown("#### Top 5 marcadores probables")
    _mostrar_top_scores(detalle)

    st.markdown("---")
    col_riesgo, col_diag = st.columns(2)
    with col_riesgo:
        st.markdown("#### Riesgo")
        _mostrar_riesgo(detalle)
    with col_diag:
        st.markdown("#### Diagnóstico")
        _mostrar_diagnostico(detalle)

    st.markdown("---")
    st.markdown("#### Modelo vs mercado")
    _mostrar_modelo_vs_mercado(detalle, local, visitante)

    st.markdown("---")
    _mostrar_features_xgb(detalle, local, visitante)

    st.markdown("---")
    st.markdown("#### Mercados secundarios")
    _mostrar_mercados_secundarios(detalle)

    st.markdown("---")
    st.markdown("#### Expected Value")
    _mostrar_ev(detalle, local, visitante)

    nota = detalle.get("nota")
    if nota:
        st.caption(str(nota))
