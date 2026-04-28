"""
pagina_asistente_ia.py — Página del Asistente IA en Streamlit
Powered by GPT-4.1 (OpenAI)

Secciones:
  1. Chat libre con memoria
  2. Análisis pre-partido
  3. Consejo de apuesta
  4. Comparar equipos
  5. Resumen diario
"""

import streamlit as st
import datetime as _dt
from pathlib import Path as _Path


# ── Colores reutilizables ──────────────────────────────────────────
_VERDE   = "#00c853"
_AMARILLO= "#f59e0b"
_ROJO    = "#ef4444"
_AZUL    = "#448aff"
_FONDO   = "#111827"
_BORDE   = "#1e2a3a"


def _card(contenido: str, color_borde: str = _VERDE):
    st.markdown(
        f"<div style='background:{_FONDO};border:1px solid {color_borde};"
        f"border-left:4px solid {color_borde};border-radius:12px;"
        f"padding:20px 24px;margin-bottom:12px;'>{contenido}</div>",
        unsafe_allow_html=True
    )


def _badge(texto: str, color: str):
    return (f"<span style='background:{color}22;color:{color};border:1px solid {color};"
            f"border-radius:20px;padding:3px 10px;font-size:0.75rem;"
            f"font-weight:600;'>{texto}</span>")


def _verificar_api_key() -> bool:
    """Verifica si la API key de OpenAI está configurada."""
    try:
        from motor.asistente_ia import OPENAI_API_KEY
        return bool(OPENAI_API_KEY and OPENAI_API_KEY.startswith("sk-"))
    except Exception:
        return False


def _cargar_partidos_cache() -> list[dict]:
    """Carga partidos del cache de 7 días si existe."""
    import json
    cache = _Path("datos/cache/proximos_8dias.json")
    if cache.exists():
        try:
            datos = json.loads(cache.read_text(encoding="utf-8"))
            return datos.get("partidos", [])
        except Exception:
            pass
    return []


def _prediccion_demo(local: str = "Equipo Local",
                     visitante: str = "Equipo Visitante") -> dict:
    """Predicción de demostración cuando no hay datos reales."""
    return {
        "prob_local": 0.45, "prob_empate": 0.27, "prob_visitante": 0.28,
        "over_2_5": 0.58, "btts": 0.52,
        "lambda_local": 1.62, "lambda_visitante": 1.18,
        "confianza": "media", "riesgo_modelo": 4.2,
        "pesos_modelos": {
            "dixon_coles": 0.40, "poisson_bivariado": 0.35, "modelo_b": 0.25
        }
    }


