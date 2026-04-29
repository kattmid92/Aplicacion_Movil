# ruff: noqa: E402
"""
Script automatizado: Descarga históricos 2016-2026 de ligas europeas
y entrena los modelos Dixon-Coles y Poisson Bivariado.
Versión 3: 8 ligas europeas via football-data.co.uk (CSV gratuitos).

Nota: Champions League, Copa Libertadores, Copa América, Mundial y Liga 1 Perú
NO están disponibles como CSV históricos gratuitos — se usan solo para datos
en vivo via API-Football.

Uso:
    python scripts/datos/descargar_y_entrenar.py
"""

import argparse
import sys
import time
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from motor.rutas_datos import (
    ANIO_INCREMENTAL_ACTUAL,
    API_FOOTBALL_HISTORICO_DIR,
    directorio_football_data_temporada,
    ensure_data_dirs,
    iter_csv_api_football,
    iter_csv_football_data,
    temporada_codigo_actual,
    temporadas_codigo_entre,
)

# Forzar salida UTF-8 en Windows para evitar errores con caracteres especiales.
try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# ══════════════════════════════════════════════
# CONFIGURACIÓN
# ══════════════════════════════════════════════

SCRAPER_NOMBRE = "football_data_historico"
LIGAS_CSV = ["E0", "SP1", "I1", "D1", "F1", "P1", "B1", "N1"]
NOMBRES_LIGAS = {
    "E0":  "Premier League (Inglaterra)",
    "SP1": "La Liga (España)",
    "I1":  "Serie A (Italia)",
    "D1":  "Bundesliga (Alemania)",
    "F1":  "Ligue 1 (Francia)",
    "P1":  "Primeira Liga (Portugal)",
    "B1":  "Jupiler League (Bélgica)",
    "N1":  "Eredivisie (Países Bajos)",
}


def _temporada_csv_actual(hoy: date | None = None) -> str:
    hoy = hoy or date.today()
    if hoy.month >= 7:
        return f"{str(hoy.year)[2:]}{str(hoy.year + 1)[2:]}"
    return f"{str(hoy.year - 1)[2:]}{str(hoy.year)[2:]}"


def _temporadas_csv_desde_2016(hoy: date | None = None) -> list[str]:
    hoy = hoy or date.today()
    temporada_final = _temporada_csv_actual(hoy)
    temporadas = []
    anio = 2016
    while True:
        temporada = f"{str(anio)[2:]}{str(anio + 1)[2:]}"
        temporadas.append(temporada)
        if temporada == temporada_final:
            break
        anio += 1
    return temporadas


TEMPORADA_ACTUAL = temporada_codigo_actual()


def _parse_fecha(valor: str) -> date:
    try:
        return date.fromisoformat(valor)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Usa formato YYYY-MM-DD") from exc


def _temporadas_objetivo(args: argparse.Namespace) -> list[str]:
    if args.temporada:
        return [str(args.temporada).strip()]
    if args.desde or args.hasta:
        desde = args.desde or date(ANIO_INCREMENTAL_ACTUAL, 1, 1)
        hasta = args.hasta or date.today()
        return temporadas_codigo_entre(desde, hasta)
    if args.historico_completo or not args.solo_actual:
        return _temporadas_csv_desde_2016()
    return [TEMPORADA_ACTUAL]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Entrena modelos usando historicos congelados e incremental actual."
    )
    parser.add_argument("--desde", type=_parse_fecha, help="Fecha inicial explicita YYYY-MM-DD")
    parser.add_argument("--hasta", type=_parse_fecha, help="Fecha final explicita YYYY-MM-DD")
    parser.add_argument("--temporada", help="Temporada football-data explicita, ejemplo 2526")
    parser.add_argument(
        "--solo-actual",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Por defecto solo descarga la temporada incremental actual.",
    )
    parser.add_argument(
        "--historico-completo",
        action="store_true",
        help="Descarga historico 2016-actual de forma explicita.",
    )
    parser.add_argument("--forzar", action="store_true", help="Redescarga aunque exista el CSV.")
    return parser.parse_args()


def args_default() -> argparse.Namespace:
    """Argumentos seguros para uso interno sin leer sys.argv de Streamlit."""
    return argparse.Namespace(
        desde=None,
        hasta=None,
        temporada=None,
        solo_actual=True,
        historico_completo=False,
        forzar=False,
    )


