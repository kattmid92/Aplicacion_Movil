"""Pagina de cobertura historica por Liga x Ano-Mes."""

from __future__ import annotations

from pathlib import Path
import warnings

import pandas as pd
import streamlit as st

from motor.rutas_datos import iter_csv_api_football, iter_csv_football_data

try:
    import plotly.graph_objects as go
except Exception:
    go = None

_LIGA_TAGS = {
    "Premier League (Inglaterra)": "[ENG]",
    "La Liga (Espana)": "[ESP]",
    "Bundesliga (Alemania)": "[GER]",
    "Serie A (Italia)": "[ITA]",
    "Ligue 1 (Francia)": "[FRA]",
    "Liga 1 (Peru)": "[PER]",
    "Champions League": "[UCL]",
    "Europa League": "[UEL]",
    "Copa Libertadores": "[LIB]",
    "Copa Sudamericana": "[SUD]",
    "Copa America": "[CAM]",
    "Mundial": "[WC]",
    "Primeira Liga (Portugal)": "[POR]",
    "Jupiler League (Belgica)": "[BEL]",
    "Eredivisie (Paises Bajos)": "[NED]",
}

_CODIGO_CSV_A_LIGA = {
    "E0": "Premier League (Inglaterra)",
    "SP1": "La Liga (Espana)",
    "D1": "Bundesliga (Alemania)",
    "I1": "Serie A (Italia)",
    "F1": "Ligue 1 (Francia)",
    "P1": "Primeira Liga (Portugal)",
    "B1": "Jupiler League (Belgica)",
    "N1": "Eredivisie (Paises Bajos)",
}

_ARCHIVO_API_A_LIGA = {
    "Champions_League": "Champions League",
    "Europa_League": "Europa League",
    "Copa_Libertadores": "Copa Libertadores",
    "Copa_Sudamericana": "Copa Sudamericana",
    "Liga1_Peru": "Liga 1 (Peru)",
    "Copa_America": "Copa America",
    "Mundial": "Mundial",
}


def _resolver_nombre_liga(archivo: Path, df: pd.DataFrame) -> str:
    nombre = archivo.stem

    if "liga_id" in df.columns:
        try:
            serie = df["liga_id"].dropna().astype(str).str.strip()
            if not serie.empty:
                liga = serie.mode().iloc[0]
                if liga:
                    return liga
        except Exception:
            pass

    if nombre.endswith("_historico"):
        base = nombre.removesuffix("_historico")
        return _ARCHIVO_API_A_LIGA.get(base, base.replace("_", " "))

    codigo = nombre.split("_")[0]
    return _CODIGO_CSV_A_LIGA.get(codigo, nombre)


@st.cache_data(ttl=600, show_spinner=False)
def _matriz_cobertura_liga_mes() -> pd.DataFrame:
    registros: list[dict] = []
    for archivo in sorted(iter_csv_football_data() + iter_csv_api_football()):
        try:
            df = pd.read_csv(archivo, dtype=str, on_bad_lines="skip")
            if df.empty:
                continue

            col_fecha = next((c for c in df.columns if c.lower() in ("date", "fecha_utc")), None)
            if not col_fecha:
                continue

            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                fechas = pd.to_datetime(df[col_fecha], dayfirst=True, errors="coerce").dropna()
            if fechas.empty:
                continue

            liga = _resolver_nombre_liga(archivo, df)
            por_mes = fechas.dt.to_period("M").astype(str).value_counts()
            for periodo, cantidad in por_mes.items():
                registros.append({"Liga": liga, "Ano-Mes": periodo, "Partidos": int(cantidad)})
        except Exception:
            continue

    if not registros:
        return pd.DataFrame()

    base = pd.DataFrame(registros)
    tabla = base.pivot_table(
        index="Liga",
        columns="Ano-Mes",
        values="Partidos",
        aggfunc="sum",
        fill_value=0,
    )
    return tabla.reindex(sorted(tabla.columns), axis=1).sort_index().astype(int)


def _graficar_heatmap(tabla: pd.DataFrame):
    if go is None:
        return None

    z = tabla.to_numpy()
    y_labels = [f"{_LIGA_TAGS.get(liga, '[LIGA]')} {liga}" for liga in tabla.index]
    x_labels = list(tabla.columns)

    fig = go.Figure(
        data=go.Heatmap(
            z=z,
            x=x_labels,
            y=y_labels,
            colorscale=[
                [0.00, "#0d1b2a"],
                [0.35, "#1d4e89"],
                [0.70, "#00a86b"],
                [1.00, "#00e676"],
            ],
            colorbar={"title": "Partidos"},
            hovertemplate="Liga: %{y}<br>Mes: %{x}<br>Partidos: %{z}<extra></extra>",
        )
    )

    fig.update_layout(
        title="Cobertura historica por liga y mes",
        height=580,
        margin={"l": 20, "r": 20, "t": 48, "b": 20},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        xaxis={"side": "top"},
    )
    return fig


def _calcular_faltantes(tabla: pd.DataFrame) -> pd.DataFrame:
    if tabla.empty:
        return pd.DataFrame()

    faltantes = []
    for liga, row in tabla.iterrows():
        meses_vacios = [mes for mes, valor in row.items() if int(valor) == 0]
        if meses_vacios:
            faltantes.append(
                {
                    "Liga": liga,
                    "Meses faltantes": len(meses_vacios),
                    "Primer mes faltante": meses_vacios[0],
                    "Ultimo mes faltante": meses_vacios[-1],
                }
            )

    if not faltantes:
        return pd.DataFrame()

    df = pd.DataFrame(faltantes).sort_values("Meses faltantes", ascending=False)
    return df.reset_index(drop=True)


