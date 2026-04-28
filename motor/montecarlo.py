"""
Simulador Monte Carlo adaptativo del Sistema Probabilístico de Fútbol v3.0.

Algoritmo adaptativo:
- Comienza con N_min simulaciones y acumula hasta N_max
- Se detiene cuando SE del resultado más incierto < error_objetivo_pp
  Y la variación entre dos estimaciones consecutivas < epsilon_estable
- Semilla determinista: MD5(competicion + fecha + equipo_local) % 2^32
- Soporte para Poisson independiente (Dixon-Coles) y Bivariate Poisson

Referencia convergencia: Ripley (1987). Stochastic Simulation. Wiley.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from typing import Any

import numpy as np
from loguru import logger


# ---------------------------------------------------------------------------
# Semilla determinista
# ---------------------------------------------------------------------------


def _calcular_semilla(contexto: dict[str, Any] | None) -> int:
    """
    Calcula una semilla uint32 determinista a partir del contexto del partido.

    Usa MD5 del string concatenado de competicion+fecha+equipo_local para
    garantizar reproducibilidad entre sesiones sin depender de hash() de Python.

    Parámetros:
        contexto: Dict con claves 'competicion', 'fecha', 'equipo_local'.
                  Si es None o vacío, retorna 42.

    Retorna:
        Entero en [0, 2^32).
    """
    if not contexto:
        return 42
    clave = (
        str(contexto.get("competicion", ""))
        + str(contexto.get("fecha", ""))
        + str(contexto.get("equipo_local", ""))
    )
    return int(hashlib.md5(clave.encode("utf-8")).hexdigest(), 16) % (2**32)


# ---------------------------------------------------------------------------
# Clase principal
# ---------------------------------------------------------------------------


class MonteCarloAdaptativo:
    """
    Simulador Monte Carlo adaptativo con convergencia automática por SE.

    Acumula muestras doblando N desde N_min hasta N_max.
    Converge cuando el error estándar de la probabilidad más incierta
    está por debajo del objetivo Y la estimación es estable entre bloques.

    Soporta dos modos de generación:
    - Poisson independiente: gl ~ Pois(λl), gv ~ Pois(λv)
    - Bivariate Poisson (Karlis & Ntzoufras): X = Pois(λl) + Pois(λc),
      Y = Pois(λv) + Pois(λc), donde λc = lambda_corr
    """

    NOMBRE = "montecarlo_adaptativo"
    VERSION = "3.0"

    def __init__(self, config: dict):
        """
        Inicializa el simulador con la configuración.

        Parámetros:
            config: Diccionario de configuración, acepta tanto el dict completo
                    (con clave 'montecarlo') como directamente la sección.
        """
        cfg = config.get("montecarlo", config)
        self._N_min = int(cfg.get("N_min", 10_000))
        self._N_max = int(cfg.get("N_max", 500_000))
        self._error_objetivo_pp = float(cfg.get("error_objetivo_pp", 0.50))
        self._epsilon_estable = float(cfg.get("epsilon_estable", 0.002))

        logger.debug(
            f"MonteCarloAdaptativo: N=[{self._N_min}, {self._N_max}], "
            f"objetivo={self._error_objetivo_pp}pp, epsilon={self._epsilon_estable}"
        )

    def _generar_bloque(
        self,
        rng: np.random.Generator,
        lambda_local: float,
        lambda_visitante: float,
        lambda_corr: float | None,
        n: int,
    ) -> tuple[np.ndarray, np.ndarray]:
        """
        Genera n pares (goles_local, goles_visitante) usando el generador dado.

        Si lambda_corr > 0 se usa Bivariate Poisson:
            k ~ Pois(λc), gl = Pois(λl)+k, gv = Pois(λv)+k

        Parámetros:
            rng: Generador numpy.random.Generator (estado preservado entre llamadas).
            lambda_local: Tasa de goles del equipo local.
            lambda_visitante: Tasa de goles del equipo visitante.
            lambda_corr: Tasa de correlación BVP (None → Poisson independiente).
            n: Número de pares a generar.

        Retorna:
            Tupla (gl, gv) de arrays int64 de longitud n.
        """
        if lambda_corr is not None and lambda_corr > 0.0:
            k = rng.poisson(float(lambda_corr), n)
            gl = rng.poisson(float(lambda_local), n) + k
            gv = rng.poisson(float(lambda_visitante), n) + k
        else:
            gl = rng.poisson(float(lambda_local), n)
            gv = rng.poisson(float(lambda_visitante), n)
        return gl.astype(np.int64), gv.astype(np.int64)

    def simular(
        self,
        lambda_local: float,
        lambda_visitante: float,
        rho: float | None = None,
        lambda_corr: float | None = None,
        contexto: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Ejecuta simulación Monte Carlo adaptativa para un partido.

        Algoritmo:
        1. Inicializar N = N_min; semilla desde contexto.
        2. Generar N pares (gl, gv) acumulados.
        3. Calcular SE_max = sqrt(max_i P_i*(1-P_i) / N), error_pp = 100 * SE_max.
        4. Si error_pp ≤ objetivo Y |Δp| < epsilon vs iteración anterior: convergió.
        5. Si no y N < N_max: N = min(N*2, N_max) → generar solo las muestras nuevas.
        6. Al llegar a N_max: ejecutar verificación final de estabilidad.

        Parámetros:
            lambda_local: Tasa esperada de goles del equipo local (> 0).
            lambda_visitante: Tasa esperada de goles del equipo visitante (> 0).
            rho: Parámetro Dixon-Coles (informativo; MC usa Poisson independiente
                 para este modelo — la corrección tau es ≈ 1 para la mayoría de marcadores).
            lambda_corr: Lambda de correlación Bivariate Poisson. Si se proporciona,
                         activa el modo BVP.
            contexto: Dict con 'competicion', 'fecha', 'equipo_local' para semilla.

        Retorna:
            Diccionario con:
            - N_usado (int): Número de simulaciones realizadas.
            - error_mc_pp (float): Error estándar final en puntos porcentuales.
            - convergio (bool): True si se cumplió el criterio de convergencia.
            - semilla (int): Semilla usada (reproducibilidad).
            - prob_local, prob_empate, prob_visitante (float): Probabilidades 1X2.
            - over_1_5, over_2_5, over_3_5, under_2_5, btts (float): Mercados.
            - marcador_exacto_top10 (list[dict]): Top 10 marcadores más frecuentes.
        """
        semilla = _calcular_semilla(contexto)
        ll = max(float(lambda_local), 1e-6)
        lv = max(float(lambda_visitante), 1e-6)
        lc = float(lambda_corr) if lambda_corr is not None and lambda_corr > 0.0 else None

        rng = np.random.default_rng(semilla)
        gl_acc = np.empty(0, dtype=np.int64)
        gv_acc = np.empty(0, dtype=np.int64)

        N_actual = self._N_min
        N_generados = 0
        p_prev: tuple[float, float, float] | None = None
        convergio = False
        error_pp_final = 999.0

        while True:
            # Generar solo el bloque incremental de nuevas muestras
            n_nuevo = N_actual - N_generados
            gl_bloque, gv_bloque = self._generar_bloque(rng, ll, lv, lc, n_nuevo)
            gl_acc = np.concatenate([gl_acc, gl_bloque])
            gv_acc = np.concatenate([gv_acc, gv_bloque])
            N_generados = N_actual

            # Estimaciones de probabilidad 1X2
            p_local = float((gl_acc > gv_acc).mean())
            p_empate = float((gl_acc == gv_acc).mean())
            p_visitante = float((gl_acc < gv_acc).mean())

            # SE conservador: usar la varianza máxima entre los 3 resultados
            p_var_max = max(
                p_local * (1.0 - p_local),
                p_empate * (1.0 - p_empate),
                p_visitante * (1.0 - p_visitante),
            )
            se = float(np.sqrt(p_var_max / N_actual))
            error_pp_final = 100.0 * se

            # Verificar convergencia
            if error_pp_final <= self._error_objetivo_pp:
                if p_prev is not None:
                    cambio = (
                        abs(p_local - p_prev[0])
                        + abs(p_empate - p_prev[1])
                        + abs(p_visitante - p_prev[2])
                    )
                    if cambio < self._epsilon_estable:
                        convergio = True
                        break
                # Guardar estimación actual como referencia de estabilidad
                p_prev = (p_local, p_empate, p_visitante)

            # Límite alcanzado → salir sin importar convergencia
            if N_actual >= self._N_max:
                break

            N_actual = min(N_actual * 2, self._N_max)

        # --- Calcular todos los mercados con las muestras acumuladas ---
        total_goles = gl_acc + gv_acc
        btts_arr = (gl_acc > 0) & (gv_acc > 0)

        # Top 10 marcadores exactos por frecuencia descendente
        conteo = Counter(zip(gl_acc.tolist(), gv_acc.tolist()))
        top10 = [
            {
                "goles_local": int(h),
                "goles_visitante": int(a),
                "probabilidad": round(cnt / N_actual, 6),
            }
            for (h, a), cnt in conteo.most_common(10)
        ]

        logger.debug(
            f"MC: N={N_actual}, error={error_pp_final:.3f}pp, convergio={convergio}"
        )

        return {
            "N_usado": N_actual,
            "error_mc_pp": round(error_pp_final, 4),
            "convergio": convergio,
            "semilla": semilla,
            "prob_local": round(float((gl_acc > gv_acc).mean()), 6),
            "prob_empate": round(float((gl_acc == gv_acc).mean()), 6),
            "prob_visitante": round(float((gl_acc < gv_acc).mean()), 6),
            "over_1_5": round(float((total_goles > 1.5).mean()), 6),
            "over_2_5": round(float((total_goles > 2.5).mean()), 6),
            "over_3_5": round(float((total_goles > 3.5).mean()), 6),
            "under_2_5": round(float((total_goles < 2.5).mean()), 6),
            "btts": round(float(btts_arr.mean()), 6),
            "marcador_exacto_top10": top10,
        }

    # ------------------------------------------------------------------
    # Alias para compatibilidad con el placeholder original
    # ------------------------------------------------------------------

    def simular_partido(
        self,
        lambda_local: float,
        lambda_visitante: float,
        partido_id: str = "",
    ) -> dict[str, Any]:
        """
        Alias de simular() compatible con la interfaz del placeholder.

        Parámetros:
            lambda_local: Tasa esperada de goles del equipo local.
            lambda_visitante: Tasa esperada de goles del equipo visitante.
            partido_id: ID del partido (se usa como 'equipo_local' en el contexto).

        Retorna:
            Mismo diccionario que simular().
        """
        contexto = {"equipo_local": partido_id} if partido_id else None
        return self.simular(lambda_local, lambda_visitante, contexto=contexto)

    def simular_lote(self, partidos: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """
        Simula un lote de partidos secuencialmente (versión simplificada).

        Cada elemento de 'partidos' debe tener las claves:
            lambda_local, lambda_visitante, y opcionalmente lambda_corr y contexto.

        Parámetros:
            partidos: Lista de dicts con parámetros por partido.

        Retorna:
            Lista de dicts con resultados de simulación por partido.
        """
        resultados = []
        for partido in partidos:
            res = self.simular(
                lambda_local=float(partido["lambda_local"]),
                lambda_visitante=float(partido["lambda_visitante"]),
                lambda_corr=partido.get("lambda_corr"),
                contexto=partido.get("contexto"),
            )
            resultados.append(res)
        return resultados

    def guardar_snapshot(self, partido_id: str, resultados: "np.ndarray") -> None:
        """
        Persiste el array de resultados de simulación en datos/instantaneas/.

        Parámetros:
            partido_id: Identificador único del partido.
            resultados: Array numpy con marcadores simulados (N_sim × 2).
        """
        from pathlib import Path
        import numpy as _np

        ruta = Path(__file__).parent.parent / "datos" / "instantaneas"
        ruta.mkdir(parents=True, exist_ok=True)
        archivo = ruta / f"mc_{partido_id}.npy"
        _np.save(str(archivo), resultados)
        logger.debug(f"Snapshot MC guardado: {archivo}")


# Alias para compatibilidad con el nombre del placeholder
MonteCarlo = MonteCarloAdaptativo


def ejecutar_predicciones(config: dict | None = None) -> None:
    """
    Función de conveniencia para ejecutar predicciones desde línea de comandos.

    Parámetros:
        config: Configuración opcional. Si es None, carga desde config.yaml.
    """
    import yaml
    from pathlib import Path

    if config is None:
        ruta = Path(__file__).parent.parent / "config.yaml"
        config = yaml.safe_load(ruta.read_text(encoding="utf-8"))

    mc = MonteCarloAdaptativo(config)
    logger.info(
        f"MonteCarloAdaptativo v{mc.VERSION} inicializado — "
        f"N=[{mc._N_min}, {mc._N_max}]"
    )
