"""
Ensemble por Bayesian Model Averaging (BMA) del Sistema Probabilístico de Fútbol v3.0.

Combina los 3 modelos base (Dixon-Coles, Poisson Bivariado y Modelo B) usando
BMA para obtener predicciones más robustas y calibradas:

- Pesos calculados por log-verosimilitud predictiva en ventana rolling configurable
- Algoritmo: softmax(log_liks) con truco log-sum-exp para estabilidad numérica
- Restricción de peso mínimo (≥ 0.05) para evitar degeneración del ensemble
- Pesos independientes por liga_id × mercado
- Si un modelo está congelado (convergencia fallida) su peso se redistribuye

Referencia: Hoeting et al. (1999). Bayesian Model Averaging: A Tutorial.
Statistical Science 14(4), 382-401.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

import numpy as np
from loguru import logger
from sqlalchemy import select

from motor.base_datos import PesoModelo


def _ahora_utc() -> datetime:
    """Retorna el instante actual en UTC sin zona horaria (naive datetime)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# Nombres canónicos de los 4 modelos del sistema (v4.1: +XGBoost)
_MODELOS = ["dixon_coles", "poisson_bivariado", "modelo_b", "modelo_xgb"]

# Claves numéricas de probabilidad que se combinan linealmente
_CLAVES_PROB = [
    "prob_local", "prob_empate", "prob_visitante",
    "over_1_5", "over_2_5", "over_3_5", "under_2_5", "btts",
    "lambda_local", "lambda_visitante",
]

# Mercados reconocidos
_MERCADOS_VALIDOS = {"1X2", "btts", "over_1_5", "over_2_5", "over_3_5", "under_2_5"}


# ------------------------------------------------------------------
# Funciones auxiliares de módulo
# ------------------------------------------------------------------


def _prob_para_mercado(pred: dict[str, Any], mercado: str, resultado: dict[str, Any]) -> float:
    """
    Extrae la probabilidad predicha relevante para el mercado y resultado dados.

    Parámetros:
        pred: Predicción de un modelo (dict con claves estándar).
        mercado: Mercado evaluado ('1X2', 'btts', 'over_2_5', etc.).
        resultado: Resultado real observado (dict con 'resultado', 'btts',
                   'goles_total' u otras claves según mercado).

    Retorna:
        Probabilidad ∈ (0, 1] predicha para el evento observado.
    """
    eps = 1e-7

    if mercado == "1X2":
        res = str(resultado.get("resultado", ""))
        if res == "local":
            return max(float(pred.get("prob_local", eps)), eps)
        if res == "empate":
            return max(float(pred.get("prob_empate", eps)), eps)
        if res == "visitante":
            return max(float(pred.get("prob_visitante", eps)), eps)
        return eps

    if mercado == "btts":
        btts_real = bool(resultado.get("btts", False))
        p_btts = float(pred.get("btts", 0.5))
        return max(p_btts if btts_real else (1.0 - p_btts), eps)

    if mercado in ("over_1_5", "over_2_5", "over_3_5"):
        umbral = float(mercado.replace("over_", "").replace("_", "."))
        total = float(resultado.get("goles_total", resultado.get("total_goles", 0)))
        es_over = total > umbral
        p_over = float(pred.get(mercado, 0.5))
        return max(p_over if es_over else (1.0 - p_over), eps)

    if mercado == "under_2_5":
        total = float(resultado.get("goles_total", resultado.get("total_goles", 0)))
        es_under = total < 2.5
        p_under = float(pred.get("under_2_5", 0.5))
        return max(p_under if es_under else (1.0 - p_under), eps)

    return eps


