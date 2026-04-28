"""
Detector de Deriva (Drift Detection) del Sistema Probabilístico de Fútbol v3.0.

Monitorea cambios en la distribución de datos y el rendimiento del ensemble
para detectar cuándo es necesario re-entrenar los modelos.

Niveles de alerta (comparando métricas actuales vs baseline):
  SIN_DERIVA: deterioro ≤ 5%
  BAJO:       5%  < deterioro ≤ 10%
  MEDIO:      10% < deterioro ≤ 20%
  ALTO:       deterioro > 20%

Métricas usadas:
  - Brier Score, Log Loss, ECE (mayor = peor → deterioro positivo)
  - PSI (Population Stability Index) para features (> 0.2 = reentrena)
  - KS-test para distribuciones de features

Referencia PSI: Kullback-Leibler divergence aplicada a distribuciones histograma.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from loguru import logger


class DetectorDeriva:
    """
    Detecta deriva estadística en datos y rendimiento del modelo.

    Dispara alertas y recomendaciones de re-entrenamiento según el nivel
    de deterioro de las métricas respecto al baseline.
    """

    NIVELES = ("SIN_DERIVA", "BAJO", "MEDIO", "ALTO")

    def __init__(self, config: dict):
        """
        Inicializa el detector con la configuración de deriva.

        Parámetros:
            config: Diccionario de configuración. Acepta el dict completo
                    (con clave 'deriva') o directamente la sección.
        """
        cfg = config.get("deriva", config)
        disp = cfg.get("disparadores", {})

        self._umbral_bajo   = float(disp.get("BAJO",   0.05))
        self._umbral_medio  = float(disp.get("MEDIO",  0.10))
        self._umbral_alto   = float(disp.get("ALTO",   0.20))
        self._ventana_dias  = int(cfg.get("ventana_dias", 30))

        logger.debug(
            f"DetectorDeriva: umbrales BAJO={self._umbral_bajo:.0%}, "
            f"MEDIO={self._umbral_medio:.0%}, ALTO={self._umbral_alto:.0%}, "
            f"ventana={self._ventana_dias}d"
        )

    # ------------------------------------------------------------------
    # Métricas rolling desde DB
    # ------------------------------------------------------------------

    def calcular_metricas_rolling(
        self,
        sesion: Any,
        liga_id: str,
    ) -> dict[str, Any]:
        """
        Calcula métricas promedio de las últimas ventana_dias días para una liga.

        Consulta la tabla EvaluacionDiaria y agrega brier, log_loss, ece.
        Retorna dict vacío si no hay datos disponibles.

        Parámetros:
            sesion:   Sesión SQLAlchemy activa.
            liga_id:  Identificador de la liga.

        Retorna:
            Dict con brier_media, log_loss_media, ece_media, n_evaluaciones,
            fecha_inicio, fecha_fin. Retorna {} si no hay datos.
        """
        from motor.base_datos import EvaluacionDiaria
        from sqlalchemy import select
        from datetime import datetime, timedelta, timezone

        fecha_corte = (
            datetime.now(timezone.utc).replace(tzinfo=None)
            - timedelta(days=self._ventana_dias)
        ).date()

        try:
            rows = sesion.execute(
                select(EvaluacionDiaria)
                .where(
                    EvaluacionDiaria.liga_id == liga_id,
                    EvaluacionDiaria.fecha >= fecha_corte,
                )
                .order_by(EvaluacionDiaria.fecha.desc())
            ).scalars().all()
        except Exception as exc:
            logger.warning(f"Error consultando EvaluacionDiaria para {liga_id}: {exc}")
            rows = []

        if not rows:
            return {}

        brier_vals    = [r.brier    for r in rows if r.brier    is not None]
        ll_vals       = [r.log_loss for r in rows if r.log_loss is not None]
        ece_vals      = [r.ece      for r in rows if r.ece      is not None]

        return {
            "brier":        round(float(np.mean(brier_vals)), 6) if brier_vals else None,
            "log_loss":     round(float(np.mean(ll_vals)),    6) if ll_vals    else None,
            "ece":          round(float(np.mean(ece_vals)),   6) if ece_vals   else None,
            "n_evaluaciones": len(rows),
            "fecha_inicio": str(min(r.fecha for r in rows)),
            "fecha_fin":    str(max(r.fecha for r in rows)),
        }

    # ------------------------------------------------------------------
    # Verificación de deriva por deterioro relativo
    # ------------------------------------------------------------------

    def verificar_deriva(
        self,
        metricas_actuales: dict[str, Any],
        metricas_base: dict[str, Any],
    ) -> dict[str, Any]:
        """
        Verifica si hay deriva estadística comparando métricas actuales vs baseline.

        Deterioro relativo = (actual − base) / |base|

        Umbrales (configurables vía 'disparadores' en config):
          SIN_DERIVA: max_deterioro ≤ BAJO  (default 5%)
          BAJO:       max_deterioro ≤ MEDIO (default 10%)
          MEDIO:      max_deterioro ≤ ALTO  (default 20%)
          ALTO:       max_deterioro > ALTO

        Solo métricas donde mayor valor = peor (Brier, Log Loss, ECE).
        Claves no numéricas se ignoran.

        Parámetros:
            metricas_actuales: Dict con métricas del período reciente.
            metricas_base:     Dict con métricas de referencia (entrenamiento).

        Retorna:
            Dict con: nivel, max_deterioro, detalles (por métrica), acciones.
        """
        detalles: dict[str, Any] = {}
        max_deterioro = 0.0

        for clave, val_actual in metricas_actuales.items():
            if clave not in metricas_base:
                continue
            val_base = metricas_base[clave]

            # Ignorar valores no numéricos o no definidos
            try:
                v_act = float(val_actual)
                v_bas = float(val_base)
            except (TypeError, ValueError):
                continue

            if abs(v_bas) < 1e-10:
                continue

            deterioro = (v_act - v_bas) / abs(v_bas)
            detalles[clave] = {
                "base":      round(v_bas, 6),
                "actual":    round(v_act, 6),
                "deterioro": round(deterioro, 4),
            }
            max_deterioro = max(max_deterioro, deterioro)

        # Asignar nivel según max_deterioro
        if max_deterioro > self._umbral_alto:
            nivel = "ALTO"
        elif max_deterioro > self._umbral_medio:
            nivel = "MEDIO"
        elif max_deterioro > self._umbral_bajo:
            nivel = "BAJO"
        else:
            nivel = "SIN_DERIVA"

        acciones = self.obtener_acciones_remediacion(nivel)

        logger.debug(
            f"Deriva: max_deterioro={max_deterioro:.1%} → {nivel} "
            f"(métricas afectadas: {list(detalles.keys())})"
        )

        return {
            "nivel":          nivel,
            "max_deterioro":  round(max_deterioro, 4),
            "detalles":       detalles,
            "acciones":       acciones,
        }

    # ------------------------------------------------------------------
    # Registro en DB
    # ------------------------------------------------------------------

    def registrar_evento_deriva(
        self,
        resultado: dict[str, Any],
        liga_id: str,
        sesion: Any,
    ) -> None:
        """
        Registra un evento de deriva en la tabla eventos_deriva.

        Solo registra eventos con nivel BAJO, MEDIO o ALTO
        (el CHECK constraint de la BD excluye SIN_DERIVA).

        Parámetros:
            resultado: Dict retornado por verificar_deriva().
            liga_id:   Identificador de la liga.
            sesion:    Sesión SQLAlchemy activa.
        """
        from motor.base_datos import EventoDeriva

        nivel = resultado.get("nivel", "SIN_DERIVA")
        if nivel not in ("BAJO", "MEDIO", "ALTO"):
            logger.debug(f"Sin deriva para {liga_id}; no se registra evento.")
            return

        detalles = resultado.get("detalles", {})

        if detalles:
            for metrica, info in detalles.items():
                if info.get("deterioro", 0.0) <= 0.0:
                    continue
                evento = EventoDeriva(
                    nivel=nivel,
                    liga_id=liga_id,
                    metrica=metrica,
                    valor=float(info.get("actual", 0.0)),
                    linea_base=float(info.get("base", 0.0)),
                    accion_tomada=resultado.get("acciones", [None])[0],
                )
                sesion.add(evento)
        else:
            # Evento sin métrica específica
            evento = EventoDeriva(
                nivel=nivel,
                liga_id=liga_id,
                metrica="global",
                valor=float(resultado.get("max_deterioro", 0.0)),
                accion_tomada=resultado.get("acciones", [None])[0],
            )
            sesion.add(evento)

        logger.info(f"Evento de deriva registrado: liga={liga_id}, nivel={nivel}")

    # ------------------------------------------------------------------
    # Acciones de remediación
    # ------------------------------------------------------------------

    def obtener_acciones_remediacion(self, nivel: str) -> list[str]:
        """
        Retorna la lista de acciones recomendadas según el nivel de deriva.

        Parámetros:
            nivel: 'SIN_DERIVA', 'BAJO', 'MEDIO' o 'ALTO'.

        Retorna:
            Lista de strings con acciones recomendadas en orden de prioridad.
        """
        _catalogo: dict[str, list[str]] = {
            "SIN_DERIVA": [
                "Continuar monitoreo en próxima ejecución programada.",
            ],
            "BAJO": [
                "Aumentar frecuencia de monitoreo (cada 3 días).",
                "Revisar distribución de features en datos recientes.",
                "Documentar posibles cambios estacionales o de competición.",
            ],
            "MEDIO": [
                "Re-calibrar ensemble con datos de las últimas 4 semanas.",
                "Revisar features con mayor deterioro (ver detalles).",
                "Enviar alerta al equipo de datos.",
                "Programar re-entrenamiento en próximo ciclo semanal.",
            ],
            "ALTO": [
                "Re-entrenar todos los modelos de inmediato.",
                "Congelar predicciones hasta validación post-reentrenamiento.",
                "Enviar alerta CRÍTICA al equipo de datos y modelos.",
                "Auditar pipeline ETL (posibles errores de ingesta).",
                "Revisar cambios en reglas del juego o formato de competición.",
            ],
        }
        return _catalogo.get(nivel, [])

    # ------------------------------------------------------------------
    # Métodos del placeholder original (compatibilidad)
    # ------------------------------------------------------------------

    def detectar_deriva_features(
        self,
        features_recientes: pd.DataFrame,
        features_baseline: pd.DataFrame,
    ) -> dict[str, Any]:
        """
        Detecta deriva en la distribución de features usando KS-test y PSI.

        Parámetros:
            features_recientes: Features de los últimos ventana_dias días.
            features_baseline:  Features del período de entrenamiento.

        Retorna:
            Dict con nivel_global y resultados por feature (ks_stat, psi, nivel).
        """
        from scipy.stats import ks_2samp

        resultados: dict[str, Any] = {}
        _orden = {"SIN_DERIVA": 0, "BAJO": 1, "MEDIO": 2, "ALTO": 3}
        nivel_global = "SIN_DERIVA"

        for col in features_recientes.columns:
            if col not in features_baseline.columns:
                continue

            rec = features_recientes[col].dropna().values
            bas = features_baseline[col].dropna().values

            if len(rec) < 5 or len(bas) < 5:
                continue

            stat, pval = ks_2samp(bas, rec)
            psi_val = self.calcular_psi(bas, rec)

            if psi_val > 0.20:
                nivel_f = "ALTO"
            elif psi_val > 0.10:
                nivel_f = "MEDIO"
            elif psi_val > 0.05:
                nivel_f = "BAJO"
            else:
                nivel_f = "SIN_DERIVA"

            resultados[col] = {
                "ks_stat": round(float(stat), 4),
                "ks_pval": round(float(pval), 4),
                "psi":     round(float(psi_val), 4),
                "nivel":   nivel_f,
            }

            if _orden.get(nivel_f, 0) > _orden.get(nivel_global, 0):
                nivel_global = nivel_f

        return {"nivel_global": nivel_global, "por_feature": resultados}

    def detectar_deriva_rendimiento(
        self,
        brier_scores_recientes: "np.ndarray",
        brier_baseline: float,
    ) -> str:
        """
        Detecta deriva por degradación del Brier Score.

        Parámetros:
            brier_scores_recientes: Array de Brier Scores recientes.
            brier_baseline:         Brier Score de referencia del entrenamiento.

        Retorna:
            Nivel de deriva: 'SIN_DERIVA', 'BAJO', 'MEDIO' o 'ALTO'.
        """
        media_reciente = float(np.mean(brier_scores_recientes))
        base = float(brier_baseline)
        if abs(base) < 1e-10:
            return "SIN_DERIVA"

        deterioro = (media_reciente - base) / abs(base)
        resultado = self.verificar_deriva({"brier": media_reciente}, {"brier": base})
        return resultado["nivel"]

    def calcular_psi(
        self,
        baseline: "np.ndarray",
        reciente: "np.ndarray",
        n_bins: int = 10,
    ) -> float:
        """
        Calcula el Population Stability Index (PSI) entre dos distribuciones.

        PSI < 0.10 → estable
        PSI 0.10–0.20 → monitorear
        PSI > 0.20 → reentrena

        Parámetros:
            baseline: Distribución de referencia.
            reciente: Distribución actual/reciente.
            n_bins:   Número de bins para discretización.

        Retorna:
            PSI ≥ 0.
        """
        b = np.asarray(baseline, dtype=float)
        r = np.asarray(reciente, dtype=float)

        # Bins basados en percentiles del baseline
        percentiles = np.linspace(0, 100, n_bins + 1)
        bordes = np.unique(np.percentile(b, percentiles))
        if len(bordes) < 2:
            return 0.0

        # Incluir extremos para capturar todos los valores
        bordes[0]  = min(bordes[0],  r.min()) - 1e-9
        bordes[-1] = max(bordes[-1], r.max()) + 1e-9

        hist_b, _ = np.histogram(b, bins=bordes)
        hist_r, _ = np.histogram(r, bins=bordes)

        # Proporciones con suavizado mínimo para evitar log(0)
        p_b = np.maximum(hist_b / max(len(b), 1), 1e-10)
        p_r = np.maximum(hist_r / max(len(r), 1), 1e-10)

        psi = float(np.sum((p_r - p_b) * np.log(p_r / p_b)))
        return psi
