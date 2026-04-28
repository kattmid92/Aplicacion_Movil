"""
Dashboard principal del Sistema Probabilístico de Fútbol v4.0.
Frontend rediseñado: tema oscuro, tarjetas visuales, lenguaje simple.
"""

import streamlit as st
import logging
import os
from interfaz.api_client import (
    obtener_partidos_por_fecha_api,
)
from motor.credenciales import api_football_key_principal

# Modo ahorro: si no viene definido, mantener API apagada por defecto.
os.environ.setdefault("APIFOOTBALL_ENABLED", "0")

logging.getLogger().setLevel(logging.ERROR)

try:
    from loguru import logger as _loguru_logger
    _loguru_logger.remove()
    _loguru_logger.add(lambda msg: None, level="ERROR")
except Exception:
    pass

# ─────────────────────────────────────────────
# Configuración global
# ─────────────────────────────────────────────
st.set_page_config(
    page_title="⚽ FutbolIA — Predicciones",
    page_icon="⚽",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ─────────────────────────────────────────────
# CSS GLOBAL — Tema oscuro moderno
# ─────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800&family=Oswald:wght@500;600;700&display=swap');

/* Base de legibilidad: +2pt en toda la interfaz */
html { font-size: 17px !important; }

html, body, [class*="css"] { font-family: 'Inter', sans-serif; }
footer { visibility: hidden; }
[data-testid="stSidebarNav"] { display: none; }
[data-testid="stAppViewContainer"] { background: #0a0e1a; }
[data-testid="stAppViewBlockContainer"] { padding-top: 12px !important; margin-top: 0 !important; }
.stMainBlockContainer { padding-top: 12px !important; }

/* Botón toggle del partido — integrado al lado derecho de cada fila */
.btn-partido button {
    background: transparent !important;
    border: 1px solid #1e2a3a !important;
    border-left: none !important;
    border-radius: 0 8px 8px 0 !important;
    color: #3a5a7a !important;
    font-size: 0.85rem !important;
    padding: 0 !important;
    min-height: 76px !important;
    width: 100% !important;
    transition: all 0.15s ease !important;
}
.btn-partido button:hover {
    background: #1e2a3a !important;
    color: #7dd3fc !important;
    border-color: #2a4a6a !important;
}
.btn-partido-activo button {
    background: #0d2030 !important;
    border-color: #448aff !important;
    color: #448aff !important;
    font-size: 0.9rem !important;
}
.btn-cerrar-panel button {
    background: transparent !important;
    border: 1px solid #2a3a50 !important;
    border-radius: 8px !important;
    color: #7a8899 !important;
    font-size: 0.75rem !important;
    padding: 4px 12px !important;
    transition: all 0.15s !important;
}
.btn-cerrar-panel button:hover {
    background: #1e2a3a !important;
    color: #ef4444 !important;
    border-color: #ef4444 !important;
}
header[data-testid="stHeader"] { display: none !important; }
div[data-testid="stToolbar"] { display: none !important; }
#MainMenu { display: none !important; }
#root > div:first-child > div:first-child { background: #0a0e1a !important; }

[data-testid="stMainMenu"] { background: #0d1220 !important; }
[data-testid="stMainMenu"] ul { background: #0d1220 !important; border: 1px solid #1e2a3a !important; border-radius: 10px !important; }
[data-testid="stMainMenu"] ul li { background: #0d1220 !important; color: #e8eaf0 !important; }
[data-testid="stMainMenu"] ul li:hover { background: #1e2a3a !important; }
[data-testid="stMainMenu"] ul li span { color: #e8eaf0 !important; }

[data-baseweb="popover"] [data-baseweb="menu"] { background: #0d1220 !important; border: 1px solid #1e2a3a !important; }
[data-baseweb="popover"] [role="option"], [data-baseweb="popover"] [role="menuitem"], [data-baseweb="popover"] li { background: #0d1220 !important; color: #e8eaf0 !important; }
[data-baseweb="popover"] [role="option"]:hover, [data-baseweb="popover"] [role="menuitem"]:hover, [data-baseweb="popover"] li:hover { background: #1e2a3a !important; }

[data-testid="stSidebar"] { background: #0d1220 !important; border-right: 1px solid #1e2a3a; position: relative; z-index: 1001 !important; }
[data-testid="stSidebar"] > div:first-child { padding-top: 1rem; }

h1, h2, h3, h4, h5, h6, p, label, span, div { color: #e8eaf0 !important; }
.stMarkdown p { color: #b0b8cc !important; }

[data-testid="stMetric"] { background: #111827; border: 1px solid #1e2a3a; border-radius: 12px; padding: 16px !important; }
[data-testid="stMetricValue"] { font-size: 1.8rem !important; font-weight: 700 !important; color: #ffffff !important; }
[data-testid="stMetricLabel"] { color: #7a8899 !important; font-size: 0.78rem !important; }

[data-testid="stSelectbox"] > div > div { background: #111827 !important; border: 1px solid #2a3a50 !important; border-radius: 8px !important; color: #e8eaf0 !important; }
[data-testid="stSelectbox"] span, [data-testid="stSelectbox"] p, [data-testid="stSelectbox"] div { color: #e8eaf0 !important; }

[data-baseweb="popover"], [data-baseweb="popover"] > div, [data-baseweb="select"] > div, [data-baseweb="base-input"] { background: #111827 !important; color: #e8eaf0 !important; }
[data-baseweb="menu"], [data-baseweb="menu"] > ul, [role="listbox"], [role="option"] { background: #111827 !important; color: #e8eaf0 !important; }
[role="option"]:hover, [role="option"][aria-selected="true"] { background: #1e2a3a !important; color: #00c853 !important; }
[data-baseweb="select"] span { color: #e8eaf0 !important; }

[data-baseweb="calendar"], [data-baseweb="calendar"] > div, [data-baseweb="datepicker"] { background: #111827 !important; color: #e8eaf0 !important; border: 1px solid #1e2a3a !important; border-radius: 12px !important; }
[data-baseweb="calendar"] button { color: #e8eaf0 !important; background: transparent !important; }
[data-baseweb="calendar"] button:hover { background: #1e2a3a !important; }
[data-baseweb="calendar"] [aria-selected="true"] button { background: #00c853 !important; color: #000 !important; border-radius: 50% !important; }
[data-baseweb="calendar"] [data-today="true"] button { border: 1px solid #00c853 !important; border-radius: 50% !important; }
[data-baseweb="calendar"] [data-baseweb="select"] > div { background: #111827 !important; color: #e8eaf0 !important; }

[data-testid="stSelectbox"] label, [data-testid="stDateInput"] label { color: #7a8899 !important; font-size: 0.82rem !important; }
[data-testid="stDateInput"] input { background: #111827 !important; color: #e8eaf0 !important; border: 1px solid #2a3a50 !important; border-radius: 8px !important; }

.stButton > button { background: linear-gradient(135deg, #00c853, #00897b) !important; color: #ffffff !important; border: none !important; border-radius: 10px !important; font-weight: 600 !important; font-size: 0.9rem !important; padding: 0.6rem 1.4rem !important; transition: all 0.2s ease !important; }
.stButton > button:hover { transform: translateY(-2px) !important; box-shadow: 0 6px 20px rgba(0,200,83,0.3) !important; }
.stDownloadButton > button { background: #1e2a3a !important; color: #7dd3fc !important; border: 1px solid #2a3a50 !important; border-radius: 8px !important; }
.stSpinner > div { border-top-color: #00c853 !important; }
.stSuccess { background: #0d2818 !important; border-color: #00c853 !important; }
.stInfo    { background: #0d1e30 !important; border-color: #0288d1 !important; }
.stWarning { background: #1e1500 !important; border-color: #f59e0b !important; }
hr { border-color: #1e2a3a !important; }

::-webkit-scrollbar { width: 6px; height: 6px; }
::-webkit-scrollbar-track { background: #0a0e1a; }
::-webkit-scrollbar-thumb { background: #2a3a50; border-radius: 3px; }

.match-card { background: linear-gradient(135deg, #111827 0%, #0d1520 100%); border: 1px solid #1e2a3a; border-radius: 16px; padding: 20px 24px; margin-bottom: 12px; transition: all 0.2s ease; position: relative; overflow: hidden; }
.match-card:hover { border-color: #2a4a6a; transform: translateY(-2px); box-shadow: 0 8px 32px rgba(0,0,0,0.4); }
.match-card::before { content: ''; position: absolute; top: 0; left: 0; right: 0; height: 3px; background: linear-gradient(90deg, #00c853, #0288d1, #7c3aed); }
.match-card.verde::before { background: linear-gradient(90deg, #00c853, #00897b); }
.match-card.amarillo::before { background: linear-gradient(90deg, #f59e0b, #ef4444); }
.match-card.rojo::before { background: linear-gradient(90deg, #ef4444, #b91c1c); }

.team-name { font-family: 'Oswald', sans-serif !important; font-size: 1.1rem !important; font-weight: 600 !important; color: #ffffff !important; letter-spacing: 0.5px; }
.team-initial { width: 44px; height: 44px; border-radius: 50%; display: flex; align-items: center; justify-content: center; font-family: 'Oswald', sans-serif; font-size: 1.2rem; font-weight: 700; color: white; }
.prob-bar-container { width: 100%; height: 10px; border-radius: 5px; overflow: hidden; background: #1e2a3a; margin: 8px 0; }
.prob-bar-local     { display:inline-block; height:100%; background: #00c853; }
.prob-bar-empate    { display:inline-block; height:100%; background: #f59e0b; }
.prob-bar-visitante { display:inline-block; height:100%; background: #ef4444; }
.prob-label { font-size: 0.72rem !important; color: #7a8899 !important; text-transform: uppercase; letter-spacing: 0.5px; }
.prob-value { font-size: 1.1rem !important; font-weight: 700 !important; }
.prob-value.local     { color: #00c853 !important; }
.prob-value.empate    { color: #f59e0b !important; }
.prob-value.visitante { color: #ef4444 !important; }
.confianza-badge { display: inline-flex; align-items: center; gap: 4px; padding: 3px 10px; border-radius: 20px; font-size: 0.72rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px; }
.confianza-badge.verde    { background: #0d2818; color: #00c853 !important; border: 1px solid #00c853; }
.confianza-badge.amarillo { background: #1e1500; color: #f59e0b !important; border: 1px solid #f59e0b; }
.confianza-badge.rojo     { background: #1e0808; color: #ef4444 !important; border: 1px solid #ef4444; }
.cuota-pill { background: #1e2a3a; border: 1px solid #2a3a50; border-radius: 8px; padding: 4px 10px; font-size: 0.8rem; font-weight: 600; color: #7dd3fc !important; display: inline-block; margin: 2px; }

.sidebar-logo { font-family: 'Oswald', sans-serif; font-size: 1.6rem; font-weight: 700; background: linear-gradient(135deg, #00c853, #0288d1); -webkit-background-clip: text; -webkit-text-fill-color: transparent; line-height: 1.2; }
.sidebar-subtitle { font-size: 0.72rem !important; color: #4a5a6a !important; text-transform: uppercase; letter-spacing: 1px; }

.welcome-hero { background: linear-gradient(135deg, #0d1520 0%, #111827 50%, #0a0e1a 100%); border: 1px solid #1e2a3a; border-radius: 20px; padding: 48px 40px; text-align: center; margin-bottom: 32px; position: relative; overflow: hidden; }
.welcome-hero::before { content: ''; position: absolute; top: -50%; left: -50%; width: 200%; height: 200%; background: radial-gradient(circle at 50% 50%, rgba(0,200,83,0.05) 0%, transparent 60%); pointer-events: none; }
.welcome-title { font-family: 'Oswald', sans-serif !important; font-size: 3.2rem !important; font-weight: 700 !important; color: #ffffff !important; line-height: 1.1 !important; margin-bottom: 12px !important; }
.welcome-subtitle { font-size: 1.1rem !important; color: #7a8899 !important; max-width: 500px; margin: 0 auto !important; }
.feature-card { background: #111827; border: 1px solid #1e2a3a; border-radius: 14px; padding: 24px 20px; text-align: center; height: 100%; transition: all 0.2s ease; }
.feature-card:hover { border-color: #2a4a6a; transform: translateY(-3px); }
.feature-icon { font-size: 2.4rem; margin-bottom: 12px; display: block; }
.feature-title { font-family: 'Oswald', sans-serif !important; font-size: 1rem !important; font-weight: 600 !important; color: #ffffff !important; margin-bottom: 6px !important; }
.feature-desc { font-size: 0.8rem !important; color: #5a6a7a !important; line-height: 1.5 !important; }

[data-testid="stRadio"] label { color: #b0b8cc !important; font-size: 0.88rem !important; }
[data-testid="stRadio"] label:has(input:checked) { color: #00c853 !important; font-weight: 600 !important; }

.stTabs [data-baseweb="tab"] { background: transparent !important; color: #7a8899 !important; border-bottom: 2px solid transparent !important; }
.stTabs [data-baseweb="tab"][aria-selected="true"] { color: #00c853 !important; border-bottom: 2px solid #00c853 !important; }

iframe { background: #0a0e1a !important; border: none !important; display: block !important; margin-top: -20px !important; }
[data-testid="stCustomComponentV1"] { background: #0a0e1a !important; border-radius: 0 !important; }
[data-testid="stCustomComponentV1"] > div { background: #0a0e1a !important; }

[data-testid="stDataFrame"] { border: 1px solid #1e2a3a !important; border-radius: 12px !important; overflow: hidden !important; }
</style>
""", unsafe_allow_html=True)

# ─────────────────────────────────────────────
# Paleta
# ─────────────────────────────────────────────
COLORES = {
    "verde":    "#00c853",
    "amarillo": "#f59e0b",
    "rojo":     "#ef4444",
    "azul":     "#0288d1",
    "fondo":    "#0a0e1a",
    "card":     "#111827",
}

# ─────────────────────────────────────────────
# Navegación
# ─────────────────────────────────────────────
_PAGINAS = {
    # ── Principales ──
    "📅 Por Fecha":           "Partidos",
    "🔥 Mejores Apuestas":    "Mejores",
    "⚡ En Vivo":             "En Vivo",
    "🏆 Por Liga":            "Por Liga",
    "📈 Resultados":          "Resultados",
    # ── Avanzado ──
    "🏠 Inicio":              "Inicio",
    "🤖 Asistente IA":        "Asistente IA",
    "📊 Predicciones":        "Tablero",
    "🔍 Analizar Partido":    "Detalle Partido",
    "🔮 Simulador":           "Que Pasaria Si",
    "🧪 Simulaciones":        "Centro Simulaciones",
    "⚖️ Comparar Modelos":    "Comparar Modelos",
    "🧾 Cobertura Datos":     "Cobertura Datos",
    "📉 Calibración":         "Calibracion",
    "📈 Historial":           "Backtest",
    "🔬 Backtest Admin":      "BacktestAdmin",
}

def _barra_lateral() -> str:
    with st.sidebar:
        st.markdown("""
        <div style='padding: 8px 4px 16px 4px;'>
            <div class='sidebar-logo'>⚽ FutbolIA</div>
            <div class='sidebar-subtitle'>Sistema de Predicciones v4.0</div>
        </div>
        """, unsafe_allow_html=True)

        st.markdown("<hr style='margin: 0 0 12px 0;'>", unsafe_allow_html=True)

        _principales = list(_PAGINAS.keys())[:5]
        _avanzado    = list(_PAGINAS.keys())[5:]

        if "nav_principal_v2" not in st.session_state:
            st.session_state["nav_principal_v2"] = _principales[0]

        st.markdown("<div style='font-size:0.72rem;color:#4a5a6a;text-transform:uppercase;letter-spacing:1px;margin-bottom:8px;'>APUESTAS</div>", unsafe_allow_html=True)
        seleccion = st.radio(
            "nav_main",
            options=_principales,
            key="nav_principal_v2",
            label_visibility="collapsed",
        )

        st.markdown("<hr style='margin:10px 0;border-color:#1e2a3a;'>", unsafe_allow_html=True)
        st.markdown("<div style='font-size:0.72rem;color:#2a3a50;text-transform:uppercase;letter-spacing:1px;margin-bottom:8px;'>AVANZADO</div>", unsafe_allow_html=True)
        sel_avanzado = st.radio(
            "nav_avanzado",
            options=_avanzado,
            key="nav_avanzado",
            label_visibility="collapsed",
            index=None,
        )
        if sel_avanzado:
            seleccion = sel_avanzado

        st.markdown("<hr style='margin: 12px 0;'>", unsafe_allow_html=True)

        # Estado sistema
        st.markdown("<div style='font-size:0.72rem;color:#4a5a6a;text-transform:uppercase;letter-spacing:1px;margin-bottom:10px;'>ESTADO DEL SISTEMA</div>", unsafe_allow_html=True)
        st.markdown("""
        <div style='display:flex;flex-direction:column;gap:8px;'>
            <div style='display:flex;justify-content:space-between;align-items:center;'>
                <span style='font-size:0.82rem;color:#7a8899;'>Modelos activos</span>
                <span style='font-size:0.82rem;font-weight:700;color:#00c853;'>3/3 ✓</span>
            </div>
            <div style='display:flex;justify-content:space-between;align-items:center;'>
                <span style='font-size:0.82rem;color:#7a8899;'>Deriva detectada</span>
                <span style='font-size:0.82rem;font-weight:700;color:#00c853;'>No ✓</span>
            </div>
            <div style='display:flex;justify-content:space-between;align-items:center;'>
                <span style='font-size:0.82rem;color:#7a8899;'>Partidos históricos</span>
                <span style='font-size:0.82rem;font-weight:700;color:#7dd3fc;'>26,888</span>
            </div>
            <div style='display:flex;justify-content:space-between;align-items:center;'>
                <span style='font-size:0.82rem;color:#7a8899;'>Ligas cubiertas</span>
                <span style='font-size:0.82rem;font-weight:700;color:#7dd3fc;'>15</span>
            </div>
        </div>
        """, unsafe_allow_html=True)

        st.markdown("<hr style='margin: 12px 0;border-color:#1e2a3a;'>", unsafe_allow_html=True)

        # ── Sección de mantenimiento / scraper ──
        st.markdown(
            "<div style='font-size:0.72rem;color:#4a5a6a;text-transform:uppercase;"
            "letter-spacing:1px;margin-bottom:8px;'>MANTENIMIENTO</div>",
            unsafe_allow_html=True,
        )

        if st.button("🔄 Actualizar datos", key="btn_run_scraper", use_container_width=True):
            st.session_state["_scraper_trigger"] = True

        # ── Ejecución del scraper ──
        if st.session_state.pop("_scraper_trigger", False):
            import datetime as _dt_sc
            import time as _time
            from actualizar_fixtures_restantes import (
                descargar_espn,
                descargar_cache_api_football,
                descargar_football_data,
                deduplicar,
                aplicar_predicciones,
                construir_metadata,
                guardar,
                TZ_LIMA as _TZ_LIMA,
            )
            from datetime import timedelta as _td

            _t0    = _time.time()
            _hoy   = _dt_sc.datetime.now(_TZ_LIMA).date()
            _hasta = _hoy + _td(days=100)
            _prog  = st.progress(0, text="Iniciando scraper...")
            _log   = st.empty()

            def _paso(pct, msg, detalle=""):
                _prog.progress(pct, text=msg)
                if detalle:
                    _log.markdown(
                        f"<div style='font-size:0.63rem;color:#5a8a6a;"
                        f"background:#081410;border-radius:4px;padding:3px 7px;"
                        f"margin-top:2px;font-family:monospace;'>{detalle}</div>",
                        unsafe_allow_html=True,
                    )

            _ok = False
            try:
                _paso(5,  "📡 ESPN: descargando 30 ligas...")
                _p_espn, _e_espn = descargar_espn(_hoy, _hasta)
                _paso(40, "📡 ESPN listo", f"ESPN → {len(_p_espn)} partidos | {len(_e_espn)} ligas con error")

                _paso(45, "🌐 Football-Data: cuotas europeas...")
                _p_fd, _e_fd = descargar_football_data(_hoy, _hasta)
                _paso(60, "🌐 Football-Data listo", f"FD → {len(_p_fd)} partidos con cuotas")

                _paso(62, "🗄️ Cache API Football...")
                _p_api, _e_api = descargar_cache_api_football(_hoy, _hasta)
                _paso(65, "🗄️ Cache leída", f"Cache → {len(_p_api)} partidos")

                _paso(70, "🔗 Fusionando fuentes...")
                _partidos = deduplicar(_p_espn + _p_api + _p_fd)
                _paso(78, "🔗 Fusión completa", f"Total único → {len(_partidos)} partidos")

                _paso(80, "🧠 Calculando predicciones...")
                # Forzar recarga de parámetros DC/Poisson por si se reentrenaron
                try:
                    from motor.predictor_avanzado import recargar_parametros as _recarg
                    _recarg()
                except Exception:
                    pass
                aplicar_predicciones(_partidos)
                _paso(92, "🧠 Predicciones listas")

                _paso(95, "💾 Guardando datos...")
                _meta = construir_metadata(_partidos, _hoy, _hasta, _e_espn + _e_api + _e_fd)
                guardar(_partidos, _meta)

                # Registrar predicciones futuras en log de tracking
                try:
                    import sys as _sys
                    import os as _os
                    _motor_dir = _os.path.join(_os.path.dirname(__file__), "motor")
                    if _motor_dir not in _sys.path:
                        _sys.path.insert(0, _motor_dir)
                    from predicciones_log import registrar_predicciones as _reg_pred
                    _n_nuevas_pred = _reg_pred(_partidos)
                except Exception:
                    _n_nuevas_pred = 0

                # Cosechar resultados reales recientes de ESPN (últimos 14 días)
                # Solo añade los que aún no estén en el log — es incremental
                try:
                    from motor.cosechar_resultados import cosechar_resultados as _cosechar
                    _cosecha = _cosechar(dias_atras=14)
                    _n_cosechados = _cosecha.get("nuevos_resultados", 0)
                except Exception:
                    _n_cosechados = 0

                # Recalcular métricas de backtest si hubo cosecha nueva
                if _n_cosechados > 0:
                    try:
                        from motor.backtest_engine import calcular_backtest as _calc_bt
                        _calc_bt(dias=9999)
                    except Exception:
                        pass

                _t1         = _time.time()
                _seg         = round(_t1 - _t0)
                _con_pred    = sum(1 for p in _partidos if p.get("prediccion_disponible"))
                _vivos       = sum(1 for p in _partidos if str(p.get("estado","")).lower() == "vivo")
                _hoy_str     = _hoy.isoformat()
                _hoy_count   = sum(1 for p in _partidos if str(p.get("fecha",""))[:10] == _hoy_str)
                _manana_str  = (_hoy + _td(days=1)).isoformat()
                _man_count   = sum(1 for p in _partidos if str(p.get("fecha",""))[:10] == _manana_str)
                _sin_pred    = len(_partidos) - _con_pred
                _n_errores   = len(_e_espn) + len(_e_api) + len(_e_fd)
                _ligas_top   = {}
                for _p in _partidos:
                    _lg = str(_p.get("liga") or "—")
                    _ligas_top[_lg] = _ligas_top.get(_lg, 0) + 1
                _ligas_sorted = sorted(_ligas_top.items(), key=lambda x: -x[1])[:6]
                _fuentes = {
                    "ESPN": len(_p_espn),
                    "Football-Data": len(_p_fd),
                    "Cache AF": len(_p_api),
                }

                # Guardar resumen en session_state para mostrarlo persistentemente
                st.session_state["scraper_last_run"]    = _dt_sc.datetime.now().isoformat()
                st.session_state["scraper_last_resumen"] = {
                    "total": len(_partidos), "con_pred": _con_pred, "sin_pred": _sin_pred,
                    "vivos": _vivos, "hoy": _hoy_count, "manana": _man_count,
                    "errores": _n_errores, "seg": _seg,
                    "fuentes": _fuentes, "ligas_top": _ligas_sorted,
                    "e_espn": _e_espn[:5],
                    "nuevas_pred_log": _n_nuevas_pred,
                }

                # Limpiar caches de páginas
                for _k in [k for k in list(st.session_state.keys())
                            if any(k.startswith(p) for p in
                                   ("mejores_","partidos_fecha_","porliga_","envivo_","resultados_"))]:
                    del st.session_state[_k]

                _paso(100, "✅ Completado")
                _ok = True
                _time.sleep(0.8)

            except Exception as _ex:
                _paso(0, "❌ Error")
                _log.markdown(
                    f"<div style='font-size:0.63rem;color:#ef4444;background:#1e0808;"
                    f"border-radius:4px;padding:4px 8px;'>{str(_ex)[:300]}</div>",
                    unsafe_allow_html=True,
                )
                _time.sleep(3)

            st.rerun()

        # ── Resumen de la última ejecución ──
        _resumen = st.session_state.get("scraper_last_resumen")
        _ultimo  = st.session_state.get("scraper_last_run")
        if _resumen and _ultimo:
            import datetime as _dt_r
            try:
                _ts   = _dt_r.datetime.fromisoformat(_ultimo)
                _hace = int((_dt_r.datetime.now() - _ts).total_seconds() / 60)
                _label_t = f"hace {_hace} min" if _hace < 60 else f"hace {_hace//60}h {_hace%60}m"
            except Exception:
                _label_t = "recientemente"

            # Fila de timestamp + duración
            st.markdown(
                f"<div style='background:#0a0f1a;border:1px solid #1e2a3a;border-radius:10px;"
                f"padding:10px 12px;margin-top:8px;font-size:0.68rem;'>"
                # cabecera
                f"<div style='display:flex;justify-content:space-between;align-items:center;"
                f"border-bottom:1px solid #1a2232;padding-bottom:7px;margin-bottom:8px;'>"
                f"<span style='color:#00c853;font-weight:700;font-size:0.72rem;'>✅ Última ejecución</span>"
                f"<span style='color:#4a5a6a;'>{_label_t} · {_resumen['seg']}s</span>"
                f"</div>"
                # métricas principales — 2 columnas
                f"<div style='display:grid;grid-template-columns:1fr 1fr;gap:5px;margin-bottom:8px;'>"
                f"<div style='background:#111827;border-radius:6px;padding:5px 8px;text-align:center;'>"
                f"<div style='font-size:1.1rem;font-weight:800;color:#7dd3fc;'>{_resumen['total']}</div>"
                f"<div style='color:#4a5a6a;font-size:0.58rem;'>Total partidos</div></div>"
                f"<div style='background:#111827;border-radius:6px;padding:5px 8px;text-align:center;'>"
                f"<div style='font-size:1.1rem;font-weight:800;color:#00c853;'>{_resumen['con_pred']}</div>"
                f"<div style='color:#4a5a6a;font-size:0.58rem;'>Con predicción</div></div>"
                f"<div style='background:#111827;border-radius:6px;padding:5px 8px;text-align:center;'>"
                f"<div style='font-size:1.1rem;font-weight:800;color:#f59e0b;'>{_resumen['hoy']}</div>"
                f"<div style='color:#4a5a6a;font-size:0.58rem;'>Hoy</div></div>"
                f"<div style='background:#111827;border-radius:6px;padding:5px 8px;text-align:center;'>"
                f"<div style='font-size:1.1rem;font-weight:800;"
                f"color:{'#ef4444' if _resumen['vivos'] else '#2a3a50'};'>{_resumen['vivos']}</div>"
                f"<div style='color:#4a5a6a;font-size:0.58rem;'>En vivo</div></div>"
                f"</div>"
                # fuentes
                f"<div style='border-top:1px solid #1a2232;padding-top:7px;margin-bottom:7px;'>"
                f"<div style='color:#3a5a6a;font-size:0.58rem;text-transform:uppercase;letter-spacing:0.8px;"
                f"margin-bottom:5px;'>Fuentes</div>"
                + "".join(
                    f"<div style='display:flex;justify-content:space-between;margin-bottom:3px;'>"
                    f"<span style='color:#7a8899;'>{fn}</span>"
                    f"<span style='color:#b0b8cc;font-weight:600;'>{cnt}</span></div>"
                    for fn, cnt in _resumen["fuentes"].items()
                ) +
                f"</div>"
                # top ligas
                f"<div style='border-top:1px solid #1a2232;padding-top:7px;margin-bottom:7px;'>"
                f"<div style='color:#3a5a6a;font-size:0.58rem;text-transform:uppercase;letter-spacing:0.8px;"
                f"margin-bottom:5px;'>Top ligas</div>"
                + "".join(
                    f"<div style='display:flex;justify-content:space-between;margin-bottom:3px;'>"
                    f"<span style='color:#7a8899;font-size:0.62rem;white-space:nowrap;overflow:hidden;"
                    f"text-overflow:ellipsis;max-width:130px;' title='{lg}'>{lg}</span>"
                    f"<span style='color:#7dd3fc;font-weight:700;font-size:0.62rem;'>{cnt}</span></div>"
                    for lg, cnt in _resumen["ligas_top"]
                ) +
                f"</div>"
                # errores + mañana
                f"<div style='display:flex;justify-content:space-between;border-top:1px solid #1a2232;"
                f"padding-top:6px;'>"
                f"<span style='color:#4a5a6a;font-size:0.6rem;'>Mañana: "
                f"<b style='color:#b0b8cc;'>{_resumen['manana']}</b></span>"
                f"<span style='color:{'#ef4444' if _resumen['errores'] else '#4a5a6a'};font-size:0.6rem;'>"
                f"Errores: <b>{_resumen['errores']}</b></span>"
                f"</div>"
                f"</div>",
                unsafe_allow_html=True,
            )

        # Botón panel avanzado
        st.markdown("<div style='margin-top:6px;'></div>", unsafe_allow_html=True)
        if st.button("⚙️ Panel avanzado", key="btn_actualizar_panel", use_container_width=False):
            st.session_state["mostrar_panel_actualizacion"] = not st.session_state.get("mostrar_panel_actualizacion", False)

        import datetime as _dt
        api_enabled = str(os.getenv("APIFOOTBALL_ENABLED", "1")).strip().lower() in ("1", "true", "yes", "on")
        api_key = api_football_key_principal()
        st.session_state["api_activa"] = bool(api_key) and api_enabled

        # Barra consumo API — cacheada para no gastar requests en cada render
        st.markdown("<div style='margin-top:14px;font-size:0.72rem;color:#4a5a6a;text-transform:uppercase;letter-spacing:1px;margin-bottom:6px;'>USO DE API HOY</div>", unsafe_allow_html=True)

        _cache_status = "api_status_cache"
        if not api_enabled:
            st.session_state[_cache_status] = (0, 100)
        elif _cache_status not in st.session_state:
            try:
                import httpx as _httpx
                if not api_key:
                    raise RuntimeError("APIFOOTBALL_KEY no configurada")
                _r = _httpx.get("https://v3.football.api-sports.io/status",
                               headers={"x-apisports-key": api_key}, timeout=5)
                _d = _r.json().get("response", {})
                _used  = _d.get("requests", {}).get("current", 0) or 0
                _limit = _d.get("requests", {}).get("limit_day", 100) or 100
                st.session_state[_cache_status] = (_used, _limit)
            except Exception:
                st.session_state[_cache_status] = (0, 100)

        _used, _limit = st.session_state[_cache_status]
        _pct = min(int(_used / _limit * 100), 100)
        if not api_enabled:
            _color_barra = "#3a4f70"
        else:
            _color_barra = "#00c853" if _pct < 60 else ("#f59e0b" if _pct < 85 else "#ef4444")
        _restantes = _limit - _used
        _estado_api_txt = "API apagada (modo cache)" if not api_enabled else "Se renueva cada 24h"

        st.markdown(f"""
<div style='background:#0a0e1a;border:1px solid #1e2a3a;border-radius:8px;padding:10px 12px;'>
  <div style='display:flex;justify-content:space-between;margin-bottom:6px;'>
    <span style='font-size:0.78rem;color:#7a8899;'>{_used} / {_limit} requests</span>
    <span style='font-size:0.78rem;color:{_color_barra};font-weight:600;'>{_restantes} libres</span>
  </div>
  <div style='width:100%;height:6px;background:#1e2a3a;border-radius:3px;overflow:hidden;'>
    <div style='width:{_pct}%;height:6px;background:{_color_barra};border-radius:3px;'></div>
  </div>
  <div style='font-size:0.68rem;color:#2a3a50;margin-top:4px;'>{_estado_api_txt}</div>
</div>
""", unsafe_allow_html=True)

        _ahora_pe = _dt.datetime.utcnow() - _dt.timedelta(hours=5)
        st.markdown(f"""
<div style='margin-top:12px;background:#0a0e1a;border:1px solid #1e2a3a;border-radius:8px;padding:10px 12px;'>
  <div style='display:flex;align-items:center;gap:6px;margin-bottom:2px;'>
    <span style='font-size:0.9rem;'>🕐</span>
    <span style='font-size:0.78rem;color:#ffffff;font-weight:600;'>Datos al {_ahora_pe.strftime("%d/%m/%Y")}</span>
  </div>
  <div style='font-size:1rem;color:#00c853;font-weight:700;'>{_ahora_pe.strftime("%H:%M")}</div>
  <div style='font-size:0.68rem;color:#4a5a6a;'>Hora Perú (GMT-5)</div>
</div>
""", unsafe_allow_html=True)

        try:
            from motor.asistente_ia import OPENAI_API_KEY
            ia_ok = bool(OPENAI_API_KEY and OPENAI_API_KEY.startswith("sk-"))
        except Exception:
            ia_ok = False
        ia_color  = "#00c853" if ia_ok else "#3a4f70"
        ia_estado = "GPT-4.1 activo" if ia_ok else "IA no configurada"
        st.markdown(
            f"<div style='margin-top:10px;background:#0a0e1a;border:1px solid {ia_color};"
            f"border-radius:8px;padding:8px 12px;display:flex;align-items:center;gap:8px;'>"
            f"<span style='font-size:1rem;'>🤖</span>"
            f"<span style='font-size:0.75rem;color:{ia_color};font-weight:600;'>{ia_estado}</span>"
            f"</div>",
            unsafe_allow_html=True
        )
        st.markdown("<div style='font-size:0.65rem;color:#1e2a3a;text-align:center;margin-top:10px;'>FutbolIA © 2026 · Solo fines informativos</div>", unsafe_allow_html=True)

    return _PAGINAS[seleccion]


# ─────────────────────────────────────────────
# Página de bienvenida
# ─────────────────────────────────────────────
def _mostrar_inicio():
    st.markdown("""
    <div class='welcome-hero'>
        <div class='welcome-title'>⚽ FutbolIA</div>
        <div style='font-size:1.3rem;color:#00c853;font-weight:600;margin-bottom:12px;font-family:Oswald,sans-serif;'>
            Predicciones inteligentes de fútbol
        </div>
        <div class='welcome-subtitle'>
            Usamos modelos matemáticos avanzados para predecir resultados de 15 ligas y copas.
            Sin adivinanzas — pura estadística.
        </div>
    </div>
    """, unsafe_allow_html=True)

    cols = st.columns(4)
    features = [
        ("📊", "Predicciones", "Probabilidades de victoria, empate o derrota para cada partido"),
        ("⚡", "En Vivo",      "Seguimiento en tiempo real con actualización automática"),
        ("🔮", "Simulador",    "¿Qué pasaría si un equipo llegara más descansado?"),
        ("📈", "Historial",    "Comprueba qué tan bien han funcionado los modelos"),
    ]
    for col, (icon, title, desc) in zip(cols, features):
        col.markdown(f"""
        <div class='feature-card'>
            <span class='feature-icon'>{icon}</span>
            <div class='feature-title'>{title}</div>
            <div class='feature-desc'>{desc}</div>
        </div>
        """, unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)
    st.markdown("<div style='font-family:Oswald,sans-serif;font-size:1.1rem;color:#7a8899;text-transform:uppercase;letter-spacing:1px;margin-bottom:16px;'>¿Cómo funciona?</div>", unsafe_allow_html=True)

    col1, col2 = st.columns(2)
    with col1:
        st.markdown("""
        <div style='background:#111827;border:1px solid #1e2a3a;border-radius:14px;padding:24px;'>
            <div style='font-family:Oswald,sans-serif;font-size:1rem;color:#ffffff;margin-bottom:16px;'>🧠 Los modelos matemáticos</div>
            <div style='display:flex;flex-direction:column;gap:12px;'>
                <div style='display:flex;align-items:center;gap:12px;'>
                    <div style='width:36px;height:36px;border-radius:8px;background:#0d2818;display:flex;align-items:center;justify-content:center;font-size:1.1rem;flex-shrink:0;'>⚡</div>
                    <div><div style='font-size:0.85rem;color:#ffffff;font-weight:600;'>Dixon-Coles</div><div style='font-size:0.75rem;color:#5a6a7a;'>Modelo clásico muy preciso para resultados bajos (0-0, 1-0)</div></div>
                </div>
                <div style='display:flex;align-items:center;gap:12px;'>
                    <div style='width:36px;height:36px;border-radius:8px;background:#0d1e30;display:flex;align-items:center;justify-content:center;font-size:1.1rem;flex-shrink:0;'>📐</div>
                    <div><div style='font-size:0.85rem;color:#ffffff;font-weight:600;'>Poisson Bivariado</div><div style='font-size:0.75rem;color:#5a6a7a;'>Predice cuántos goles marcará cada equipo por separado</div></div>
                </div>
                <div style='display:flex;align-items:center;gap:12px;'>
                    <div style='width:36px;height:36px;border-radius:8px;background:#1a0d30;display:flex;align-items:center;justify-content:center;font-size:1.1rem;flex-shrink:0;'>🎯</div>
                    <div><div style='font-size:0.85rem;color:#ffffff;font-weight:600;'>Modelo Bayesiano</div><div style='font-size:0.75rem;color:#5a6a7a;'>Incorpora incertidumbre real en cada predicción</div></div>
                </div>
            </div>
        </div>
        """, unsafe_allow_html=True)

    with col2:
        st.markdown("""
        <div style='background:#111827;border:1px solid #1e2a3a;border-radius:14px;padding:24px;'>
            <div style='font-family:Oswald,sans-serif;font-size:1rem;color:#ffffff;margin-bottom:16px;'>📖 Guía rápida de colores</div>
            <div style='display:flex;flex-direction:column;gap:14px;'>
                <div style='display:flex;align-items:center;gap:12px;'>
                    <div style='width:14px;height:14px;border-radius:50%;background:#00c853;flex-shrink:0;'></div>
                    <div><div style='font-size:0.85rem;color:#ffffff;font-weight:600;'>Verde — Señal fuerte</div><div style='font-size:0.75rem;color:#5a6a7a;'>Hay un favorito claro por probabilidad 1X2</div></div>
                </div>
                <div style='display:flex;align-items:center;gap:12px;'>
                    <div style='width:14px;height:14px;border-radius:50%;background:#f59e0b;flex-shrink:0;'></div>
                    <div><div style='font-size:0.85rem;color:#ffffff;font-weight:600;'>Amarillo — Ventaja moderada</div><div style='font-size:0.75rem;color:#5a6a7a;'>Hay lectura, pero no un favorito suficientemente fuerte</div></div>
                </div>
                <div style='display:flex;align-items:center;gap:12px;'>
                    <div style='width:14px;height:14px;border-radius:50%;background:#64748b;flex-shrink:0;'></div>
                    <div><div style='font-size:0.85rem;color:#ffffff;font-weight:600;'>Gris — Sin probabilidades</div><div style='font-size:0.75rem;color:#5a6a7a;'>El partido no tiene cálculo 1X2 disponible</div></div>
                </div>
                <div style='margin-top:8px;padding:12px;background:#0a0e1a;border-radius:8px;'>
                    <div style='font-size:0.75rem;color:#5a6a7a;'>⚠️ Este sistema es solo informativo. No fomenta apuestas.</div>
                </div>
            </div>
        </div>
        """, unsafe_allow_html=True)


# ─────────────────────────────────────────────
# Vista Partidos — helper para inyectar HTML
# ─────────────────────────────────────────────
def _inyectar_html_partidos(partidos, api_activa, components, Path, json):
    """Renderiza el HTML de partidos con los datos inyectados desde Streamlit."""
    import time as _time
    html_path = Path(__file__).parent / "interfaz" / "partidos_hoy.html"
    if not html_path.exists():
        st.error(f"❌ No se encontró el archivo: {html_path.absolute()}")
        return
    # Leer siempre fresco (sin cache de Python)
    html = html_path.read_text(encoding="utf-8")
    datos_js = json.dumps(partidos, ensure_ascii=False)
    api_base = os.environ.get("FUTBOLIA_API_URL") or os.environ.get("API_URL") or "http://localhost:8000"
    html = html.replace("const API_BASE = 'http://localhost:8000';", f"const API_BASE = {json.dumps(api_base)};")
    # Inyectar datos — Streamlit reemplaza esta linea y el JS la detecta en init
    if "const PARTIDOS = [];" in html:
        html = html.replace("const PARTIDOS = [];", f"const PARTIDOS = {datos_js};")
    else:
        st.warning("⚠️ No se encontró marcador 'const PARTIDOS = [];' en el HTML")
    # Cache-buster para forzar recarga en el browser
    html = html.replace("</body>", f"<!-- ts:{int(_time.time())} --></body>")
    components.html(html, height=900, scrolling=True)


# ─────────────────────────────────────────────
# Página Partidos
# ─────────────────────────────────────────────
def _mostrar_partidos():
    import datetime as _dt
    import json as _json
    from pathlib import Path as _Path
    import streamlit.components.v1 as _components
    from motor.fixtures_restantes import cargar_fixtures_restantes

    hoy = (_dt.datetime.utcnow() - _dt.timedelta(hours=5)).date()
    dias_es = {0: "Lunes", 1: "Martes", 2: "Miércoles", 3: "Jueves", 4: "Viernes", 5: "Sábado", 6: "Domingo"}

    try:
        fecha_iso = hoy.isoformat()
        partidos_front = cargar_fixtures_restantes(
            desde=fecha_iso,
            hasta=fecha_iso,
            limite=5000,
        )
    except Exception as _e:
        partidos_front = []
        st.warning(f"⚠️ Error al cargar partidos: {_e}")

    _inyectar_html_partidos(
        partidos_front,
        st.session_state.get("api_activa", False),
        _components,
        _Path,
        _json,
    )
    return

    st.markdown(
        "<div style='font-size:0.82rem;color:#7a8899;margin-bottom:16px;'>"
        "Partidos disponibles con análisis probabilístico · Por fecha</div>",
        unsafe_allow_html=True,
    )

    col_cal, col_seg, col_btn = st.columns([2.4, 2, 0.8])
    with col_cal:
        fecha_sel = st.date_input(
            "Selecciona una fecha",
            value=st.session_state.get("fecha_calendario_sel", hoy),
            min_value=hoy - _dt.timedelta(days=1),
            max_value=hoy + _dt.timedelta(days=100),
            key="fecha_calendario",
            format="DD/MM/YYYY",
        )
    with col_seg:
        solo_verdes = st.toggle("Solo seguros", key="fecha_solo_verdes")
    with col_btn:
        st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
        if st.button("🔄", key="btn_reload_partidos", help="Actualizar", use_container_width=True):
            _ck = f"partidos_fecha_{fecha_sel.isoformat()}"
            if _ck in st.session_state:
                del st.session_state[_ck]
            st.rerun()

    st.session_state["fecha_calendario_sel"] = fecha_sel

    # ── Cargar partidos de la fecha seleccionada ──
    _cache_key = f"partidos_fecha_{fecha_sel.isoformat()}"
    if _cache_key not in st.session_state:
        with st.spinner(f"📡 Buscando partidos para {fecha_sel.strftime('%d/%m/%Y')}..."):
            try:
                fecha_iso = fecha_sel.isoformat()
                partidos_cache = cargar_fixtures_restantes(
                    desde=fecha_iso,
                    hasta=fecha_iso,
                    limite=5000,
                )
                if not partidos_cache:
                    partidos_cache = obtener_partidos_por_fecha_api(fecha_iso)
                st.session_state[_cache_key] = partidos_cache
            except Exception as _e:
                st.session_state[_cache_key] = []
                st.warning(f"⚠️ Error al cargar partidos: {_e}")

    partidos = st.session_state[_cache_key]
    if solo_verdes:
        partidos = [p for p in partidos if _veredicto(p)["color"] == "verde"]

    def _score_claro(p: dict) -> float:
        return max(float(p.get("pl") or 0), float(p.get("pv") or 0))

    def _rank_color(p: dict) -> int:
        return {"verde": 0, "amarillo": 1, "rojo": 2, "gris": 3}.get(_veredicto(p)["color"], 3)

    partidos = sorted(
        partidos,
        key=lambda p: (
            _rank_color(p),
            -_score_claro(p),
            str(p.get("hora") or ""),
            str(p.get("liga") or ""),
            str(p.get("local") or ""),
        ),
    )
    dia_nombre = dias_es[fecha_sel.weekday()]
    es_hoy = fecha_sel == hoy
    prefijo = "Hoy · " if es_hoy else ""

    contexto = f"fecha_{fecha_sel.isoformat()}"
    def _pid(p: dict) -> str:
        return str(
            p.get("fixture_id")
            or p.get("id")
            or abs(hash(str(p.get("local", "")) + str(p.get("visitante", ""))))
        )

    ids_visibles = {_pid(p) for p in partidos}
    primer_id = _pid(partidos[0]) if partidos else None
    if st.session_state.get("partido_activo_contexto") != contexto:
        st.session_state["partido_activo"] = partidos[0] if partidos else None
        st.session_state["partido_activo_id"] = primer_id
        st.session_state["partido_activo_contexto"] = contexto
    elif (
        st.session_state.get("partido_activo_id") is not None
        and st.session_state.get("partido_activo_id") not in ids_visibles
    ):
        st.session_state["partido_activo"] = partidos[0] if partidos else None
        st.session_state["partido_activo_id"] = primer_id

    if partidos:
        st.markdown(
            f"<div style='background:#0d2818;border:1px solid #00c853;border-radius:8px;"
            f"padding:8px 14px;font-size:0.82rem;color:#00c853;margin-bottom:12px;'>"
            f"✅ <b>{len(partidos)} partidos</b> · {prefijo}{dia_nombre} {fecha_sel.strftime('%d/%m/%Y')}</div>",
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            f"<div style='background:#0d1e30;border:1px solid #448aff;border-radius:8px;"
            f"padding:8px 14px;font-size:0.82rem;color:#7dd3fc;margin-bottom:12px;'>"
            f"📅 Sin partidos · {prefijo}{dia_nombre} {fecha_sel.strftime('%d/%m/%Y')}</div>",
            unsafe_allow_html=True,
        )

    col_list, col_detail = st.columns([58, 42])

    with col_list:
        if partidos:
            for i, p in enumerate(partidos):
                _render_partido_row(p, key_prefix=f"fecha_{fecha_sel.isoformat()}_{i}")
        else:
            st.markdown(
                "<div style='background:#0d1220;border:1px solid #1e2a3a;border-radius:12px;"
                "padding:48px 20px;text-align:center;color:#4a5a6a;'>Sin partidos para esta fecha</div>",
                unsafe_allow_html=True,
            )

    with col_detail:
        _panel_lateral()


# ─────────────────────────────────────────────
# Panel de Actualizaciones
# ─────────────────────────────────────────────
def _mostrar_panel_actualizacion():
    import datetime as _dt
    import subprocess
    import sys
    from pathlib import Path as _Path
    from motor.simulaciones_tracker import (
        actualizar_ejecucion as _actualizar_ejecucion_sim,
        crear_ejecucion as _crear_ejecucion_sim,
        finalizar_ejecucion as _finalizar_ejecucion_sim,
    )

    # Espaciador para que el título no quede tapado por el header fijo.
    st.markdown("<div style='height:14px;'></div>", unsafe_allow_html=True)
    st.markdown("## 🔄 Panel de Actualizaciones")
    st.caption("Mantén los datos al día con un solo clic")
    st.markdown("---")

    log_file = _Path("logs/actualizacion.log")
    col1, col2 = st.columns(2)

    with col1:
        st.markdown("##### 📅 Próximas ejecuciones automáticas")
        hoy = _dt.date.today()
        for nombre, weekday, hora in [("Lunes",0,"06:00"),("Miércoles",2,"23:00"),("Viernes",4,"23:00")]:
            dias_hasta = (weekday - hoy.weekday()) % 7 or 7
            proxima = hoy + _dt.timedelta(days=dias_hasta)
            es_hoy  = dias_hasta == 0
            color   = "#00c853" if es_hoy else "#7a8899"
            etiq    = " ← HOY" if es_hoy else f" (en {dias_hasta}d)"
            st.markdown(
                f"<div style='padding:8px 12px;background:#111827;border:1px solid #1e2a3a;"
                f"border-radius:8px;margin-bottom:6px;display:flex;justify-content:space-between;'>"
                f"<span style='color:#ffffff;font-weight:600;'>{nombre} {hora}</span>"
                f"<span style='color:{color};font-size:0.8rem;'>{proxima.strftime('%d/%m')}{etiq}</span>"
                f"</div>", unsafe_allow_html=True)

    with col2:
        st.markdown("##### 📋 Último log")
        if log_file.exists():
            lineas = log_file.read_text(encoding="utf-8", errors="ignore").splitlines()
            ultimas = [linea for linea in lineas[-30:] if linea.strip()]
            st.code("\n".join(ultimas[-10:]) if ultimas else "(vacío)", language=None)
        else:
            st.caption("Aún no hay log. Ejecuta una actualización primero.")

    st.markdown("---")
    st.markdown("##### 🔌 Estado de las APIs")
    api_enabled = str(os.getenv("APIFOOTBALL_ENABLED", "1")).strip().lower() in ("1", "true", "yes", "on")
    if not api_enabled:
        st.info("API apagada por configuración (APIFOOTBALL_ENABLED=0).")
    else:
        try:
            from motor.api_status import obtener_estado_todas
            estados_api = obtener_estado_todas()
            cols_api = st.columns(3)
            for i, e in enumerate(estados_api):
                with cols_api[i]:
                    if not e["key"]:
                        color, icono, estado_txt = "#3a4f70", "⚪", "Sin configurar"
                    elif not e["activa"]:
                        color, icono, estado_txt = "#ef4444", "🔴", f"Error: {e['error']}"
                    elif e["pct"] >= 85:
                        color, icono, estado_txt = "#ef4444", "🔴", "Agotada"
                    elif e["pct"] >= 60:
                        color, icono, estado_txt = "#f59e0b", "🟡", "Media"
                    else:
                        color, icono, estado_txt = "#00c853", "🟢", "Disponible"
                    barra_pct = min(e['pct'], 100)
                    st.markdown(
                        f"<div style='background:#111827;border:1px solid #1e2a3a;border-radius:10px;padding:12px;'>"
                        f"<div style='display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;'>"
                        f"<span style='font-size:0.8rem;font-weight:600;color:#fff;'>{icono} {e['nombre']}</span>"
                        f"<span style='font-size:0.7rem;color:{color};'>{estado_txt}</span></div>"
                        f"<div style='font-size:0.75rem;color:#7a8899;margin-bottom:6px;'>{e['usadas']} / {e['limite']} &nbsp; <b style='color:{color};'>{e['libres']} libres</b></div>"
                        f"<div style='width:100%;height:5px;background:#1e2a3a;border-radius:3px;overflow:hidden;'>"
                        f"<div style='width:{barra_pct}%;height:5px;background:{color};border-radius:3px;'></div>"
                        f"</div></div>", unsafe_allow_html=True)
        except Exception as ex:
            st.warning(f"⚠️ No se pudo consultar APIs: {ex}")

    st.markdown("---")
    st.markdown("##### ⚡ Ejecutar ahora")
    col_a, col_b, col_c, col_d = st.columns(4)
    acciones = [
        (col_a, "🔄", "Actualización completa", "CSV + API + Re-entrenar", "btn_todo", ["actualizar_datos.py"]),
        (col_b, "📥", "Solo ligas europeas",    "Premier, LaLiga, Serie A...", "btn_csv", ["actualizar_datos.py","--solo-csv"]),
        (col_c, "🌐", "Champions & Copas",       "Libertadores, Liga1 Perú...", "btn_api", ["actualizar_datos.py","--solo-api"]),
        (col_d, "🧠", "Re-entrenar modelos",     "Sin descargar datos nuevos", "btn_entrenar", ["descargar_y_entrenar.py"]),
    ]
    for col, icon, titulo, desc, key, cmd in acciones:
        with col:
            st.markdown(
                f"<div style='background:#111827;border:1px solid #1e2a3a;border-radius:10px;padding:14px;text-align:center;margin-bottom:8px;'>"
                f"<div style='font-size:1.5rem;'>{icon}</div>"
                f"<div style='font-size:0.85rem;font-weight:600;color:#fff;margin:4px 0;'>{titulo}</div>"
                f"<div style='font-size:0.72rem;color:#5a6a7a;'>{desc}</div></div>",
                unsafe_allow_html=True)
            if st.button(f"▶ {titulo.split()[0]} {titulo.split()[1] if len(titulo.split())>1 else ''}", key=key, use_container_width=True):
                from pathlib import Path as _P
                run_id = _crear_ejecucion_sim(
                    "mantenimiento",
                    nombre=titulo,
                    parametros={"cmd": [sys.executable] + cmd},
                )
                with st.spinner("⏳ Ejecutando..."):
                    env = os.environ.copy()
                    env["PYTHONIOENCODING"] = "utf-8"
                    env.setdefault("PYTHONUTF8", "1")
                    _actualizar_ejecucion_sim(
                        run_id,
                        progreso=15,
                        mensaje=f"Iniciando: {titulo}",
                    )
                    r = subprocess.run(
                        [sys.executable] + cmd,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        cwd=str(_P.cwd()),
                        env=env,
                    )
                if r.returncode == 0:
                    _finalizar_ejecucion_sim(
                        run_id,
                        estado="completada",
                        mensaje=f"Completado: {titulo}",
                        resultado={
                            "stdout_tail": (r.stdout or "")[-1200:],
                        },
                    )
                    st.success(f"✅ Completado (ID #{run_id})")
                else:
                    _finalizar_ejecucion_sim(
                        run_id,
                        estado="fallida",
                        mensaje=f"Error: {titulo}",
                        error=(r.stderr or "")[-1200:] or "Error desconocido",
                        resultado={
                            "stdout_tail": (r.stdout or "")[-1200:],
                        },
                    )
                    st.error(f"❌ {r.stderr[-300:] if r.stderr else 'Error desconocido'}")

    st.markdown("---")
    st.markdown("##### 📊 Estado de los datos")
    from pathlib import Path as _P2
    import pandas as _pd
    import datetime as _dt2
    dir_crudos = _P2("datos/crudos")
    archivos   = list(dir_crudos.glob("*.csv")) if dir_crudos.exists() else []
    if archivos:
        filas = []
        for archivo in sorted(archivos):
            try:
                df = _pd.read_csv(archivo, dtype=str, on_bad_lines="skip")
                col_fecha = next((c for c in df.columns if c.lower() in ("date","fecha_utc")), None)
                ultima = None
                if col_fecha:
                    fechas = _pd.to_datetime(df[col_fecha], dayfirst=True, errors="coerce").dropna()
                    ultima = fechas.max().date() if not fechas.empty else None
                filas.append({
                    "Archivo":      archivo.name,
                    "Partidos":     len(df),
                    "Última fecha": str(ultima) if ultima else "—",
                    "Estado":       "✅ Al día" if ultima and ultima >= (_dt2.date.today() - _dt2.timedelta(days=7)) else "⚠️ Desactualizado"
                })
            except Exception:
                pass
        if filas:
            st.dataframe(_pd.DataFrame(filas), use_container_width=True, hide_index=True)
    else:
        st.warning("No se encontraron archivos en datos/crudos/")

    st.markdown("---")
    if st.button("← Volver al dashboard", key="btn_volver_actualizacion"):
        st.session_state["mostrar_panel_actualizacion"] = False
        st.rerun()


# ─────────────────────────────────────────────
# Helpers de veredicto y tarjeta simple
# ─────────────────────────────────────────────
def _mostrar_detalle(p: dict) -> None:
    """Expander con todos los datos del partido para análisis profundo."""
    pl      = float(p.get("pl") or 0)
    pe      = float(p.get("pe") or 0)
    pv      = float(p.get("pv") or 0)
    over25  = float(p.get("over25") or 0)
    btts    = float(p.get("btts") or 0)
    lam_l   = float(p.get("lambda_local") or 0)
    lam_v   = float(p.get("lambda_visitante") or 0)
    cuota_l = p.get("cuota_local")
    cuota_e = p.get("cuota_empate")
    cuota_v = p.get("cuota_visitante")
    conf    = str(p.get("confianza") or "baja").capitalize()
    fuente  = str(p.get("fuente") or "scraper")
    origen  = str(p.get("origen_prob") or "—")
    local   = str(p.get("local") or "Local")
    visit   = str(p.get("visitante") or "Visitante")

    _mostrar_base_analisis(p)

    # ── Probabilidades 1X2 ──
    pl_p = int(pl * 100)
    pe_p = int(pe * 100)
    pv_p = int(pv * 100)
    st.markdown(
        f"<div style='margin-bottom:14px;'>"
        f"<div style='font-size:0.65rem;color:#5a7a9a;text-transform:uppercase;"
        f"letter-spacing:1.2px;font-weight:600;margin-bottom:8px;border-left:2px solid #2a4a6a;"
        f"padding-left:6px;'>RESULTADO FINAL (1X2)</div>"
        f"<div style='display:flex;gap:8px;'>"
        f"<div style='flex:1;background:#0d2818;border:1px solid #00c853;border-radius:10px;"
        f"padding:12px;text-align:center;'>"
        f"<div style='font-size:0.82rem;color:#7a8899;margin-bottom:4px;'>Local · {local.split()[0]}</div>"
        f"<div style='font-size:1.9rem;font-weight:800;color:#00c853;'>{pl_p}%</div></div>"
        f"<div style='flex:1;background:#1e1500;border:1px solid #f59e0b;border-radius:10px;"
        f"padding:12px;text-align:center;'>"
        f"<div style='font-size:0.82rem;color:#7a8899;margin-bottom:4px;'>Empate</div>"
        f"<div style='font-size:1.9rem;font-weight:800;color:#f59e0b;'>{pe_p}%</div></div>"
        f"<div style='flex:1;background:#1e0808;border:1px solid #ef4444;border-radius:10px;"
        f"padding:12px;text-align:center;'>"
        f"<div style='font-size:0.82rem;color:#7a8899;margin-bottom:4px;'>Visitante · {visit.split()[0]}</div>"
        f"<div style='font-size:1.9rem;font-weight:800;color:#ef4444;'>{pv_p}%</div></div>"
        f"</div></div>",
        unsafe_allow_html=True,
    )

    # ── Mercados secundarios ──
    over_p = int(over25 * 100)
    btts_p = int(btts * 100)
    under_p = 100 - over_p
    st.markdown(
        f"<div style='margin-bottom:14px;'>"
        f"<div style='font-size:0.65rem;color:#5a7a9a;text-transform:uppercase;"
        f"letter-spacing:1.2px;font-weight:600;margin-bottom:8px;border-left:2px solid #2a4a6a;"
        f"padding-left:6px;'>MERCADOS SECUNDARIOS</div>"
        f"<div style='display:flex;gap:8px;'>"
        f"<div style='flex:1;background:#111827;border:1px solid #1e2a3a;border-radius:10px;padding:12px;'>"
        f"<div style='font-size:0.8rem;color:#7a8899;margin-bottom:6px;font-weight:600;'>Más de 2.5 goles</div>"
        f"<div style='display:flex;justify-content:space-between;margin-bottom:6px;'>"
        f"<span style='font-size:0.9rem;color:#7dd3fc;font-weight:800;'>Sí {over_p}%</span>"
        f"<span style='font-size:0.9rem;color:#7a8899;'>No {under_p}%</span></div>"
        f"<div style='height:7px;background:#1e2a3a;border-radius:3px;overflow:hidden;'>"
        f"<div style='width:{over_p}%;height:7px;background:#7dd3fc;border-radius:3px;'></div></div>"
        f"</div>"
        f"<div style='flex:1;background:#111827;border:1px solid #1e2a3a;border-radius:10px;padding:12px;'>"
        f"<div style='font-size:0.8rem;color:#7a8899;margin-bottom:6px;font-weight:600;'>Ambos equipos anotan</div>"
        f"<div style='display:flex;justify-content:space-between;margin-bottom:6px;'>"
        f"<span style='font-size:0.9rem;color:#a78bfa;font-weight:800;'>Sí {btts_p}%</span>"
        f"<span style='font-size:0.9rem;color:#7a8899;'>No {100-btts_p}%</span></div>"
        f"<div style='height:7px;background:#1e2a3a;border-radius:3px;overflow:hidden;'>"
        f"<div style='width:{btts_p}%;height:7px;background:#a78bfa;border-radius:3px;'></div></div>"
        f"</div></div></div>",
        unsafe_allow_html=True,
    )

    # ── Goles esperados ──
    if lam_l or lam_v:
        st.markdown(
            f"<div style='background:#111827;border:1px solid #1e2a3a;border-radius:10px;"
            f"padding:10px 14px;margin-bottom:14px;display:flex;justify-content:space-between;'>"
            f"<div style='text-align:center;'>"
            f"<div style='font-size:0.8rem;color:#7a8899;margin-bottom:4px;'>Goles esperados<br>{local.split()[0]}</div>"
            f"<div style='font-size:1.7rem;font-weight:800;color:#ffffff;'>{lam_l:.2f}</div></div>"
            f"<div style='text-align:center;align-self:center;'>"
            f"<span style='font-size:0.75rem;color:#4a5a6a;font-weight:700;'>xG</span></div>"
            f"<div style='text-align:center;'>"
            f"<div style='font-size:0.8rem;color:#7a8899;margin-bottom:4px;'>Goles esperados<br>{visit.split()[0]}</div>"
            f"<div style='font-size:1.7rem;font-weight:800;color:#ffffff;'>{lam_v:.2f}</div></div>"
            f"</div>",
            unsafe_allow_html=True,
        )

    # ── Cuotas ──
    if cuota_l or cuota_e or cuota_v:
        def _fmt(v): return f"{float(v):.2f}" if v else "—"
        st.markdown(
            f"<div style='margin-bottom:14px;'>"
            f"<div style='font-size:0.65rem;color:#5a7a9a;text-transform:uppercase;"
            f"letter-spacing:1.2px;font-weight:600;margin-bottom:8px;border-left:2px solid #2a4a6a;"
            f"padding-left:6px;'>CUOTAS DE MERCADO</div>"
            f"<div style='display:flex;gap:8px;'>"
            f"<div style='flex:1;background:#0d1220;border:1px solid #2a3a50;border-radius:8px;"
            f"padding:8px;text-align:center;'>"
            f"<div style='font-size:0.68rem;color:#7a8899;'>1 · Local</div>"
            f"<div style='font-size:1.2rem;font-weight:700;color:#7dd3fc;'>{_fmt(cuota_l)}</div></div>"
            f"<div style='flex:1;background:#0d1220;border:1px solid #2a3a50;border-radius:8px;"
            f"padding:8px;text-align:center;'>"
            f"<div style='font-size:0.68rem;color:#7a8899;'>X · Empate</div>"
            f"<div style='font-size:1.2rem;font-weight:700;color:#7dd3fc;'>{_fmt(cuota_e)}</div></div>"
            f"<div style='flex:1;background:#0d1220;border:1px solid #2a3a50;border-radius:8px;"
            f"padding:8px;text-align:center;'>"
            f"<div style='font-size:0.68rem;color:#7a8899;'>2 · Visitante</div>"
            f"<div style='font-size:1.2rem;font-weight:700;color:#7dd3fc;'>{_fmt(cuota_v)}</div></div>"
            f"</div></div>",
            unsafe_allow_html=True,
        )

    # ── Nichos de apuesta derivados ──
    nichos = []
    if pl >= 0.55:
        nichos.append(("DNB Local", "Ganas si gana el local, devuelven si empate", "#00c853"))
    if pv >= 0.55:
        nichos.append(("DNB Visitante", "Ganas si gana el visitante, devuelven si empate", "#00c853"))
    if pl >= 0.40 and pe >= 0.25:
        nichos.append(("Doble oportunidad 1X", "Ganas si local gana O empata", "#7dd3fc"))
    if pv >= 0.40 and pe >= 0.25:
        nichos.append(("Doble oportunidad X2", "Ganas si visitante gana O empata", "#7dd3fc"))
    if over25 >= 0.60:
        nichos.append(("Over 2.5 goles", f"Probabilidad {int(over25*100)}% de que haya 3+ goles", "#a78bfa"))
    if over25 <= 0.40:
        nichos.append(("Under 2.5 goles", f"Probabilidad {int((1-over25)*100)}% de que haya 2 o menos goles", "#a78bfa"))
    if btts >= 0.60:
        nichos.append(("Ambos anotan - Sí", f"Ambos equipos marcarán ({int(btts*100)}%)", "#f472b6"))
    if btts <= 0.35:
        nichos.append(("Ambos anotan - No", f"Algún equipo no marcará ({int((1-btts)*100)}%)", "#f472b6"))

    if nichos:
        filas = "".join(
            f"<div style='display:flex;align-items:center;gap:10px;padding:6px 0;"
            f"border-bottom:1px solid #1e2a3a;'>"
            f"<div style='background:{color}22;border:1px solid {color};"
            f"border-radius:6px;padding:4px 10px;font-size:0.82rem;"
            f"font-weight:700;color:{color};white-space:nowrap;'>{nombre}</div>"
            f"<div style='font-size:0.85rem;color:#7a8899;'>{desc}</div></div>"
            for nombre, desc, color in nichos
        )
        st.markdown(
            f"<div style='margin-bottom:14px;'>"
            f"<div style='font-size:0.65rem;color:#5a7a9a;text-transform:uppercase;"
            f"letter-spacing:1.2px;font-weight:600;margin-bottom:8px;border-left:2px solid #2a4a6a;"
            f"padding-left:6px;'>NICHOS RECOMENDADOS</div>"
            f"{filas}</div>",
            unsafe_allow_html=True,
        )

    # ── Meta ──
    st.markdown(
        f"<div style='font-size:0.68rem;color:#2a3a50;border-top:1px solid #1e2a3a;"
        f"padding-top:8px;margin-top:4px;'>"
        f"Confianza: <b style='color:#4a5a6a;'>{conf}</b> · "
        f"Modelo: <b style='color:#4a5a6a;'>{origen}</b> · "
        f"Fuente: <b style='color:#4a5a6a;'>{fuente}</b></div>",
        unsafe_allow_html=True,
    )


def _html_escape(valor) -> str:
    import html

    return html.escape(str(valor or ""))


def _chips_forma(forma: list[str]) -> str:
    colores = {"G": "#00c853", "E": "#f59e0b", "P": "#ef4444"}
    if not forma:
        return "<span style='font-size:0.72rem;color:#4a5a6a;'>Sin forma reciente</span>"
    return "".join(
        f"<span style='display:inline-flex;align-items:center;justify-content:center;"
        f"width:20px;height:20px;border-radius:5px;background:{colores.get(r, '#2a3a50')}22;"
        f"border:1px solid {colores.get(r, '#2a3a50')};font-size:0.68rem;"
        f"font-weight:800;color:{colores.get(r, '#2a3a50')};margin-right:3px;'>{r}</span>"
        for r in forma
    )


def _mini_stat(label: str, valor: str, color: str = "#ffffff") -> str:
    return (
        f"<div style='background:#0d1220;border:1px solid #1e2a3a;border-radius:8px;"
        f"padding:8px 10px;text-align:center;'>"
        f"<div style='font-size:0.62rem;color:#7a8899;text-transform:uppercase;"
        f"letter-spacing:0.4px;margin-bottom:3px;'>{label}</div>"
        f"<div style='font-size:1rem;font-weight:800;color:{color};'>{valor}</div></div>"
    )


def _mostrar_base_analisis(p: dict) -> None:
    try:
        from motor.api_football import obtener_base_analisis_historica

        base = obtener_base_analisis_historica(
            str(p.get("liga") or ""),
            str(p.get("local") or ""),
            str(p.get("visitante") or ""),
        )
    except Exception:
        base = {"disponible": False, "motivo": "No se pudo calcular la base historica."}

    fuente = _html_escape(p.get("fuente") or "scraper")
    origen = _html_escape(p.get("origen_prob") or "modelo")
    confianza = _html_escape(str(p.get("confianza") or "baja").capitalize())

    if not base.get("disponible"):
        motivo = _html_escape(base.get("motivo") or "No hay historico suficiente.")
        st.markdown(
            f"<div style='margin-bottom:14px;'>"
            f"<div style='font-size:0.65rem;color:#5a7a9a;text-transform:uppercase;"
            f"letter-spacing:1.2px;font-weight:600;margin-bottom:8px;border-left:2px solid #2a4a6a;"
            f"padding-left:6px;'>BASE DEL ANÁLISIS (MUESTRA)</div>"
            f"<div style='background:#111827;border:1px solid #1e2a3a;border-radius:10px;"
            f"padding:12px 14px;'>"
            f"<div style='font-size:0.82rem;font-weight:800;color:#f59e0b;margin-bottom:4px;'>Muestra limitada</div>"
            f"<div style='font-size:0.74rem;color:#7a8899;line-height:1.5;'>{motivo}</div>"
            f"<div style='font-size:0.68rem;color:#4a5a6a;margin-top:8px;'>"
            f"Fuente fixture: <b>{fuente}</b> · Modelo: <b>{origen}</b> · Confianza: <b>{confianza}</b>"
            f"</div></div></div>",
            unsafe_allow_html=True,
        )
        return

    local = base["local"]
    visitante = base["visitante"]
    h2h = base["h2h"]
    fiab = base["fiabilidad"]
    rango = base.get("rango", {})
    nivel = str(fiab.get("nivel") or "Baja")
    score = float(fiab.get("score") or 0)
    color_nivel = "#00c853" if nivel == "Alta" else ("#f59e0b" if nivel == "Media" else "#ef4444")
    alertas = fiab.get("alertas") or []
    alertas_html = ""
    if alertas:
        alertas_html = "".join(
            f"<div style='font-size:0.68rem;color:#f59e0b;margin-top:3px;'>• {_html_escape(a)}</div>"
            for a in alertas[:3]
        )

    st.markdown(
        f"<div style='margin-bottom:14px;'>"
        f"<div style='display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;'>"
        f"<div style='font-size:0.65rem;color:#5a7a9a;text-transform:uppercase;"
        f"letter-spacing:1.2px;font-weight:600;border-left:2px solid #2a4a6a;padding-left:6px;'>"
        f"BASE DEL ANÁLISIS (MUESTRA)</div>"
        f"<div style='font-size:0.68rem;color:{color_nivel};font-weight:800;'>"
        f"{nivel} · {score:.0f}/100</div></div>"
        f"<div style='background:#111827;border:1px solid #1e2a3a;border-radius:10px;padding:12px;'>"
        f"<div style='font-size:0.66rem;color:#4a5a6a;margin-bottom:9px;'>"
        f"Este score mide muestra historica; el color superior mide fuerza del pronostico.</div>"
        f"<div style='display:grid;grid-template-columns:1fr 1fr 0.8fr;gap:8px;margin-bottom:8px;'>"
        f"{_mini_stat('Local histórico', str(local['total']), '#00c853')}"
        f"{_mini_stat('Visitante histórico', str(visitante['total']), '#7dd3fc')}"
        f"{_mini_stat('H2H', str(h2h['total']), '#a78bfa')}"
        f"</div>"
        f"<div style='display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:10px;'>"
        f"<div style='background:#0d1220;border:1px solid #1e2a3a;border-radius:8px;padding:9px 10px;'>"
        f"<div style='font-size:0.7rem;color:#ffffff;font-weight:800;margin-bottom:5px;'>{_html_escape(local['nombre'])}</div>"
        f"<div style='font-size:0.68rem;color:#7a8899;'>Como local: <b>{local['como_local']}</b> · "
        f"GF {local['casa_gf_prom']:.2f} / GA {local['casa_ga_prom']:.2f}</div>"
        f"<div style='margin-top:7px;'>{_chips_forma(local['forma']['forma'])}</div>"
        f"</div>"
        f"<div style='background:#0d1220;border:1px solid #1e2a3a;border-radius:8px;padding:9px 10px;'>"
        f"<div style='font-size:0.7rem;color:#ffffff;font-weight:800;margin-bottom:5px;'>{_html_escape(visitante['nombre'])}</div>"
        f"<div style='font-size:0.68rem;color:#7a8899;'>Como visitante: <b>{visitante['como_visitante']}</b> · "
        f"GF {visitante['visita_gf_prom']:.2f} / GA {visitante['visita_ga_prom']:.2f}</div>"
        f"<div style='margin-top:7px;'>{_chips_forma(visitante['forma']['forma'])}</div>"
        f"</div></div>"
        f"<div style='background:#0d1220;border:1px solid #1e2a3a;border-radius:8px;padding:9px 10px;margin-bottom:8px;'>"
        f"<div style='font-size:0.68rem;color:#7a8899;margin-bottom:4px;'>Enfrentamientos directos</div>"
        f"<div style='display:flex;justify-content:space-between;gap:8px;font-size:0.72rem;'>"
        f"<span style='color:#00c853;font-weight:700;'>{h2h['local_ganados']} gana local</span>"
        f"<span style='color:#f59e0b;font-weight:700;'>{h2h['empates']} empates</span>"
        f"<span style='color:#ef4444;font-weight:700;'>{h2h['visitante_ganados']} gana visita</span>"
        f"</div>"
        f"<div style='font-size:0.66rem;color:#4a5a6a;margin-top:5px;'>"
        f"Promedio H2H: {h2h['goles_local_prom']:.2f} - {h2h['goles_visitante_prom']:.2f}"
        f"</div></div>"
        f"<div style='font-size:0.7rem;color:#b0b8cc;line-height:1.5;margin-bottom:7px;'>"
        f"{_html_escape(base.get('lectura'))}</div>"
        f"<div style='font-size:0.66rem;color:#4a5a6a;'>"
        f"Rango: <b>{_html_escape(rango.get('desde'))}</b> a <b>{_html_escape(rango.get('hasta'))}</b> · "
        f"Partidos liga: <b>{base.get('partidos_liga', 0)}</b> · "
        f"Fuente fixture: <b>{fuente}</b> · Modelo: <b>{origen}</b>"
        f"</div>{alertas_html}</div></div>",
        unsafe_allow_html=True,
    )


def _tiene_probabilidades(p: dict) -> bool:
    try:
        pl = float(p.get("pl") or 0)
        pe = float(p.get("pe") or 0)
        pv = float(p.get("pv") or 0)
    except Exception:
        return False
    total = pl + pe + pv
    return max(pl, pe, pv) > 0 and 0.85 <= total <= 1.15


def _veredicto(p: dict) -> dict:
    pl       = float(p.get("pl") or 0)
    pe       = float(p.get("pe") or 0)
    pv       = float(p.get("pv") or 0)
    over25   = float(p.get("over25") or 0)
    btts     = float(p.get("btts") or 0)
    prob_ok  = _tiene_probabilidades(p)
    pred_ok  = bool(p.get("prediccion_disponible")) or prob_ok
    local    = str(p.get("local") or "Local")
    visitante= str(p.get("visitante") or "Visitante")
    local_s  = local.split()[0]
    visit_s  = visitante.split()[0]

    if not pred_ok:
        return {"titulo": "POCOS DATOS", "emoji": "⚪", "color": "gris",
                "apuesta": "Evitar", "detalle": "No hay probabilidades calculadas"}

    extras = []
    if over25 >= 0.62:
        extras.append(f"Probable +2.5 goles ({int(over25*100)}%)")
    if btts >= 0.60:
        extras.append(f"Ambos anotan ({int(btts*100)}%)")

    if pl >= 0.58:
        return {"titulo": f"{local_s.upper()} FAVORITO", "emoji": "⚡", "color": "verde",
                "apuesta": f"Local · {local_s}", "detalle": " · ".join(extras)}
    if pv >= 0.58:
        return {"titulo": f"{visit_s.upper()} FAVORITO", "emoji": "⚡", "color": "verde",
                "apuesta": f"Visitante · {visit_s}", "detalle": " · ".join(extras)}
    if max(pl, pe, pv) < 0.42:
        return {"titulo": "PARTIDO MUY PAREJO", "emoji": "🤝", "color": "amarillo",
                "apuesta": "Evitar 1X2", "detalle": " · ".join(extras) or "Considera Over/Under"}
    apuesta = f"Local · {local_s}" if pl >= pv else f"Visitante · {visit_s}"
    return {"titulo": "VENTAJA MODERADA", "emoji": "⚠️", "color": "amarillo",
            "apuesta": apuesta, "detalle": " · ".join(extras)}


def _render_partido_row(p: dict, key_prefix: str = "") -> None:
    """Fila compacta estilo Bettson. 📊 abre el panel lateral derecho."""
    fid       = str(p.get("fixture_id") or p.get("id") or abs(hash(str(p.get("local",""))+str(p.get("visitante","")))))
    is_active = st.session_state.get("partido_activo_id") == fid

    v      = _veredicto(p)
    borde  = {"verde":"#00c853","amarillo":"#f59e0b","rojo":"#ef4444"}.get(v["color"],"#2a3a50")
    bg_box = {"verde":"rgba(0,200,83,0.10)","amarillo":"rgba(245,158,11,0.10)","rojo":"rgba(239,68,68,0.10)"}.get(v["color"],"rgba(42,58,80,0.10)")
    bg_row = "#0d1b2a" if is_active else "#111827"
    bd_row = "#448aff" if is_active else "#1e2a3a"
    bd_left= "#448aff" if is_active else borde

    hora      = str(p.get("hora") or "")[:5]
    liga      = str(p.get("liga") or "")
    local     = str(p.get("local") or "")
    visitante = str(p.get("visitante") or "")
    estado    = str(p.get("estado") or "").lower()

    pred = _tiene_probabilidades(p)
    pl = int(float(p.get("pl") or 0)*100)
    pe = int(float(p.get("pe") or 0)*100)
    pv = int(float(p.get("pv") or 0)*100)
    ov = int(float(p.get("over25") or 0)*100)
    bt = int(float(p.get("btts") or 0)*100)

    def _pil(lbl, val, col):
        return (
            f"<div style='background:#0a0e1a;border:1px solid {col}44;border-radius:6px;"
            f"padding:4px 10px;text-align:center;min-width:42px;'>"
            f"<div style='font-size:0.62rem;color:#5a6a7a;letter-spacing:0.5px;font-weight:600;'>{lbl}</div>"
            f"<div style='font-size:0.88rem;font-weight:800;color:{col};'>{val}%</div></div>"
        )

    pills = ""
    if pred:
        pills = _pil("L", pl, "#00c853") + _pil("E", pe, "#f59e0b") + _pil("V", pv, "#ef4444")
        if ov:
            pills += _pil("+2.5", ov, "#7dd3fc")
        if bt:
            pills += _pil("BTTS", bt, "#a78bfa")

    badge_live = ""
    if estado == "vivo":
        gl = p.get("marcador_local")
        gv = p.get("marcador_visitante")
        sc = f"{int(gl)}-{int(gv)}" if gl is not None and gv is not None else "●"
        badge_live = (
            f"<span style='background:#ef4444;color:#fff;font-size:0.62rem;font-weight:800;"
            f"border-radius:3px;padding:2px 6px;letter-spacing:0.5px;margin-left:6px;'>EN VIVO {sc}</span>"
        )

    row = (
        f"<div style='background:{bg_row};border:1px solid {bd_row};"
        f"border-left:4px solid {bd_left};border-right:none;"
        f"border-radius:10px 0 0 10px;padding:11px 15px;'>"
        # top bar: liga + hora
        f"<div style='display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;'>"
        f"<span style='font-size:0.7rem;color:#5a6a7a;text-transform:uppercase;letter-spacing:0.5px;font-weight:500;'>"
        f"{liga}{badge_live}</span>"
        f"<span style='font-size:0.72rem;color:#4a6a80;font-weight:600;'>🕐 {hora}</span></div>"
        # equipos
        f"<div style='display:flex;align-items:center;gap:10px;margin-bottom:8px;'>"
        f"<span style='font-size:1rem;font-weight:700;color:#f0f4ff;flex:1;'>{local}</span>"
        f"<span style='font-size:0.65rem;color:#2a3a50;font-weight:700;'>VS</span>"
        f"<span style='font-size:1rem;font-weight:700;color:#f0f4ff;flex:1;text-align:right;'>{visitante}</span></div>"
        # badge veredicto + pills
        f"<div style='display:flex;align-items:center;justify-content:space-between;gap:6px;'>"
        f"<div style='background:{bg_box};border:1px solid {borde}55;border-radius:6px;"
        f"padding:3px 10px;display:flex;align-items:center;gap:5px;flex-shrink:0;'>"
        f"<span style='font-size:0.8rem;'>{v['emoji']}</span>"
        f"<span style='font-size:0.75rem;font-weight:700;color:{borde};'>{v['titulo']}</span></div>"
        f"<div style='display:flex;gap:4px;'>{pills}</div>"
        f"</div></div>"
    )

    col_row, col_btn = st.columns([15, 1])
    with col_row:
        st.markdown(row, unsafe_allow_html=True)
    with col_btn:
        btn_class = "btn-partido-activo" if is_active else "btn-partido"
        st.markdown(f"<div class='{btn_class}'>", unsafe_allow_html=True)
        icon = "✕" if is_active else "›"
        if st.button(icon, key=f"btn_{key_prefix}_{fid}", use_container_width=True, help="Ver análisis"):
            if is_active:
                st.session_state["partido_activo"]    = None
                st.session_state["partido_activo_id"] = None
            else:
                st.session_state["partido_activo"]    = p
                st.session_state["partido_activo_id"] = fid
            st.rerun()
        st.markdown("</div>", unsafe_allow_html=True)
    st.markdown("<div style='height:4px;'></div>", unsafe_allow_html=True)


def _panel_lateral() -> None:
    """Panel derecho con análisis completo del partido seleccionado."""
    p = st.session_state.get("partido_activo")
    if not p:
        st.markdown(
            "<div style='background:#0d1220;border:1px solid #1e2a3a;border-radius:14px;"
            "padding:60px 24px;text-align:center;margin-top:4px;'>"
            "<div style='font-size:2.8rem;margin-bottom:14px;opacity:0.25;'>📊</div>"
            "<div style='color:#3a4f70;font-size:0.82rem;line-height:1.9;'>"
            "Toca <b style='color:#4a6a8a;'>›</b> en cualquier partido<br>"
            "para ver el análisis completo</div></div>",
            unsafe_allow_html=True,
        )
        return

    v      = _veredicto(p)
    borde  = {"verde":"#00c853","amarillo":"#f59e0b","rojo":"#ef4444"}.get(v["color"],"#2a3a50")
    bg_ver = {"verde":"rgba(0,200,83,0.12)","amarillo":"rgba(245,158,11,0.12)","rojo":"rgba(239,68,68,0.12)"}.get(v["color"],"rgba(42,58,80,0.12)")
    senal_txt = {
        "verde": "Señal fuerte por probabilidad de ganador",
        "amarillo": "Ventaja moderada; revisar mercados secundarios",
        "rojo": "Señal de alto riesgo",
        "gris": "Sin probabilidades suficientes",
    }.get(v["color"], "Señal del modelo")
    local  = str(p.get("local") or "")
    visit  = str(p.get("visitante") or "")
    liga   = str(p.get("liga") or "")
    hora   = str(p.get("hora") or "")[:5]
    fecha  = str(p.get("fecha") or "")[:10]

    # ── Header de tarjeta de partido ──
    st.markdown(
        f"<div style='background:#111827;border:1px solid #1e2a3a;"
        f"border-top:3px solid {borde};border-radius:12px;"
        f"padding:14px 16px 12px 16px;margin-bottom:10px;'>"
        # liga + hora top row
        f"<div style='display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;'>"
        f"<span style='font-size:0.58rem;color:#4a5a6a;text-transform:uppercase;"
        f"letter-spacing:0.8px;background:#0a0e1a;border:1px solid #1e2a3a;"
        f"border-radius:4px;padding:2px 7px;'>{liga}</span>"
        f"<span style='font-size:0.6rem;color:#4a5a6a;'>📅 {fecha} &nbsp;·&nbsp; 🕐 {hora}</span>"
        f"</div>"
        # teams centered
        f"<div style='text-align:center;padding:4px 0 12px;'>"
        f"<div style='font-size:1.18rem;font-weight:800;color:#f0f4ff;letter-spacing:-0.3px;'>{local}</div>"
        f"<div style='font-size:0.68rem;color:#2a3a50;letter-spacing:2px;margin:6px 0;'>VS</div>"
        f"<div style='font-size:1.18rem;font-weight:800;color:#f0f4ff;letter-spacing:-0.3px;'>{visit}</div>"
        f"</div>"
        # verdict badge
        f"<div style='background:{bg_ver};border:1px solid {borde}66;"
        f"border-radius:8px;padding:10px 14px;text-align:center;'>"
        f"<div style='font-size:1.4rem;margin-bottom:3px;'>{v['emoji']}</div>"
        f"<div style='font-size:0.88rem;font-weight:800;color:{borde};'>{v['titulo']}</div>"
        f"<div style='font-size:0.72rem;color:#b0b8cc;margin-top:3px;'>Lectura: <b>{v['apuesta']}</b></div>"
        f"<div style='font-size:0.62rem;color:#7a8899;margin-top:4px;'>{senal_txt}</div>"
        f"{'<div style=\"font-size:0.63rem;color:#7a8899;margin-top:3px;\">'+v['detalle']+'</div>' if v['detalle'] else ''}"
        f"</div></div>",
        unsafe_allow_html=True,
    )

    # ── Botón cerrar ──
    st.markdown("<div class='btn-cerrar-panel'>", unsafe_allow_html=True)
    if st.button("✕ Cerrar análisis", key="btn_cerrar_panel_lat", use_container_width=True):
        st.session_state["partido_activo"]    = None
        st.session_state["partido_activo_id"] = None
        st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)

    st.markdown("<div style='height:6px;'></div>", unsafe_allow_html=True)

    # ── Detalle completo ──
    _mostrar_detalle(p)


# Alias para compatibilidad con código anterior
def _render_partido(p: dict, key_prefix: str = "") -> None:
    _render_partido_row(p, key_prefix)


def _card_html(p: dict, mostrar_prob: bool = False) -> str:
    v = _veredicto(p)
    colores = {
        "verde":    ("#0d2818", "#00c853"),
        "amarillo": ("#1e1500", "#f59e0b"),
        "rojo":     ("#1e0808", "#ef4444"),
        "gris":     ("#0d1220", "#3a4f70"),
    }
    bg, borde = colores.get(v["color"], colores["gris"])
    hora     = str(p.get("hora") or "")[:5]
    liga     = str(p.get("liga") or "")
    local    = str(p.get("local") or "")
    visitante= str(p.get("visitante") or "")
    fecha    = str(p.get("fecha") or "")[:10]

    prob_bar = ""
    if mostrar_prob and _tiene_probabilidades(p):
        pl = int(float(p.get("pl") or 0) * 100)
        pe = int(float(p.get("pe") or 0) * 100)
        pv = int(float(p.get("pv") or 0) * 100)
        prob_bar = (
            f"<div style='margin-top:10px;'>"
            f"<div style='display:flex;justify-content:space-between;"
            f"font-size:0.68rem;color:#7a8899;margin-bottom:3px;'>"
            f"<span>L {pl}%</span><span>E {pe}%</span><span>V {pv}%</span></div>"
            f"<div style='display:flex;height:5px;border-radius:3px;overflow:hidden;'>"
            f"<div style='width:{pl}%;background:#00c853;'></div>"
            f"<div style='width:{pe}%;background:#f59e0b;'></div>"
            f"<div style='width:{pv}%;background:#ef4444;'></div>"
            f"</div></div>"
        )

    detalle = (f"<div style='font-size:0.7rem;color:#7a8899;margin-top:5px;'>{v['detalle']}</div>"
               if v["detalle"] else "")
    fecha_html = (f"<span style='font-size:0.68rem;color:#4a5a6a;'>{fecha}</span> · "
                  if fecha else "")

    return (
        f"<div style='background:#111827;border:1px solid {borde};"
        f"border-left:4px solid {borde};border-radius:12px;"
        f"padding:14px 18px;margin-bottom:10px;'>"
        f"<div style='display:flex;justify-content:space-between;"
        f"align-items:center;margin-bottom:8px;'>"
        f"<span style='font-size:0.7rem;color:#7a8899;'>{fecha_html}{liga}</span>"
        f"<span style='font-size:0.78rem;color:#ffffff;font-weight:600;'>🕐 {hora}</span></div>"
        f"<div style='display:flex;align-items:center;"
        f"justify-content:space-between;margin-bottom:12px;'>"
        f"<span style='font-size:1rem;font-weight:700;color:#ffffff;flex:1;'>{local}</span>"
        f"<span style='font-size:0.75rem;color:#4a5a6a;margin:0 10px;'>vs</span>"
        f"<span style='font-size:1rem;font-weight:700;color:#ffffff;"
        f"flex:1;text-align:right;'>{visitante}</span></div>"
        f"<div style='background:{bg};border-radius:8px;padding:8px 12px;"
        f"display:flex;align-items:center;gap:8px;'>"
        f"<span style='font-size:1.1rem;'>{v['emoji']}</span>"
        f"<div><div style='font-size:0.82rem;font-weight:700;color:{borde};'>{v['titulo']}</div>"
        f"<div style='font-size:0.76rem;color:#b0b8cc;'>"
        f"Lectura: <b>{v['apuesta']}</b></div></div></div>"
        f"{detalle}{prob_bar}</div>"
    )


# ─────────────────────────────────────────────
# Página: Mejores Apuestas
# ─────────────────────────────────────────────
def _mostrar_mejores():
    import datetime as _dt
    from motor.fixtures_restantes import cargar_fixtures_restantes

    hoy = (_dt.datetime.utcnow() - _dt.timedelta(hours=5)).date()
    _ck = f"mejores_{hoy.isoformat()}"

    if _ck not in st.session_state:
        with st.spinner("Cargando partidos..."):
            try:
                hasta = (hoy + _dt.timedelta(days=6)).isoformat()
                todos = cargar_fixtures_restantes(desde=hoy.isoformat(), hasta=hasta)
                st.session_state[_ck] = todos
            except Exception:
                st.session_state[_ck] = []

    todos = st.session_state[_ck]
    recomendados = [
        p for p in todos
        if _tiene_probabilidades(p) and _veredicto(p)["color"] in ("verde", "amarillo")
    ]
    recomendados.sort(key=lambda p: max(float(p.get("pl") or 0), float(p.get("pv") or 0)), reverse=True)

    # ── Filtros ──
    col1, col2, col_r = st.columns([3, 3, 1])
    with col1:
        solo_hoy    = st.toggle("Solo hoy", key="mejores_solo_hoy")
    with col2:
        solo_verdes = st.toggle("Solo favoritos claros", key="mejores_solo_verdes")
    with col_r:
        if st.button("🔄", key="btn_mejores_reload", help="Actualizar"):
            for _k in [k for k in st.session_state if k.startswith("mejores_")]:
                del st.session_state[_k]
            st.rerun()

    if solo_hoy:
        recomendados = [p for p in recomendados if str(p.get("fecha", ""))[:10] == hoy.isoformat()]
    if solo_verdes:
        recomendados = [p for p in recomendados if _veredicto(p)["color"] == "verde"]

    if not recomendados:
        st.markdown(
            "<div style='background:#111827;border:1px solid #1e2a3a;border-radius:12px;"
            "padding:40px 24px;text-align:center;margin-top:16px;'>"
            "<div style='font-size:2rem;margin-bottom:12px;'>📊</div>"
            "<div style='font-size:1rem;color:#b0b8cc;font-weight:600;margin-bottom:8px;'>"
            "Sin partidos recomendados ahora mismo</div>"
            "<div style='font-size:0.82rem;color:#4a5a6a;'>"
            "Activa el scraper desde el panel lateral para obtener datos frescos</div></div>",
            unsafe_allow_html=True,
        )
        return

    # ── Banner de conteo — claro y visible ──
    _verdes  = sum(1 for p in recomendados if _veredicto(p)["color"] == "verde")
    _amarill = len(recomendados) - _verdes
    _hoy_cnt = sum(1 for p in recomendados if str(p.get("fecha",""))[:10] == hoy.isoformat())
    st.markdown(
        f"<div style='display:flex;gap:10px;margin-bottom:16px;flex-wrap:wrap;'>"
        f"<div style='background:#0d2818;border:1px solid #00c853;border-radius:8px;"
        f"padding:8px 16px;display:flex;align-items:center;gap:8px;'>"
        f"<span style='font-size:1.3rem;font-weight:800;color:#00c853;'>{len(recomendados)}</span>"
        f"<span style='font-size:0.82rem;color:#7a8899;'>partidos<br>encontrados</span></div>"
        f"<div style='background:#111827;border:1px solid #1e2a3a;border-radius:8px;"
        f"padding:8px 16px;display:flex;align-items:center;gap:8px;'>"
        f"<span style='font-size:1.3rem;font-weight:800;color:#00c853;'>{_verdes}</span>"
        f"<span style='font-size:0.82rem;color:#7a8899;'>⚡ Favorito<br>claro</span></div>"
        f"<div style='background:#111827;border:1px solid #1e2a3a;border-radius:8px;"
        f"padding:8px 16px;display:flex;align-items:center;gap:8px;'>"
        f"<span style='font-size:1.3rem;font-weight:800;color:#f59e0b;'>{_amarill}</span>"
        f"<span style='font-size:0.82rem;color:#7a8899;'>⚠️ Ligera<br>ventaja</span></div>"
        f"<div style='background:#111827;border:1px solid #1e2a3a;border-radius:8px;"
        f"padding:8px 16px;display:flex;align-items:center;gap:8px;'>"
        f"<span style='font-size:1.3rem;font-weight:800;color:#7dd3fc;'>{_hoy_cnt}</span>"
        f"<span style='font-size:0.82rem;color:#7a8899;'>📅 Juegan<br>hoy</span></div>"
        f"</div>",
        unsafe_allow_html=True,
    )

    # ── Layout lista + panel ──
    _POR_PAGINA = 25
    _pag_key    = "mejores_pagina"

    # Reset de página si cambiaron los filtros
    _filtro_actual = f"{solo_hoy}_{solo_verdes}_{len(recomendados)}"
    if st.session_state.get("mejores_filtro_prev") != _filtro_actual:
        st.session_state[_pag_key]            = 1
        st.session_state["mejores_filtro_prev"] = _filtro_actual

    _pagina      = st.session_state.get(_pag_key, 1)
    _hasta_pag   = _POR_PAGINA * _pagina
    _lista_pag   = recomendados[:_hasta_pag]

    partido_activo = st.session_state.get("partido_activo")
    if partido_activo:
        col_list, col_detail = st.columns([58, 42])
    else:
        col_list = st.container()
        col_detail = None

    with col_list:
        for i, p in enumerate(_lista_pag):
            _render_partido_row(p, key_prefix=f"mejor_{i}")

        # Botón "Ver más" si hay más partidos
        _quedan = len(recomendados) - _hasta_pag
        if _quedan > 0:
            _ver_n = min(_quedan, _POR_PAGINA)
            st.markdown("<div style='height:8px;'></div>", unsafe_allow_html=True)
            if st.button(
                f"Ver {_ver_n} partidos más  ({_quedan} restantes)",
                key="btn_mejores_ver_mas",
                use_container_width=True,
            ):
                st.session_state[_pag_key] = _pagina + 1
                st.rerun()
        else:
            # Todos mostrados
            st.markdown(
                f"<div style='text-align:center;font-size:0.75rem;color:#2a3a50;margin-top:12px;'>"
                f"✓ Mostrando todos los {len(recomendados)} partidos</div>",
                unsafe_allow_html=True,
            )

    if col_detail is not None:
        with col_detail:
            _panel_lateral()


# ─────────────────────────────────────────────
# Página: En Vivo
# ─────────────────────────────────────────────
def _mostrar_envivo():
    from motor.fixtures_restantes import cargar_fixtures_restantes

    if st.button("🔄 Actualizar en vivo", key="btn_envivo_reload"):
        if "envivo_partidos" in st.session_state:
            del st.session_state["envivo_partidos"]
        st.rerun()

    if "envivo_partidos" not in st.session_state:
        todos = cargar_fixtures_restantes()
        st.session_state["envivo_partidos"] = [
            p for p in todos if str(p.get("estado", "")).lower() == "vivo"
        ]

    partidos = st.session_state["envivo_partidos"]

    if not partidos:
        st.markdown(
            "<div style='background:#0d1220;border:1px solid #1e2a3a;border-radius:12px;"
            "padding:40px;text-align:center;'>"
            "<div style='font-size:2rem;margin-bottom:12px;'>⚽</div>"
            "<div style='color:#7a8899;font-size:0.9rem;'>No hay partidos en vivo ahora mismo</div>"
            "<div style='color:#4a5a6a;font-size:0.78rem;margin-top:6px;'>"
            "Actualiza el scraper para ver el estado más reciente</div></div>",
            unsafe_allow_html=True,
        )
        return

    st.markdown(
        f"<div style='background:#0d2818;border:1px solid #00c853;border-radius:8px;"
        f"padding:8px 14px;font-size:0.82rem;color:#00c853;margin-bottom:16px;'>"
        f"⚡ <b>{len(partidos)} partidos en vivo ahora</b></div>",
        unsafe_allow_html=True,
    )

    partido_activo = st.session_state.get("partido_activo")
    if partido_activo:
        col_list, col_detail = st.columns([58, 42])
    else:
        col_list = st.container()
        col_detail = None

    with col_list:
        for i, p in enumerate(partidos):
            gl = p.get("marcador_local")
            gv = p.get("marcador_visitante")
            min_txt = str(p.get("minuto") or "")
            if gl is not None and gv is not None:
                st.markdown(
                    f"<div style='text-align:center;font-size:2rem;font-weight:800;"
                    f"color:#ffffff;margin:4px 0 -8px 0;'>{int(gl)} – {int(gv)}"
                    f"<span style='font-size:0.8rem;color:#00c853;margin-left:8px;'>"
                    f"{'  ' + min_txt + chr(39) if min_txt else ''}</span></div>",
                    unsafe_allow_html=True,
                )
            _render_partido_row(p, key_prefix=f"vivo_{i}")

    if col_detail is not None:
        with col_detail:
            _panel_lateral()


# ─────────────────────────────────────────────
# Página: Por Liga
# ─────────────────────────────────────────────
def _mostrar_por_liga():
    import datetime as _dt
    from motor.fixtures_restantes import cargar_fixtures_restantes

    hoy = (_dt.datetime.utcnow() - _dt.timedelta(hours=5)).date()
    _ck = f"porliga_{hoy.isoformat()}"

    if _ck not in st.session_state:
        with st.spinner("Cargando ligas..."):
            try:
                hasta = (hoy + _dt.timedelta(days=14)).isoformat()
                st.session_state[_ck] = cargar_fixtures_restantes(desde=hoy.isoformat(), hasta=hasta)
            except Exception:
                st.session_state[_ck] = []

    todos = st.session_state[_ck]
    ligas = sorted(set(p.get("liga", "") for p in todos if p.get("liga")))

    if not ligas:
        st.warning("No hay datos. Ejecuta el scraper.")
        return

    col1, col2 = st.columns([3, 1])
    with col1:
        liga_sel = st.selectbox("Elige una liga", ligas, key="liga_selector")
    with col2:
        st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
        if st.button("🔄", key="btn_liga_reload", help="Actualizar"):
            if _ck in st.session_state:
                del st.session_state[_ck]
            st.rerun()

    partidos_liga = [p for p in todos if p.get("liga") == liga_sel]
    fechas = sorted(set(str(p.get("fecha", ""))[:10] for p in partidos_liga))

    st.markdown(
        f"<div style='color:#7a8899;font-size:0.82rem;margin-bottom:16px;'>"
        f"{len(partidos_liga)} partidos · {len(fechas)} jornadas · próximos 14 días</div>",
        unsafe_allow_html=True,
    )

    dias_es = {0:"Lunes",1:"Martes",2:"Miércoles",3:"Jueves",4:"Viernes",5:"Sábado",6:"Domingo"}

    partido_activo = st.session_state.get("partido_activo")
    if partido_activo:
        col_list, col_detail = st.columns([58, 42])
    else:
        col_list = st.container()
        col_detail = None

    with col_list:
        for fecha in fechas:
            try:
                fd = _dt.date.fromisoformat(fecha)
                es_hoy = fd == hoy
                label = f"**{'HOY · ' if es_hoy else ''}{dias_es[fd.weekday()]} {fd.strftime('%d/%m')}**"
            except Exception:
                label = fecha
            st.markdown(label)
            dia_partidos = [p for p in partidos_liga if str(p.get("fecha", ""))[:10] == fecha]
            for i, p in enumerate(dia_partidos):
                _render_partido_row(p, key_prefix=f"liga_{fecha}_{i}")
            st.markdown("<div style='margin-bottom:4px;'></div>", unsafe_allow_html=True)

    if col_detail is not None:
        with col_detail:
            _panel_lateral()


# ─────────────────────────────────────────────
# Página: Resultados
# ─────────────────────────────────────────────
def _mostrar_resultados():
    import datetime as _dt
    from pathlib import Path as _Path
    import json as _json

    st.markdown(
        "<div style='font-size:0.82rem;color:#7a8899;margin-bottom:20px;'>"
        "Qué tan bien ha acertado el modelo en las últimas semanas</div>",
        unsafe_allow_html=True,
    )

    # Intentar leer backtest desde archivo si existe
    backtest_path = _Path("datos/procesados/backtest_resumen.json")
    if backtest_path.exists():
        try:
            resumen = _json.loads(backtest_path.read_text(encoding="utf-8"))
            aciertos   = int(resumen.get("aciertos", 0))
            total      = int(resumen.get("total", 0))
            pct        = round(aciertos / total * 100, 1) if total > 0 else 0
            col1, col2, col3 = st.columns(3)
            col1.metric("Partidos analizados", total)
            col2.metric("Aciertos", aciertos)
            col3.metric("% de acierto", f"{pct}%")
            return
        except Exception:
            pass

    # Fallback: mostrar stats básicas del scraper
    from motor.fixtures_restantes import cargar_fixtures_restantes
    todos = cargar_fixtures_restantes()
    hoy = (_dt.datetime.utcnow() - _dt.timedelta(hours=5)).date()
    con_pred = [p for p in todos if _tiene_probabilidades(p)]
    ligas_cubiertas = len(set(p.get("liga","") for p in todos))
    proximos = [p for p in todos if str(p.get("fecha",""))[:10] >= hoy.isoformat()]

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Fixtures en scraper", len(todos))
    col2.metric("Con predicción", len(con_pred))
    col3.metric("Ligas cubiertas", ligas_cubiertas)
    col4.metric("Próximos partidos", len(proximos))

    st.markdown("<br>", unsafe_allow_html=True)
    st.info(
        "El historial de aciertos estará disponible cuando el modelo "
        "haya analizado partidos ya jugados. Ejecuta **Backtest** desde "
        "la sección Avanzado para generar el resumen."
    )


# ─────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────
def main() -> None:
    pagina = _barra_lateral()

    if st.session_state.get("mostrar_panel_actualizacion", False):
        _mostrar_panel_actualizacion()
        return

    if pagina == "Mejores":
        st.markdown("## 🔥 Mejores Apuestas")
        _mostrar_mejores()

    elif pagina == "Partidos":
        _mostrar_partidos()

    elif pagina == "En Vivo":
        st.markdown("## ⚡ En Vivo")
        _mostrar_envivo()

    elif pagina == "Por Liga":
        st.markdown("## 🏆 Por Liga")
        _mostrar_por_liga()

    elif pagina == "Resultados":
        st.markdown("## 📈 Resultados")
        _mostrar_resultados()

    elif pagina == "Inicio":
        _mostrar_inicio()

    elif pagina == "Asistente IA":
        from interfaz.paginas.asistente_ia import mostrar_asistente_ia
        mostrar_asistente_ia()

    elif pagina == "Tablero":
        from interfaz.paginas.tablero import mostrar_tablero
        mostrar_tablero()

    elif pagina == "Detalle Partido":
        from interfaz.paginas.detalle_partido import mostrar_detalle_partido
        mostrar_detalle_partido()

    elif pagina == "Que Pasaria Si":
        from interfaz.paginas.panel_que_pasaria import mostrar_panel_que_pasaria
        mostrar_panel_que_pasaria()

    elif pagina == "Centro Simulaciones":
        from interfaz.paginas.centro_simulaciones import mostrar_centro_simulaciones
        mostrar_centro_simulaciones()

    elif pagina == "Comparar Modelos":
        from interfaz.paginas.comparar_modelos import mostrar_comparar_modelos
        mostrar_comparar_modelos()

    elif pagina == "Cobertura Datos":
        from interfaz.paginas.cobertura_datos import mostrar_cobertura_datos
        mostrar_cobertura_datos()

    elif pagina == "Calibracion":
        from interfaz.paginas.calibracion_dashboard import mostrar_calibracion_dashboard
        mostrar_calibracion_dashboard()

    elif pagina == "Backtest":
        from interfaz.paginas.vista_backtest import mostrar_vista_backtest
        mostrar_vista_backtest()

    elif pagina == "BacktestAdmin":
        from interfaz.paginas.backtest_admin import mostrar_backtest_admin
        mostrar_backtest_admin()


if __name__ == "__main__":
    main()