def _softmax_log_sum_exp(
    log_liks: dict[str, float],
    modelos_activos: list[str],
    peso_minimo: float,
) -> dict[str, float]:
    """
    Calcula pesos BMA via softmax con truco log-sum-exp y restricción de peso mínimo.

    Algoritmo:
    1. Softmax estable: exp(log_lik_m - max(log_liks))
    2. Clip al peso_minimo: peso = max(peso_softmax, peso_minimo)
    3. Renormalización: pesos / sum(pesos)

    Si todos los log_liks son -inf (sin datos), retorna pesos uniformes.

    Parámetros:
        log_liks: Diccionario {modelo: log_verosimilitud_acumulada}.
        modelos_activos: Lista de modelos no congelados.
        peso_minimo: Peso mínimo garantizado por modelo.

    Retorna:
        Diccionario {modelo: peso} con pesos normalizados sumando a 1.
    """
    n = len(modelos_activos)
    if n == 0:
        return {}
    if n == 1:
        return {modelos_activos[0]: 1.0}

    log_vals = np.array(
        [log_liks.get(m, -1e6) for m in modelos_activos], dtype=float
    )

    # Manejar -inf / nan → reemplazar con valor muy negativo pero finito
    log_vals = np.where(np.isfinite(log_vals), log_vals, -1e6)

    # Softmax con log-sum-exp (truco de estabilidad numérica)
    log_vals_adj = log_vals - log_vals.max()
    exp_vals = np.exp(log_vals_adj)
    total_exp = exp_vals.sum()

    if total_exp <= 0.0 or not np.isfinite(total_exp):
        pesos_raw = np.ones(n) / n
    else:
        pesos_raw = exp_vals / total_exp

    # Aplicar peso mínimo con algoritmo iterativo:
    # En cada iteración se fijan los modelos bajo el mínimo, y se renormaliza
    # el resto → converge en ≤ n pasos (para n=3, siempre < 3 iteraciones).
    pesos = pesos_raw.copy()
    for _ in range(n):
        fijados = pesos < peso_minimo
        if not fijados.any():
            break
        masa_fijada = float(peso_minimo * fijados.sum())
        masa_libre = 1.0 - masa_fijada
        libres = ~fijados
        suma_libres = float(pesos[libres].sum())
        if suma_libres > 0.0:
            pesos[libres] = pesos[libres] * (masa_libre / suma_libres)
        pesos[fijados] = peso_minimo

    # Corrección numérica para suma exacta a 1.0
    pesos /= pesos.sum()

    return {m: float(pesos[i]) for i, m in enumerate(modelos_activos)}


def _combinar_matrices(
    matrices: list[list[list[float]] | None],
    pesos: list[float],
) -> list[list[float]] | None:
    """
    Combina matrices de marcadores de distintos modelos mediante promedio ponderado.

    Parámetros:
        matrices: Lista de matrices (listas de listas) de cada modelo.
        pesos: Pesos correspondientes a cada modelo.

    Retorna:
        Matriz combinada como lista de listas, o None si no hay datos.
    """
    arrs: list[np.ndarray] = []
    ws: list[float] = []
    for mat, w in zip(matrices, pesos):
        if mat is not None:
            try:
                arr = np.array(mat, dtype=float)
                arrs.append(arr)
                ws.append(w)
            except Exception:
                pass

    if not arrs:
        return None

    # Normalizar pesos de las matrices disponibles
    ws_arr = np.array(ws, dtype=float)
    ws_arr /= ws_arr.sum()

    # Alinear tamaños al mínimo
    min_shape = min(a.shape[0] for a in arrs), min(a.shape[1] for a in arrs)
    resultado = np.zeros(min_shape)
    for arr, w in zip(arrs, ws_arr):
        resultado += w * arr[: min_shape[0], : min_shape[1]]

    # Renormalizar
    total = resultado.sum()
    if total > 0.0:
        resultado /= total

    return resultado.tolist()


# ------------------------------------------------------------------
# Clase principal
# ------------------------------------------------------------------