def separador(titulo):
    print(f"\n{'═'*60}\n  {titulo}\n{'═'*60}")


# Archivos CSV adicionales descargados via API
ARCHIVOS_API = [
    "Champions_League_historico.csv",
    "Europa_League_historico.csv",
    "Copa_Libertadores_historico.csv",
    "Copa_Sudamericana_historico.csv",
    "Liga1_Peru_historico.csv",
    "Copa_America_historico.csv",
    "Mundial_historico.csv",
]


# ══════════════════════════════════════════════
# FASE 1 — DESCARGA CSV
# ══════════════════════════════════════════════
def fase_descarga(args: argparse.Namespace) -> list[Path]:
    from ingesta_datos.scraper_respaldo import descargar_datos_futbol
    temporadas = _temporadas_objetivo(args)
    separador("FASE 1 - DESCARGA FOOTBALL-DATA")
    print(f"  Scraper: {SCRAPER_NOMBRE}")
    print(f"  Temporadas objetivo: {temporadas[0]} -> {temporadas[-1]}")
    ensure_data_dirs()

    exitosos, fallidos = [], []

    for liga in LIGAS_CSV:
        print(f"\n  📥 {NOMBRES_LIGAS[liga]}")
        for temporada in temporadas:
            directorio_destino = directorio_football_data_temporada(temporada)
            nombre  = f"{liga}_{temporada}.csv"
            destino = directorio_destino / nombre

            if destino.exists() and destino.stat().st_size > 1024 and not args.forzar:
                print(f"     ✓ {nombre} (ya existe)")
                exitosos.append(destino)
                continue

            print(f"     ↓ {nombre}... ", end="", flush=True)
            try:
                descargar_datos_futbol(
                    liga,
                    temporada,
                    str(directorio_destino),
                    1.0,
                    args.forzar,
                )
                print("OK ✓")
                exitosos.append(destino)
            except Exception as e:
                print(f"ERROR ✗ ({e})")
                fallidos.append(nombre)
            time.sleep(0.3)

    print(f"\n  ✅ {len(exitosos)} archivos OK, {len(fallidos)} errores")
    if fallidos:
        print(f"  ⚠️  Fallidos: {', '.join(fallidos)}")
    return exitosos


# ══════════════════════════════════════════════
# FASE 1B — UNDERSTAT xG (scraping gratuito)
# ══════════════════════════════════════════════
def fase_understat(args: argparse.Namespace):
    separador("FASE 1B — DESCARGANDO xG (understat.com)")
    try:
        import sys as _sys
        _sys.path.insert(0, str(Path(__file__).resolve().parent))
        from scrapers.understat import descargar_todo, LIGAS_UNDERSTAT

        temporadas = (
            [str(y) for y in range(2018, ANIO_INCREMENTAL_ACTUAL + 1)]
            if args.historico_completo or not args.solo_actual
            else [str(ANIO_INCREMENTAL_ACTUAL)]
        )
        print(f"  Ligas: {', '.join(LIGAS_UNDERSTAT.keys())}")
        print(f"  Temporadas: {temporadas[0]} -> {temporadas[-1]}")

        def cb(msg):
            print(msg)

        res = descargar_todo(temporadas=temporadas, progress_cb=cb)
        print(f"\n  xG descargados: {res['guardados']} | omitidos: {res['omitidos']} | errores: {res['errores']}")
    except Exception as e:
        print(f"  Aviso Understat: {e}")
        print("  Continua sin datos xG (modelo sigue funcionando)")


# ══════════════════════════════════════════════
# FASE 1C — FBREF xG (ligas no cubiertas por Understat)
# ══════════════════════════════════════════════
def fase_fbref(args: argparse.Namespace):
    separador("FASE 1C — DESCARGANDO xG FBref (Championship, Eredivisie, etc.)")
    try:
        from scrapers.fbref import descargar_todo as fbref_dl
        temporadas = (
            list(range(2020, ANIO_INCREMENTAL_ACTUAL + 1))
            if args.historico_completo or not args.solo_actual
            else [ANIO_INCREMENTAL_ACTUAL]
        )
        print(f"  Temporadas: {temporadas[0]}-{temporadas[-1]}")

        def cb(msg):
            print(f"  {msg}")

        res = fbref_dl(temporadas=temporadas, progress_cb=cb)
        ok  = sum(1 for v in res.values() if v.get("ok"))
        err = sum(1 for v in res.values() if not v.get("ok"))
        print(f"\n  FBref: {ok} ligas OK, {err} errores")
    except Exception as e:
        print(f"  Aviso FBref: {e}")
        print("  Continua sin datos FBref")


