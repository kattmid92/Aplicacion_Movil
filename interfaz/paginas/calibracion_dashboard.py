from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import yaml
from sqlalchemy import inspect, text


ROOT = Path(__file__).resolve().parents[2]
BIN_SIZE = 0.05
MERCADOS_ORDEN = ["1X2 Local", "1X2 Empate", "1X2 Visitante", "Over2.5", "BTTS"]


def _cargar_config() -> dict:
    ruta = ROOT / "config.yaml"
    if not ruta.exists():
        return {}
    with ruta.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _umbral_ece(config: dict) -> float:
    candidatos = [
        config.get("calibracion", {}).get("umbral_ece_alerta"),
        config.get("calibracion", {}).get("ece_alerta"),
        config.get("calibracion", {}).get("dashboard", {}).get("umbral_ece"),
        config.get("backtest", {}).get("umbrales", {}).get("ece"),
        config.get("deriva", {}).get("disparadores", {}).get("BAJO"),
    ]
    for valor in candidatos:
        if valor is not None:
            return float(valor)
    return float("inf")


def _config_db_absoluta(config: dict) -> dict:
    cfg = dict(config)
    base_datos = dict(cfg.get("base_datos", {}))
    url = str(base_datos.get("url", "sqlite:///datos/base_datos.db"))
    if url.startswith("sqlite:///") and not url.startswith("sqlite:////") and ":memory:" not in url:
        ruta_db = ROOT / url.replace("sqlite:///", "", 1)
        base_datos["url"] = f"sqlite:///{ruta_db.as_posix()}"
    cfg["base_datos"] = base_datos
    return cfg


def _normalizar_mercado(valor: object) -> str:
    raw = str(valor).strip()
    clave = raw.lower().replace("-", "_").replace(" ", "_")
    mapa = {
        "1": "1X2 Local",
        "local": "1X2 Local",
        "home": "1X2 Local",
        "1x2_local": "1X2 Local",
        "x": "1X2 Empate",
        "empate": "1X2 Empate",
        "draw": "1X2 Empate",
        "1x2_empate": "1X2 Empate",
        "2": "1X2 Visitante",
        "visitante": "1X2 Visitante",
        "away": "1X2 Visitante",
        "1x2_visitante": "1X2 Visitante",
        "over25": "Over2.5",
        "over_25": "Over2.5",
        "over2.5": "Over2.5",
        "over_2_5": "Over2.5",
        "btts": "BTTS",
        "ambos_marcan": "BTTS",
        "both_teams_score": "BTTS",
    }
    return mapa.get(clave, raw)


def _normalizar_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    columnas = {
        "fecha_utc": "fecha",
        "competicion_id": "liga",
        "liga_id": "liga",
        "p_calibrada": "prob_predicha",
        "p_ensamble": "prob_predicha",
        "probabilidad": "prob_predicha",
        "outcome": "resultado_real",
        "resultado": "resultado_real",
    }
    df = df.rename(columns={c: columnas.get(c, c) for c in df.columns}).copy()
    requeridas = {"fecha", "liga", "mercado", "prob_predicha", "resultado_real"}
    if not requeridas.issubset(df.columns):
        return pd.DataFrame(columns=sorted(requeridas))

    df = df[list(requeridas)].copy()
    df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce", utc=True).dt.tz_convert(None)
    df["liga"] = df["liga"].astype(str).str.strip()
    df["mercado"] = df["mercado"].map(_normalizar_mercado)
    df["prob_predicha"] = pd.to_numeric(df["prob_predicha"], errors="coerce")
    if df["prob_predicha"].max(skipna=True) and df["prob_predicha"].max(skipna=True) > 1:
        df["prob_predicha"] = df["prob_predicha"] / 100.0

    resultado = df["resultado_real"]
    if resultado.dtype == bool:
        df["resultado_real"] = resultado.astype(int)
    else:
        texto = resultado.astype(str).str.lower().str.strip()
        df["resultado_real"] = texto.map({"true": 1, "false": 0, "si": 1, "sí": 1, "no": 0})
        df["resultado_real"] = df["resultado_real"].fillna(pd.to_numeric(resultado, errors="coerce"))

    df = df.dropna(subset=["fecha", "liga", "mercado", "prob_predicha", "resultado_real"])
    df["prob_predicha"] = df["prob_predicha"].clip(0.0, 1.0).astype(float)
    df["resultado_real"] = df["resultado_real"].astype(int)
    return df[df["resultado_real"].isin([0, 1])].sort_values("fecha")


