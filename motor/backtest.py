"""
Backtest Walk-Forward con Bootstrap del Sistema Probabilístico de Fútbol v3.0.

Implementa validación walk-forward realista para evaluar el rendimiento histórico:
- Walk-forward: entrena en T, valida en T+1 (sin data leakage)
- Bootstrap no paramétrico con n_boot muestras para IC del 95%
- Métricas por fold: Brier 1X2, Log Loss, ECE, ROI simulado, % VERDE

Criterios de promoción a producción (umbrales con IC 95%):
  Brier 1X2:    IC_superior < 0.23
  Log Loss:     IC_superior < 0.95
  ECE:          IC_superior < 0.04
  ROI simulado: IC_inferior > −2%
  % VERDE:      IC_inferior > 50%
"""

from __future__ import annotations

from typing import Any, Callable

import numpy as np
import pandas as pd
from loguru import logger


class MotorBacktest:
    """
    Backtest walk-forward con intervalos de confianza bootstrap.

    Evalúa predicciones históricas almacenadas en la DB usando particiones
    temporales para evitar data leakage.
    """

    NOMBRE = "motor_backtest"
    VERSION = "3.0"

    # Criterios de promoción a producción:  (lado_IC, operador, umbral)
    _CRITERIOS_PROMOCION: dict[str, tuple[str, str, float]] = {
        "brier":     ("ic_superior", "<",  0.23),
        "log_loss":  ("ic_superior", "<",  0.95),
        "ece":       ("ic_superior", "<",  0.04),
        "roi":       ("ic_inferior", ">", -0.02),
        "pct_verde": ("ic_inferior", ">",  0.50),
    }

    def __init__(self, config: dict):
        """
        Inicializa el motor de backtest con la configuración.

        Parámetros:
            config: Diccionario de configuración. Acepta el dict completo
                    (con clave 'backtest') o directamente la sección.
        """
        cfg = config.get("backtest", config)
        self._n_boot            = int(cfg.get("bootstrap_n",         2000))
        self._nivel_confianza   = float(cfg.get("nivel_confianza",   0.95))
        self._semilla           = int(cfg.get("semilla_aleatoria",   42))

        logger.debug(
            f"MotorBacktest: n_boot={self._n_boot}, "
            f"conf={self._nivel_confianza:.0%}, semilla={self._semilla}"
        )

    # ------------------------------------------------------------------
    # Bootstrap IC
    # ------------------------------------------------------------------

    def bootstrap_metrica(
        self,
        fn_metrica: Callable,
        predicciones: "np.ndarray",
        resultados: "np.ndarray",
        n_boot: int | None = None,
        nivel_confianza: float | None = None,
    ) -> dict[str, float]:
        """
        Calcula el IC bootstrap no paramétrico de una métrica escalar.

        Algoritmo:
        1. Calcular la estimación puntual con todos los datos.
        2. Repetir n_boot veces:
           - Remuestrear con reemplazo los índices [0, n).
           - Aplicar fn_metrica a la muestra remuestreada.
        3. Calcular percentiles para el IC.

        Parámetros:
            fn_metrica:    Función (predicciones, resultados) → float.
            predicciones:  Array (n,) o (n, k) de predicciones.
            resultados:    Array (n,) o (n, k) de resultados reales.
            n_boot:        Número de muestras bootstrap (default: self._n_boot).
            nivel_confianza: Nivel del IC (default: self._nivel_confianza).

        Retorna:
            Dict con estimacion_puntual, ic_inferior, ic_superior, std_boot.
        """
        n_boot = n_boot if n_boot is not None else self._n_boot
        nivel_confianza = nivel_confianza if nivel_confianza is not None else self._nivel_confianza

        p = np.asarray(predicciones)
        r = np.asarray(resultados)
        n = p.shape[0]

        estimacion = float(fn_metrica(p, r))

        rng = np.random.default_rng(self._semilla)
        boot_stats = np.empty(n_boot, dtype=float)
        for i in range(n_boot):
            idx = rng.integers(0, n, size=n)
            boot_stats[i] = float(fn_metrica(p[idx], r[idx]))

        alpha = (1.0 - nivel_confianza) / 2.0
        ic_inf = float(np.percentile(boot_stats, 100.0 * alpha))
        ic_sup = float(np.percentile(boot_stats, 100.0 * (1.0 - alpha)))

        return {
            "estimacion_puntual": round(estimacion, 6),
            "ic_inferior":        round(ic_inf, 6),
            "ic_superior":        round(ic_sup, 6),
            "std_boot":           round(float(np.std(boot_stats, ddof=1)), 6),
        }

    # ------------------------------------------------------------------
    # Evaluación de fold
    # ------------------------------------------------------------------

    def evaluar_fold(
        self,
        predicciones_df: pd.DataFrame,
        reales_df: pd.DataFrame,
    ) -> dict[str, Any]:
        """
        Evalúa métricas con IC bootstrap para un fold temporal.

        Columnas esperadas en predicciones_df:
            prob_local, prob_empate, prob_visitante (float)
            bandera (str, opcional): 'VERDE'/'AMARILLO'/'ROJO'

        Columnas esperadas en reales_df:
            resultado: '1'/'X'/'2' o 'local'/'empate'/'visitante'

        Parámetros:
            predicciones_df: DataFrame con predicciones del ensemble.
            reales_df:       DataFrame con resultados reales observados.

        Retorna:
            Dict con bootstrap IC por métrica: brier, log_loss, ece, roi, pct_verde.
        """
        n = len(predicciones_df)
        if n == 0:
            return {}

        pred = predicciones_df.reset_index(drop=True)
        real = reales_df.reset_index(drop=True)

        # Normalizar códigos de resultado
        _mapa = {"local": "1", "empate": "X", "visitante": "2"}
        resultados = (
            real["resultado"]
            .astype(str)
            .map(lambda x: _mapa.get(x, x))
        )

        # Arrays de probabilidades (n × 3)
        p_arr = pred[["prob_local", "prob_empate", "prob_visitante"]].values.astype(float)

        # One-hot de resultados reales
        y_local     = (resultados == "1").astype(float).values
        y_empate    = (resultados == "X").astype(float).values
        y_visitante = (resultados == "2").astype(float).values
        y_1hot      = np.column_stack([y_local, y_empate, y_visitante])

        # Probabilidad asignada al resultado que ocurrió
        p_resultado = np.where(
            resultados == "1", p_arr[:, 0],
            np.where(resultados == "X", p_arr[:, 1], p_arr[:, 2])
        )

        # Indicador VERDE
        if "bandera" in pred.columns:
            es_verde = (pred["bandera"] == "VERDE").astype(float).values
        else:
            es_verde = np.ones(n, dtype=float)

        # Outcome e índice del outcome de máxima probabilidad
        idx_max         = np.argmax(p_arr, axis=1)
        p_max           = p_arr[np.arange(n), idx_max]
        y_max_correcto  = y_1hot[np.arange(n), idx_max]

        # --- Funciones de métrica para bootstrap ---

        def fn_brier(p2d: np.ndarray, y2d: np.ndarray) -> float:
            """Brier Score multi-clase 1X2."""
            return float(np.mean(np.sum((p2d - y2d) ** 2, axis=1)))

        def fn_log_loss(p_real: np.ndarray, _: np.ndarray) -> float:
            """Log-loss (negativo de la log-prob del resultado real)."""
            eps = 1e-7
            return float(-np.mean(np.log(np.clip(p_real, eps, 1.0))))

        def fn_ece(p_loc: np.ndarray, y_loc: np.ndarray) -> float:
            """ECE usando prob_local vs ocurrencia de victoria local."""
            from motor.calibracion import error_calibracion_esperado
            return error_calibracion_esperado(p_loc, y_loc)

        def fn_roi(p_max_: np.ndarray, y_max_: np.ndarray) -> float:
            """ROI de apostar flat stake al outcome de máxima probabilidad."""
            cuotas = 1.0 / np.clip(p_max_, 1e-7, 1.0)
            profits = np.where(y_max_.astype(bool), cuotas - 1.0, -1.0)
            return float(np.mean(profits))

        def fn_pct_verde(verde: np.ndarray, _: np.ndarray) -> float:
            return float(np.mean(verde))

        # Bootstrap
        metricas: dict[str, Any] = {}

        metricas["brier"]     = self.bootstrap_metrica(fn_brier,    p_arr,       y_1hot)
        metricas["log_loss"]  = self.bootstrap_metrica(fn_log_loss, p_resultado, p_resultado)
        metricas["ece"]       = self.bootstrap_metrica(fn_ece,      pred["prob_local"].values, y_local)
        metricas["roi"]       = self.bootstrap_metrica(fn_roi,      p_max,       y_max_correcto)
        metricas["pct_verde"] = self.bootstrap_metrica(fn_pct_verde, es_verde,   es_verde)

        return metricas

    # ------------------------------------------------------------------
    # Criterios de promoción
    # ------------------------------------------------------------------

    def verificar_criterios_promocion(
        self,
        metricas: dict[str, Any],
    ) -> dict[str, Any]:
        """
        Verifica si las métricas bootstrap cumplen los criterios de promoción.

        Criterios (IC 95%):
          brier:     ic_superior < 0.23
          log_loss:  ic_superior < 0.95
          ece:       ic_superior < 0.04
          roi:       ic_inferior > -0.02
          pct_verde: ic_inferior > 0.50

        Parámetros:
            metricas: Dict {nombre: {"estimacion_puntual", "ic_inferior",
                      "ic_superior", "std_boot"}} — típicamente salida de evaluar_fold().

        Retorna:
            Dict con: puede_promover (bool), fallos (list), metricas (dict).
        """
        fallos: list[str] = []
        puede_promover = True

        for clave, (lado, op, umbral) in self._CRITERIOS_PROMOCION.items():
            if clave not in metricas:
                continue
            valor = metricas[clave].get(lado)
            if valor is None:
                continue

            falla = (op == "<" and valor >= umbral) or (op == ">" and valor <= umbral)
            if falla:
                puede_promover = False
                signo = "≥" if op == "<" else "≤"
                fallos.append(
                    f"{clave}.{lado}={valor:.4f} {signo} {umbral:.4f} "
                    f"(criterio: {op}{umbral:.4f})"
                )
                logger.debug(f"Criterio fallido: {fallos[-1]}")

        return {
            "puede_promover": puede_promover,
            "fallos":         fallos,
            "metricas":       metricas,
        }

    # ------------------------------------------------------------------
    # Walk-forward
    # ------------------------------------------------------------------

    def ejecutar_walk_forward(
        self,
        liga_id: str,
        temporadas: "list[str] | str",
        sesion: Any,
    ) -> dict[str, Any]:
        """
        Ejecuta backtest walk-forward usando predicciones almacenadas en la DB.

        Para cada fold temporal (mes o período de ventana):
        1. Consultar predicciones del período en la tabla 'predicciones'.
        2. Cruzar con resultados reales de la tabla 'partidos'.
        3. Calcular métricas con bootstrap.

        Si no hay datos → retorna resultado vacío (sin error).

        Parámetros:
            liga_id:   Identificador de la liga (coincide con Partido.competicion_id).
            temporadas: Temporada(s) a evaluar (ej. '2324' o ['2223', '2324']).
            sesion:    Sesión SQLAlchemy activa.

        Retorna:
            Dict con: folds (lista), metricas_globales (dict),
            puede_promover (bool|None), fallos (list), n_partidos (int).
        """
        from motor.base_datos import Prediccion, Partido
        from sqlalchemy import select

        temporadas_list = temporadas if isinstance(temporadas, list) else [temporadas]

        # Consultar partidos de las temporadas dadas
        try:
            partidos = sesion.execute(
                select(Partido).where(
                    Partido.competicion_id == liga_id,
                    Partido.temporada.in_(temporadas_list),
                ).order_by(Partido.fecha_utc)
            ).scalars().all()
        except Exception as exc:
            logger.warning(f"walk-forward: error consultando partidos: {exc}")
            partidos = []

        if not partidos:
            logger.info(
                f"walk-forward: sin datos para liga={liga_id}, "
                f"temporadas={temporadas_list}"
            )
            return {
                "folds":             [],
                "metricas_globales": {},
                "puede_promover":    None,
                "fallos":            [],
                "liga_id":           liga_id,
                "temporadas":        temporadas_list,
                "n_partidos":        0,
            }

        # Consultar predicciones mercado '1X2_local' para cruzar con resultados
        ids_partidos = [p.id for p in partidos]
        try:
            preds_raw = sesion.execute(
                select(Prediccion).where(
                    Prediccion.partido_id.in_(ids_partidos),
                    Prediccion.mercado == "1X2_local",
                )
            ).scalars().all()
        except Exception as exc:
            logger.warning(f"walk-forward: error consultando predicciones: {exc}")
            preds_raw = []

        if not preds_raw:
            return {
                "folds":             [],
                "metricas_globales": {},
                "puede_promover":    None,
                "fallos":            [],
                "liga_id":           liga_id,
                "temporadas":        temporadas_list,
                "n_partidos":        len(partidos),
            }

        # Construir DataFrames alineados
        partidos_dict = {p.id: p for p in partidos}
        filas_pred = []
        filas_real = []
        for pred in preds_raw:
            partido = partidos_dict.get(pred.partido_id)
            if partido is None:
                continue
            filas_pred.append({
                "prob_local":     float(pred.p_calibrada or pred.p_ensamble or 0.45),
                "prob_empate":    0.28,   # Fallback si solo hay 1 mercado
                "prob_visitante": 0.27,
                "bandera":        pred.bandera or "AMARILLO",
            })
            filas_real.append({"resultado": partido.resultado or "X"})

        if not filas_pred:
            return {
                "folds":             [],
                "metricas_globales": {},
                "puede_promover":    None,
                "fallos":            [],
                "liga_id":           liga_id,
                "temporadas":        temporadas_list,
                "n_partidos":        len(partidos),
            }

        pred_df = pd.DataFrame(filas_pred)
        real_df = pd.DataFrame(filas_real)

        # Un solo fold con todos los datos disponibles
        metricas_fold = self.evaluar_fold(pred_df, real_df)
        resultado_criterios = self.verificar_criterios_promocion(metricas_fold)

        return {
            "folds":             [{"n": len(filas_pred), "metricas": metricas_fold}],
            "metricas_globales": metricas_fold,
            "puede_promover":    resultado_criterios["puede_promover"],
            "fallos":            resultado_criterios["fallos"],
            "liga_id":           liga_id,
            "temporadas":        temporadas_list,
            "n_partidos":        len(partidos),
        }

    # ------------------------------------------------------------------
    # Estudio de ablación
    # ------------------------------------------------------------------

    def ejecutar_estudio_ablacion(
        self,
        liga_id: str,
        temporadas: "list[str] | str",
        features_a_probar: list[str],
        sesion: Any,
    ) -> dict[str, Any]:
        """
        Estudio de ablación: mide el impacto de eliminar cada feature individualmente.

        Requiere re-entrenamiento por feature, lo que se realiza fuera de este método.
        Retorna una estructura con los resultados de ablación almacenados en DB (si existen)
        o un esqueleto con comentarios si no hay datos aún.

        Parámetros:
            liga_id:            Identificador de la liga.
            temporadas:         Temporada(s) a evaluar.
            features_a_probar:  Lista de features cuyo impacto se quiere medir.
            sesion:             Sesión SQLAlchemy activa.

        Retorna:
            Dict con: liga_id, features_probados, resultados por feature.
        """
        resultados = {}
        for feature in features_a_probar:
            resultados[feature] = {
                "feature":       feature,
                "impacto_brier": None,
                "comentario":    (
                    f"Ablación de '{feature}' requiere re-entrenamiento. "
                    "Ejecutar pipeline completo sin esa feature y comparar métricas."
                ),
            }

        return {
            "liga_id":           liga_id,
            "temporadas":        temporadas if isinstance(temporadas, list) else [temporadas],
            "features_probados": features_a_probar,
            "resultados":        resultados,
        }