# ══════════════════════════════════════════════
# FASE 1D — TABLAS ESPN (posiciones actuales)
# ══════════════════════════════════════════════
def fase_tabla_espn():
    separador("FASE 1D — DESCARGANDO TABLAS ESPN (posiciones actuales)")
    try:
        from scrapers.tabla_espn import descargar_todas
        print("  Descargando tablas de posiciones...")

        def cb(msg):
            print(f"  {msg}")

        res = descargar_todas(progress_cb=cb)
        ok  = sum(1 for v in res.values() if v)
        total = len(res)
        print(f"\n  ESPN tablas: {ok}/{total} ligas descargadas")
    except Exception as e:
        print(f"  Aviso ESPN tablas: {e}")
        print("  Continua sin datos de posición en tabla")


def fase_lesiones_espn():
    separador("FASE 1E - DESCARGANDO LESIONES ESPN")
    try:
        from scrapers.lesiones_espn import descargar_todas

        def cb(msg):
            print(f"  {msg}")

        res = descargar_todas(progress_cb=cb)
        print(
            f"  Lesiones ESPN: ligas={res.get('ligas', 0)} "
            f"equipos={res.get('equipos', 0)} lesiones={res.get('lesiones', 0)} "
            f"errores={res.get('errores', 0)}"
        )
    except Exception as e:
        print(f"  Aviso lesiones ESPN: {e}")
        print("  Continua sin datos de lesiones")


def fase_xg_estimativo():
    separador("FASE 1F - ENTRENANDO xG ESTIMATIVO")
    try:
        from motor.xg_estimativo import entrenar
        res = entrenar(min_muestras=500)
        if "error" in res:
            print(f"  Aviso xG estimativo: {res['error']}")
            print("  Continua con proxy CSV")
        else:
            print(
                f"  xG estimativo entrenado: n={res.get('n', 0):,} "
                f"R2={res.get('r2', 0):.3f} MAE={res.get('mae', 0):.3f}"
            )
    except Exception as e:
        print(f"  Aviso xG estimativo: {e}")
        print("  Continua con proxy CSV")


# ══════════════════════════════════════════════
# FASE 2 — CARGA Y UNIFICACIÓN
# ══════════════════════════════════════════════
def fase_carga(archivos: list[Path] | None = None):
    import pandas as pd
    from ingesta_datos.cargador_csv import cargar_csv
    separador("FASE 2 — PROCESANDO DATOS")

    frames = []
    archivos_entrenamiento = archivos or iter_csv_football_data()
    print(f"  CSV football-data disponibles: {len(archivos_entrenamiento)}")
    for archivo in archivos_entrenamiento:
        if not archivo.exists():
            continue
        try:
            df = cargar_csv(str(archivo))
            partes = archivo.stem.split("_")
            df["liga_id"]   = NOMBRES_LIGAS.get(partes[0], partes[0])
            df["temporada"] = partes[1] if len(partes) > 1 else "?"
            frames.append(df)
            print(f"  ✓ {archivo.name}: {len(df)} partidos")
        except Exception as e:
            print(f"  ✗ {archivo.name}: {e}")

    # Cargar CSV adicionales de API-Football
    print("\n  🌐 Cargando datos de API-Football...")
    api_files = [p for p in iter_csv_api_football() if p.name in ARCHIVOS_API or p.name.endswith("_2026.csv")]
    if not api_files:
        print(f"  ⚠️  Sin CSV API-Football en {API_FOOTBALL_HISTORICO_DIR}")
    for archivo in api_files:
        try:
            df = pd.read_csv(archivo)
            df["fecha_utc"] = pd.to_datetime(df["fecha_utc"], errors="coerce")
            frames.append(df)
            print(f"  ✓ {archivo.name}: {len(df)} partidos")
        except Exception as e:
            print(f"  ✗ {archivo.name}: {e}")

    if not frames:
        print("  ❌ No hay datos.")
        sys.exit(1)

    df = pd.concat(frames, ignore_index=True)
    df["fecha_utc"] = pd.to_datetime(df["fecha_utc"], dayfirst=True, errors="coerce")
    df = df.dropna(subset=["fecha_utc", "goles_local", "goles_visitante"])
    df["goles_local"]     = df["goles_local"].astype(int)
    df["goles_visitante"] = df["goles_visitante"].astype(int)
    df = df.sort_values("fecha_utc").reset_index(drop=True)

    print(f"\n  📊 Total: {len(df):,} partidos")
    print(f"  📅 {df['fecha_utc'].min().date()} → {df['fecha_utc'].max().date()}")
    ligas = sorted(df['liga_id'].unique())
    print(f"  🏆 Ligas ({len(ligas)}): {', '.join(ligas)}")
    return df


