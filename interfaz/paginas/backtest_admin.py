# -*- coding: utf-8 -*-
"""
Panel de Trazabilidad — Admin.
Compara predicciones del modelo vs resultados reales.
Visualización en tema oscuro, solo para uso interno.
"""
from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

TRACKING_DIR = Path(__file__).resolve().parent.parent.parent / "datos" / "tracking"
PRED_LOG     = TRACKING_DIR / "predicciones_log.jsonl"
RESULTS_LOG  = TRACKING_DIR / "resultados_historico.jsonl"
RESUMEN_PATH = Path(__file__).resolve().parent.parent.parent / "datos" / "procesados" / "backtest_resumen.json"

# ── Paleta ────────────────────────────────────────────────────────────────────
_V = "#00c853"   # verde
_A = "#f59e0b"   # amarillo
_R = "#ef4444"   # rojo
_B = "#7dd3fc"   # azul claro
_P = "#a78bfa"   # violeta
_BG  = "#111827"
_BG2 = "#0d1220"
_BRD = "#1e2a3a"


def _card(titulo: str, valor: str, sub: str = "", color: str = _B) -> str:
    return (
        f"<div style='background:{_BG};border:1px solid {_BRD};border-top:3px solid {color};"
        f"border-radius:10px;padding:14px 16px;text-align:center;'>"
        f"<div style='font-size:0.75rem;color:#5a7a9a;text-transform:uppercase;letter-spacing:1px;"
        f"margin-bottom:6px;'>{titulo}</div>"
        f"<div style='font-size:2rem;font-weight:800;color:{color};'>{valor}</div>"
        f"{'<div style=\"font-size:0.78rem;color:#7a8899;margin-top:4px;\">'+sub+'</div>' if sub else ''}"
        f"</div>"
    )


def _badge(txt: str, color: str) -> str:
    return (
        f"<span style='background:{color}22;border:1px solid {color};color:{color};"
        f"border-radius:5px;padding:2px 8px;font-size:0.75rem;font-weight:700;"
        f"white-space:nowrap;'>{txt}</span>"
    )


def _seccion(titulo: str) -> None:
    st.markdown(
        f"<div style='font-size:0.7rem;color:#5a7a9a;text-transform:uppercase;"
        f"letter-spacing:1.5px;font-weight:700;border-left:3px solid #2a4a6a;"
        f"padding-left:8px;margin:20px 0 10px 0;'>{titulo}</div>",
        unsafe_allow_html=True,
    )


def _color_pct(pct: float) -> str:
    if pct >= 60: return _V
    if pct >= 45: return _A
    return _R