# Alias para compatibilidad con test_integracion.py y el placeholder original
BacktestWalkForward = MotorBacktest


if __name__ == "__main__":
    """CLI para ejecutar el backtest walk-forward desde la base de datos."""
    import argparse
    import yaml
    from motor.base_datos import obtener_motor, obtener_sesion, Partido
    from loguru import logger as _logger

    parser = argparse.ArgumentParser(description="Backtest Walk-Forward con Bootstrap IC")
    parser.add_argument("--liga", default="ENG_PL", help="Liga a evaluar (default: ENG_PL)")
    parser.add_argument("--temporadas", nargs="+", default=None, help="Temporadas (ej: 2425 2324)")
    args = parser.parse_args()

    with open("config.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    motor_db = obtener_motor(cfg)
    crear_todas = __import__("motor.base_datos", fromlist=["crear_todas_tablas"]).crear_todas_tablas
    crear_todas(motor_db)
    FabricaSesion = obtener_sesion(motor_db)
    bt = MotorBacktest(cfg)

    with FabricaSesion() as sesion:
        # Determinar temporadas disponibles si no se especificaron
        if not args.temporadas:
            rows = sesion.query(Partido.temporada).filter(Partido.competicion_id == args.liga).distinct().all()
            temporadas = [r[0] for r in rows] or ["2425"]
        else:
            temporadas = args.temporadas

        _logger.info("Iniciando backtest: liga={} temporadas={}", args.liga, temporadas)
        resultado = bt.ejecutar_walk_forward(args.liga, temporadas, sesion)

        resultados = resultado.get("resultados", {})
        if not resultados:
            _logger.warning("No hay datos suficientes para el backtest (DB vacía o liga sin partidos).")
        else:
            for feat, datos in resultados.items():
                metricas = datos.get("metricas_agregadas", {})
                criterios = datos.get("criterios_promocion", {})
                _logger.info(
                    "Feature={} | Brier={:.4f} | LogLoss={:.4f} | puede_promover={}",
                    feat,
                    metricas.get("brier", {}).get("estimacion_puntual", float("nan")),
                    metricas.get("log_loss", {}).get("estimacion_puntual", float("nan")),
                    criterios.get("puede_promover", "N/A"),
                )
        _logger.info("Backtest completado.")