# ══════════════════════════════════════════════
# FASE 3 — DIXON-COLES CON DECAY TEMPORAL
# ══════════════════════════════════════════════
def fase_entrenar_dixon_coles(df):
    import numpy as np
    import json
    from scipy.optimize import minimize
    from scipy.stats import poisson

    separador("FASE 3 — ENTRENANDO DIXON-COLES (decay temporal, todos los datos)")

    # Usar TODOS los datos con decay temporal (half-life=365 días)
    # Los partidos recientes pesan más; los antiguos contribuyen con la cobertura de equipos.
    df_r = df.copy().reset_index(drop=True)
    print(f"  📉 Partidos: {len(df_r):,} (histórico completo con decay temporal)")

    fecha_col = "fecha_utc" if "fecha_utc" in df_r.columns else "fecha"
    equipos = sorted(set(df_r["equipo_local_id"]) | set(df_r["equipo_visitante_id"]))
    idx = {e: i for i, e in enumerate(equipos)}
    n   = len(equipos)
    print(f"  📋 Equipos: {n}")

    h_idx = np.array([idx[e] for e in df_r["equipo_local_id"]])
    a_idx = np.array([idx[e] for e in df_r["equipo_visitante_id"]])
    gh    = df_r["goles_local"].values.astype(int)
    ga    = df_r["goles_visitante"].values.astype(int)

    # Pesos por decay temporal (half-life=365 días)
    import pandas as pd
    fechas = pd.to_datetime(df_r[fecha_col], errors="coerce")
    fecha_max = fechas.max()
    delta_dias = (fecha_max - fechas).dt.days.fillna(0).values.astype(float)
    half_life  = 365.0
    pesos = np.exp(-np.log(2) * delta_dias / half_life)
    pesos = pesos / pesos.mean()  # normalizar

    def tau_vec(gh, ga, lam, mu, rho):
        t = np.ones(len(gh))
        m00 = (gh == 0) & (ga == 0)
        m01 = (gh == 0) & (ga == 1)
        m10 = (gh == 1) & (ga == 0)
        m11 = (gh == 1) & (ga == 1)
        t[m00] = 1 - lam[m00]*mu[m00]*rho
        t[m01] = 1 + lam[m01]*rho
        t[m10] = 1 + mu[m10]*rho
        t[m11] = 1 - rho
        return np.clip(t, 1e-9, None)

    def log_verosimilitud(params):
        atq  = params[:n]
        dfs  = params[n:2*n]
        vent = params[2*n]
        rho  = params[2*n+1]
        lam  = np.exp(atq[h_idx] - dfs[a_idx] + vent)
        mu   = np.exp(atq[a_idx] - dfs[h_idx])
        t    = tau_vec(gh, ga, lam, mu, rho)
        ll   = np.log(t) + poisson.logpmf(gh, lam) + poisson.logpmf(ga, mu)
        return -(pesos * ll).sum()

    x0  = np.concatenate([np.zeros(n), np.zeros(n), [0.20], [-0.08]])
    print("  ⚙️  Optimizando (~60-120 seg)...")
    t0  = time.time()
    res = minimize(log_verosimilitud, x0, method="L-BFGS-B",
                   bounds=[(-4, 4)]*n + [(-4, 4)]*n + [(0.0, 0.6)] + [(-0.5, 0.5)],
                   options={"maxiter": 800, "ftol": 1e-8, "gtol": 1e-6})
    print(f"  ✅ Convergencia={res.success} en {time.time()-t0:.1f}s, log-L={-res.fun:.1f}")

    params    = res.x
    resultado = {
        "equipos":           equipos,
        "ataque":            dict(zip(equipos, params[:n].tolist())),
        "defensa":           dict(zip(equipos, params[n:2*n].tolist())),
        "ventaja_local":     float(params[2*n]),
        "rho":               float(params[2*n+1]),
        "convergencia":      bool(res.success),
        "log_verosimilitud": float(-res.fun),
        "half_life_dias":    int(half_life),
        "n_partidos":        int(len(df_r)),
    }

    Path("datos").mkdir(exist_ok=True)
    with open("datos/parametros_dixon_coles.json", "w", encoding="utf-8") as f:
        json.dump(resultado, f, ensure_ascii=False, indent=2)
    print(f"  💾 Guardado: datos/parametros_dixon_coles.json ({n} equipos)")
    print(f"  📈 gamma={params[2*n]:.4f}, rho={params[2*n+1]:.4f}")

    top5 = sorted(resultado["ataque"].items(), key=lambda x: x[1], reverse=True)[:5]
    print("\n  🏅 Top 5 ataque:")
    for eq, v in top5:
        print(f"     {eq:30s}  α={v:.3f}")
    return resultado