def _tabla_fuentes_sugeridas() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "Fuente": "football-data.co.uk",
                "Cobertura": "Ligas europeas por temporada",
                "Formato": "CSV",
                "Integracion": "Usar scripts/datos/actualizar_datos.py --solo-csv",
            },
            {
                "Fuente": "API-Football",
                "Cobertura": "Copas + ligas adicionales",
                "Formato": "API",
                "Integracion": "Usar scripts/datos/actualizar_datos.py --solo-api",
            },
            {
                "Fuente": "Ligas/Federaciones oficiales",
                "Cobertura": "Historial local especifico",
                "Formato": "CSV/HTML",
                "Integracion": "Guardar CSV en datos/historicos o datos/incremental/2026",
            },
            {
                "Fuente": "Datasets historicos (Kaggle)",
                "Cobertura": "Temporadas antiguas",
                "Formato": "CSV",
                "Integracion": "Importar a datos/historicos y volver a entrenar",
            },
        ]
    )


def mostrar_cobertura_datos() -> None:
    st.markdown(
        """
        <div style='background:linear-gradient(125deg,#0f172a 0%,#0a223f 55%,#0b3d2e 100%);
                    border:1px solid #1e2a3a;border-radius:16px;padding:22px 24px;margin-bottom:14px;'>
            <div style='font-size:1.35rem;font-weight:700;color:#ffffff;'>Cobertura de Datos</div>
            <div style='font-size:0.92rem;color:#a9b8d0;margin-top:6px;'>
                Vista completa Liga x Ano-Mes con cantidad de partidos disponibles.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    tabla = _matriz_cobertura_liga_mes()
    if tabla.empty:
        st.warning("No se encontraron datos en datos/historicos ni datos/incremental.")
        return

    col_f1, col_f2 = st.columns([1, 2])
    with col_f1:
        rango = st.selectbox(
            "Rango de meses",
            options=["Ultimos 12", "Ultimos 24", "Todo"],
            index=1,
            key="cov_rango_meses",
        )

    meses_limite = {"Ultimos 12": 12, "Ultimos 24": 24, "Todo": None}[rango]
    tabla_filtrada = tabla.copy()
    if meses_limite:
        tabla_filtrada = tabla_filtrada.iloc[:, -meses_limite:]

    with col_f2:
        ligas = st.multiselect(
            "Filtrar ligas",
            options=list(tabla_filtrada.index),
            default=list(tabla_filtrada.index),
            key="cov_filtro_ligas",
        )

    if ligas:
        tabla_filtrada = tabla_filtrada.loc[ligas]
    else:
        tabla_filtrada = tabla_filtrada.iloc[0:0]

    if tabla_filtrada.empty:
        st.info("No hay datos para el filtro seleccionado.")
        return

    total_partidos = int(tabla_filtrada.to_numpy().sum())
    total_ligas = int(len(tabla_filtrada.index))
    total_meses = int(len(tabla_filtrada.columns))
    total_celdas = max(total_ligas * total_meses, 1)
    celdas_con_datos = int((tabla_filtrada.to_numpy() > 0).sum())
    celdas_vacias = total_celdas - celdas_con_datos
    cobertura_pct = round((celdas_con_datos / total_celdas) * 100, 1)

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Ligas visibles", total_ligas)
    c2.metric("Meses visibles", total_meses)
    c3.metric("Partidos totales", f"{total_partidos:,}")
    c4.metric("Celdas vacias", celdas_vacias)
    c5.metric("Cobertura", f"{cobertura_pct}%")

    fig = _graficar_heatmap(tabla_filtrada)
    if fig is not None:
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("Plotly no esta disponible en este entorno. Mostrando tabla simple.")

    st.markdown("#### Tabla detallada")
    tabla_show = tabla_filtrada.copy()
    tabla_show.index = [
        f"{_LIGA_TAGS.get(liga, '[LIGA]')} {liga}" for liga in tabla_show.index
    ]
    st.dataframe(tabla_show, use_container_width=True, height=420)

    csv = tabla_filtrada.reset_index().to_csv(index=False).encode("utf-8")
    st.download_button(
        "Descargar matriz CSV",
        data=csv,
        file_name="cobertura_liga_mes.csv",
        mime="text/csv",
    )

    st.markdown("---")
    st.markdown("#### Faltantes detectados")
    faltantes = _calcular_faltantes(tabla_filtrada)
    if faltantes.empty:
        st.success("No hay huecos en el rango seleccionado.")
    else:
        st.dataframe(faltantes, use_container_width=True, hide_index=True, height=260)
        csv_falt = faltantes.to_csv(index=False).encode("utf-8")
        st.download_button(
            "Descargar faltantes CSV",
            data=csv_falt,
            file_name="faltantes_liga_mes.csv",
            mime="text/csv",
        )

        faltantes_por_mes = (tabla_filtrada == 0).sum(axis=0).sort_values(ascending=False)
        top_meses = (
            faltantes_por_mes[faltantes_por_mes > 0]
            .head(12)
            .rename_axis("Mes")
            .reset_index(name="Ligas con faltante")
        )
        if not top_meses.empty:
            st.markdown("##### Meses con mayor faltante")
            st.dataframe(top_meses, use_container_width=True, hide_index=True)

    st.markdown("---")
    st.markdown("#### Fuentes sugeridas para ampliar historico")
    st.dataframe(_tabla_fuentes_sugeridas(), use_container_width=True, hide_index=True)
    st.caption("Revisa terminos de uso y licencias de cada fuente antes de automatizar scraping.")

    st.markdown("##### Comandos rapidos")
    st.code(
        "\n".join(
            [
                "python scripts/datos/actualizar_datos.py --solo-csv",
                "python scripts/datos/actualizar_datos.py --solo-api",
                "python scripts/datos/descargar_y_entrenar.py",
            ]
        ),
        language="bash",
    )
