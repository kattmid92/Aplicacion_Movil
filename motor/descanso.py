# -*- coding: utf-8 -*-
"""
Fatiga por días de descanso — ajuste de lambda según días desde último partido.
< 3 días: 0.91 | 3-4 días: 0.95 | 5-6 días: 0.98 | 7-14 días: 1.00 | >14 días: 0.98
"""
from __future__ import annotations
import csv
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
CRUDOS = ROOT / "datos" / "crudos"
_LIGA_CODIGOS = ["E0", "SP1", "I1", "D1", "F1", "P1", "B1", "N1"]

@lru_cache(maxsize=1)
def _ultimos_partidos() -> dict[str, datetime]:
    """Fecha del último partido para cada equipo."""
    ultimo: dict[str, datetime] = {}
    for codigo in _LIGA_CODIGOS:
        for ruta in sorted(CRUDOS.glob(f"{codigo}_*.csv")):
            try:
                with ruta.open(encoding="latin-1", newline="") as f:
                    for row in csv.DictReader(f):
                        home = (row.get("HomeTeam") or "").strip()
                        away = (row.get("AwayTeam") or "").strip()
                        fthg = row.get("FTHG") or row.get("HG") or ""
                        ftag = row.get("FTAG") or row.get("AG") or ""
                        fecha_str = (row.get("Date") or "").strip()
                        if not (home and away and fthg and ftag and fecha_str):
                            continue
                        try:
                            int(float(fthg)); int(float(ftag))
                        except (ValueError, TypeError):
                            continue
                        fecha = None
                        for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d"):
                            try:
                                fecha = datetime.strptime(fecha_str, fmt)
                                break
                            except ValueError:
                                pass
                        if not fecha:
                            continue
                        for eq in [home, away]:
                            k = eq.lower().strip()
                            if k not in ultimo or fecha > ultimo[k]:
                                ultimo[k] = fecha
            except Exception:
                continue
    return ultimo

def _dias_descanso(equipo: str, fecha_partido: datetime) -> Optional[int]:
    ultimos = _ultimos_partidos()
    norm = equipo.lower().strip()
    fecha_ult = ultimos.get(norm)
    if not fecha_ult:
        for k, v in ultimos.items():
            if (norm in k or k in norm) and len(min(norm, k, key=len)) >= 5:
                fecha_ult = v
                break
    if not fecha_ult:
        return None
    return max(0, (fecha_partido - fecha_ult).days)

def _factor(dias: Optional[int]) -> float:
    if dias is None:  return 1.0
    if dias < 3:      return 0.91
    if dias < 5:      return 0.95
    if dias < 7:      return 0.98
    if dias <= 14:    return 1.00
    return 0.98

def obtener_factores_descanso(
    local: str,
    visitante: str,
    fecha_partido: Optional[datetime] = None,
) -> tuple[float, float]:
    """Retorna (factor_local, factor_visitante) por días de descanso."""
    if fecha_partido is None:
        fecha_partido = datetime.now()
    return _factor(_dias_descanso(local, fecha_partido)), _factor(_dias_descanso(visitante, fecha_partido))

def invalidar_cache() -> None:
    _ultimos_partidos.cache_clear()