# ══════════════════════════════════════════════
# FASE 4 — POISSON BIVARIADO
# ══════════════════════════════════════════════
def fase_entrenar_poisson(df):
    import json
    separador("FASE 4 — ENTRENANDO POISSON BIVARIADO")

    df_r = df[["equipo_local_id", "equipo_visitante_id",
               "goles_local", "goles_visitante", "liga_id"]].dropna()

    ataque  = df_r.groupby("equipo_local_id")["goles_local"].mean()
    defensa = df_r.groupby("equipo_visitante_id")["goles_visitante"].mean()
    vent    = float(df_r["goles_local"].mean() - df_r["goles_visitante"].mean())

    print("\n  📊 Media goles por liga:")
    stats = df_r.groupby("liga_id")["goles_local"].agg(["mean", "std"]).round(3)
    for liga, row in stats.iterrows():
        print(f"     {liga}: media={row['mean']:.2f}, std={row['std']:.2f}")

    resultado = {
        "tasa_ataque":   ataque.to_dict(),
        "tasa_defensa":  defensa.to_dict(),
        "ventaja_local": vent,
        "media_global":  float(df_r["goles_local"].mean()),
    }
    with open("datos/parametros_poisson.json", "w", encoding="utf-8") as f:
        json.dump(resultado, f, ensure_ascii=False, indent=2)

    print("\n  ✅ Poisson Bivariado entrenado")
    print(f"  📈 Ventaja local: +{vent:.3f} goles/partido")
    print("  💾 Guardado: datos/parametros_poisson.json")
    return resultado


# ══════════════════════════════════════════════
# FASE 5 — CALIBRADOR DE TEMPERATURA
# ══════════════════════════════════════════════
def fase_calibrar():
    separador("FASE 5 — CALIBRANDO TEMPERATURA (temperature scaling)")

    try:
        from motor.predictor_avanzado import recargar_parametros
        recargar_parametros()
        print("  Parametros invalidados — recargando desde disco")
    except Exception as e:
        print(f"  Aviso: {e}")

    print("  Repoblando historico con predictor DC actualizado...")
    try:
        from motor.backtest_retroactivo import poblar_historico
        res = poblar_historico(force=True)
        print(f"  {res['nuevos']} registros generados")
    except Exception as e:
        print(f"  Error repoblando historico: {e}")
        return

    print("  Entrenando calibrador de temperatura...")
    try:
        import motor.calibrador_global as cal_mod
        cal_mod._calibrador_cargado = False
        from motor.calibrador_global import entrenar
        res_cal = entrenar(min_registros=500)
        if "error" in res_cal:
            print(f"  {res_cal['error']}")
        else:
            print(f"  T={res_cal['temperatura']} NLL={res_cal['nll']} N={res_cal['n_registros']:,}")
    except Exception as e:
        print(f"  Error calibrando: {e}")

    print("  Calculando metricas de backtest...")
    try:
        from motor.backtest_engine import calcular_backtest
        r = calcular_backtest(dias=9999)
        g = r.get("global_total", {})
        print(f"  Accuracy: {g.get('pct_1x2', 0)}% ({g.get('total', 0):,} partidos)")
        pa = r.get("por_año", {})
        for año in ["2024", "2025", "2026"]:
            v = pa.get(año, {})
            if v.get("total", 0) > 0:
                print(f"    {año}: {v['pct_1x2']}% ({v['total']:,})")
    except Exception as e:
        print(f"  Error backtest: {e}")


