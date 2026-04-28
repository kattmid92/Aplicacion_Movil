# -*- coding: utf-8 -*-
"""
Scraper de xG desde FBref.com — gratuito.
Complementa a Understat cubriendo ligas adicionales:
Championship, Eredivisie, Primeira Liga, Scottish Prem, Super Lig, etc.

FBref embede tablas HTML parseables con pandas.
Guarda en datos/crudos/fbref_{liga_code}_{temporada}.json
"""
from __future__ import annotations
import json
import time
from pathlib import Path
from typing import Optional

ROOT   = Path(__file__).resolve().parent.parent
CRUDOS = ROOT / "datos" / "crudos"

# FBref competition IDs (en URL)
_LIGAS_FBREF: dict[str, dict] = {
    "Championship (Inglaterra)": {
        "comp_id": "10", "liga_nombre": "Championship"
    },
    "Eredivisie (Paises Bajos)": {
        "comp_id": "23", "liga_nombre": "Eredivisie"
    },
    "Primeira Liga (Portugal)": {
        "comp_id": "32", "liga_nombre": "Primeira Liga"
    },
    "Premiership (Escocia)": {
        "comp_id": "40", "liga_nombre": "Scottish Premiership"
    },
    "Super Lig (Turquia)": {
        "comp_id": "26", "liga_nombre": "Super Lig"
    },
    "Super League (Grecia)": {
        "comp_id": "27", "liga_nombre": "Super League Greece"
    },
    "Liga MX (Mexico)": {
        "comp_id": "31", "liga_nombre": "Liga MX"
    },
    "Brasileirao (Brasil)": {
        "comp_id": "24", "liga_nombre": "Campeonato Brasileiro Série A"
    },
    "MLS (Estados Unidos)": {
        "comp_id": "22", "liga_nombre": "MLS"
    },
}

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

_BASE_URL = "https://fbref.com/en/comps/{comp_id}/{season}/schedule/{season}-{liga_nombre}-Scores-and-Fixtures"


def _temporada_fbref(anio: int) -> str:
    """Convierte año inicio → string temporada FBref."""
    return f"{anio}-{anio+1}"


def descargar_liga(
    liga: str,
    temporadas: list[int],
    progress_cb=None,
    omitir_existentes: bool = True,
) -> dict:
    """
    Descarga xG de FBref para una liga y temporadas dadas.
    temporadas: lista de años de inicio [2021, 2022, 2023, 2024]
    """
    try:
        import pandas as pd
    except ImportError:
        if progress_cb:
            progress_cb("  ⚠️  pandas no disponible — instala con: pip install pandas lxml")
        return {"guardados": 0, "errores": 0, "omitidos": 0}

    config = _LIGAS_FBREF.get(liga)
    if not config:
        return {"guardados": 0, "errores": 0, "omitidos": 0}

    CRUDOS.mkdir(parents=True, exist_ok=True)
    guardados = errores = omitidos = 0
    liga_code = liga.lower().replace(" ", "_").replace("(", "").replace(")", "")

    for anio in temporadas:
        temp_str = _temporada_fbref(anio)
        ruta = CRUDOS / f"fbref_{liga_code}_{temp_str}.json"

        if omitir_existentes and ruta.exists() and ruta.stat().st_size > 100:
            omitidos += 1
            continue

        url = _BASE_URL.format(
            comp_id=config["comp_id"],
            season=temp_str,
            liga_nombre=config["liga_nombre"].replace(" ", "-"),
        )

        if progress_cb:
            progress_cb(f"  Descargando FBref {liga} {temp_str}…")
        try:
            tablas = pd.read_html(url, attrs={"id": "sched_all"}, storage_options={"User-Agent": _HEADERS["User-Agent"]})
            if not tablas:
                errores += 1
                continue
            df = tablas[0]
            # Limpiar y extraer columnas relevantes
            cols_map = {}
            for col in df.columns:
                col_s = str(col).lower()
                if "home" in col_s and "xg" not in col_s:
                    cols_map["home"] = col
                elif "away" in col_s and "xg" not in col_s:
                    cols_map["away"] = col
                elif col_s in ("xg", "home xg", "xghome"):
                    cols_map["xg_home"] = col
                elif "xg" in col_s and "away" in col_s:
                    cols_map["xg_away"] = col
                elif col_s == "date":
                    cols_map["date"] = col
                elif col_s in ("score", "result"):
                    cols_map["score"] = col

            if "home" not in cols_map or "away" not in cols_map:
                errores += 1
                continue

            registros = []
            for _, row in df.iterrows():
                try:
                    home = str(row[cols_map["home"]]).strip()
                    away = str(row[cols_map["away"]]).strip()
                    if not home or not away or home == "nan" or away == "nan":
                        continue
                    rec = {
                        "date": str(row.get(cols_map.get("date", "Date"), "")),
                        "home": home,
                        "away": away,
                    }
                    if "xg_home" in cols_map:
                        try:
                            rec["xg_home"] = float(row[cols_map["xg_home"]])
                        except (ValueError, TypeError):
                            pass
                    if "xg_away" in cols_map:
                        try:
                            rec["xg_away"] = float(row[cols_map["xg_away"]])
                        except (ValueError, TypeError):
                            pass
                    registros.append(rec)
                except Exception:
                    continue

            if registros:
                ruta.write_text(json.dumps(registros, ensure_ascii=False, indent=2), encoding="utf-8")
                guardados += 1
                if progress_cb:
                    progress_cb(f"    ✓ {len(registros)} partidos")
            else:
                errores += 1

            time.sleep(4)  # FBref es estricto con el rate limiting
        except Exception as e:
            errores += 1
            if progress_cb:
                progress_cb(f"    ✗ Error: {e}")
            time.sleep(6)

    return {"guardados": guardados, "errores": errores, "omitidos": omitidos}


def descargar_todo(
    temporadas: Optional[list[int]] = None,
    progress_cb=None,
) -> dict:
    """Descarga FBref para todas las ligas configuradas."""
    if temporadas is None:
        temporadas = list(range(2020, 2025))
    total_g = total_e = total_o = 0
    for liga in _LIGAS_FBREF:
        r = descargar_liga(liga, temporadas, progress_cb)
        total_g += r["guardados"]
        total_e += r["errores"]
        total_o += r["omitidos"]
    return {"guardados": total_g, "errores": total_e, "omitidos": total_o}