class EnsembleBMA:
    """
    Ensemble por Bayesian Model Averaging de los 3 modelos probabilísticos.

    Actualiza automáticamente los pesos por liga × mercado según el rendimiento
    predictivo reciente de cada modelo en una ventana rolling configurable.
    """

    def __init__(self, config: dict[str, Any]) -> None:
        """
        Inicializa el ensemble con la sección 'ensamble' de config.yaml.

        Parámetros:
            config: Diccionario de configuración completo. Se usa la sub-sección
                    'ensamble' si existe.
        """
        cfg = config.get("ensamble", config)
        self._peso_minimo: float = float(cfg.get("peso_minimo", 0.05))
        self._ventana_dias: int = int(cfg.get("ventana_validacion_dias", 60))
        self._dias_actualizacion: int = int(cfg.get("dias_actualizacion", 7))

        # Pesos en memoria: {liga_id: {mercado: {modelo: peso}}}
        self._pesos: dict[str, dict[str, dict[str, float]]] = {}

        # Modelos congelados: {liga_id: set(nombre_modelo)}
        self._congelados: dict[str, set[str]] = {}

    # ------------------------------------------------------------------
    # Gestión de pesos y congelamiento
    # ------------------------------------------------------------------

    def _pesos_activos(self, liga_id: str, mercado: str) -> dict[str, float]:
        """
        Retorna los pesos activos para una liga × mercado.

        Si no hay pesos cargados, usa distribución uniforme entre modelos
        no congelados.

        Parámetros:
            liga_id: Identificador de la liga.
            mercado: Mercado de apuestas.

        Retorna:
            Diccionario {modelo: peso} con pesos que suman a 1.
        """
        congelados = self._congelados.get(liga_id, set())
        modelos_activos = [m for m in _MODELOS if m not in congelados]

        if not modelos_activos:
            logger.warning(
                "Todos los modelos congelados para liga={}. Usando DC por defecto.", liga_id
            )
            return {"dixon_coles": 1.0}

        pesos_guardados = self._pesos.get(liga_id, {}).get(mercado)
        if pesos_guardados:
            # Filtrar congelados y renormalizar
            pesos_filtrados = {
                m: w for m, w in pesos_guardados.items() if m in modelos_activos
            }
            total = sum(pesos_filtrados.values())
            if total > 0.0:
                return {m: w / total for m, w in pesos_filtrados.items()}

        # Fallback: uniforme
        return {m: 1.0 / len(modelos_activos) for m in modelos_activos}

    def congelar_modelo(self, nombre: str, liga_id: str, sesion: Any | None = None) -> None:
        """
        Congela un modelo para una liga: su peso se redistribuye a los demás.

        Parámetros:
            nombre: Nombre del modelo ('dixon_coles', 'poisson_bivariado', 'modelo_b').
            liga_id: Identificador de la liga.
            sesion: Sesión SQLAlchemy (opcional, para guardar en BD).
        """
        if liga_id not in self._congelados:
            self._congelados[liga_id] = set()
        self._congelados[liga_id].add(nombre)

        logger.warning(
            "Modelo '{}' congelado para liga='{}'. Peso redistribuido.", nombre, liga_id
        )

        # Invalidar pesos en caché para forzar recálculo uniforme
        if liga_id in self._pesos:
            for mercado in list(self._pesos[liga_id]):
                if nombre in self._pesos[liga_id].get(mercado, {}):
                    self._pesos[liga_id][mercado].pop(nombre, None)
                    restantes = self._pesos[liga_id][mercado]
                    total = sum(restantes.values())
                    if total > 0.0:
                        self._pesos[liga_id][mercado] = {
                            m: w / total for m, w in restantes.items()
                        }

    def cargar_pesos(self, sesion: Any, liga_id: str) -> None:
        """
        Carga los pesos más recientes de la base de datos para una liga.

        Parámetros:
            sesion: Sesión SQLAlchemy activa con el esquema creado.
            liga_id: Identificador de la liga.
        """
        filas = sesion.scalars(
            select(PesoModelo)
            .where(PesoModelo.liga_id == str(liga_id))
            .order_by(PesoModelo.actualizado_en.desc())
        ).all()

        if not filas:
            logger.info("No hay pesos guardados para liga={}. Se usarán uniformes.", liga_id)
            return

        if liga_id not in self._pesos:
            self._pesos[liga_id] = {}

        for fila in filas:
            mercado = str(fila.mercado)
            if mercado not in self._pesos[liga_id] and fila.pesos_json:
                try:
                    pesos = json.loads(fila.pesos_json)
                    self._pesos[liga_id][mercado] = pesos
                except json.JSONDecodeError:
                    pass

        logger.info(
            "Pesos cargados para liga={}: {} mercados", liga_id, len(self._pesos.get(liga_id, {}))
        )

    def _guardar_pesos_db(
        self,
        sesion: Any,
        liga_id: str,
        mercado: str,
        pesos: dict[str, float],
        log_lik_total: float,
    ) -> None:
        """
        Guarda los pesos actualizados en la tabla pesos_modelo.

        Parámetros:
            sesion: Sesión SQLAlchemy activa.
            liga_id: Identificador de la liga.
            mercado: Mercado de apuestas.
            pesos: Diccionario de pesos {modelo: peso}.
            log_lik_total: Log-verosimilitud total del ensemble.
        """
        fila = PesoModelo(
            liga_id=str(liga_id),
            mercado=str(mercado),
            pesos_json=json.dumps(pesos, ensure_ascii=False),
            log_lik_validacion=float(log_lik_total),
            actualizado_en=_ahora_utc(),
        )
        sesion.add(fila)
        sesion.flush()

    # ------------------------------------------------------------------
    # Actualización de pesos BMA
    # ------------------------------------------------------------------

    def actualizar_pesos(
        self,
        liga_id: str,
        mercado: str,
        predicciones_dc: list[dict[str, Any]],
        predicciones_bvp: list[dict[str, Any]],
        predicciones_b: list[dict[str, Any]],
        resultados: list[dict[str, Any]],
        sesion: Any,
        predicciones_xgb: list[dict[str, Any]] | None = None,
    ) -> dict[str, float]:
        """
        Calcula y actualiza los pesos BMA basados en log-verosimilitud predictiva.

        Evalúa el rendimiento de cada modelo en los partidos pasados (ventana
        rolling de ``ventana_validacion_dias`` días) y asigna pesos mediante
        softmax con log-sum-exp, aplicando la restricción de peso mínimo.

        Parámetros:
            liga_id: Identificador de la liga.
            mercado: Mercado a optimizar ('1X2', 'btts', 'over_2_5', etc.).
            predicciones_dc: Lista de predicciones del modelo Dixon-Coles,
                una por partido en el orden de ``resultados``.
            predicciones_bvp: Lista de predicciones del modelo Poisson Bivariado.
            predicciones_b: Lista de predicciones del Modelo B.
            resultados: Lista de resultados reales observados, uno por partido.
                Cada dict puede contener: 'resultado' (para 1X2),
                'btts' (bool), 'goles_total' (int).
            sesion: Sesión SQLAlchemy activa para persistir pesos.

        Retorna:
            Diccionario {modelo: peso} con pesos actualizados sumando a 1.
        """
        n = len(resultados)
        if n == 0:
            logger.warning(
                "actualizar_pesos llamado sin resultados para liga={} mercado={}",
                liga_id, mercado,
            )
            pesos = self._pesos_activos(liga_id, mercado)
            return pesos

        congelados = self._congelados.get(liga_id, set())
        modelos_activos = [m for m in _MODELOS if m not in congelados]

        # Agrupar predicciones por modelo para acceso eficiente
        preds_por_modelo = {
            "dixon_coles": predicciones_dc,
            "poisson_bivariado": predicciones_bvp,
            "modelo_b": predicciones_b,
            "modelo_xgb": predicciones_xgb or [],
        }
        modelos_activos = [m for m in modelos_activos if preds_por_modelo.get(m)]
        if not modelos_activos:
            logger.warning(
                "No hay predicciones disponibles para actualizar pesos: liga={} mercado={}",
                liga_id,
                mercado,
            )
            return self._pesos_activos(liga_id, mercado)

        # Acumular log-verosimilitud por modelo
        log_liks: dict[str, float] = {m: 0.0 for m in modelos_activos}
        n_validos = 0

        for i, resultado in enumerate(resultados):
            for modelo in modelos_activos:
                preds_lista = preds_por_modelo.get(modelo, [])
                if i >= len(preds_lista):
                    continue
                pred = preds_lista[i]
                p = _prob_para_mercado(pred, mercado, resultado)
                log_liks[modelo] += np.log(max(p, 1e-10))
            n_validos += 1

        if n_validos == 0:
            return self._pesos_activos(liga_id, mercado)

        # Softmax con peso mínimo
        pesos = _softmax_log_sum_exp(log_liks, modelos_activos, self._peso_minimo)

        # Actualizar caché en memoria
        if liga_id not in self._pesos:
            self._pesos[liga_id] = {}
        self._pesos[liga_id][mercado] = pesos

        # Persistir en BD
        log_lik_total = sum(log_liks.values())
        self._guardar_pesos_db(sesion, liga_id, mercado, pesos, log_lik_total)

        logger.info(
            "Pesos BMA actualizados: liga={} mercado={} n_partidos={} pesos={}",
            liga_id, mercado, n_validos,
            {m: f"{w:.3f}" for m, w in pesos.items()},
        )
        return pesos

    # ------------------------------------------------------------------
    # Combinación de predicciones
    # ------------------------------------------------------------------

    def combinar(
        self,
        p_dc: dict[str, Any],
        p_bvp: dict[str, Any],
        p_b: dict[str, Any],
        liga_id: str,
        mercado: str = "1X2",
        p_xgb: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Combina las predicciones de los 3 modelos mediante suma ponderada BMA.

        Para las claves numéricas (prob_local, over_2_5, btts, etc.) aplica
        combinación lineal ponderada. Para la matriz de marcadores calcula el
        promedio ponderado elemento a elemento y renormaliza.

        Si el Modelo B está congelado, su peso se redistribuye proporcional-
        mente entre Dixon-Coles y Poisson Bivariado.

        Parámetros:
            p_dc: Predicción de Dixon-Coles.
            p_bvp: Predicción de Poisson Bivariado.
            p_b: Predicción del Modelo B.
            liga_id: Identificador de la liga (para seleccionar pesos).
            mercado: Mercado de apuestas para seleccionar pesos.

        Retorna:
            Diccionario con predicciones combinadas + metadatos del ensemble:
            pesos_modelos, riesgo_modelo, log_lik_ensamble (None).
        """
        preds_map = {
            "dixon_coles": p_dc,
            "poisson_bivariado": p_bvp,
            "modelo_b": p_b,
            "modelo_xgb": p_xgb or {},
        }
        pesos_base = self._pesos_activos(liga_id, mercado)
        modelos_disponibles = [m for m in pesos_base if preds_map.get(m)]
        total_peso = sum(pesos_base[m] for m in modelos_disponibles)
        if total_peso <= 0.0:
            return {"pesos_modelos": {}, "riesgo_modelo": 0.0}
        pesos = {m: pesos_base[m] / total_peso for m in modelos_disponibles}

        resultado: dict[str, Any] = {}

        # Combinar claves numéricas
        for clave in _CLAVES_PROB:
            vals_pesos = [
                (float(preds_map[m].get(clave, 0.0)), w)
                for m, w in pesos.items()
                if clave in preds_map.get(m, {})
            ]
            if vals_pesos:
                total_w = sum(w for _, w in vals_pesos)
                if total_w > 0:
                    resultado[clave] = sum(v * w for v, w in vals_pesos) / total_w

        # Combinar matrices de marcadores
        matrices = [preds_map[m].get("matriz_marcadores") for m in pesos]
        pesos_vals = list(pesos.values())
        mat_comb = _combinar_matrices(matrices, pesos_vals)
        if mat_comb is not None:
            resultado["matriz_marcadores"] = mat_comb

        # Combinar marcador_exacto (promedio ponderado de claves comunes)
        marcador_exacto: dict[str, float] = {}
        for m, w in pesos.items():
            for clave_m, p_val in preds_map[m].get("marcador_exacto", {}).items():
                marcador_exacto[clave_m] = marcador_exacto.get(clave_m, 0.0) + w * float(p_val)
        if marcador_exacto:
            resultado["marcador_exacto"] = marcador_exacto

        # Renormalizar 1X2 si hay pequeñas desviaciones numéricas
        suma_1x2 = (
            resultado.get("prob_local", 0.0)
            + resultado.get("prob_empate", 0.0)
            + resultado.get("prob_visitante", 0.0)
        )
        if suma_1x2 > 0.0:
            for k in ["prob_local", "prob_empate", "prob_visitante"]:
                if k in resultado:
                    resultado[k] /= suma_1x2

        # Metadatos del ensemble
        resultado["pesos_modelos"] = dict(pesos)
        resultado["riesgo_modelo"] = self.calcular_riesgo_modelo(p_dc, p_bvp, p_b, p_xgb)

        return resultado

    # ------------------------------------------------------------------
    # Riesgo del modelo (desacuerdo entre modelos)
    # ------------------------------------------------------------------

    def calcular_riesgo_modelo(
        self,
        p_dc: dict[str, Any],
        p_bvp: dict[str, Any],
        p_b: dict[str, Any],
        p_xgb: dict[str, Any] | None = None,
    ) -> float:
        """
        Calcula el riesgo de modelo como la desviación estándar promedio de las
        predicciones de los 3 modelos en puntos porcentuales (pp).

        A mayor desacuerdo entre modelos, mayor riesgo. Un riesgo > 5 pp indica
        incertidumbre significativa en el ensemble.

        Parámetros:
            p_dc: Predicción de Dixon-Coles.
            p_bvp: Predicción de Poisson Bivariado.
            p_b: Predicción del Modelo B.

        Retorna:
            Riesgo en puntos porcentuales (0.0 a ~50.0).
        """
        claves = ["prob_local", "prob_empate", "prob_visitante", "over_2_5", "btts"]
        stds: list[float] = []

        modelos_activos_preds = [p for p in [p_dc, p_bvp, p_b, p_xgb] if p]
        for clave in claves:
            vals = [
                float(p.get(clave, 0.0))
                for p in modelos_activos_preds
                if clave in p
            ]
            if len(vals) >= 2:
                stds.append(float(np.std(vals, ddof=0)) * 100.0)

        return float(np.mean(stds)) if stds else 0.0

    # ------------------------------------------------------------------
    # Interfaz de consulta
    # ------------------------------------------------------------------

    def obtener_pesos_actuales(self, liga_id: str = "", mercado: str = "1X2") -> dict[str, float]:
        """
        Retorna los pesos actuales para una liga × mercado.

        Parámetros:
            liga_id: Identificador de la liga.
            mercado: Mercado de apuestas.

        Retorna:
            Diccionario {modelo: peso}.
        """
        return self._pesos_activos(liga_id, mercado)

    def obtener_pesos_todos_mercados(self, liga_id: str) -> dict[str, dict[str, float]]:
        """
        Retorna todos los pesos guardados para una liga (todos los mercados).

        Parámetros:
            liga_id: Identificador de la liga.

        Retorna:
            Diccionario {mercado: {modelo: peso}}.
        """
        return dict(self._pesos.get(liga_id, {}))

    def esta_congelado(self, nombre: str, liga_id: str) -> bool:
        """
        Verifica si un modelo está congelado para una liga.

        Parámetros:
            nombre: Nombre del modelo.
            liga_id: Identificador de la liga.

        Retorna:
            True si el modelo está congelado, False en caso contrario.
        """
        return nombre in self._congelados.get(liga_id, set())


if __name__ == "__main__":
    """CLI para inicializar pesos BMA por defecto en la base de datos."""
    import argparse
    import yaml
    from motor.base_datos import obtener_motor, obtener_sesion, Partido

    parser = argparse.ArgumentParser(description="Inicializar/actualizar pesos del ensemble BMA")
    parser.add_argument("--liga", default=None, help="Liga a procesar. Todas si se omite.")
    args = parser.parse_args()

    with open("config.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    motor_db = obtener_motor(cfg)
    crear_todas = __import__("motor.base_datos", fromlist=["crear_todas_tablas"]).crear_todas_tablas
    crear_todas(motor_db)
    FabricaSesion = obtener_sesion(motor_db)
    bma = EnsembleBMA(cfg)

    with FabricaSesion() as sesion:
        consulta = sesion.query(Partido.competicion_id).distinct()
        if args.liga:
            consulta = consulta.filter(Partido.competicion_id == args.liga)
        ligas = [r[0] for r in consulta.all()]

        if not ligas:
            logger.warning("No hay ligas en la base de datos.")
        else:
            for liga_id in ligas:
                pesos = bma.obtener_pesos_actuales(liga_id=liga_id, mercado="1X2")
                logger.info("Pesos BMA iniciales para liga={}: {}", liga_id, pesos)
            sesion.commit()
            logger.info("Pesos BMA inicializados para {} ligas.", len(ligas))