# ══════════════════════════════════════════════
# FASE 6 — XGBOOST STANDALONE
# ══════════════════════════════════════════════
def fase_xgboost():
    separador("FASE 6 — ENTRENANDO XGBOOST STANDALONE (30 features)")
    try:
        from motor.xgb_standalone import entrenar, invalidar_cache
        invalidar_cache()
        print("  Cargando datos históricos para features...")

        def cb(msg):
            print(f"  {msg}")

        res = entrenar(min_partidos=1000, progress_cb=cb)
        if "ventanas" in res:
            for i, ventana in enumerate(res.get("ventanas", []), start=1):
                print(
                    f"  Ventana {i}: {ventana.get('inicio')} -> {ventana.get('fin')} "
                    f"acc={ventana.get('accuracy', 0):.1%} n={ventana.get('n_test', 0):,}"
                )
            acc_wf = res.get("accuracy_walk_forward", res.get("accuracy", 0))
            print(f"  FASE 6 completada - accuracy walk-forward: {acc_wf:.1%}")
        if "error" in res:
            print(f"  ⚠️  {res['error']}")
        else:
            print(f"  ✅ XGBoost entrenado: {res.get('n_train', '?')} partidos train, "
                  f"{res.get('n_test', '?')} test")
            acc = res.get("accuracy", 0)
            print(f"  📊 Accuracy 1X2 en test: {acc:.1%}")
    except ImportError:
        print("  ⚠️  xgboost no instalado. Ejecuta: pip install xgboost")
        print("  Continua sin capa XGBoost")
    except Exception as e:
        print(f"  Aviso XGBoost: {e}")
        print("  Continua sin capa XGBoost")


# ══════════════════════════════════════════════
# FASE 7 — CALIBRADOR POR LIGA
# ══════════════════════════════════════════════
def fase_calibrador_liga():
    separador("FASE 7 — CALIBRACIÓN POR GRUPO DE LIGA (temperature scaling)")
    try:
        from motor.calibrador_liga import entrenar as cal_entrenar, invalidar_cache
        invalidar_cache()
        print("  Entrenando temperatures por grupo de liga...")
        res = cal_entrenar(min_registros=200)
        if "error" in res:
            print(f"  ⚠️  {res['error']}")
        else:
            print("  ✅ Calibración completada:")
            for grupo, info in res.get("detalle", {}).items():
                t = info.get("T", 1.0)
                n = info.get("n", 0)
                print(f"     {grupo:15s} T={t:.3f}  ({n:,} partidos)")
    except ImportError:
        print("  ⚠️  scipy no instalado. Ejecuta: pip install scipy")
    except Exception as e:
        print(f"  Aviso calibrador liga: {e}")
        print("  Continua con temperaturas por defecto")


# ══════════════════════════════════════════════
# FASE 8 — VALIDACIÓN TEMPORAL (walk-forward)
# ══════════════════════════════════════════════
def fase_validacion_temporal():
    separador("FASE 8 — VALIDACIÓN TEMPORAL (walk-forward, ~2-3 min)")
    try:
        from motor.validacion_temporal import validar
        print("  Ejecutando walk-forward en 8 ventanas de 90 días...")

        def cb(msg):
            print(f"  {msg}")

        res = validar(n_ventanas=8, dias_validacion=90, progress_cb=cb)
        if "error" in res:
            print(f"  ⚠️  {res['error']}")
        else:
            g = res.get("global", {})
            print("\n  ✅ Validación completada:")
            print(f"     Accuracy 1X2 : {g.get('accuracy_1x2', 0):.1%}")
            print(f"     Brier Score  : {g.get('brier_score', 0):.4f}")
            print(f"     Log-loss     : {g.get('log_loss', 0):.4f}")
            print(f"     Partidos     : {g.get('n_partidos', 0):,}")
            print("  💾 Guardado: datos/validacion_temporal.json")
    except Exception as e:
        print(f"  Aviso validación temporal: {e}")
        print("  Continua sin validación temporal")