def _leer_db(config: dict) -> tuple[pd.DataFrame, str]:
    try:
        from motor.base_datos import obtener_motor

        motor = obtener_motor(_config_db_absoluta(config))
        inspector = inspect(motor)
        if "predicciones" not in inspector.get_table_names():
            return pd.DataFrame(), "La tabla predicciones no existe en la base de datos."

        cols_pred = {c["name"] for c in inspector.get_columns("predicciones")}
        with motor.connect() as conn:
            if {"fecha", "liga", "mercado", "prob_predicha", "resultado_real"}.issubset(cols_pred):
                sql = text(
                    "SELECT fecha, liga, mercado, prob_predicha, resultado_real "
                    "FROM predicciones"
                )
                return pd.read_sql_query(sql, conn), "Base de datos: predicciones"

            tablas = set(inspector.get_table_names())
            cols_partidos = set()
            if "partidos" in tablas:
                cols_partidos = {c["name"] for c in inspector.get_columns("partidos")}

            requiere_pred = {"partido_id", "mercado"}
            requiere_part = {"id", "fecha_utc", "competicion_id", "goles_local", "goles_visitante"}
            prob_cols = {"p_calibrada", "p_ensamble", "p_dc", "p_bvp", "p_b"}
            if not requiere_pred.issubset(cols_pred) or not requiere_part.issubset(cols_partidos):
                return pd.DataFrame(), "La tabla predicciones no tiene columnas compatibles."
            if not prob_cols.intersection(cols_pred):
                return pd.DataFrame(), "La tabla predicciones no tiene probabilidades compatibles."

            probabilidad = "COALESCE(" + ", ".join(c for c in ["p_calibrada", "p_ensamble", "p_dc", "p_bvp", "p_b"] if c in cols_pred) + ")"
            sql = text(
                f"""
                SELECT
                    pa.fecha_utc AS fecha,
                    pa.competicion_id AS liga,
                    pr.mercado AS mercado,
                    {probabilidad} AS prob_predicha,
                    CASE
                        WHEN lower(pr.mercado) IN ('1', 'local', 'home', '1x2_local') THEN
                            CASE WHEN pa.goles_local > pa.goles_visitante THEN 1 ELSE 0 END
                        WHEN lower(pr.mercado) IN ('x', 'empate', 'draw', '1x2_empate') THEN
                            CASE WHEN pa.goles_local = pa.goles_visitante THEN 1 ELSE 0 END
                        WHEN lower(pr.mercado) IN ('2', 'visitante', 'away', '1x2_visitante') THEN
                            CASE WHEN pa.goles_local < pa.goles_visitante THEN 1 ELSE 0 END
                        WHEN lower(pr.mercado) IN ('over25', 'over_25', 'over2.5', 'over_2_5') THEN
                            CASE WHEN pa.goles_local + pa.goles_visitante > 2 THEN 1 ELSE 0 END
                        WHEN lower(pr.mercado) IN ('btts', 'ambos_marcan', 'both_teams_score') THEN
                            CASE WHEN pa.goles_local > 0 AND pa.goles_visitante > 0 THEN 1 ELSE 0 END
                        ELSE NULL
                    END AS resultado_real
                FROM predicciones pr
                JOIN partidos pa ON pa.id = pr.partido_id
                """
            )
            return pd.read_sql_query(sql, conn), "Base de datos: predicciones + partidos"
    except Exception as exc:
        return pd.DataFrame(), f"No se pudo leer la base de datos: {exc}"


@st.cache_data(ttl=60)
def _cargar_predicciones() -> tuple[pd.DataFrame, str, str]:
    config = _cargar_config()
    ruta_csv = ROOT / "datos" / "predicciones_log.csv"
    if ruta_csv.exists():
        try:
            df = _normalizar_dataframe(pd.read_csv(ruta_csv))
            return df, f"CSV: {ruta_csv}", "" if not df.empty else "CSV encontrado sin filas validas."
        except Exception as exc:
            return pd.DataFrame(), f"CSV: {ruta_csv}", f"No se pudo leer el CSV: {exc}"

    df_db, detalle = _leer_db(config)
    df = _normalizar_dataframe(df_db) if not df_db.empty else pd.DataFrame()
    if df.empty:
        return df, detalle, f"No se encontraron filas validas en {detalle}."
    return df, detalle, ""


