"""Centro de Simulaciones: monitoreo de corridas y resultados."""

from __future__ import annotations

import json
from typing import Any

import pandas as pd
import streamlit as st

from motor.simulaciones_tracker import (
    listar_ejecuciones,
    obtener_ejecucion,
    obtener_eventos,
    obtener_resumen,
)


def _fix_mojibake_text(txt: str) -> str:
    if not isinstance(txt, str):
        return txt
    if ("Ã" not in txt) and ("â" not in txt):
        return txt
    try:
        return txt.encode("latin1").decode("utf-8")
    except Exception:
        return txt


def _fix_mojibake_obj(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _fix_mojibake_obj(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_fix_mojibake_obj(v) for v in obj]
    if isinstance(obj, str):
        return _fix_mojibake_text(obj)
    return obj


def _pretty_json(raw: str | None) -> str:
    if not raw:
        return "{}"
    try:
        normalizado = _fix_mojibake_obj(json.loads(raw))
        return json.dumps(normalizado, ensure_ascii=False, indent=2)
    except Exception:
        return _fix_mojibake_text(str(raw))


def _fmt_duracion(segundos: Any) -> str:
    try:
        s = float(segundos or 0)
    except Exception:
        return "0ms"
    if s < 1:
        return f"{max(1, int(round(s * 1000)))}ms"
    return f"{s:.2f}s"


def _df_ejecuciones(rows: list[dict[str, Any]]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    for col in df.columns:
        if df[col].dtype == object:
            df[col] = df[col].map(
                lambda x: _fix_mojibake_text(x) if isinstance(x, str) else x
            )
    for col in ("inicio_utc", "fin_utc"):
        if col in df.columns:
            df[col] = df[col].fillna("").astype(str)
    if "duracion_s" in df.columns:
        df["duracion_s"] = pd.to_numeric(df["duracion_s"], errors="coerce").round(3)
    return df


def mostrar_centro_simulaciones() -> None:
    st.markdown(
        """
        <div style='background:linear-gradient(120deg,#10203a 0%,#0b2b45 55%,#0f3d2e 100%);
                    border:1px solid #1e2a3a;border-radius:16px;padding:22px 24px;margin-bottom:14px;'>
            <div style='font-size:1.35rem;font-weight:700;color:#ffffff;'>Centro de Simulaciones</div>
            <div style='font-size:0.92rem;color:#a9b8d0;margin-top:6px;'>
                Visualiza total de corridas, avance, detalle y resultado por cada ejecucion.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    resumen = obtener_resumen()
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Totales", resumen.get("total", 0))
    c2.metric("Hoy", resumen.get("hoy", 0))
    c3.metric("En proceso", resumen.get("en_proceso", 0))
    c4.metric("Completadas", resumen.get("completadas", 0))
    c5.metric("Fallidas", resumen.get("fallidas", 0))

    st.markdown("---")

    col_f1, col_f2, col_f3 = st.columns([1, 1, 1.5])
    with col_f1:
        estado = st.selectbox(
            "Estado",
            ["Todos", "en_proceso", "completada", "fallida", "cancelada"],
            index=0,
            key="sim_filter_estado",
        )
    with col_f2:
        tipo = st.selectbox(
            "Tipo",
            ["Todos", "what_if", "mantenimiento", "entrenamiento", "otro"],
            index=0,
            key="sim_filter_tipo",
        )
    with col_f3:
        limite = st.slider("Max. filas", min_value=50, max_value=1000, value=300, step=50)

    estado_q = None if estado == "Todos" else estado
    tipo_q = None if tipo in ("Todos", "otro") else tipo
    rows = listar_ejecuciones(limit=limite, tipo=tipo_q, estado=estado_q)
    if tipo == "otro":
        rows = [
            r
            for r in rows
            if r.get("tipo") not in ("what_if", "mantenimiento", "entrenamiento")
        ]

    df = _df_ejecuciones(rows)
    if df.empty:
        st.info("Aun no hay ejecuciones registradas para el filtro seleccionado.")
        return

    cols_show = [
        c
        for c in [
            "id",
            "tipo",
            "nombre",
            "estado",
            "progreso",
            "mensaje",
            "inicio_utc",
            "fin_utc",
            "duracion_s",
        ]
        if c in df.columns
    ]
    st.dataframe(df[cols_show], use_container_width=True, height=360, hide_index=True)

    ids = df["id"].astype(int).tolist()
    sel = st.selectbox("Detalle de ejecucion", ids, index=0, key="sim_detalle_id")
    item = obtener_ejecucion(int(sel))
    if not item:
        st.warning("No se encontro la ejecucion seleccionada.")
        return

    st.markdown("### Detalle")
    d1, d2, d3, d4 = st.columns(4)
    d1.metric("ID", item.get("id", "-"))
    d2.metric("Estado", item.get("estado", "-"))
    d3.metric("Progreso", f"{item.get('progreso', 0)}%")
    d4.metric("Duracion", _fmt_duracion(item.get("duracion_s")))
    progreso = max(0, min(int(item.get("progreso", 0) or 0), 100))
    st.progress(progreso)

    e1, e2 = st.columns(2)
    with e1:
        st.markdown("#### Parametros")
        st.code(_pretty_json(item.get("parametros_json")), language="json")
    with e2:
        st.markdown("#### Resultado")
        st.code(_pretty_json(item.get("resultado_json")), language="json")

    if item.get("error"):
        st.error(str(item["error"]))

    eventos = obtener_eventos(int(sel), limit=500)
    if eventos:
        st.markdown("#### Timeline de eventos")
        df_ev = pd.DataFrame(eventos)
        cols_ev = [
            c for c in ["id", "ts_utc", "estado", "progreso", "mensaje"] if c in df_ev.columns
        ]
        st.dataframe(df_ev[cols_ev], use_container_width=True, height=260, hide_index=True)