# ══════════════════════════════════════════════
# FASE 9 — MODELO HT (Half-Time → Full-Time)
# ══════════════════════════════════════════════
def fase_modelo_ht():
    separador("FASE 9 — MODELO HT→FT (tabla de transición Half-Time)")
    try:
        from motor.modelo_ht import entrenar, invalidar_cache
        invalidar_cache()
        print("  Entrenando tabla de transición HT→FT desde CSVs...")
        tabla = entrenar()
        n_celdas = len(tabla)
        n_partidos = sum(v.get("n", 0) for v in tabla.values())
        print(f"  ✅ Tabla HT→FT: {n_celdas} celdas de transición, {n_partidos:,} partidos")
        # Mostrar algunas celdas clave
        for clave in ["H_+1", "D_+0", "A_-1"]:
            info = tabla.get(clave)
            if info:
                print(f"     {clave}: pl={info['pl']:.2f} pe={info['pe']:.2f} pv={info['pv']:.2f} (n={info['n']:,})")
    except Exception as e:
        print(f"  Aviso modelo_ht: {e}")
        print("  Continua sin modelo HT→FT")


# ══════════════════════════════════════════════
# FASE 10 — OPTIMIZADOR DE PESOS DEL ENSEMBLE
# ══════════════════════════════════════════════
def fase_optimizador_ensemble():
    separador("FASE 10 — OPTIMIZADOR DE PESOS (grid search, ~3-5 min)")
    try:
        from motor.optimizador_ensemble import optimizar, invalidar_cache
        invalidar_cache()
        print("  Optimizando pesos del ensemble por log-loss...")
        print("  (Solo usa datos históricos de los últimos 365 días)")

        def cb(msg):
            print(f"  {msg}")

        res = optimizar(n_dias_muestra=365, progress_cb=cb)
        if "error" in res:
            print(f"  ⚠️  {res['error']}")
        else:
            print("\n  ✅ Pesos óptimos encontrados:")
            print(f"     w_poi     = {res.get('w_poi',    '?')} (Poisson en ensemble DC+Poi)")
            print(f"     w_xgb     = {res.get('w_xgb',    '?')} (XGBoost blend final)")
            print(f"     w_xg_csv  = {res.get('w_xg_csv', '?')} (xG CSV proxy en lambdas)")
            print(f"     w_xg_und  = {res.get('w_xg_und', '?')} (xG Understat en lambdas)")
            print(f"     Log-loss  : {res.get('log_loss', '?')}")
            print("  💾 Guardado: datos/pesos_ensemble.json")
    except Exception as e:
        print(f"  Aviso optimizador ensemble: {e}")
        print("  Continua con pesos por defecto (70/30 DC/Poi, 25% XGBoost)")