def _calcular_ece(probs: pd.Series, reales: pd.Series) -> float:
    p = probs.to_numpy(dtype=float)
    y = reales.to_numpy(dtype=float)
    if len(p) == 0:
        return float("nan")
    indices = np.minimum((p / BIN_SIZE).astype(int), int(1 / BIN_SIZE) - 1)
    ece = 0.0
    for idx in range(int(1 / BIN_SIZE)):
        mask = indices == idx
        if mask.any():
            ece += (mask.sum() / len(p)) * abs(p[mask].mean() - y[mask].mean())
    return float(ece)


def _tabla_ece(df: pd.DataFrame) -> pd.DataFrame:
    filas = []
    for (liga, mercado), grupo in df.groupby(["liga", "mercado"], dropna=False):
        filas.append(
            {
                "liga": liga,
                "mercado": mercado,
                "ECE": _calcular_ece(grupo["prob_predicha"], grupo["resultado_real"]),
                "n_predicciones": int(len(grupo)),
                "fecha_último_partido": grupo["fecha"].max().date().isoformat(),
            }
        )
    return pd.DataFrame(filas).sort_values("ECE", ascending=False).reset_index(drop=True)


def _reliability_por_mercado(grupo: pd.DataFrame) -> pd.DataFrame:
    if grupo.empty:
        return pd.DataFrame(columns=["bin", "prob_media", "frecuencia_real", "n"])
    df = grupo.copy()
    indices = np.minimum((df["prob_predicha"].to_numpy(dtype=float) / BIN_SIZE).astype(int), int(1 / BIN_SIZE) - 1)
    df["bin"] = indices
    salida = df.groupby("bin", as_index=False).agg(
        prob_media=("prob_predicha", "mean"),
        frecuencia_real=("resultado_real", "mean"),
        n=("resultado_real", "size"),
    )
    salida["bin"] = (salida["bin"] + 0.5) * BIN_SIZE
    return salida


def _grafico_reliability(df: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=[0, 1],
            y=[0, 1],
            mode="lines",
            name="Perfecta",
            line=dict(color="#94a3b8", dash="dash", width=1),
        )
    )
    mercados = [m for m in MERCADOS_ORDEN if m in set(df["mercado"])]
    mercados.extend(m for m in sorted(set(df["mercado"])) if m not in mercados)
    colores = ["#00c853", "#f59e0b", "#ef4444", "#38bdf8", "#a78bfa", "#f472b6"]

    for i, mercado in enumerate(mercados):
        datos = _reliability_por_mercado(df[df["mercado"] == mercado])
        fig.add_trace(
            go.Scatter(
                x=datos["bin"],
                y=datos["frecuencia_real"],
                mode="lines+markers",
                name=mercado,
                marker=dict(size=7),
                line=dict(color=colores[i % len(colores)], width=2),
                customdata=np.stack([datos["prob_media"], datos["n"]], axis=-1) if not datos.empty else None,
                hovertemplate="Bin %{x:.2f}<br>Freq real %{y:.3f}<br>Prob media %{customdata[0]:.3f}<br>n %{customdata[1]}<extra></extra>",
            )
        )

    fig.update_layout(
        title="Reliability diagram",
        xaxis=dict(title="Probabilidad predicha", range=[0, 1], dtick=0.1, gridcolor="#1e2a3a"),
        yaxis=dict(title="Frecuencia real observada", range=[0, 1], dtick=0.1, gridcolor="#1e2a3a"),
        height=460,
        margin=dict(l=40, r=20, t=55, b=45),
        paper_bgcolor="#0a0e1a",
        plot_bgcolor="#111827",
        font=dict(color="#e8eaf0"),
        legend=dict(orientation="h", y=-0.22),
    )
    return fig


