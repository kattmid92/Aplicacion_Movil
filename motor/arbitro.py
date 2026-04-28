# -*- coding: utf-8 -*-
"""
Estadísticas de árbitros desde Football-Data CSVs.

Factores calculados por árbitro:
  - over_rate: fracción de partidos con >2.5 goles (ajusta over25 prediction)
  - home_bias: gana local más de lo normal con este árbitro (ajusta pl)
  - cards_rate: tarjetas por partido (informativo)

Ajuste lambda: árbitros con over_rate muy alto/bajo ajustan ligeramente los lambdas.
"""
from __future__ import annotations
import csv
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Optional

ROOT   = Path(__file__).resolve().parent.parent
CRUDOS = ROOT / "datos" / "crudos"
_CODIGOS = ["E0", "SP1", "I1", "D1", "F1", "P1", "B1", "N1"]
_MIN_PARTIDOS = 15   # mínimo para considerar stats significativas
_K_ARBITRO = 0.06   # máximo ±3% de ajuste en lambda

@lru_cache(maxsize=1)
def _calcular_stats_arbitros() -> dict[str, dict]:
    """
    Calcula estadísticas agregadas por árbitro.
    Retorna: {nombre_arbitro: {partidos, over25_rate, home_win_rate, cards_avg}}
    """
    stats: dict[str, dict] = defaultdict(lambda: {
        "partidos": 0, "over25": 0, "home_wins": 0,
        "total_cards": 0, "total_goles": 0
    })

    for codigo in _CODIGOS:
        for ruta in sorted(CRUDOS.glob(f"{codigo}_*.csv")):
            try:
                with ruta.open(encoding="latin-1", newline="") as f:
                    for row in csv.DictReader(f):
                        ref = (row.get("Referee") or "").strip()
                        if not ref or ref in ("", "N/A"):
                            continue
                        try:
                            fthg = int(float(row.get("FTHG") or 0))
                            ftag = int(float(row.get("FTAG") or 0))
                            hy   = int(float(row.get("HY") or 0))
                            ay   = int(float(row.get("AY") or 0))
                            hr   = int(float(row.get("HR") or 0))
                            ar   = int(float(row.get("AR") or 0))
                        except (ValueError, TypeError):
                            continue
                        ftr = (row.get("FTR") or "").strip()
                        s = stats[ref]
                        s["partidos"]    += 1
                        s["total_goles"] += fthg + ftag
                        s["over25"]      += 1 if (fthg + ftag) > 2.5 else 0
                        s["home_wins"]   += 1 if ftr == "H" else 0
                        s["total_cards"] += hy + ay + hr + ar
            except Exception:
                continue

    # Calcular ratios
    resultado = {}
    for ref, s in stats.items():
        n = s["partidos"]
        if n < _MIN_PARTIDOS:
            continue
        resultado[ref] = {
            "partidos":      n,
            "over25_rate":   round(s["over25"] / n, 4),
            "home_win_rate": round(s["home_wins"] / n, 4),
            "goles_avg":     round(s["total_goles"] / n, 4),
            "cards_avg":     round(s["total_cards"] / n, 4),
        }
    return resultado


def _buscar_arbitro(nombre: str, stats: dict) -> Optional[dict]:
    if not nombre:
        return None
    norm = nombre.lower().strip()
    if norm in {k.lower(): k for k in stats}:
        clave = {k.lower(): k for k in stats}[norm]
        return stats[clave]
    for k, v in stats.items():
        if norm in k.lower() or k.lower() in norm:
            return v
    return None


# Over25 global media para calcular desviación
_MEDIA_OVER25 = 0.52  # aprox histórico en ligas europeas


def obtener_factor_arbitro(nombre_arbitro: str) -> dict:
    """
    Retorna factores de ajuste para el árbitro dado.

    Returns:
        {
          "factor_lambda": float,  # ajusta lambdas globalmente (over/under tendency)
          "factor_home":   float,  # ajusta pl (home bias del árbitro)
          "encontrado":    bool,
        }
    """
    stats = _calcular_stats_arbitros()
    data = _buscar_arbitro(nombre_arbitro, stats)

    if not data:
        return {"factor_lambda": 1.0, "factor_home": 1.0, "encontrado": False}

    # Desviación del over25 vs media global
    over_dev = data["over25_rate"] - _MEDIA_OVER25  # positivo = árbitro genera más goles
    factor_lambda = max(0.97, min(1.03, 1.0 + _K_ARBITRO * over_dev))

    # Desviación del home win rate vs media global (~0.46)
    home_dev = data["home_win_rate"] - 0.46
    factor_home = max(0.98, min(1.02, 1.0 + 0.04 * home_dev))

    return {
        "factor_lambda": round(factor_lambda, 4),
        "factor_home":   round(factor_home, 4),
        "over25_rate":   data["over25_rate"],
        "encontrado":    True,
    }


def invalidar_cache() -> None:
    _calcular_stats_arbitros.cache_clear()