def _cargar_resumen() -> dict:
    if not RESUMEN_PATH.exists():
        return {}
    try:
        return json.loads(RESUMEN_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _total_lineas(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(1 for l in path.read_text(encoding="utf-8").splitlines() if l.strip())


# ── Sección: acciones (cosechar + recalcular) ─────────────────────────────────

def _panel_acciones() -> None:
    _seccion("Acciones")

    # ── Fila 1: botones de acción ─────────────────────────────────────────────
    col1, col2, col3 = st.columns(3)

    with col1:
        st.markdown(
            f"<div style='background:{_BG2};border:1px solid {_BRD};border-top:3px solid {_B};"
            f"border-radius:10px;padding:12px 14px;margin-bottom:8px;'>"
            f"<div style='font-size:0.72rem;color:{_B};font-weight:700;margin-bottom:4px;'>"
            f"📦 DATOS HISTÓRICOS</div>"
            f"<div style='font-size:0.78rem;color:#8a9aaa;'>Añade partidos nuevos del historial CSV "
            f"usando el predictor DC-MLE. Idempotente: omite fixtures ya existentes.</div>"
            f"</div>",
            unsafe_allow_html=True,
        )
        if st.button("⏮ Poblar histórico", use_container_width=True, key="btn_retroactivo"):
            from motor.backtest_retroactivo import poblar_historico
            _prog = st.progress(0, text="Procesando archivos históricos…")
            _log  = st.empty()

            def _cb_retro(pct: int, msg: str) -> None:
                _prog.progress(pct, text=msg)
                _log.markdown(
                    f"<div style='font-size:0.65rem;color:#5a7a9a;font-family:monospace;"
                    f"background:#080c18;border-radius:4px;padding:3px 7px;'>{msg}</div>",
                    unsafe_allow_html=True,
                )

            try:
                res = poblar_historico(progress_cb=_cb_retro)
                if "error" in res:
                    st.error(f"❌ {res['error']}")
                else:
                    st.success(
                        f"✅ Histórico poblado — {res['nuevos']} registros nuevos · "
                        f"{res['revisados']} partidos revisados · "
                        f"{res.get('sin_prediccion', 0)} sin predicción"
                    )
                    with st.spinner("Calculando métricas…"):
                        from motor.backtest_engine import calcular_backtest
                        calcular_backtest(dias=9999)
                    st.rerun()
            except Exception as ex:
                st.error(f"❌ Error: {ex}")

        st.divider()

        # Repoblar completo con DC (borra y reprocesa todo)
        with st.expander("⚠️ Repoblar completo con DC-MLE"):
            st.markdown(
                "<div style='font-size:0.75rem;color:#f59e0b;'>"
                "Borra el historial actual y reprocesa <b>todos</b> los partidos usando "
                "el predictor Dixon-Coles. Mejora las métricas de 2024+ en ~1pp "
                "(sin contar blend de mercado). Tarda ~2-4 min.</div>",
                unsafe_allow_html=True,
            )
            if st.button("🔄 Repoblar con DC (borra historial)", use_container_width=True,
                         key="btn_repoblar_dc", type="secondary"):
                from motor.backtest_retroactivo import poblar_historico
                _prog2 = st.progress(0, text="Borrando historial y reprocesando…")
                _log2  = st.empty()

                def _cb_dc(pct: int, msg: str) -> None:
                    _prog2.progress(pct, text=msg)
                    _log2.markdown(
                        f"<div style='font-size:0.65rem;color:#f59e0b;font-family:monospace;"
                        f"background:#120c00;border-radius:4px;padding:3px 7px;'>{msg}</div>",
                        unsafe_allow_html=True,
                    )

                try:
                    res = poblar_historico(progress_cb=_cb_dc, force=True)
                    if "error" in res:
                        st.error(f"❌ {res['error']}")
                    else:
                        st.success(
                            f"✅ Repoblado con DC — {res['nuevos']} registros · "
                            f"{res.get('sin_prediccion', 0)} sin predicción"
                        )
                        with st.spinner("Calculando métricas…"):
                            from motor.backtest_engine import calcular_backtest
                            calcular_backtest(dias=9999)
                        st.rerun()
                except Exception as ex:
                    st.error(f"❌ Error: {ex}")

    with col2:
        st.markdown(
            f"<div style='background:{_BG2};border:1px solid {_BRD};border-top:3px solid {_V};"
            f"border-radius:10px;padding:12px 14px;margin-bottom:8px;'>"
            f"<div style='font-size:0.72rem;color:{_V};font-weight:700;margin-bottom:4px;'>"
            f"🌾 RESULTADOS RECIENTES</div>"
            f"<div style='font-size:0.78rem;color:#8a9aaa;'>Descarga resultados reales de ESPN "
            f"y cruza con predicciones del log de los últimos N días.</div>"
            f"</div>",
            unsafe_allow_html=True,
        )
        dias = st.number_input("Días atrás a cosechar", min_value=1, max_value=90, value=30, step=1,
                               key="ni_dias_cosechar")
        if st.button("🌾 Cosechar resultados ESPN", use_container_width=True, key="btn_cosechar"):
            from motor.cosechar_resultados import cosechar_resultados
            _prog = st.progress(0, text="Iniciando cosecha…")
            _log  = st.empty()

            def _cb(pct: int, msg: str) -> None:
                _prog.progress(pct, text=msg)
                _log.markdown(
                    f"<div style='font-size:0.65rem;color:#5a8a6a;font-family:monospace;"
                    f"background:#081410;border-radius:4px;padding:3px 7px;'>{msg}</div>",
                    unsafe_allow_html=True,
                )

            try:
                res = cosechar_resultados(dias_atras=int(dias), progress_cb=_cb)
                st.success(
                    f"✅ Cosecha completa — "
                    f"{res['nuevos_resultados']} nuevos · "
                    f"{res['partidos_revisados']} revisados · "
                    f"{res['sin_prediccion']} sin predicción en log"
                )
            except Exception as ex:
                st.error(f"❌ Error: {ex}")

    with col3:
        st.markdown(
            f"<div style='background:{_BG2};border:1px solid {_BRD};border-top:3px solid {_A};"
            f"border-radius:10px;padding:12px 14px;margin-bottom:8px;'>"
            f"<div style='font-size:0.72rem;color:{_A};font-weight:700;margin-bottom:4px;'>"
            f"🧮 CALCULAR MÉTRICAS</div>"
            f"<div style='font-size:0.78rem;color:#8a9aaa;'>Recalcula el dashboard a partir "
            f"de todos los resultados en el log.</div>"
            f"</div>",
            unsafe_allow_html=True,
        )
        dias_bt = st.number_input("Ventana de análisis (días)", min_value=7, max_value=9999, value=9999,
                                  step=30, key="ni_dias_bt",
                                  help="9999 = toda la historia disponible")
        if st.button("🧮 Recalcular métricas", use_container_width=True, key="btn_recalcular"):
            from motor.backtest_engine import calcular_backtest
            with st.spinner("Calculando…"):
                try:
                    r = calcular_backtest(dias=int(dias_bt))
                    total = r.get("global_30d", {}).get("total", 0) or r.get("global_total", {}).get("total", 0)
                    st.success(f"✅ Recalculado — {total:,} partidos analizados")
                    st.rerun()
                except Exception as ex:
                    st.error(f"❌ {ex}")

    # ── Estado del log ────────────────────────────────────────────────────────
    n_pred = _total_lineas(PRED_LOG)
    n_res  = _total_lineas(RESULTS_LOG)
    retro  = sum(
        1 for l in (RESULTS_LOG.read_text(encoding="utf-8").splitlines() if RESULTS_LOG.exists() else [])
        if l.strip() and '"retroactivo' in l
    )
    st.markdown(
        f"<div style='background:{_BG2};border:1px solid {_BRD};border-radius:10px;"
        f"padding:12px 16px;margin-top:4px;display:flex;gap:32px;align-items:center;'>"
        f"<div style='font-size:0.7rem;color:#5a7a9a;text-transform:uppercase;"
        f"letter-spacing:1px;white-space:nowrap;'>Estado del log</div>"
        f"<div style='font-size:0.82rem;'>"
        f"<span style='color:#b0b8cc;'>Predicciones guardadas: </span>"
        f"<span style='color:{_B};font-weight:700;'>{n_pred:,}</span>"
        f"&nbsp;&nbsp;·&nbsp;&nbsp;"
        f"<span style='color:#b0b8cc;'>Resultados: </span>"
        f"<span style='color:{_V};font-weight:700;'>{n_res:,}</span>"
        f"&nbsp;&nbsp;·&nbsp;&nbsp;"
        f"<span style='color:#b0b8cc;'>Retroactivos: </span>"
        f"<span style='color:{_P};font-weight:700;'>{retro:,}</span>"
        f"</div></div>",
        unsafe_allow_html=True,
    )

    # ── Reentrenamiento de modelos ────────────────────────────────────────────
    _seccion("Reentrenar modelos")
    with st.expander("🔁 Reentrenamiento completo de modelos (DC + Poisson + Calibrador)"):
        st.markdown(
            "<div style='font-size:0.78rem;color:#8a9aaa;'>"
            "Descarga CSVs nuevos, reentrena Dixon-Coles (581 equipos, decay 365d), "
            "Poisson bivariado, repuebla el histórico con el predictor mejorado y "
            "reentrena el calibrador de temperatura.<br>"
            "<span style='color:#f59e0b;font-weight:700;'>⏱ ~4-8 minutos</span> — "
            "hacerlo mensualmente o tras cada temporada nueva.</div>",
            unsafe_allow_html=True,
        )
        col_a, col_b = st.columns(2)
        with col_a:
            if st.button("📥 Solo descargar CSVs nuevos", use_container_width=True, key="btn_dl_csv"):
                with st.spinner("Descargando CSVs…"):
                    try:
                        import sys, time
                        from pathlib import Path
                        sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
                        import descargar_y_entrenar as dye
                        archivos = dye.fase_descarga()
                        st.success(f"✅ {len(archivos)} archivos OK")
                    except Exception as ex:
                        st.error(f"❌ {ex}")

        with col_b:
            if st.button("🧠 Reentrenar DC + Poisson + Calibrador", use_container_width=True,
                         key="btn_entrenar_full", type="primary"):
                _prog_e = st.progress(0, text="Iniciando reentrenamiento…")
                _log_e  = st.empty()

                def _upd(pct, msg):
                    _prog_e.progress(pct, text=msg)
                    _log_e.markdown(
                        f"<div style='font-size:0.65rem;color:#a78bfa;font-family:monospace;"
                        f"background:#0c0818;border-radius:4px;padding:3px 7px;'>{msg}</div>",
                        unsafe_allow_html=True,
                    )

                try:
                    import sys
                    from pathlib import Path
                    sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
                    import pandas as pd, descargar_y_entrenar as dye

                    _upd(5, "Cargando datos históricos…")
                    archivos = [p for p in (Path(__file__).resolve().parent.parent.parent / "datos" / "crudos").glob("*.csv")]
                    df_total = dye.fase_carga(archivos)

                    _upd(20, f"Entrenando Dixon-Coles ({len(df_total):,} partidos)…")
                    dye.fase_entrenar_dixon_coles(df_total)

                    _upd(55, "Entrenando Poisson bivariado…")
                    dye.fase_entrenar_poisson(df_total)

                    # Invalidar cache de parámetros
                    _upd(65, "Invalidando cache de parámetros…")
                    try:
                        from motor.predictor_avanzado import recargar_parametros
                        recargar_parametros()
                    except Exception:
                        pass

                    _upd(70, "Repoblando histórico con predictor mejorado…")
                    from motor.backtest_retroactivo import poblar_historico
                    poblar_historico(force=True)

                    _upd(90, "Reentrenando calibrador de temperatura…")
                    import motor.calibrador_global as cal_mod
                    cal_mod._calibrador_cargado = False
                    from motor.calibrador_global import entrenar as entrenar_cal
                    res_cal = entrenar_cal(min_registros=500)

                    _upd(97, "Calculando métricas de backtest…")
                    from motor.backtest_engine import calcular_backtest
                    r_bt = calcular_backtest(dias=9999)
                    acc = r_bt.get("global_total", {}).get("pct_1x2", 0)

                    _upd(100, "Completado")
                    st.success(
                        f"✅ Reentrenamiento completo — "
                        f"Calibrador T={res_cal.get('temperatura', '?')} · "
                        f"Accuracy histórica: {acc}%"
                    )
                    st.rerun()
                except Exception as ex:
                    st.error(f"❌ Error en reentrenamiento: {ex}")
                    import traceback
                    st.code(traceback.format_exc())


# ── Sección: métricas globales ────────────────────────────────────────────────

def _panel_global(resumen: dict) -> None:
    g  = resumen.get("global_30d", {})
    gt = resumen.get("global_total", {})

    # Si la ventana filtrada no tiene datos, caer a global_total
    usando_total = not g.get("total") and gt.get("total")
    g_mostrar = gt if usando_total else g

    if not g_mostrar.get("total"):
        st.markdown(
            f"<div style='background:{_BG2};border:1px solid {_BRD};border-left:4px solid {_A};"
            f"border-radius:10px;padding:16px 20px;'>"
            f"<div style='font-size:1rem;font-weight:700;color:{_A};margin-bottom:6px;'>Sin datos calculados</div>"
            f"<div style='font-size:0.85rem;color:#8a9aaa;'>"
            f"El log tiene resultados pero aún no se calcularon las métricas.<br>"
            f"→ Haz clic en <b style='color:#f0f0f0;'>🧮 Recalcular métricas</b> (dejando la ventana en 9999 días)."
            f"</div></div>",
            unsafe_allow_html=True,
        )
        return

    dias_v = resumen.get("dias_ventana", 30)
    if usando_total:
        label_ventana = f"Todo el histórico ({gt['total']:,} partidos)"
    else:
        label_ventana = f"Últimos {dias_v} días ({g['total']:,} partidos)"

    _seccion(f"Resumen global — {label_ventana}")

    if usando_total:
        st.markdown(
            f"<div style='background:#0a1a0a;border:1px solid #1a3a1a;border-radius:8px;"
            f"padding:8px 14px;font-size:0.8rem;color:#5a9a5a;margin-bottom:12px;'>"
            f"ℹ️ Mostrando datos de todo el histórico porque la ventana de {dias_v} días no tiene registros. "
            f"Para filtrar por fechas, ajusta la ventana y recalcula."
            f"</div>",
            unsafe_allow_html=True,
        )

    cols = st.columns(4)
    data_cards = [
        ("Partidos analizados", f"{g_mostrar['total']:,}",
         f"Ventana: {dias_v} d · Histórico total: {gt.get('total',0):,}", _B),
        ("Acierto 1X2",
         f"{g_mostrar['pct_1x2']}%",
         f"{g_mostrar['aciertos_1x2']} aciertos de {g_mostrar['total']}",
         _color_pct(g_mostrar["pct_1x2"])),
        ("Acierto Over/Under",
         f"{g_mostrar['pct_ou']}%",
         f"{g_mostrar['aciertos_ou']} de {g_mostrar['total']}",
         _color_pct(g_mostrar["pct_ou"])),
        ("Acierto BTTS",
         f"{g_mostrar['pct_btts']}%",
         f"{g_mostrar['aciertos_btts']} de {g_mostrar['total']}",
         _color_pct(g_mostrar["pct_btts"])),
    ]
    for col, (tit, val, sub, col_) in zip(cols, data_cards):
        with col:
            st.markdown(_card(tit, val, sub, col_), unsafe_allow_html=True)

    st.markdown("<div style='height:10px;'></div>", unsafe_allow_html=True)

    c1, c2 = st.columns(2)
    with c1:
        brier = g_mostrar.get("brier_medio", 0)
        brier_color = _V if brier < 0.20 else (_A if brier < 0.25 else _R)
        st.markdown(
            f"<div style='background:{_BG};border:1px solid {_BRD};border-radius:10px;padding:14px;'>"
            f"<div style='font-size:0.72rem;color:#5a7a9a;text-transform:uppercase;letter-spacing:1px;"
            f"margin-bottom:10px;'>Brier Score — qué tan bien calibradas están las probabilidades</div>"
            f"<div style='font-size:1.8rem;font-weight:800;color:{brier_color};'>{brier:.4f}</div>"
            f"<div style='font-size:0.75rem;color:#7a8899;margin-top:4px;'>"
            f"{'✅ Bueno' if brier < 0.20 else ('⚠️ Aceptable' if brier < 0.25 else '❌ Mejorable')} "
            f"· Referencia: &lt;0.20 bueno · &lt;0.25 aceptable · &gt;0.25 mejorable</div>"
            f"</div>",
            unsafe_allow_html=True,
        )
    with c2:
        dist_p = resumen.get("distribucion_pred", {})
        dist_r = resumen.get("distribucion_real", {})
        n = g_mostrar["total"] or 1
        st.markdown(
            f"<div style='background:{_BG};border:1px solid {_BRD};border-radius:10px;padding:14px;'>"
            f"<div style='font-size:0.72rem;color:#5a7a9a;text-transform:uppercase;letter-spacing:1px;"
            f"margin-bottom:10px;'>¿Qué predijo el modelo vs qué pasó en realidad?</div>"
            f"<div style='display:grid;grid-template-columns:auto 1fr 1fr;gap:6px 12px;font-size:0.8rem;'>"
            f"<span style='color:#5a7a9a;font-weight:600;'></span>"
            f"<span style='color:#5a7a9a;font-weight:600;'>Predicho</span>"
            f"<span style='color:#5a7a9a;font-weight:600;'>Real</span>"
            + "".join(
                f"<span style='color:#b0b8cc;'>{lbl}</span>"
                f"<span style='color:{col_};font-weight:700;'>{dist_p.get(k,0)} ({dist_p.get(k,0)/n*100:.0f}%)</span>"
                f"<span style='color:{col_};font-weight:700;'>{dist_r.get(k,0)} ({dist_r.get(k,0)/n*100:.0f}%)</span>"
                for k, lbl, col_ in [("1","Local gana",_V),("x","Empate",_A),("2","Visitante gana",_R)]
            ) +
            f"</div></div>",
            unsafe_allow_html=True,
        )


# ── Sección: calibración ──────────────────────────────────────────────────────

def _panel_calibracion(resumen: dict) -> None:
    cal = resumen.get("calibracion", [])
    if not cal:
        return

    _seccion("Calibración del modelo")
    st.markdown(
        "<div style='font-size:0.8rem;color:#7a8899;margin-bottom:12px;'>"
        "Un modelo bien calibrado tiene <b style='color:#b0b8cc;'>Tasa Real ≈ Probabilidad Predicha</b>. "
        "Si la tasa real es menor, el modelo sobreestima; si es mayor, subestima.</div>",
        unsafe_allow_html=True,
    )

    # Tabla de calibración
    filas = ""
    for b in cal:
        diff = b["diferencia"]
        col_diff = _V if abs(diff) <= 5 else (_A if abs(diff) <= 12 else _R)
        signo = "+" if diff > 0 else ""
        filas += (
            f"<tr>"
            f"<td style='padding:8px 12px;color:#b0b8cc;font-weight:600;'>{b['rango']}</td>"
            f"<td style='padding:8px 12px;text-align:center;color:#7a8899;'>{b['total']}</td>"
            f"<td style='padding:8px 12px;text-align:center;color:#7a8899;'>{b['aciertos']}</td>"
            f"<td style='padding:8px 12px;text-align:center;color:{_B};font-weight:700;'>{b['tasa_esperada']:.0f}%</td>"
            f"<td style='padding:8px 12px;text-align:center;color:{_color_pct(b['tasa_real'])};font-weight:700;'>{b['tasa_real']}%</td>"
            f"<td style='padding:8px 12px;text-align:center;color:{col_diff};font-weight:700;'>{signo}{diff}%</td>"
            f"</tr>"
        )

    st.markdown(
        f"<div style='background:{_BG};border:1px solid {_BRD};border-radius:10px;overflow:hidden;'>"
        f"<table style='width:100%;border-collapse:collapse;font-size:0.83rem;'>"
        f"<thead><tr style='background:{_BG2};border-bottom:1px solid {_BRD};'>"
        f"<th style='padding:10px 12px;text-align:left;color:#5a7a9a;text-transform:uppercase;"
        f"letter-spacing:1px;font-size:0.68rem;'>Prob. predicha</th>"
        f"<th style='padding:10px 12px;text-align:center;color:#5a7a9a;font-size:0.68rem;'>Partidos</th>"
        f"<th style='padding:10px 12px;text-align:center;color:#5a7a9a;font-size:0.68rem;'>Aciertos</th>"
        f"<th style='padding:10px 12px;text-align:center;color:#5a7a9a;font-size:0.68rem;'>Esperado</th>"
        f"<th style='padding:10px 12px;text-align:center;color:#5a7a9a;font-size:0.68rem;'>Tasa real</th>"
        f"<th style='padding:10px 12px;text-align:center;color:#5a7a9a;font-size:0.68rem;'>Diferencia</th>"
        f"</tr></thead><tbody>{filas}</tbody></table></div>",
        unsafe_allow_html=True,
    )


# ── Sección: por nivel de confianza ──────────────────────────────────────────

def _panel_confianza(resumen: dict) -> None:
    pc = resumen.get("por_confianza", {})
    if not pc:
        return

    _seccion("Accuracy por nivel de confianza del modelo")
    cols = st.columns(3)
    config = [("alta", "⚡ Alta", _V), ("media", "⚠️ Media", _A), ("baja", "🔴 Baja", _R)]
    for col, (key, lbl, color) in zip(cols, config):
        m = pc.get(key, {})
        with col:
            st.markdown(
                f"<div style='background:{_BG};border:1px solid {color}55;border-top:3px solid {color};"
                f"border-radius:10px;padding:14px;'>"
                f"<div style='font-size:0.82rem;color:{color};font-weight:700;margin-bottom:12px;'>{lbl}</div>"
                f"<div style='display:flex;justify-content:space-between;margin-bottom:6px;'>"
                f"<span style='color:#7a8899;font-size:0.8rem;'>Partidos</span>"
                f"<span style='color:#b0b8cc;font-weight:700;'>{m.get('total',0)}</span></div>"
                f"<div style='display:flex;justify-content:space-between;margin-bottom:6px;'>"
                f"<span style='color:#7a8899;font-size:0.8rem;'>Acierto 1X2</span>"
                f"<span style='color:{_color_pct(m.get('pct_1x2',0))};font-weight:800;font-size:1.1rem;'>"
                f"{m.get('pct_1x2',0)}%</span></div>"
                f"<div style='display:flex;justify-content:space-between;margin-bottom:6px;'>"
                f"<span style='color:#7a8899;font-size:0.8rem;'>Over/Under</span>"
                f"<span style='color:{_color_pct(m.get('pct_ou',0))};font-weight:700;'>{m.get('pct_ou',0)}%</span></div>"
                f"<div style='display:flex;justify-content:space-between;'>"
                f"<span style='color:#7a8899;font-size:0.8rem;'>BTTS</span>"
                f"<span style='color:{_color_pct(m.get('pct_btts',0))};font-weight:700;'>{m.get('pct_btts',0)}%</span></div>"
                f"</div>",
                unsafe_allow_html=True,
            )


# ── Sección: por liga ─────────────────────────────────────────────────────────

def _panel_por_liga(resumen: dict) -> None:
    pl = resumen.get("por_liga", {})
    if not pl:
        return

    _seccion("Accuracy por liga")
    filas = ""
    for liga, m in sorted(pl.items(), key=lambda x: -x[1].get("pct_1x2", 0)):
        pct = m.get("pct_1x2", 0)
        pct_ou = m.get("pct_ou", 0)
        brier = m.get("brier_medio", 0)
        col_p = _color_pct(pct)
        filas += (
            f"<tr style='border-bottom:1px solid {_BRD};'>"
            f"<td style='padding:8px 12px;color:#b0b8cc;'>{liga}</td>"
            f"<td style='padding:8px 12px;text-align:center;color:#7a8899;'>{m['total']}</td>"
            f"<td style='padding:8px 12px;text-align:center;'>"
            f"<span style='color:{col_p};font-weight:800;font-size:0.9rem;'>{pct}%</span></td>"
            f"<td style='padding:8px 12px;text-align:center;color:{_color_pct(pct_ou)};font-weight:700;'>{pct_ou}%</td>"
            f"<td style='padding:8px 12px;text-align:center;color:#7a8899;font-size:0.8rem;'>{brier:.4f}</td>"
            f"</tr>"
        )

    st.markdown(
        f"<div style='background:{_BG};border:1px solid {_BRD};border-radius:10px;overflow:hidden;"
        f"max-height:400px;overflow-y:auto;'>"
        f"<table style='width:100%;border-collapse:collapse;font-size:0.83rem;'>"
        f"<thead><tr style='background:{_BG2};position:sticky;top:0;'>"
        f"<th style='padding:10px 12px;text-align:left;color:#5a7a9a;font-size:0.7rem;text-transform:uppercase;letter-spacing:1px;'>Liga</th>"
        f"<th style='padding:10px 12px;text-align:center;color:#5a7a9a;font-size:0.7rem;'>Partidos</th>"
        f"<th style='padding:10px 12px;text-align:center;color:#5a7a9a;font-size:0.7rem;'>1X2</th>"
        f"<th style='padding:10px 12px;text-align:center;color:#5a7a9a;font-size:0.7rem;'>Over/Under</th>"
        f"<th style='padding:10px 12px;text-align:center;color:#5a7a9a;font-size:0.7rem;'>Brier</th>"
        f"</tr></thead><tbody>{filas}</tbody></table></div>",
        unsafe_allow_html=True,
    )


# ── Sección: sorpresas ────────────────────────────────────────────────────────

def _panel_sorpresas(resumen: dict) -> None:
    sorpresas = resumen.get("sorpresas", [])
    if not sorpresas:
        return

    _seccion("Sorpresas — alta confianza, resultado incorrecto")
    st.markdown(
        "<div style='font-size:0.8rem;color:#7a8899;margin-bottom:10px;'>"
        "Partidos donde el modelo predijo con ≥70% y falló. Útil para detectar sesgos.</div>",
        unsafe_allow_html=True,
    )
    filas = ""
    for r in sorpresas:
        pl_s = int(r.get("pl", 0) * 100)
        pe_s = int(r.get("pe", 0) * 100)
        pv_s = int(r.get("pv", 0) * 100)
        prob_r = int(r.get("prob_resultado_real", 0) * 100)
        pred = r.get("predicho_1x2", "?").upper()
        real = r.get("resultado_real", "?").upper()
        map_lbl = {"1": "Local", "X": "Empate", "2": "Visit."}
        filas += (
            f"<tr style='border-bottom:1px solid {_BRD};'>"
            f"<td style='padding:7px 10px;font-size:0.72rem;color:#7a8899;'>{r.get('liga','')}</td>"
            f"<td style='padding:7px 10px;font-size:0.72rem;color:#b0b8cc;'>"
            f"{r.get('local','')} vs {r.get('visitante','')}</td>"
            f"<td style='padding:7px 10px;font-size:0.72rem;color:#7a8899;'>{r.get('fecha','')}</td>"
            f"<td style='padding:7px 10px;text-align:center;'>"
            f"<span style='color:#7a8899;font-size:0.72rem;'>L{pl_s}% E{pe_s}% V{pv_s}%</span></td>"
            f"<td style='padding:7px 10px;text-align:center;'>"
            f"{_badge(map_lbl.get(pred, pred), _A)}</td>"
            f"<td style='padding:7px 10px;text-align:center;'>"
            f"{_badge(map_lbl.get(real, real), _R)}</td>"
            f"<td style='padding:7px 10px;text-align:center;font-size:0.78rem;"
            f"color:{_R};font-weight:700;'>{prob_r}%</td>"
            f"</tr>"
        )

    st.markdown(
        f"<div style='background:{_BG};border:1px solid {_BRD};border-radius:10px;overflow:hidden;'>"
        f"<table style='width:100%;border-collapse:collapse;font-size:0.82rem;'>"
        f"<thead><tr style='background:{_BG2};border-bottom:1px solid {_BRD};'>"
        f"<th style='padding:8px 10px;text-align:left;color:#5a7a9a;font-size:0.68rem;'>Liga</th>"
        f"<th style='padding:8px 10px;text-align:left;color:#5a7a9a;font-size:0.68rem;'>Partido</th>"
        f"<th style='padding:8px 10px;color:#5a7a9a;font-size:0.68rem;'>Fecha</th>"
        f"<th style='padding:8px 10px;text-align:center;color:#5a7a9a;font-size:0.68rem;'>Probabilidades</th>"
        f"<th style='padding:8px 10px;text-align:center;color:#5a7a9a;font-size:0.68rem;'>Predicho</th>"
        f"<th style='padding:8px 10px;text-align:center;color:#5a7a9a;font-size:0.68rem;'>Real</th>"
        f"<th style='padding:8px 10px;text-align:center;color:#5a7a9a;font-size:0.68rem;'>Prob. real</th>"
        f"</tr></thead><tbody>{filas}</tbody></table></div>",
        unsafe_allow_html=True,
    )


# ── Sección: serie temporal ───────────────────────────────────────────────────

def _panel_serie_temporal(resumen: dict) -> None:
    serie = resumen.get("serie_temporal", [])
    if not serie:
        return

    _seccion("Evolución del acierto (por fecha)")
    import pandas as pd

    df = pd.DataFrame(serie)
    if df.empty or "pct" not in df.columns:
        return

    df["fecha"] = pd.to_datetime(df["fecha"])
    df = df.sort_values("fecha")

    st.markdown(
        "<div style='background:#111827;border:1px solid #1e2a3a;border-radius:10px;"
        "padding:16px;margin-bottom:6px;'>",
        unsafe_allow_html=True,
    )
    st.line_chart(
        df.set_index("fecha")[["pct"]].rename(columns={"pct": "Acierto 1X2 (%)"}),
        color=["#00c853"],
        height=200,
    )
    st.markdown("</div>", unsafe_allow_html=True)

    # Mini tabla resumen de las últimas 10 fechas
    ultimas = df.tail(10)[["fecha", "total", "aciertos", "pct"]].copy()
    ultimas["fecha"] = ultimas["fecha"].dt.strftime("%d/%m")
    ultimas.columns = ["Fecha", "Partidos", "Aciertos", "% Acierto"]
    st.dataframe(
        ultimas.style.background_gradient(subset=["% Acierto"], cmap="RdYlGn", vmin=30, vmax=75),
        use_container_width=True,
        hide_index=True,
    )


# ── Entry point ───────────────────────────────────────────────────────────────

def mostrar_backtest_admin() -> None:
    st.markdown(
        "<div style='font-size:0.82rem;color:#7a8899;margin-bottom:4px;'>"
        "Trazabilidad interna — predicciones vs resultados reales · Solo admin</div>",
        unsafe_allow_html=True,
    )

    resumen = _cargar_resumen()

    _panel_acciones()

    if not resumen:
        st.markdown(
            f"<div style='background:{_BG2};border:1px dashed {_BRD};border-radius:12px;"
            f"padding:40px;text-align:center;margin-top:20px;'>"
            f"<div style='font-size:2rem;margin-bottom:12px;'>📊</div>"
            f"<div style='color:#b0b8cc;font-size:1rem;font-weight:600;margin-bottom:8px;'>"
            f"Sin datos de backtest aún</div>"
            f"<div style='color:#4a5a6a;font-size:0.82rem;line-height:1.7;'>"
            f"1. Asegúrate de que el scraper haya corrido al menos una vez (guarda el log de predicciones)<br>"
            f"2. Presiona <b style='color:#b0b8cc;'>Cosechar resultados ESPN</b> para traer partidos completados<br>"
            f"3. Presiona <b style='color:#b0b8cc;'>Recalcular métricas</b> para generar el análisis</div></div>",
            unsafe_allow_html=True,
        )
        return

    _panel_global(resumen)
    _panel_calibracion(resumen)
    _panel_confianza(resumen)
    _panel_por_liga(resumen)
    _panel_sorpresas(resumen)
    _panel_serie_temporal(resumen)

    # Timestamp
    calc_en = resumen.get("calculado_en", "")[:19].replace("T", " ")
    st.markdown(
        f"<div style='font-size:0.65rem;color:#2a3a50;text-align:right;margin-top:16px;'>"
        f"Último cálculo: {calc_en} UTC</div>",
        unsafe_allow_html=True,
    )