def _grafico_drift(df: pd.DataFrame, liga: str, mercado: str, umbral: float) -> go.Figure:
    filtrado = df[(df["liga"] == liga) & (df["mercado"] == mercado)].copy()
    filtrado["mes"] = filtrado["fecha"].dt.to_period("M").dt.to_timestamp()
    filas = []
    for mes, grupo in filtrado.groupby("mes"):
        filas.append({"mes": mes, "ECE": _calcular_ece(grupo["prob_predicha"], grupo["resultado_real"]), "n": len(grupo)})
    mensual = pd.DataFrame(filas).sort_values("mes")

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=mensual["mes"] if not mensual.empty else [],
            y=mensual["ECE"] if not mensual.empty else [],
            mode="lines+markers",
            name="ECE mensual",
            line=dict(color="#38bdf8", width=2),
            marker=dict(size=8),
            customdata=mensual["n"] if not mensual.empty else [],
            hovertemplate="%{x|%Y-%m}<br>ECE %{y:.4f}<br>n %{customdata}<extra></extra>",
        )
    )
    if np.isfinite(umbral):
        fig.add_hline(y=umbral, line_dash="dash", line_color="#ef4444", annotation_text=f"Umbral {umbral:.3f}")
    fig.update_layout(
        title=f"Drift de calibracion: {liga} / {mercado}",
        xaxis=dict(title="Mes", gridcolor="#1e2a3a"),
        yaxis=dict(title="ECE mensual", rangemode="tozero", gridcolor="#1e2a3a"),
        height=360,
        margin=dict(l=40, r=20, t=55, b=45),
        paper_bgcolor="#0a0e1a",
        plot_bgcolor="#111827",
        font=dict(color="#e8eaf0"),
        showlegend=False,
    )
    return fig


def _mostrar_sin_datos(detalle: str) -> None:
    st.info("Sin datos de calibración disponibles")
    if detalle:
        st.caption(detalle)
    ejemplo = pd.DataFrame(
        [
            {
                "fecha": "2026-04-01",
                "liga": "Premier League",
                "mercado": "1X2 Local",
                "prob_predicha": 0.52,
                "resultado_real": 1,
            },
            {
                "fecha": "2026-04-01",
                "liga": "Premier League",
                "mercado": "Over2.5",
                "prob_predicha": 0.61,
                "resultado_real": 0,
            },
        ]
    )
    st.markdown("#### Estructura esperada")
    st.dataframe(ejemplo, use_container_width=True, hide_index=True)


def _estilo_ece(df: pd.DataFrame, umbral: float):
    def marcar(row: pd.Series) -> list[str]:
        estilo = "background-color: #5c1f24; color: #fecaca;" if row["ECE"] > umbral else ""
        return [estilo for _ in row]

    return df.style.apply(marcar, axis=1).format({"ECE": "{:.4f}"})


def mostrar_calibracion_dashboard() -> None:
    st.title("📉 Calibracion")
    config = _cargar_config()
    umbral = _umbral_ece(config)
    df, fuente, detalle = _cargar_predicciones()

    if df.empty:
        _mostrar_sin_datos(detalle)
        return

    ligas = sorted(df["liga"].dropna().unique())
    mercados = [m for m in MERCADOS_ORDEN if m in set(df["mercado"])]
    mercados.extend(m for m in sorted(df["mercado"].dropna().unique()) if m not in mercados)

    with st.sidebar:
        st.markdown("### Calibracion")
        liga_sel = st.selectbox("Liga", ligas, key="calibracion_liga")
        mercados_liga = [m for m in mercados if m in set(df.loc[df["liga"] == liga_sel, "mercado"])]
        mercado_sel = st.selectbox("Mercado", mercados_liga or mercados, key="calibracion_mercado")

    st.caption(f"Fuente: {fuente} · Bin size: {BIN_SIZE:.2f} · Umbral ECE: {umbral:.3f}" if np.isfinite(umbral) else f"Fuente: {fuente} · Bin size: {BIN_SIZE:.2f}")
    col1, col2, col3 = st.columns(3)
    col1.metric("Predicciones", f"{len(df):,}")
    col2.metric("Ligas", f"{df['liga'].nunique():,}")
    col3.metric("Mercados", f"{df['mercado'].nunique():,}")

    st.plotly_chart(_grafico_reliability(df), use_container_width=True)

    st.markdown("### ECE por liga y mercado")
    tabla = _tabla_ece(df)
    if np.isfinite(umbral):
        st.dataframe(_estilo_ece(tabla, umbral), use_container_width=True, hide_index=True)
    else:
        st.dataframe(tabla, use_container_width=True, hide_index=True)

    st.markdown("### Drift de calibracion en el tiempo")
    st.plotly_chart(_grafico_drift(df, liga_sel, mercado_sel, umbral), use_container_width=True)
