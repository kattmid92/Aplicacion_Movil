"""
Consensus Odds — Integración con The Odds API v4.

Obtiene cuotas de casas europeas (Pinnacle, Bet365, etc.) para partidos
de fútbol próximos y las convierte en probabilidades implícitas sin margen,
usando el método Shin para eliminar el overround de forma óptima.

Las probabilidades resultantes se usan como feature adicional en el pipeline
de features.py, capturando información de mercado no modelada internamente
(lesiones, clima de vestuario, smart money, etc.).

Referencia método Shin:
  Shin, H.S. (1993). Measuring the Incidence of Insider Trading in a Market
  for State-Contingent Claims. Economic Journal 103(420), 1141-1153.

Configuración:
  La API key se lee de `.env` (ODDS_API_KEY) o de config.yaml → consensus_odds.api_key
  O se puede pasar directamente al constructor.

Plan gratuito: 500 requests/mes — suficiente para uso diario con cache.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

import httpx
from loguru import logger
from motor.credenciales import odds_api_key

# ─────────────────────────────────────────────────────────────────────────────
# Constantes
# ─────────────────────────────────────────────────────────────────────────────

BASE_URL = "https://api.the-odds-api.com/v4"

# Mapa de ligas del sistema → sport_key de The Odds API
LIGAS_SPORT_KEY: dict[str, str] = {
    "Premier League (Inglaterra)": "soccer_epl",
    "La Liga (España)":            "soccer_spain_la_liga",
    "Bundesliga (Alemania)":       "soccer_germany_bundesliga",
    "Serie A (Italia)":            "soccer_italy_serie_a",
    "Ligue 1 (Francia)":           "soccer_france_ligue_1",
    "Eredivisie (Países Bajos)":   "soccer_netherlands_eredivisie",
    "Primeira Liga (Portugal)":    "soccer_portugal_primeira_liga",
    "Jupiler League (Bélgica)":    "soccer_belgium_first_div",
    "Champions League":            "soccer_uefa_champs_league",
    "Europa League":               "soccer_uefa_europa_league",
    "Copa Libertadores":           "soccer_conmebol_copa_libertadores",
}

# Casas bookmaker preferidas (de menor a mayor margen → más informativas)
BOOKMAKERS_PREFERIDOS = [
    "pinnacle",
    "betfair_ex_eu",
    "sport888",
    "unibet_eu",
    "williamhill",
    "bwin",
    "bet365",
    "betway",
]

# Cache: tiempo de validez en segundos (4 horas)
_CACHE_TTL_SEGUNDOS = 4 * 3600
_RUTA_CACHE = Path("datos/cache/consensus_odds.json")


# ─────────────────────────────────────────────────────────────────────────────
# Método Shin para eliminar overround
# ─────────────────────────────────────────────────────────────────────────────

def _shin_probabilities(cuotas: list[float]) -> list[float]:
    """
    Convierte cuotas brutas a probabilidades sin margen usando el método Shin.

    El método Shin modela el overround como consecuencia de la presencia de
    apostadores con información privilegiada (insiders), obteniendo una
    distribución de probabilidades más precisa que la simple renormalización.

    Algoritmo iterativo (converge en < 20 iteraciones para casos típicos):
      z = parámetro de insider trading (estimado iterativamente)
      p_i = sqrt(z^2 + 4*(1-z)*q_i^2/S) - z) / (2*(1-z))
      donde q_i = 1/cuota_i, S = suma de q_i

    Parámetros:
        cuotas: Lista de cuotas brutas del bookmaker (>1).

    Retorna:
        Lista de probabilidades sin margen, sumando a 1.
    """
    import numpy as np

    cuotas_arr = np.array([max(float(c), 1.001) for c in cuotas])
    q = 1.0 / cuotas_arr
    S = float(q.sum())

    # Si ya están normalizadas (S ≈ 1), retornar directamente
    if abs(S - 1.0) < 0.001:
        return (q / S).tolist()

    # Estimación iterativa del parámetro z (insider fraction)
    z = 0.0
    for _ in range(100):
        discriminante = z**2 + 4.0 * (1.0 - z) * q**2 / S
        discriminante = np.maximum(discriminante, 0.0)
        p = (np.sqrt(discriminante) - z) / (2.0 * (1.0 - z + 1e-12))
        z_nuevo = float((S - 1.0) / (S - p.sum()))
        if abs(z_nuevo - z) < 1e-8:
            break
        z = z_nuevo

    # Renormalizar para garantizar suma = 1
    p = p / p.sum()
    return p.tolist()


def _normalizar_simple(cuotas: list[float]) -> list[float]:
    """
    Normalización simple (Pari-mutuel) como fallback si Shin falla.

    Parámetros:
        cuotas: Lista de cuotas brutas.

    Retorna:
        Probabilidades normalizadas sumando a 1.
    """
    import numpy as np
    q = np.array([1.0 / max(float(c), 1.001) for c in cuotas])
    return (q / q.sum()).tolist()


# ─────────────────────────────────────────────────────────────────────────────
# Cache de disco
# ─────────────────────────────────────────────────────────────────────────────

def _cargar_cache() -> dict[str, Any]:
    """Carga el cache de odds desde disco si existe y no ha expirado."""
    try:
        if not _RUTA_CACHE.exists():
            return {}
        datos = json.loads(_RUTA_CACHE.read_text(encoding="utf-8"))
        ts = datos.get("_timestamp", 0.0)
        if time.time() - ts > _CACHE_TTL_SEGUNDOS:
            return {}
        return datos
    except Exception:
        return {}


def _guardar_cache(datos: dict[str, Any]) -> None:
    """Persiste el cache de odds en disco."""
    try:
        _RUTA_CACHE.parent.mkdir(parents=True, exist_ok=True)
        datos["_timestamp"] = time.time()
        _RUTA_CACHE.write_text(
            json.dumps(datos, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception as exc:
        logger.warning("No se pudo guardar cache consensus_odds: {}", exc)


# ─────────────────────────────────────────────────────────────────────────────
# Clase principal
# ─────────────────────────────────────────────────────────────────────────────

class ConsensusOdds:
    """
    Cliente de The Odds API v4 con método Shin y cache automático.

    Obtiene cuotas de casas europeas para partidos próximos y las convierte
    en probabilidades implícitas sin margen. Estas probabilidades se usan
    como features adicionales en el pipeline de predicción.

    Uso típico:
        odds = ConsensusOdds(config)
        features = odds.obtener_features_partido("Real Madrid", "Barcelona", "La Liga (España)")
        # → {"p_consensus_local": 0.52, "p_consensus_empate": 0.27,
        #    "p_consensus_visitante": 0.21, "consensus_disponible": True,
        #    "n_bookmakers": 5, "margen_mercado": 0.045}
    """

    def __init__(self, config: dict[str, Any] | None = None, api_key: str | None = None) -> None:
        """
        Inicializa el cliente de Consensus Odds.

        Parámetros:
            config: Diccionario de configuración completo (lee consensus_odds.api_key).
            api_key: API key directa (tiene prioridad sobre config).
        """
        cfg = (config or {}).get("consensus_odds", config or {})
        self._api_key: str = (
            api_key
            or cfg.get("api_key", "")
            or odds_api_key()
        )
        self._timeout: int = int(cfg.get("timeout_segundos", 10))
        self._usar_shin: bool = bool(cfg.get("usar_shin", True))

        # Cache en memoria: {sport_key: [partidos]}
        self._cache_memoria: dict[str, Any] = _cargar_cache()

        logger.debug("ConsensusOdds inicializado: api_key={}***", self._api_key[:6])

    # ──────────────────────────────────────────────────────────────────────────
    # Llamadas a la API
    # ──────────────────────────────────────────────────────────────────────────

    def _get(self, endpoint: str, params: dict[str, str]) -> list[dict] | None:
        """
        Realiza una llamada GET a la API con manejo de errores.

        Parámetros:
            endpoint: Ruta del endpoint (ej: '/sports/soccer_epl/odds').
            params: Parámetros de query string.

        Retorna:
            Lista de dicts con la respuesta, o None si hay error.
        """
        url = f"{BASE_URL}{endpoint}"
        params["apiKey"] = self._api_key

        try:
            with httpx.Client(timeout=self._timeout) as cliente:
                resp = cliente.get(url, params=params)

            # Registrar requests restantes
            restantes = resp.headers.get("x-requests-remaining", "?")
            usados = resp.headers.get("x-requests-used", "?")
            logger.debug(
                "Odds API: {} → {} | requests usados={} restantes={}",
                endpoint, resp.status_code, usados, restantes,
            )

            if resp.status_code == 200:
                return resp.json()
            elif resp.status_code == 401:
                logger.error("API key inválida para The Odds API")
            elif resp.status_code == 422:
                logger.warning("Parámetros inválidos en llamada a Odds API: {}", params)
            elif resp.status_code == 429:
                logger.warning("Rate limit alcanzado en The Odds API")
            else:
                logger.warning("Odds API respuesta {}: {}", resp.status_code, resp.text[:200])

        except httpx.TimeoutException:
            logger.warning("Timeout conectando a The Odds API ({}s)", self._timeout)
        except Exception as exc:
            logger.error("Error en llamada a The Odds API: {}", exc)

        return None

    def obtener_odds_liga(self, liga: str, forzar: bool = False) -> list[dict[str, Any]]:
        """
        Obtiene cuotas para todos los partidos próximos de una liga.

        Usa cache de memoria y disco (TTL 4 horas) para minimizar requests.

        Parámetros:
            liga: Nombre de la liga (clave de LIGAS_SPORT_KEY).
            forzar: Si True, ignora cache y descarga de nuevo.

        Retorna:
            Lista de partidos con cuotas por bookmaker.
        """
        sport_key = LIGAS_SPORT_KEY.get(liga)
        if not sport_key:
            logger.debug("Liga '{}' no tiene sport_key configurado para Odds API", liga)
            return []

        cache_key = f"odds_{sport_key}"

        # Verificar cache
        if not forzar and cache_key in self._cache_memoria:
            datos_cache = self._cache_memoria[cache_key]
            ts = datos_cache.get("timestamp", 0.0)
            if time.time() - ts < _CACHE_TTL_SEGUNDOS:
                logger.debug("Odds API: usando cache para liga={} ({})", liga, sport_key)
                return datos_cache.get("partidos", [])

        # Llamada a la API
        logger.info("Odds API: descargando cuotas para liga={} ({})", liga, sport_key)
        datos = self._get(
            f"/sports/{sport_key}/odds",
            params={
                "regions": "eu",
                "markets": "h2h",
                "oddsFormat": "decimal",
                "dateFormat": "iso",
            },
        )

        if datos is None:
            return []

        # Guardar en cache
        self._cache_memoria[cache_key] = {
            "timestamp": time.time(),
            "partidos": datos,
        }
        _guardar_cache(self._cache_memoria)

        return datos

    # ──────────────────────────────────────────────────────────────────────────
    # Procesamiento de cuotas
    # ──────────────────────────────────────────────────────────────────────────

    def _extraer_cuotas_partido(
        self, partido: dict[str, Any]
    ) -> dict[str, Any] | None:
        """
        Extrae las cuotas consenso de un partido usando los bookmakers preferidos.

        Selecciona el bookmaker con menor margen (Pinnacle primero) y aplica
        el método Shin para obtener probabilidades sin overround.

        Parámetros:
            partido: Dict de un partido de la Odds API.

        Retorna:
            Dict con probabilidades sin margen, o None si no hay datos.
        """
        import numpy as np

        bookmakers = partido.get("bookmakers", [])
        if not bookmakers:
            return None

        # Ordenar por preferencia (menos margen primero)
        def _prioridad(bm: dict) -> int:
            key = bm.get("key", "")
            try:
                return BOOKMAKERS_PREFERIDOS.index(key)
            except ValueError:
                return len(BOOKMAKERS_PREFERIDOS)

        bookmakers_ordenados = sorted(bookmakers, key=_prioridad)

        # Recopilar cuotas de todos los bookmakers para consenso
        cuotas_local: list[float] = []
        cuotas_empate: list[float] = []
        cuotas_visitante: list[float] = []
        margenes: list[float] = []

        for bm in bookmakers_ordenados:
            for market in bm.get("markets", []):
                if market.get("key") != "h2h":
                    continue
                outcomes = market.get("outcomes", [])
                if len(outcomes) < 2:
                    continue

                # Mapear home/away/draw
                cuotas_bm = {o["name"]: o["price"] for o in outcomes}
                home_name = partido.get("home_team", "")
                away_name = partido.get("away_team", "")
                draw_key = "Draw"

                c_h = cuotas_bm.get(home_name)
                c_a = cuotas_bm.get(away_name)
                c_d = cuotas_bm.get(draw_key)

                if c_h and c_a:
                    cuotas_bm_lista = [c_h, c_a]
                    if c_d:
                        cuotas_bm_lista = [c_h, c_d, c_a]

                    margen_bm = sum(1.0 / c for c in cuotas_bm_lista) - 1.0
                    margenes.append(margen_bm)

                    if c_d:
                        cuotas_local.append(float(c_h))
                        cuotas_empate.append(float(c_d))
                        cuotas_visitante.append(float(c_a))

        if not cuotas_local:
            return None

        # Cuota consenso = mediana de todos los bookmakers
        c_local_med = float(np.median(cuotas_local))
        c_empate_med = float(np.median(cuotas_empate))
        c_visit_med = float(np.median(cuotas_visitante))
        margen_med = float(np.median(margenes)) if margenes else 0.05

        # Aplicar método Shin para eliminar overround
        try:
            if self._usar_shin:
                probs = _shin_probabilities([c_local_med, c_empate_med, c_visit_med])
            else:
                probs = _normalizar_simple([c_local_med, c_empate_med, c_visit_med])
        except Exception:
            probs = _normalizar_simple([c_local_med, c_empate_med, c_visit_med])

        return {
            "p_consensus_local":     round(probs[0], 5),
            "p_consensus_empate":    round(probs[1], 5),
            "p_consensus_visitante": round(probs[2], 5),
            "cuota_mercado_local":   round(c_local_med, 3),
            "cuota_mercado_empate":  round(c_empate_med, 3),
            "cuota_mercado_visit":   round(c_visit_med, 3),
            "n_bookmakers":          len(cuotas_local),
            "margen_mercado":        round(margen_med, 4),
            "consensus_disponible":  True,
        }

    @staticmethod
    def _normalizar_nombre(nombre: str) -> str:
        """Normaliza nombre de equipo para comparación fuzzy."""
        import unicodedata
        nombre = unicodedata.normalize("NFD", nombre)
        nombre = "".join(c for c in nombre if unicodedata.category(c) != "Mn")
        return nombre.lower().strip()

    def _match_equipo(self, nombre_sistema: str, nombre_api: str) -> bool:
        """
        Verifica si dos nombres de equipo corresponden al mismo equipo.

        Usa comparación fuzzy: normalización + substrings de palabras clave.

        Parámetros:
            nombre_sistema: Nombre en el sistema (ej: "Real Madrid").
            nombre_api: Nombre en la API (ej: "Real Madrid CF").

        Retorna:
            True si parecen el mismo equipo.
        """
        n1 = self._normalizar_nombre(nombre_sistema)
        n2 = self._normalizar_nombre(nombre_api)

        # Coincidencia exacta
        if n1 == n2:
            return True

        # Coincidencia por palabras clave (mínimo 1 palabra de 4+ chars)
        palabras1 = {p for p in n1.split() if len(p) >= 4}
        palabras2 = {p for p in n2.split() if len(p) >= 4}
        if palabras1 and palabras2 and palabras1 & palabras2:
            return True

        # Una contiene a la otra
        if n1 in n2 or n2 in n1:
            return True

        return False

    # ──────────────────────────────────────────────────────────────────────────
    # API pública
    # ──────────────────────────────────────────────────────────────────────────

    def obtener_features_partido(
        self,
        equipo_local: str,
        equipo_visitante: str,
        liga: str,
    ) -> dict[str, Any]:
        """
        Obtiene los features de consensus odds para un partido específico.

        Busca el partido en los datos de la API por nombre de equipo
        (con matching fuzzy para manejar variantes de nombres).

        Parámetros:
            equipo_local: Nombre del equipo local en el sistema.
            equipo_visitante: Nombre del equipo visitante.
            liga: Nombre de la liga en el sistema.

        Retorna:
            Diccionario con:
            - p_consensus_local, p_consensus_empate, p_consensus_visitante (float)
            - cuota_mercado_local, cuota_mercado_empate, cuota_mercado_visit (float)
            - n_bookmakers (int): número de casas que ofrecen el partido
            - margen_mercado (float): margen promedio del mercado
            - consensus_disponible (bool): True si se encontraron datos
        """
        _fallback = {
            "p_consensus_local":     0.0,
            "p_consensus_empate":    0.0,
            "p_consensus_visitante": 0.0,
            "cuota_mercado_local":   0.0,
            "cuota_mercado_empate":  0.0,
            "cuota_mercado_visit":   0.0,
            "n_bookmakers":          0,
            "margen_mercado":        0.0,
            "consensus_disponible":  False,
        }

        if not self._api_key:
            return _fallback

        partidos = self.obtener_odds_liga(liga)
        if not partidos:
            return _fallback

        # Buscar el partido por nombre de equipo
        for partido in partidos:
            home_api = partido.get("home_team", "")
            away_api = partido.get("away_team", "")

            if (
                self._match_equipo(equipo_local, home_api)
                and self._match_equipo(equipo_visitante, away_api)
            ):
                resultado = self._extraer_cuotas_partido(partido)
                if resultado:
                    logger.debug(
                        "Consensus odds encontrado: {} vs {} → p_l={:.3f} p_e={:.3f} p_v={:.3f}",
                        equipo_local, equipo_visitante,
                        resultado["p_consensus_local"],
                        resultado["p_consensus_empate"],
                        resultado["p_consensus_visitante"],
                    )
                    return resultado

        logger.debug(
            "No se encontraron consensus odds para {} vs {} en {}",
            equipo_local, equipo_visitante, liga,
        )
        return _fallback

    def obtener_features_lote(
        self,
        partidos: list[dict[str, str]],
        liga: str,
    ) -> list[dict[str, Any]]:
        """
        Obtiene features de consensus odds para múltiples partidos de una liga.

        Descarga los odds de la liga una sola vez y luego busca cada partido.
        Mucho más eficiente que llamadas individuales.

        Parámetros:
            partidos: Lista de dicts con 'local' y 'visitante'.
            liga: Nombre de la liga.

        Retorna:
            Lista de dicts de features, uno por partido.
        """
        # Precalentar cache con una sola llamada
        self.obtener_odds_liga(liga)

        return [
            self.obtener_features_partido(p["local"], p["visitante"], liga)
            for p in partidos
        ]

    def obtener_ev_partido(
        self,
        equipo_local: str,
        equipo_visitante: str,
        liga: str,
        p_modelo_local: float,
        p_modelo_empate: float,
        p_modelo_visitante: float,
    ) -> dict[str, Any]:
        """
        Calcula el Expected Value (EV) comparando probabilidades del modelo
        con las cuotas del mercado.

        EV = p_modelo × cuota_mercado - 1
        EV > 0 → apuesta con valor positivo esperado
        EV < 0 → apuesta con valor negativo esperado

        Parámetros:
            equipo_local, equipo_visitante, liga: Identificación del partido.
            p_modelo_local/empate/visitante: Probabilidades del modelo interno.

        Retorna:
            Diccionario con EV por resultado y resumen de la mejor apuesta.
        """
        features = self.obtener_features_partido(equipo_local, equipo_visitante, liga)

        if not features["consensus_disponible"]:
            return {
                "ev_disponible": False,
                "ev_local": 0.0,
                "ev_empate": 0.0,
                "ev_visitante": 0.0,
                "mejor_apuesta": None,
                "ev_mejor": 0.0,
            }

        c_l = features["cuota_mercado_local"]
        c_e = features["cuota_mercado_empate"]
        c_v = features["cuota_mercado_visit"]

        # EV = p_modelo * cuota_mercado - 1
        ev_l = round(p_modelo_local * c_l - 1.0, 4) if c_l > 1 else 0.0
        ev_e = round(p_modelo_empate * c_e - 1.0, 4) if c_e > 1 else 0.0
        ev_v = round(p_modelo_visitante * c_v - 1.0, 4) if c_v > 1 else 0.0

        evs = {"local": ev_l, "empate": ev_e, "visitante": ev_v}
        mejor = max(evs, key=evs.get)
        ev_mejor = evs[mejor]

        return {
            "ev_disponible":  True,
            "ev_local":       ev_l,
            "ev_empate":      ev_e,
            "ev_visitante":   ev_v,
            "mejor_apuesta":  mejor if ev_mejor > 0 else None,
            "ev_mejor":       ev_mejor,
            "cuota_local":    c_l,
            "cuota_empate":   c_e,
            "cuota_visitante":c_v,
        }

    def estado_api(self) -> dict[str, Any]:
        """
        Verifica el estado de la API key y los requests restantes.

        Retorna:
            Dict con requests_usados, requests_restantes, activa (bool).
        """
        try:
            # Hacemos una llamada mínima al endpoint de sports para obtener headers
            url = f"{BASE_URL}/sports"
            with httpx.Client(timeout=5) as cliente:
                resp = cliente.get(url, params={"apiKey": self._api_key})

            return {
                "activa":               resp.status_code == 200,
                "requests_usados":      int(resp.headers.get("x-requests-used", -1)),
                "requests_restantes":   int(resp.headers.get("x-requests-remaining", -1)),
                "status_code":          resp.status_code,
            }
        except Exception as exc:
            return {"activa": False, "error": str(exc)}


# ─────────────────────────────────────────────────────────────────────────────
# CLI de prueba
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    """
    CLI para probar la integración con The Odds API.

    Uso:
        python -m motor.consensus_odds
        python -m motor.consensus_odds --liga "Premier League (Inglaterra)"
        python -m motor.consensus_odds --estado
    """
    import argparse

    parser = argparse.ArgumentParser(description="Probar integración Consensus Odds")
    parser.add_argument("--liga", default="Premier League (Inglaterra)", help="Liga a consultar")
    parser.add_argument("--local", default=None, help="Equipo local para buscar")
    parser.add_argument("--visitante", default=None, help="Equipo visitante para buscar")
    parser.add_argument("--estado", action="store_true", help="Solo verificar estado de la API")
    args = parser.parse_args()

    odds = ConsensusOdds()

    if args.estado:
        estado = odds.estado_api()
        print(f"\n=== Estado The Odds API ===")
        for k, v in estado.items():
            print(f"  {k}: {v}")
    elif args.local and args.visitante:
        features = odds.obtener_features_partido(args.local, args.visitante, args.liga)
        print(f"\n=== Features Consensus Odds ===")
        print(f"  Partido: {args.local} vs {args.visitante}")
        for k, v in features.items():
            print(f"  {k}: {v}")
    else:
        partidos = odds.obtener_odds_liga(args.liga)
        print(f"\n=== Partidos disponibles en {args.liga} ===")
        print(f"  Total: {len(partidos)}")
        for p in partidos[:5]:
            home = p.get("home_team", "?")
            away = p.get("away_team", "?")
            fecha = p.get("commence_time", "?")[:16]
            bms = len(p.get("bookmakers", []))
            print(f"  {fecha}  {home} vs {away}  ({bms} bookmakers)")