# ══════════════════════════════════════════════════════════════════════
def mostrar_asistente_ia():
    """Página principal del Asistente IA."""

    # Header
    st.markdown("""
    <div style='background:linear-gradient(135deg,#0d1520,#111827);
         border:1px solid #1e2a3a;border-radius:16px;padding:28px 32px;
         margin-bottom:24px;position:relative;overflow:hidden;'>
      <div style='position:absolute;top:-30px;right:-30px;width:120px;height:120px;
           background:radial-gradient(circle,rgba(0,200,83,0.12),transparent 70%);'></div>
      <div style='font-family:Oswald,sans-serif;font-size:2rem;font-weight:700;color:#fff;'>
        🤖 Asistente IA
      </div>
      <div style='color:#7a8899;font-size:0.9rem;margin-top:4px;'>
        Powered by <b style='color:#00c853;'>GPT-4.1</b> · Análisis basado en tus modelos Dixon-Coles, Poisson y Bayesiano
      </div>
    </div>
    """, unsafe_allow_html=True)

    # Verificar API key
    api_ok = _verificar_api_key()
    if not api_ok:
        st.markdown("""
        <div style='background:#1e1500;border:1px solid #f59e0b;border-left:4px solid #f59e0b;
             border-radius:12px;padding:16px 20px;margin-bottom:20px;'>
          <div style='color:#f59e0b;font-weight:700;font-size:0.95rem;margin-bottom:6px;'>
            ⚠️ API Key de OpenAI no configurada
          </div>
          <div style='color:#b08030;font-size:0.85rem;'>
            Configura tu clave en <code>.env</code> como
            <code>OPENAI_API_KEY=sk-...</code>
          </div>
        </div>
        """, unsafe_allow_html=True)

    # Tabs principales
    tab_chat, tab_analisis, tab_apuesta, tab_comparar, tab_resumen = st.tabs([
        "💬 Chat",
        "🔍 Analizar Partido",
        "💰 Consejo Apuesta",
        "⚖️ Comparar Equipos",
        "📋 Resumen del Día",
    ])

    partidos_cache = _cargar_partidos_cache()
    opciones_partidos = [
        f"{p.get('local','?')} vs {p.get('visitante','?')} — {p.get('liga','?')} ({p.get('fecha','?')})"
        for p in partidos_cache
    ] if partidos_cache else []

    # ─────────────────────────────────────────
    # TAB 1 — CHAT LIBRE
    # ─────────────────────────────────────────
    with tab_chat:
        st.markdown("#### 💬 Chat con FutbolIA Analyst")
        st.caption("Pregunta lo que quieras sobre fútbol, partidos, modelos o estrategias")

        # Inicializar historial
        if "ia_chat_history" not in st.session_state:
            st.session_state["ia_chat_history"] = []

        # Mostrar historial
        for msg in st.session_state["ia_chat_history"]:
            if msg["role"] == "user":
                st.markdown(
                    f"<div style='background:#1e2a3a;border-radius:12px 12px 4px 12px;"
                    f"padding:12px 16px;margin:6px 0 6px 20%;color:#e8eaf0;font-size:0.88rem;'>"
                    f"👤 {msg['content']}</div>",
                    unsafe_allow_html=True
                )
            else:
                st.markdown(
                    f"<div style='background:#0d1520;border:1px solid #1e2a3a;"
                    f"border-radius:4px 12px 12px 12px;padding:12px 16px;"
                    f"margin:6px 20% 6px 0;color:#e8eaf0;font-size:0.88rem;'>"
                    f"🤖 {msg['content']}</div>",
                    unsafe_allow_html=True
                )

        # Input de chat
        col_input, col_send = st.columns([5, 1])
        with col_input:
            pregunta = st.text_input(
                "Pregunta",
                placeholder="Ej: ¿Qué partido tiene mejor valor hoy? ¿Qué es Over 2.5?...",
                label_visibility="collapsed",
                key="ia_chat_input"
            )
        with col_send:
            enviar = st.button("➤ Enviar", key="ia_chat_send", use_container_width=True,
                               disabled=not api_ok)

        col_borrar, col_sugerencias = st.columns([1, 3])
        with col_borrar:
            if st.button("🗑 Borrar chat", key="ia_borrar_chat"):
                st.session_state["ia_chat_history"] = []
                st.rerun()

        with col_sugerencias:
            st.markdown(
                "<div style='font-size:0.75rem;color:#4a5a6a;margin-top:8px;'>"
                "💡 Sugerencias: <i>¿Cómo funciona Dixon-Coles?</i> · "
                "<i>¿Qué significa riesgo del modelo?</i> · "
                "<i>¿Cuándo conviene apostar Over 2.5?</i></div>",
                unsafe_allow_html=True
            )

        if enviar and pregunta.strip():
            with st.spinner("🤖 Analizando..."):
                from motor.asistente_ia import chat_libre
                historial = [
                    {"role": m["role"], "content": m["content"]}
                    for m in st.session_state["ia_chat_history"]
                ]
                respuesta = chat_libre(
                    historial_chat=historial,
                    pregunta=pregunta.strip(),
                    contexto_partidos=partidos_cache[:8] if partidos_cache else None
                )

            st.session_state["ia_chat_history"].append(
                {"role": "user", "content": pregunta.strip()}
            )
            st.session_state["ia_chat_history"].append(
                {"role": "assistant", "content": respuesta}
            )
            st.rerun()

    # ─────────────────────────────────────────
    # TAB 2 — ANÁLISIS PRE-PARTIDO
    # ─────────────────────────────────────────
    with tab_analisis:
        st.markdown("#### 🔍 Análisis Pre-Partido")
        st.caption("Análisis profundo basado en los 3 modelos del sistema")

        col1, col2 = st.columns(2)
        with col1:
            if opciones_partidos:
                partido_sel = st.selectbox(
                    "Selecciona un partido del calendario",
                    ["— Elige un partido —"] + opciones_partidos,
                    key="ia_analisis_partido"
                )
            else:
                st.info("💡 Sin partidos en cache. Usa el modo manual:")
                partido_sel = "— Elige un partido —"

        with col2:
            modo_manual = st.checkbox("✏️ Introducir manualmente", key="ia_analisis_manual")

        # Datos del partido
        if modo_manual or not opciones_partidos:
            col_l, col_v = st.columns(2)
            with col_l:
                local_m    = st.text_input("Equipo local", "Manchester City", key="ia_local_m")
            with col_v:
                visitante_m = st.text_input("Equipo visitante", "Arsenal", key="ia_visit_m")
            liga_m = st.text_input("Liga", "Premier League (Inglaterra)", key="ia_liga_m")

            st.markdown("**Probabilidades del modelo** (o usa los valores por defecto):")
            cA, cB, cC = st.columns(3)
            with cA:
                pl_m = st.number_input("% Victoria local", 0.0, 100.0, 45.0, key="ia_pl_m") / 100
            with cB:
                pe_m = st.number_input("% Empate", 0.0, 100.0, 27.0, key="ia_pe_m") / 100
            with cC:
                pv_m = st.number_input("% Victoria visitante", 0.0, 100.0, 28.0, key="ia_pv_m") / 100

            local_sel     = local_m
            visitante_sel = visitante_m
            liga_sel      = liga_m
            pred_sel      = {
                "prob_local": pl_m, "prob_empate": pe_m, "prob_visitante": pv_m,
                "over_2_5": 0.58, "btts": 0.52,
                "lambda_local": 1.62, "lambda_visitante": 1.18,
                "confianza": "media", "riesgo_modelo": 4.2,
            }

        elif partido_sel != "— Elige un partido —":
            idx = opciones_partidos.index(partido_sel)
            p   = partidos_cache[idx]
            local_sel     = p.get("local", "?")
            visitante_sel = p.get("visitante", "?")
            liga_sel      = p.get("liga", "?")
            pred_sel      = {
                "prob_local":     p.get("pl", 0.40),
                "prob_empate":    p.get("pe", 0.28),
                "prob_visitante": p.get("pv", 0.32),
                "over_2_5":       p.get("over25", 0.55),
                "btts":           p.get("btts", 0.50),
                "lambda_local":    p.get("lambda_local", 1.5),
                "lambda_visitante":p.get("lambda_visitante", 1.2),
                "confianza":      p.get("confianza", "media"),
                "riesgo_modelo":  p.get("riesgo_modelo", 4.0),
            }
        else:
            local_sel = visitante_sel = liga_sel = None
            pred_sel  = None

        if local_sel and st.button("🔍 Analizar con IA", key="ia_btn_analizar",
                                    disabled=not api_ok, use_container_width=False):
            with st.spinner(f"🤖 Analizando {local_sel} vs {visitante_sel}..."):
                from motor.asistente_ia import analizar_partido
                resultado = analizar_partido(
                    local=local_sel,
                    visitante=visitante_sel,
                    liga=liga_sel,
                    prediccion=pred_sel,
                )
            st.markdown("---")
            st.markdown(
                f"<div style='background:#0d1520;border:1px solid {_VERDE};"
                f"border-left:4px solid {_VERDE};border-radius:12px;"
                f"padding:20px 24px;'>"
                f"<div style='font-size:0.75rem;color:#00c853;font-weight:700;"
                f"text-transform:uppercase;letter-spacing:1px;margin-bottom:12px;'>"
                f"🤖 Análisis GPT-4.1 · {local_sel} vs {visitante_sel}</div>"
                f"<div style='color:#e8eaf0;font-size:0.88rem;line-height:1.7;'>"
                f"{resultado.replace(chr(10), '<br>')}</div></div>",
                unsafe_allow_html=True
            )

    # ─────────────────────────────────────────
    # TAB 3 — CONSEJO APUESTA
    # ─────────────────────────────────────────
    with tab_apuesta:
        st.markdown("#### 💰 Consejo de Apuesta")
        st.caption("El modelo te dice qué mercados tienen más valor real")

        col1, col2 = st.columns(2)
        with col1:
            local_a    = st.text_input("Equipo local",     "Liverpool",  key="ia_ap_local")
            visitante_a = st.text_input("Equipo visitante", "Chelsea",   key="ia_ap_visit")
            liga_a     = st.text_input("Liga",  "Premier League (Inglaterra)", key="ia_ap_liga")
        with col2:
            pl_a  = st.number_input("% Victoria local",     0.0, 100.0, 52.0, key="ia_ap_pl") / 100
            pe_a  = st.number_input("% Empate",             0.0, 100.0, 24.0, key="ia_ap_pe") / 100
            pv_a  = st.number_input("% Victoria visitante", 0.0, 100.0, 24.0, key="ia_ap_pv") / 100
            o25_a = st.number_input("% Over 2.5",           0.0, 100.0, 62.0, key="ia_ap_o25") / 100
            btts_a = st.number_input("% Ambos marcan",      0.0, 100.0, 58.0, key="ia_ap_btts") / 100

        mercados_extra = st.multiselect(
            "¿Sobre qué mercados quieres consejo específico?",
            ["1X2 (resultado)", "Over/Under 2.5", "Ambos marcan (BTTS)",
             "Over 1.5", "Handicap", "Primer goleador"],
            key="ia_ap_mercados"
        )

        if st.button("💰 Obtener consejo", key="ia_btn_apuesta",
                     disabled=not api_ok, use_container_width=False):
            pred_a = {
                "prob_local": pl_a, "prob_empate": pe_a, "prob_visitante": pv_a,
                "over_2_5": o25_a, "btts": btts_a,
                "lambda_local": 1.8, "lambda_visitante": 1.3,
                "confianza": "media", "riesgo_modelo": 3.5,
            }
            with st.spinner("🤖 Calculando valor esperado..."):
                from motor.asistente_ia import consejo_apuesta
                resultado = consejo_apuesta(
                    local=local_a, visitante=visitante_a, liga=liga_a,
                    prediccion=pred_a,
                    mercados_deseados=mercados_extra if mercados_extra else None
                )
            st.markdown("---")
            st.markdown(
                f"<div style='background:#0d1520;border:1px solid {_AMARILLO};"
                f"border-left:4px solid {_AMARILLO};border-radius:12px;"
                f"padding:20px 24px;'>"
                f"<div style='font-size:0.75rem;color:{_AMARILLO};font-weight:700;"
                f"text-transform:uppercase;letter-spacing:1px;margin-bottom:12px;'>"
                f"💰 Consejo GPT-4.1 · {local_a} vs {visitante_a}</div>"
                f"<div style='color:#e8eaf0;font-size:0.88rem;line-height:1.7;'>"
                f"{resultado.replace(chr(10), '<br>')}</div></div>",
                unsafe_allow_html=True
            )

    # ─────────────────────────────────────────
    # TAB 4 — COMPARAR EQUIPOS
    # ─────────────────────────────────────────
    with tab_comparar:
        st.markdown("#### ⚖️ Comparación Profunda de Equipos")
        st.caption("Análisis cara a cara con todos los datos disponibles")

        col1, col2 = st.columns(2)
        with col1:
            st.markdown("**Equipo A (Local)**")
            eq_a  = st.text_input("Nombre", "Real Madrid", key="ia_cmp_a")
            gf_a  = st.number_input("Goles a favor (prom/partido)", 0.0, 5.0, 2.1, 0.1, key="ia_cmp_gf_a")
            gc_a  = st.number_input("Goles en contra (prom/partido)", 0.0, 5.0, 0.9, 0.1, key="ia_cmp_gc_a")
            win_a = st.number_input("Victorias últimos 10 partidos", 0, 10, 7, key="ia_cmp_win_a")
            racha_a = st.text_input("Racha actual", "4 victorias seguidas", key="ia_cmp_racha_a")

        with col2:
            st.markdown("**Equipo B (Visitante)**")
            eq_b  = st.text_input("Nombre", "Barcelona", key="ia_cmp_b")
            gf_b  = st.number_input("Goles a favor (prom/partido)", 0.0, 5.0, 1.9, 0.1, key="ia_cmp_gf_b")
            gc_b  = st.number_input("Goles en contra (prom/partido)", 0.0, 5.0, 1.1, 0.1, key="ia_cmp_gc_b")
            win_b = st.number_input("Victorias últimos 10 partidos", 0, 10, 5, key="ia_cmp_win_b")
            racha_b = st.text_input("Racha actual", "1 derrota, 3 victorias", key="ia_cmp_racha_b")

        liga_cmp = st.text_input("Liga / Competición", "La Liga (España)", key="ia_cmp_liga")
        pl_c  = st.slider("% Victoria local", 0, 100, 42, key="ia_cmp_pl")
        pe_c  = st.slider("% Empate", 0, 100, 27, key="ia_cmp_pe")
        pv_c  = 100 - pl_c - pe_c

        st.markdown(f"*% Victoria visitante calculado automáticamente: **{pv_c}%***")

        if st.button("⚖️ Comparar equipos", key="ia_btn_comparar",
                     disabled=not api_ok, use_container_width=False):
            pred_c = {
                "prob_local": pl_c/100, "prob_empate": pe_c/100,
                "prob_visitante": max(pv_c/100, 0),
                "over_2_5": 0.60, "btts": 0.55,
                "lambda_local": gf_a, "lambda_visitante": gf_b,
                "confianza": "media", "riesgo_modelo": 5.0,
            }
            stats_a = {"goles_favor": gf_a, "goles_contra": gc_a,
                       "victorias": win_a, "racha": racha_a}
            stats_b = {"goles_favor": gf_b, "goles_contra": gc_b,
                       "victorias": win_b, "racha": racha_b}

            with st.spinner(f"🤖 Comparando {eq_a} vs {eq_b}..."):
                from motor.asistente_ia import comparar_equipos
                resultado = comparar_equipos(
                    equipo_a=eq_a, equipo_b=eq_b, liga=liga_cmp,
                    stats_a=stats_a, stats_b=stats_b, prediccion=pred_c
                )
            st.markdown("---")
            st.markdown(
                f"<div style='background:#0d1520;border:1px solid {_AZUL};"
                f"border-left:4px solid {_AZUL};border-radius:12px;padding:20px 24px;'>"
                f"<div style='font-size:0.75rem;color:{_AZUL};font-weight:700;"
                f"text-transform:uppercase;letter-spacing:1px;margin-bottom:12px;'>"
                f"⚖️ Comparación GPT-4.1 · {eq_a} vs {eq_b}</div>"
                f"<div style='color:#e8eaf0;font-size:0.88rem;line-height:1.7;'>"
                f"{resultado.replace(chr(10), '<br>')}</div></div>",
                unsafe_allow_html=True
            )

    # ─────────────────────────────────────────
    # TAB 5 — RESUMEN DIARIO
    # ─────────────────────────────────────────
    with tab_resumen:
        st.markdown("#### 📋 Resumen Inteligente del Día")
        st.caption("GPT-4.1 analiza todos los partidos del día y elige los mejores")

        n_partidos = len(partidos_cache)

        if n_partidos > 0:
            st.markdown(
                f"<div style='background:#0d2818;border:1px solid {_VERDE};"
                f"border-radius:8px;padding:10px 16px;margin-bottom:12px;"
                f"font-size:0.85rem;color:{_VERDE};'>"
                f"✅ <b>{n_partidos} partidos disponibles</b> en el cache para analizar</div>",
                unsafe_allow_html=True
            )
        else:
            st.markdown(
                f"<div style='background:#0d1e30;border:1px solid {_AZUL};"
                f"border-radius:8px;padding:10px 16px;margin-bottom:12px;"
                f"font-size:0.85rem;color:#7dd3fc;'>"
                f"📡 Sin partidos en cache. Ve a <b>🗓 Partidos → Próximos 8 días</b> "
                f"y presiona Actualizar primero.</div>",
                unsafe_allow_html=True
            )

        fecha_resumen = st.date_input("Fecha del resumen", value=_dt.date.today(),
                                       key="ia_fecha_resumen")
        filtrar_hoy = st.checkbox("Solo partidos de la fecha seleccionada", value=False,
                                   key="ia_filtrar_hoy")

        partidos_a_analizar = partidos_cache
        if filtrar_hoy and partidos_cache:
            fecha_str = fecha_resumen.isoformat()
            partidos_a_analizar = [
                p for p in partidos_cache
                if p.get("fecha", "") == fecha_str
            ]

        st.caption(f"{len(partidos_a_analizar)} partidos a analizar en el resumen")

        if st.button("📋 Generar resumen del día", key="ia_btn_resumen",
                     disabled=not api_ok, use_container_width=False):
            with st.spinner("🤖 GPT-4.1 analizando todos los partidos..."):
                from motor.asistente_ia import resumen_diario
                resultado = resumen_diario(
                    partidos=partidos_a_analizar if partidos_a_analizar else [],
                    fecha=str(fecha_resumen.strftime("%A %d/%m/%Y"))
                )
            st.markdown("---")
            st.markdown(
                f"<div style='background:#0d1520;border:1px solid #7c3aed;"
                f"border-left:4px solid #7c3aed;border-radius:12px;padding:20px 24px;'>"
                f"<div style='font-size:0.75rem;color:#a78bfa;font-weight:700;"
                f"text-transform:uppercase;letter-spacing:1px;margin-bottom:12px;'>"
                f"📋 Resumen GPT-4.1 · {fecha_resumen.strftime('%d/%m/%Y')}</div>"
                f"<div style='color:#e8eaf0;font-size:0.88rem;line-height:1.7;'>"
                f"{resultado.replace(chr(10), '<br>')}</div></div>",
                unsafe_allow_html=True
            )

        # Botón de exportar si hay resultado guardado
        st.markdown("---")
        st.markdown(
            "<div style='font-size:0.75rem;color:#3a4f70;'>💡 Los análisis generados "
            "no se guardan entre sesiones. Copia el texto si quieres conservarlo.</div>",
            unsafe_allow_html=True
        )
