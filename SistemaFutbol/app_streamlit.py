"""
Dashboard principal del Sistema Probabilístico de Fútbol v3.0.

Interfaz Streamlit multi-página que integra:
- Tablero principal con predicciones de la jornada
- Detalle por partido con distribuciones probabilísticas
- Panel en vivo (in-play) con recalibración por minuto/goles
- Vista de resultados de backtest con bootstrap IC
- Simulador what-if (¿Qué pasaría si?)
- Comparación de rendimiento entre modelos del ensemble

Arranque:
    streamlit run app_streamlit.py
"""

import streamlit as st

# ─────────────────────────────────────────────
# Configuración global (DEBE IR ANTES DE CUALQUIER OTRO st.*)
# ─────────────────────────────────────────────
st.set_page_config(
    page_title="⚽ Sistema Probabilístico Fútbol v3.0",
    page_icon="⚽",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ─────────────────────────────────────────────
# Paleta de colores corporativa
# ─────────────────────────────────────────────
COLORES = {
    "verde":    "#2E8B57",
    "amarillo": "#E8A317",
    "rojo":     "#C0392B",
    "azul":     "#1B3A5C",
}

# ─────────────────────────────────────────────
# Navegación
# ─────────────────────────────────────────────
_PAGINAS = {
    "📊 Tablero":             "Tablero",
    "🔍 Detalle Partido":    "Detalle Partido",
    "⚡ En Vivo":            "En Vivo",
    "📈 Backtest":           "Backtest",
    "🔮 Qué Pasaría Si":    "Que Pasaria Si",
    "⚖️ Comparar Modelos":  "Comparar Modelos",
}


def _barra_lateral() -> str:
    """
    Renderiza la barra lateral con navegación y estado del sistema.

    Retorna:
        Clave de la página seleccionada.
    """
    with st.sidebar:
        st.image(
            "https://upload.wikimedia.org/wikipedia/commons/thumb/2/2f/Rec%C3%B3rdMarca.svg/1200px-Rec%C3%B3rdMarca.svg.png",
            width=60,
        ) if False else st.markdown(
            f"<h2 style='color:{COLORES['azul']};margin:0'>⚽ SisProb v3.0</h2>",
            unsafe_allow_html=True,
        )
        st.markdown("---")

        seleccion = st.radio(
            "Navegación",
            options=list(_PAGINAS.keys()),
            label_visibility="collapsed",
        )
        st.markdown("---")

        # Estado rápido del sistema
        st.caption("**Estado del sistema**")
        col_a, col_b = st.columns(2)
        col_a.metric("Modelos", "3/3", delta=None)
        col_b.metric("Deriva", "SIN", delta=None)

        st.markdown("---")
        st.caption("Sistema Probabilístico Fútbol v3.0")

    return _PAGINAS[seleccion]


def main() -> None:
    """Punto de entrada principal del dashboard."""
    pagina = _barra_lateral()

    if pagina == "Tablero":
        from interfaz.paginas.tablero import mostrar_tablero
        mostrar_tablero()

    elif pagina == "Detalle Partido":
        from interfaz.paginas.detalle_partido import mostrar_detalle_partido
        mostrar_detalle_partido()

    elif pagina == "En Vivo":
        from interfaz.paginas.panel_envivo import mostrar_panel_envivo
        mostrar_panel_envivo()

    elif pagina == "Backtest":
        from interfaz.paginas.vista_backtest import mostrar_vista_backtest
        mostrar_vista_backtest()

    elif pagina == "Que Pasaria Si":
        from interfaz.paginas.panel_que_pasaria import mostrar_panel_que_pasaria
        mostrar_panel_que_pasaria()

    elif pagina == "Comparar Modelos":
        from interfaz.paginas.comparar_modelos import mostrar_comparar_modelos
        mostrar_comparar_modelos()


if __name__ == "__main__":
    main()