# ══════════════════════════════════════════════
# RESUMEN
# ══════════════════════════════════════════════
def resumen_final(df, archivos):
    separador("✅ PROCESO COMPLETADO — v4.1")
    print(f"  📥 Archivos CSV          : {len(archivos)}")
    print(f"  📊 Partidos procesados   : {len(df):,}")
    ligas = sorted(df['liga_id'].unique())
    print(f"  🏆 Ligas ({len(ligas)})            : {', '.join(ligas)}")
    print(f"  📅 Período               : {df['fecha_utc'].min().date()} → {df['fecha_utc'].max().date()}")
    print("  📁 Modelos guardados en  : datos/")
    print()
    print("  Capas activas en predictor_avanzado:")
    print("    ✅ Dixon-Coles MLE (decay 365d)")
    print("    ✅ Ensemble DC + Poisson bivariado (70/30)")
    print("    ✅ Forma reciente ELO-ponderada")
    print("    ✅ xG Understat (top 5 europeas, blend 30%)")
    print("    ✅ xG CSV proxy HST/AST (todas las ligas, blend 25%)")
    print("    ✅ xG FBref (ligas adicionales)")
    print("    ✅ Fatiga / días de descanso")
    print("    ✅ Factor árbitro (over_rate / home_bias)")
    print("    ✅ Ventaja local por equipo")
    print("    ✅ Altitud (visitante penalty)")
    print("    ✅ Clima Open-Meteo (lluvia / viento)")
    print("    ✅ XGBoost standalone (30 features, blend 25%)")
    print("    ✅ H2H ajuste (±5%, mín 3 partidos)")
    print("    ✅ Motivación tabla ESPN (1.04x → 0.97x)")
    print("    ✅ Calibración por grupo de liga")
    print("    ✅ Córners proxy (HC/AC, blend 10%)")
    print("    ✅ Forma específica local/visitante (casa vs fuera)")
    print("    ✅ Halftime factor (over/under calibration)")
    print("    ✅ Importancia jugadores (alineaciones ESPN)")
    print("    ✅ Over/Under blend mercado (B365>2.5/Avg>2.5, 45%)")
    print("    ✅ HTR→FT modelo condicional (tabla transición HT)")
    print("    ✅ BTTS calibración histórica por equipo")
    print("    ✅ Pesos ensemble optimizados (grid search log-loss)")
    print("    ✅ Top scores export (top 5 marcadores más probables)")
    print()
    print("  ℹ️  Champions, Libertadores, Copa América, Mundial")
    print("     y Liga 1 Perú se cargan en vivo via API-Football.")
    print()
    print("  🚀 Recarga Streamlit con F5 en el navegador!")
    print()


# ══════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════
if __name__ == "__main__":
    args = parse_args()
    temporadas_plan = _temporadas_objetivo(args)
    print("\n" + "⚽ "*30)
    print("  SISTEMA PROBABILÍSTICO FÚTBOL v4.0 — Entrenamiento completo")
    print("⚽ "*30)
    print("\n  📋 Ligas a descargar (CSV gratuitos football-data.co.uk):")
    for cod, nombre in NOMBRES_LIGAS.items():
        print(f"     {cod:4s} → {nombre}")
    print(f"\n  📅 Temporadas descarga: {temporadas_plan[0]} → {temporadas_plan[-1]}")
    print(f"  📦 Total archivos descarga: {len(LIGAS_CSV) * len(temporadas_plan)} CSVs")
    print("  📁 Entrenamiento: historicos congelados + incremental actual disponible")
    print()
    print("  Pipeline completo:")
    print("    1   Descarga CSVs football-data.co.uk (8 ligas)")
    print("    1B  Understat xG (top 5 europeas)")
    print("    1C  FBref xG (Championship, Eredivisie, Primeira Liga, etc.)")
    print("    1D  Tablas ESPN (posiciones actuales, 18 ligas)")
    print("    2   Carga y unificación de datos")
    print("    3   Dixon-Coles MLE con decay temporal (581 equipos)")
    print("    4   Poisson Bivariado")
    print("    5   Calibrador global de temperatura")
    print("    6   XGBoost standalone (30 features)")
    print("    7   Calibrador por grupo de liga")
    print("    8   Validación temporal (walk-forward)")
    print("    9   Modelo HT→FT (tabla de transición Half-Time)")
    print("   10   Optimizador de pesos del ensemble (grid search)")
    print()

    t0 = time.time()

    archivos = fase_descarga(args)
    fase_understat(args)    # 1B: xG Understat top 5 ligas
    fase_fbref(args)        # 1C: xG FBref ligas adicionales
    fase_tabla_espn()       # 1D: tablas de posiciones ESPN
    fase_lesiones_espn()    # 1E: lesiones ESPN
    fase_xg_estimativo()    # 1F: xG estimativo transferible
    df_total = fase_carga()
    fase_entrenar_dixon_coles(df_total)
    fase_entrenar_poisson(df_total)
    fase_calibrar()         # 5: calibrador global + backtest
    fase_xgboost()          # 6: XGBoost standalone
    fase_calibrador_liga()      # 7: calibración por liga
    fase_validacion_temporal()  # 8: walk-forward validation
    fase_modelo_ht()            # 9: modelo HT→FT
    fase_optimizador_ensemble() # 10: optimizador de pesos
    resumen_final(df_total, archivos)

    print(f"  ⏱️  Tiempo total: {(time.time()-t0)/60:.1f} minutos\n")
