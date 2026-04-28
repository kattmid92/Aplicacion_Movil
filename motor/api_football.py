"""
Módulo de integración con API-Football (RapidAPI).
Obtiene partidos en vivo, fixtures y resultados reales.
"""

import httpx
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from functools import lru_cache
from difflib import get_close_matches
import csv
import json
import math
import os
import re
import statistics
import unicodedata
from loguru import logger
from motor.credenciales import api_football_key_principal

API_KEY = api_football_key_principal()
BASE_URL = "https://v3.football.api-sports.io"

HEADERS = {"x-apisports-key": API_KEY} if API_KEY else {}
APP_TIMEZONE = "America/Lima"
TZ_PE = timezone(timedelta(hours=-5))
_SECS_DIA = 24 * 3600
_HALF_LIFE_DIAS = 365.0
_CACHE_DIR = Path(__file__).resolve().parents[1] / "datos" / "cache"
_CACHE_DIR_FECHAS = _CACHE_DIR / "partidos_por_fecha"
_CACHE_FILE_VIVO = _CACHE_DIR / "partidos_en_vivo.json"

_LIGA_A_PATRONES = {
    "Premier League (Inglaterra)": ["E0_*.csv"],
    "La Liga (España)": ["SP1_*.csv"],
    "Bundesliga (Alemania)": ["D1_*.csv"],
    "Serie A (Italia)": ["I1_*.csv"],
    "Ligue 1 (Francia)": ["F1_*.csv"],
    "Eredivisie (Paises Bajos)": ["N1_*.csv"],
    "Primeira Liga (Portugal)": ["P1_*.csv"],
    "Jupiler Pro League (Belgica)": ["B1_*.csv"],
    "Liga 1 (Perú)": ["Liga1_Peru_historico.csv"],
    "Champions League": ["Champions_League_historico.csv"],
    "Europa League": ["Europa_League_historico.csv"],
    "Copa Libertadores": ["Copa_Libertadores_historico.csv"],
    "Copa Sudamericana": ["Copa_Sudamericana_historico.csv"],
    "Copa América": ["Copa_America_historico.csv"],
    "Mundial": ["Mundial_historico.csv"],
}

# Alias puntuales para mejorar matching con nombres de API-Football.
_ALIASES_EQUIPO = {
    "bayern munchen": "bayern munich",
    "borussia monchengladbach": "borussia m gladbach",
    "paris saint germain": "paris sg",
    "inter milan": "inter",
    "internazionale": "inter",
    "atletico de madrid": "atletico madrid",
    "borussia dortmund": "dortmund",
    "sc freiburg": "freiburg",
    "heracles almelo": "heracles",
    "fc volendam": "volendam",
    "sporting cp": "sp lisbon",
    "sporting lisbon": "sp lisbon",
    "celta vigo": "celta",
    "celta de vigo": "celta",
    "union st gilloise": "union saint gilloise",
    "st gilloise": "union saint gilloise",
    "sint truidense": "st truiden",
    "sint truiden": "st truiden",
    "kv mechelen": "mechelen",
    "real oviedo": "oviedo",
    "vfb stuttgart": "stuttgart",
}


def _parse_fecha_historica(valor: object) -> date | None:
    """Intenta parsear fecha desde filas históricas con varios formatos."""
    if not valor:
        return None
    valor_s = str(valor).strip()
    if not valor_s:
        return None
    candidatos = [
        "%Y-%m-%d",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M:%S%z",
        "%d/%m/%Y",
        "%d/%m/%Y %H:%M",
        "%d/%m/%Y %H:%M:%S",
        "%m/%d/%Y",
        "%m/%d/%Y %H:%M",
        "%m/%d/%Y %H:%M:%S",
    ]
    # Manejo rápido de ISO con sufijo Z
    try:
        if valor_s.endswith("Z"):
            return datetime.fromisoformat(valor_s.replace("Z", "+00:00")).astimezone(
                TZ_PE
            ).date()
    except Exception:
        pass
    for fmt in candidatos:
        try:
            return datetime.strptime(valor_s, fmt).date()
        except Exception:
            continue
    try:
        return datetime.fromisoformat(valor_s).date()
    except Exception:
        pass
    try:
        return datetime.strptime(valor_s.split(" ")[0], "%Y-%m-%d").date()
    except Exception:
        return None


def _peso_reciente(fecha_partido: date | None, hoy_lima: date) -> float:
    if fecha_partido is None:
        return 1.0
    dias = (hoy_lima - fecha_partido).days
    if dias <= 0:
        return 1.25
    return max(0.08, math.exp(-dias / _HALF_LIFE_DIAS))


def _hoy_lima() -> date:
    return (datetime.utcnow() - timedelta(hours=5)).date()


def _leer_cache_json(path: Path) -> list[dict]:
    try:
        if not path.exists():
            return []
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return data
    except Exception:
        return []
    return []


def _guardar_cache_json(path: Path, partidos: list[dict]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(partidos, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
    except Exception:
        # El cache es best-effort: nunca debe romper el flujo principal.
        pass


def _ruta_cache_fecha(fecha: str) -> Path:
    fecha_segura = str(fecha or "").replace("/", "-")
    return _CACHE_DIR_FECHAS / f"{fecha_segura}.json"


def _leer_cache_partidos_fecha(fecha: str) -> list[dict]:
    return _leer_cache_json(_ruta_cache_fecha(fecha))


def _guardar_cache_partidos_fecha(fecha: str, partidos: list[dict]) -> None:
    _guardar_cache_json(_ruta_cache_fecha(fecha), partidos)


def _api_habilitada() -> bool:
    flag = str(os.getenv("APIFOOTBALL_ENABLED", "1")).strip().lower()
    return flag in ("1", "true", "yes", "on")


def _valor_promedio(nombrado: float, peso: float, n_raw: float, fallback: float) -> float:
    """Promedio robusto usando media ponderada por recencia cuando hay peso."""
    if peso > 0:
        return nombrado / peso
    if n_raw <= 0:
        return fallback
    return fallback


def _headers_activos() -> dict:
    """Devuelve los headers de la mejor API disponible (con más requests libres)."""
    if not _api_habilitada():
        return {}
    try:
        from motor.api_status import get_headers_mejor_api
        h = get_headers_mejor_api()
        if h:
            return h
    except Exception:
        pass
    return HEADERS  # fallback a la principal


def _params_fixtures(params: dict) -> dict:
    p = dict(params or {})
    p["timezone"] = APP_TIMEZONE
    return p


def _hora_lima(fecha_iso: str) -> str:
    if not fecha_iso:
        return "--:--"
    try:
        dt = datetime.fromisoformat(fecha_iso.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(TZ_PE).strftime("%H:%M")
    except Exception:
        return fecha_iso[11:16] if len(fecha_iso) > 10 else "--:--"


def _normalizar_equipo(nombre: str) -> str:
    txt = unicodedata.normalize("NFKD", str(nombre or "")).encode("ascii", "ignore").decode("ascii")
    txt = txt.lower()
    txt = txt.replace("&", " and ")
    txt = re.sub(r"[^a-z0-9 ]+", " ", txt)
    tokens = [t for t in txt.split() if t not in {"fc", "cf", "sc", "ac", "cd", "club", "the"}]
    txt = " ".join(tokens).strip()
    return _ALIASES_EQUIPO.get(txt, txt)


def _to_int(v):
    try:
        return int(float(str(v).strip()))
    except Exception:
        return None


def _iterar_partidos_archivo(path: Path):
    try:
        with path.open("r", encoding="utf-8", errors="ignore", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                if not row:
                    continue
                # Esquema "historico": equipo_local_id / goles_local...
                if "equipo_local_id" in row and "equipo_visitante_id" in row:
                    local = row.get("equipo_local_id")
                    visitante = row.get("equipo_visitante_id")
                    gl = _to_int(row.get("goles_local"))
                    gv = _to_int(row.get("goles_visitante"))
                    fecha = _parse_fecha_historica(row.get("fecha_utc"))
                # Esquema football-data: HomeTeam / FTHG...
                elif "HomeTeam" in row and "AwayTeam" in row:
                    local = row.get("HomeTeam")
                    visitante = row.get("AwayTeam")
                    gl = _to_int(row.get("FTHG"))
                    gv = _to_int(row.get("FTAG"))
                    fecha = _parse_fecha_historica(row.get("Date"))
                else:
                    continue

                if not local or not visitante or gl is None or gv is None:
                    continue
                if gl < 0 or gv < 0:
                    continue
                # Normalizar fecha a date, si no existe, se usa None.
                fecha_l = fecha if fecha else None
                yield str(local), str(visitante), gl, gv, fecha_l
    except Exception:
        return


def _resolver_equipo(nombre: str, claves: set[str]) -> str:
    key = _normalizar_equipo(nombre)
    if key in claves:
        return key
    # Matching tolerante para variantes ortográficas.
    matches = get_close_matches(key, list(claves), n=1, cutoff=0.80)
    if matches:
        return matches[0]
    return key


def _archivos_liga_historica(liga_nombre: str) -> list[Path]:
    base = Path(__file__).resolve().parents[1] / "datos" / "crudos"
    archivos: list[Path] = []
    for patron in _LIGA_A_PATRONES.get(liga_nombre, []):
        archivos.extend(sorted(base.glob(patron)))
    return archivos


@lru_cache(maxsize=64)
def _historial_liga_partidos(liga_nombre: str) -> dict:
    partidos: list[dict] = []
    archivos = _archivos_liga_historica(liga_nombre)
    for path in archivos:
        for local, visitante, gl, gv, fecha_partido in _iterar_partidos_archivo(path):
            kl = _normalizar_equipo(local)
            kv = _normalizar_equipo(visitante)
            if not kl or not kv:
                continue
            partidos.append(
                {
                    "fecha": fecha_partido,
                    "local": local,
                    "visitante": visitante,
                    "local_key": kl,
                    "visitante_key": kv,
                    "gl": gl,
                    "gv": gv,
                }
            )
    partidos.sort(key=lambda p: p.get("fecha") or date.min)
    fechas = [p["fecha"] for p in partidos if p.get("fecha")]
    return {
        "partidos": partidos,
        "archivos": [p.name for p in archivos],
        "desde": min(fechas).isoformat() if fechas else None,
        "hasta": max(fechas).isoformat() if fechas else None,
    }


def _avg(valor: float, n: float) -> float:
    return float(valor) / float(n) if n else 0.0


def _forma_reciente(partidos: list[dict], equipo_key: str, n: int = 5) -> dict:
    filas = [
        p
        for p in partidos
        if p.get("fecha") and equipo_key in {p.get("local_key"), p.get("visitante_key")}
    ]
    filas.sort(key=lambda p: p["fecha"], reverse=True)
    ultimos = filas[:n]
    forma: list[str] = []
    puntos = 0
    gf_total = 0
    ga_total = 0
    for partido in ultimos:
        if partido["local_key"] == equipo_key:
            gf = int(partido["gl"])
            ga = int(partido["gv"])
        else:
            gf = int(partido["gv"])
            ga = int(partido["gl"])
        gf_total += gf
        ga_total += ga
        if gf > ga:
            forma.append("G")
            puntos += 3
        elif gf == ga:
            forma.append("E")
            puntos += 1
        else:
            forma.append("P")
    return {
        "n": len(ultimos),
        "forma": forma,
        "puntos": puntos,
        "gf_prom": round(_avg(gf_total, len(ultimos)), 2),
        "ga_prom": round(_avg(ga_total, len(ultimos)), 2),
        "ultimo_partido": ultimos[0]["fecha"].isoformat() if ultimos else None,
    }


def obtener_base_analisis_historica(liga_nombre: str, local: str, visitante: str) -> dict:
    """Resume la muestra historica usada para explicar una prediccion."""
    stats = _stats_liga_historica(liga_nombre)
    equipos = stats.get("equipos", {})
    historial = _historial_liga_partidos(liga_nombre)
    partidos = historial.get("partidos", [])
    if not equipos:
        return {
            "disponible": False,
            "motivo": "No hay historico local para esta liga.",
            "liga": liga_nombre,
            "rango": {"desde": None, "hasta": None},
            "archivos": [],
        }

    claves = set(equipos.keys())
    kl = _resolver_equipo(local, claves)
    kv = _resolver_equipo(visitante, claves)
    dl = equipos.get(kl, {})
    dv = equipos.get(kv, {})
    local_match = bool(dl)
    visitante_match = bool(dv)

    local_total = int(float(dl.get("hp", 0)) + float(dl.get("ap", 0))) if dl else 0
    visitante_total = int(float(dv.get("hp", 0)) + float(dv.get("ap", 0))) if dv else 0
    local_casa = int(float(dl.get("hp", 0))) if dl else 0
    visitante_fuera = int(float(dv.get("ap", 0))) if dv else 0

    h2h_rows = [
        p
        for p in partidos
        if {p.get("local_key"), p.get("visitante_key")} == {kl, kv}
    ]
    h2h_local_g = h2h_empates = h2h_visitante_g = 0
    h2h_gf_local = h2h_gf_visitante = 0
    for partido in h2h_rows:
        if partido["local_key"] == kl:
            gf_l = int(partido["gl"])
            gf_v = int(partido["gv"])
        else:
            gf_l = int(partido["gv"])
            gf_v = int(partido["gl"])
        h2h_gf_local += gf_l
        h2h_gf_visitante += gf_v
        if gf_l > gf_v:
            h2h_local_g += 1
        elif gf_l == gf_v:
            h2h_empates += 1
        else:
            h2h_visitante_g += 1

    forma_local = _forma_reciente(partidos, kl)
    forma_visitante = _forma_reciente(partidos, kv)

    muestra_min = min(local_total, visitante_total)
    rol_min = min(local_casa, visitante_fuera)
    score = (
        min(muestra_min / 40.0, 1.0) * 45.0
        + min(rol_min / 20.0, 1.0) * 25.0
        + min(len(h2h_rows) / 5.0, 1.0) * 15.0
        + (15.0 if local_match and visitante_match else 0.0)
    )
    nivel = "Alta" if score >= 75 else ("Media" if score >= 45 else "Baja")

    alertas: list[str] = []
    if not local_match:
        alertas.append(f"No encontre match historico fuerte para {local}.")
    if not visitante_match:
        alertas.append(f"No encontre match historico fuerte para {visitante}.")
    if muestra_min < 12:
        alertas.append("Muestra historica limitada para al menos un equipo.")
    if not h2h_rows:
        alertas.append("Sin enfrentamientos directos en el historico local.")

    lectura = "Muestra suficiente para comparar rendimiento local/visita."
    if nivel == "Baja":
        lectura = "Usar con cautela: la muestra disponible no sostiene una lectura fuerte."
    elif len(h2h_rows) >= 3:
        lectura = "Incluye muestra amplia de equipos y cruces directos entre ambos."

    return {
        "disponible": True,
        "liga": liga_nombre,
        "rango": {"desde": historial.get("desde"), "hasta": historial.get("hasta")},
        "archivos": historial.get("archivos", []),
        "partidos_liga": int(stats.get("n", 0)),
        "fiabilidad": {"score": round(score, 1), "nivel": nivel, "alertas": alertas},
        "local": {
            "nombre": local,
            "match": kl,
            "total": local_total,
            "como_local": local_casa,
            "como_visitante": int(float(dl.get("ap", 0))) if dl else 0,
            "gf_prom": round(_avg(float(dl.get("hgf", 0)) + float(dl.get("agf", 0)), local_total), 2),
            "ga_prom": round(_avg(float(dl.get("hga", 0)) + float(dl.get("aga", 0)), local_total), 2),
            "casa_gf_prom": round(_avg(float(dl.get("hgf", 0)), local_casa), 2),
            "casa_ga_prom": round(_avg(float(dl.get("hga", 0)), local_casa), 2),
            "forma": forma_local,
        },
        "visitante": {
            "nombre": visitante,
            "match": kv,
            "total": visitante_total,
            "como_local": int(float(dv.get("hp", 0))) if dv else 0,
            "como_visitante": visitante_fuera,
            "gf_prom": round(_avg(float(dv.get("hgf", 0)) + float(dv.get("agf", 0)), visitante_total), 2),
            "ga_prom": round(_avg(float(dv.get("hga", 0)) + float(dv.get("aga", 0)), visitante_total), 2),
            "visita_gf_prom": round(_avg(float(dv.get("agf", 0)), visitante_fuera), 2),
            "visita_ga_prom": round(_avg(float(dv.get("aga", 0)), visitante_fuera), 2),
            "forma": forma_visitante,
        },
        "h2h": {
            "total": len(h2h_rows),
            "local_ganados": h2h_local_g,
            "empates": h2h_empates,
            "visitante_ganados": h2h_visitante_g,
            "goles_local_prom": round(_avg(h2h_gf_local, len(h2h_rows)), 2),
            "goles_visitante_prom": round(_avg(h2h_gf_visitante, len(h2h_rows)), 2),
            "ultimo_partido": h2h_rows[-1]["fecha"].isoformat() if h2h_rows and h2h_rows[-1].get("fecha") else None,
        },
        "lectura": lectura,
    }


@lru_cache(maxsize=64)
def _stats_liga_historica(liga_nombre: str) -> dict:
    archivos = _archivos_liga_historica(liga_nombre)

    hoy_lima = _hoy_lima()
    total_partidos = 0
    total_home = 0.0
    total_away = 0.0
    total_home_w = 0.0
    total_away_w = 0.0
    peso_home_total = 0.0
    peso_away_total = 0.0
    h2h: dict[tuple[str, str], dict[str, float]] = {}
    equipos: dict[str, dict[str, float]] = {}

    for path in archivos:
        for local, visitante, gl, gv, fecha_partido in _iterar_partidos_archivo(path):
            kl = _normalizar_equipo(local)
            kv = _normalizar_equipo(visitante)
            if not kl or not kv:
                continue

            total_partidos += 1
            peso_rec = _peso_reciente(fecha_partido, hoy_lima)
            total_home += gl
            total_away += gv
            total_home_w += gl * peso_rec
            total_away_w += gv * peso_rec
            peso_home_total += peso_rec
            peso_away_total += peso_rec

            dl = equipos.setdefault(kl, {"hp": 0, "hgf": 0, "hga": 0, "ap": 0, "agf": 0, "aga": 0})
            dv = equipos.setdefault(kv, {"hp": 0, "hgf": 0, "hga": 0, "ap": 0, "agf": 0, "aga": 0})
            # Expandir estructura con componentes recencia/forma si no estaban antes.
            if len(dl) == 6:
                dl.update({
                    "hp_w": 0.0, "hgf_w": 0.0, "hga_w": 0.0,
                    "ap_w": 0.0, "agf_w": 0.0, "aga_w": 0.0,
                    "pts_h": 0.0, "pts_h_w": 0.0, "pts_a": 0.0, "pts_a_w": 0.0,
                })
            if len(dv) == 6:
                dv.update({
                    "hp_w": 0.0, "hgf_w": 0.0, "hga_w": 0.0, "ap_w": 0.0,
                    "agf_w": 0.0, "aga_w": 0.0, "pts_h": 0.0, "pts_h_w": 0.0,
                    "pts_a": 0.0, "pts_a_w": 0.0,
                })

            dl["hp"] += 1
            dl["hp_w"] += peso_rec
            dl["hgf"] += gl
            dl["hgf_w"] += gl * peso_rec
            dl["hga"] += gv
            dl["hga_w"] += gv * peso_rec
            dv["ap"] += 1
            dv["ap_w"] += peso_rec
            dv["agf"] += gv
            dv["agf_w"] += gv * peso_rec
            dv["aga"] += gl
            dv["aga_w"] += gl * peso_rec
            # Puntos de forma por rendimiento reciente (ajusta lambda por momentum).
            if gl > gv:
                dl["pts_h"] += 3
                dl["pts_h_w"] += 3 * peso_rec
                dv["pts_a"] += 0
                dv["pts_a_w"] += 0 * peso_rec
            elif gl == gv:
                dl["pts_h"] += 1
                dl["pts_h_w"] += 1 * peso_rec
                dv["pts_a"] += 1
                dv["pts_a_w"] += 1 * peso_rec
            else:
                dv["pts_a"] += 3
                dv["pts_a_w"] += 3 * peso_rec
                dl["pts_h"] += 0
                dl["pts_h_w"] += 0 * peso_rec

            # Head-to-head por cruce directo con mismo rol local/visitante.
            clave_h2h = (kl, kv)
            h2h_stats = h2h.setdefault(clave_h2h, {
                "n": 0,
                "n_w": 0.0,
                "hgf": 0.0,
                "agf": 0.0,
                "hga": 0.0,
                "aga": 0.0,
            })
            h2h_stats["n"] += 1
            h2h_stats["n_w"] += peso_rec
            h2h_stats["hgf"] += gl
            h2h_stats["agf"] += gv
            h2h_stats["hga"] += gv
            h2h_stats["aga"] += gl

    if total_partidos:
        if peso_home_total > 0:
            avg_home = total_home_w / peso_home_total
        else:
            avg_home = total_home / max(total_partidos, 1)
        if peso_away_total > 0:
            avg_away = total_away_w / peso_away_total
        else:
            avg_away = total_away / max(total_partidos, 1)
    else:
        avg_home = 1.35
        avg_away = 1.10
    home_adv = avg_home / max(avg_away, 1e-6)
    return {
        "n": total_partidos,
        "avg_home": max(0.5, float(avg_home)),
        "avg_away": max(0.4, float(avg_away)),
        "home_adv": max(0.75, min(1.35, float(home_adv))),
        "equipos": equipos,
        "h2h": h2h,
    }


def _shrink_factor(raw: float, n: float, k: float = 10.0) -> float:
    # Suavizado hacia 1.0 para evitar extremos con pocas muestras.
    if n <= 0:
        return 1.0
    return (raw * n + 1.0 * k) / (n + k)


def _pmf_poisson(k: int, lam: float) -> float:
    return math.exp(-lam) * (lam ** k) / math.factorial(k)


def _prediccion_desde_historico(liga_nombre: str, local: str, visitante: str) -> dict | None:
    stats = _stats_liga_historica(liga_nombre)
    equipos = stats.get("equipos", {})
    if not equipos:
        return None

    claves = set(equipos.keys())
    kl = _resolver_equipo(local, claves)
    kv = _resolver_equipo(visitante, claves)
    dl = equipos.get(kl, {})
    dv = equipos.get(kv, {})

    avg_h = float(stats.get("avg_home", 1.35))
    avg_v = float(stats.get("avg_away", 1.10))
    home_adv = float(stats.get("home_adv", 1.0))
    if home_adv <= 0 or not math.isfinite(home_adv):
        home_adv = 1.0

    hp_l = float(dl.get("hp", 0))
    ap_v = float(dv.get("ap", 0))
    ap_l = float(dl.get("ap", 0))
    hp_v = float(dv.get("hp", 0))

    # Factores ataque/defensa en local y visita.
    atk_home_l_raw = _valor_promedio(
        float(dl.get("hgf_w", dl.get("hgf", 0))),
        float(dl.get("hp_w", 0)),
        float(dl.get("hp", 0)),
        avg_h,
    ) / avg_h if hp_l > 0 else 1.0
    def_home_l_raw = _valor_promedio(
        float(dl.get("hga_w", dl.get("hga", 0))),
        float(dl.get("hp_w", 0)),
        float(dl.get("hp", 0)),
        avg_v,
    ) / avg_v if hp_l > 0 else 1.0
    atk_away_v_raw = _valor_promedio(
        float(dv.get("agf_w", dv.get("agf", 0))),
        float(dv.get("ap_w", 0)),
        float(dv.get("ap", 0)),
        avg_v,
    ) / avg_v if ap_v > 0 else 1.0
    def_away_v_raw = _valor_promedio(
        float(dv.get("aga_w", dv.get("aga", 0))),
        float(dv.get("ap_w", 0)),
        float(dv.get("ap", 0)),
        avg_h,
    ) / avg_h if ap_v > 0 else 1.0

    atk_home_l = _shrink_factor(float(atk_home_l_raw), hp_l)
    def_home_l = _shrink_factor(float(def_home_l_raw), hp_l)
    atk_away_v = _shrink_factor(float(atk_away_v_raw), ap_v)
    def_away_v = _shrink_factor(float(def_away_v_raw), ap_v)

    lambda_l = avg_h * atk_home_l * def_away_v
    lambda_v = avg_v * atk_away_v * def_home_l
    lambda_l *= home_adv
    # Ajuste por forma reciente (peso suave para no sobreajustar).
    forma_l = 0.5
    forma_v = 0.5
    if dl.get("pts_h_w", 0) and dl.get("hp_w", 0) > 0:
        forma_l = max(0.0, min(1.0, float(dl.get("pts_h", 0) / (3.0 * dl.get("hp", 1)))))
    if dv.get("pts_a_w", 0) and dv.get("ap_w", 0) > 0:
        forma_v = max(0.0, min(1.0, float(dv.get("pts_a", 0) / (3.0 * dv.get("ap", 1)))))
    lambda_l *= (1.0 + 0.2 * (forma_l - 0.5))
    lambda_v *= (1.0 + 0.2 * (forma_v - 0.5))

    # Ajuste H2H para evitar estimaciones fuera de la dinámica del cruce.
    h2h_key = (kl, kv)
    h2h_stats = stats.get("h2h", {}).get(h2h_key, {})
    n_h2h = float(h2h_stats.get("n", 0))
    if n_h2h >= 2:
        w = min(0.22, n_h2h / 10.0)
        h2h_l = float(h2h_stats.get("hgf", 0)) / n_h2h
        h2h_v = float(h2h_stats.get("agf", 0)) / n_h2h
        h2h_goles = (h2h_l + h2h_v) / 2.0
        liga_h = (avg_h + avg_v) / 2.0
        if liga_h > 0:
            lambda_l = (1.0 - w) * lambda_l + w * max(0.20, h2h_l)
            lambda_v = (1.0 - w) * lambda_v + w * max(0.20, h2h_v)
            # Pequeño ajuste por goles totales del histórico H2H.
            if h2h_goles > 0:
                media_goles = h2h_goles
                if media_goles > liga_h:
                    lambda_l *= 1.02
                else:
                    lambda_v *= 1.02

    lambda_l = max(0.18, min(4.0, float(lambda_l)))
    lambda_v = max(0.16, min(3.6, float(lambda_v)))

    max_g = 10
    ph = [_pmf_poisson(i, lambda_l) for i in range(max_g + 1)]
    pv = [_pmf_poisson(j, lambda_v) for j in range(max_g + 1)]

    p_local = 0.0
    p_empate = 0.0
    p_visitante = 0.0
    p_over25 = 0.0
    p_btts = 0.0

    for i in range(max_g + 1):
        for j in range(max_g + 1):
            p = ph[i] * pv[j]
            if i > j:
                p_local += p
            elif i == j:
                p_empate += p
            else:
                p_visitante += p
            if i + j >= 3:
                p_over25 += p
            if i >= 1 and j >= 1:
                p_btts += p

    total_1x2 = p_local + p_empate + p_visitante
    if total_1x2 <= 0:
        return None
    p_local /= total_1x2
    p_empate /= total_1x2
    p_visitante /= total_1x2

    muestras = min(
        (hp_l + ap_l) if (hp_l + ap_l) > 0 else 0.0,
        (hp_v + ap_v) if (hp_v + ap_v) > 0 else 0.0,
    )
    if muestras >= 30:
        conf = "alta"
    elif muestras >= 12:
        conf = "media"
    else:
        conf = "baja"

    return {
        "pl": float(max(0.01, min(0.98, p_local))),
        "pe": float(max(0.01, min(0.98, p_empate))),
        "pv": float(max(0.01, min(0.98, p_visitante))),
        "over25": float(max(0.02, min(0.98, p_over25))),
        "btts": float(max(0.02, min(0.98, p_btts))),
        "lambda_local": lambda_l,
        "lambda_visitante": lambda_v,
        "confianza": conf,
    }


def _normalizar_valor_odd(odd_raw: object) -> float:
    try:
        odd = float(str(odd_raw).strip())
    except Exception:
        return 0.0
    return odd if odd > 1.0 else 0.0


def _parse_over_under(valor_raw: object) -> tuple[str, float] | None:
    txt = str(valor_raw or "").lower().strip()
    m = re.match(r"^(over|under)\s*([0-9]+(?:\.[0-9]+)?)", txt)
    if not m:
        return None
    try:
        umbral = float(m.group(2))
    except Exception:
        return None
    return (m.group(1), umbral)


def _promedio_probs_odds(valores: list[float]) -> float:
    if not valores:
        return 0.0
    inv = [1.0 / v for v in valores if v > 0]
    return sum(inv) / len(inv) if inv else 0.0


def _mediana_odds(valores: list[float]) -> float:
    limpios = [float(v) for v in valores if float(v) > 1.0]
    if not limpios:
        return 0.0
    return float(statistics.median(limpios))


def _prob_over_poisson(mu: float, umbral: float) -> float:
    """P(X > umbral) para X~Poisson(mu), sin depender de scipy."""
    mu = max(0.01, float(mu))
    kmax = max(0, int(math.floor(float(umbral))))
    # PMF(0)
    pmf = math.exp(-mu)
    cdf = pmf
    for k in range(1, kmax + 1):
        pmf *= mu / k
        cdf += pmf
    return max(0.0, min(1.0, 1.0 - cdf))


def _estimar_mercados_secundarios(
    pl: float,
    pe: float,
    pv: float,
    over25: float,
    btts: float,
    lambda_local: float,
    lambda_visitante: float,
) -> dict[str, float]:
    """
    Estima mercados secundarios desde señales del modelo pre-partido.
    No son cuotas externas; son estimaciones internas basadas en historico.
    """
    pl = float(max(0.01, min(0.98, pl)))
    pe = float(max(0.01, min(0.98, pe)))
    pv = float(max(0.01, min(0.98, pv)))
    over25 = float(max(0.01, min(0.99, over25)))
    btts = float(max(0.01, min(0.99, btts)))
    lambda_total = max(0.25, float(lambda_local) + float(lambda_visitante))

    # Intensidad del partido: mas xG + mas igualdad => mas eventos secundarios.
    equilibrio = 1.0 - abs(pl - pv)
    mu_corners = max(5.0, min(16.0, 6.7 + 1.55 * lambda_total + 0.65 * over25))
    mu_tarjetas = max(1.8, min(9.0, 2.6 + 1.10 * equilibrio + 0.80 * btts))
    mu_faltas = max(12.0, min(38.0, 17.0 + 3.2 * equilibrio + 2.1 * btts))

    p_corners_95 = _prob_over_poisson(mu_corners, 9.5)
    p_corners_105 = _prob_over_poisson(mu_corners, 10.5)
    p_tarjetas_35 = _prob_over_poisson(mu_tarjetas, 3.5)
    p_tarjetas_45 = _prob_over_poisson(mu_tarjetas, 4.5)
    p_faltas_215 = _prob_over_poisson(mu_faltas, 21.5)

    severidad_arbitro = max(2.0, min(8.0, 2.3 + 0.95 * mu_tarjetas))
    return {
        "mu_corners_total": round(mu_corners, 2),
        "mu_tarjetas_total": round(mu_tarjetas, 2),
        "mu_faltas_total": round(mu_faltas, 2),
        "corners_over_9_5": round(p_corners_95, 3),
        "corners_over_10_5": round(p_corners_105, 3),
        "tarjetas_over_3_5": round(p_tarjetas_35, 3),
        "tarjetas_over_4_5": round(p_tarjetas_45, 3),
        "faltas_over_21_5": round(p_faltas_215, 3),
        "severidad_arbitro": round(severidad_arbitro, 2),
        "arbitro_muestras": int(12 + max(0.0, min(18.0, lambda_total * 5.5))),
    }


@lru_cache(maxsize=512)
def _odds_por_fixture(fixture_id: int) -> dict | None:
    """
    Consulta odds por fixture y retorna probabilidades implícitas promedio.

    Retorna claves opcionales:
    - pl, pe, pv
    - over25
    - btts
    - cuota_local, cuota_empate, cuota_visitante
    """
    if not fixture_id:
        return None

    data = _get("odds", {"fixture": int(fixture_id)})
    response = data.get("response", [])
    if not response:
        return None

    bookmakers = response[0].get("bookmakers", [])
    if not bookmakers:
        return None

    match_winner_samples: dict[str, list[float]] = {"Home": [], "Draw": [], "Away": []}
    over_under_samples: dict[str, list[float]] = {"over": [], "under": []}
    btts_samples = {"Yes": [], "No": []}

    for bk in bookmakers:
        for bet in bk.get("bets", []):
            nombre = str(bet.get("name", "")).lower()
            valores = bet.get("values", [])
            if not isinstance(valores, list):
                continue

            if "match winner" in nombre:
                for v in valores:
                    odd_val = _normalizar_valor_odd(v.get("odd"))
                    clave = str(v.get("value", ""))
                    if clave in match_winner_samples and odd_val > 0:
                        match_winner_samples[clave].append(odd_val)
                continue

            if "goals over/under" in nombre and "first half" not in nombre and "second half" not in nombre:
                for v in valores:
                    odd_val = _normalizar_valor_odd(v.get("odd"))
                    tupla = _parse_over_under(v.get("value"))
                    if not tupla or odd_val <= 0:
                        continue
                    direccion, umbral = tupla
                    if abs(umbral - 2.5) <= 0.1:
                        over_under_samples[direccion].append(odd_val)
                continue

            if "both teams score" in nombre:
                for v in valores:
                    odd_val = _normalizar_valor_odd(v.get("odd"))
                    clave = str(v.get("value", "")).strip().lower()
                    if odd_val <= 0:
                        continue
                    if clave in ("yes", "si"):
                        btts_samples["Yes"].append(odd_val)
                    elif clave == "no":
                        btts_samples["No"].append(odd_val)

    out: dict[str, float] = {}
    if all(match_winner_samples.values()):
        pl_prob = _promedio_probs_odds(match_winner_samples["Home"])
        pe_prob = _promedio_probs_odds(match_winner_samples["Draw"])
        pv_prob = _promedio_probs_odds(match_winner_samples["Away"])
        total_1x2 = pl_prob + pe_prob + pv_prob
        if total_1x2 > 0:
            out["pl"] = pl_prob / total_1x2
            out["pe"] = pe_prob / total_1x2
            out["pv"] = pv_prob / total_1x2
            out["cuota_local"] = _mediana_odds(match_winner_samples["Home"])
            out["cuota_empate"] = _mediana_odds(match_winner_samples["Draw"])
            out["cuota_visitante"] = _mediana_odds(match_winner_samples["Away"])

    if over_under_samples["over"] and over_under_samples["under"]:
        p_over = _promedio_probs_odds(over_under_samples["over"])
        p_under = _promedio_probs_odds(over_under_samples["under"])
        total_ou = p_over + p_under
        if total_ou > 0:
            out["over25"] = p_over / total_ou

    if btts_samples["Yes"] and btts_samples["No"]:
        p_btts = _promedio_probs_odds(btts_samples["Yes"])
        p_no = _promedio_probs_odds(btts_samples["No"])
        total_btts = p_btts + p_no
        if total_btts > 0:
            out["btts"] = p_btts / total_btts

    return out if out else None

# IDs de todas las ligas en API-Football
LIGAS_IDS = {
    # Ligas nacionales
    "Premier League (Inglaterra)": 39,
    "La Liga (España)":            140,
    "Bundesliga (Alemania)":       78,
    "Serie A (Italia)":            135,
    "Ligue 1 (Francia)":           61,
    "Liga 1 (Perú)":              268,
    # Copas internacionales
    "Champions League":            2,
    "Europa League":               3,
    "Copa Libertadores":           13,
    "Copa Sudamericana":           11,
    "Copa América":                9,
    "Mundial":                     1,
}

def _temporada_actual_api(hoy: date | None = None) -> int:
    hoy = hoy or _hoy_lima()
    return hoy.year if hoy.month >= 7 else hoy.year - 1


TEMPORADA_ACTUAL = _temporada_actual_api()


def _get(endpoint: str, params: dict) -> dict:
    """Realiza una petición GET a la API, usando la mejor key disponible."""
    if not _api_habilitada():
        return {}

    headers = _headers_activos()
    if not headers:
        return {}

    try:
        r = httpx.get(
            f"{BASE_URL}/{endpoint}",
            headers=headers,
            params=params,
            timeout=10,
        )
        r.raise_for_status()
        return r.json()
    except Exception as e:
        logger.error(f"Error API-Football [{endpoint}]: {e}")
        return {}


def obtener_partidos_hoy(nombre_liga: str) -> list[dict]:
    """
    Obtiene los partidos de hoy para una liga.
    NOTA: No incluye 'season' para compatibilidad con plan Free de API-Football.
    El plan Free no siempre tiene acceso a la temporada actual via este parametro.
    """
    liga_id = LIGAS_IDS.get(nombre_liga)
    if not liga_id:
        return []

    hoy = (datetime.utcnow() - timedelta(hours=5)).date().isoformat()
    # Sin 'season' para compatibilidad plan Free
    data = _get("fixtures", _params_fixtures({
        "league": liga_id,
        "date":   hoy,
    }))

    partidos = []
    for f in data.get("response", []):
        teams    = f.get("teams", {})
        goals    = f.get("goals", {})
        fixture  = f.get("fixture", {})
        status   = fixture.get("status", {})

        # Convertir hora UTC -> hora Perú (UTC-5)
        _fd = fixture.get("date", "")
        _hora_pe = _hora_lima(_fd)

        partidos.append({
            "id":              fixture.get("id"),
            "partido":         f"{teams['home']['name']} — {teams['away']['name']}",
            "local":           teams["home"]["name"],
            "visitante":       teams["away"]["name"],
            "hora":            _hora_pe,
            "estado":          status.get("long", "Por jugar"),
            "minuto":          status.get("elapsed") or 0,
            "goles_local":     goals.get("home") or 0,
            "goles_visitante": goals.get("away") or 0,
        })

    return partidos


def obtener_partidos_en_vivo() -> list[dict]:
    """Obtiene TODOS los partidos en vivo ahora mismo."""
    cache_local = _leer_cache_json(_CACHE_FILE_VIVO)
    data = _get("fixtures", _params_fixtures({"live": "all"}))
    response = data.get("response") if isinstance(data, dict) else None
    if response is None:
        if cache_local:
            logger.warning("API en vivo no disponible. Usando cache local.")
        return cache_local
    if not isinstance(response, list):
        return cache_local

    partidos = []
    for f in response:
        teams   = f.get("teams", {})
        goals   = f.get("goals", {})
        fixture = f.get("fixture", {})
        status  = fixture.get("status", {})
        league  = f.get("league", {})

        partidos.append({
            "id":              fixture.get("id"),
            "liga":            league.get("name", ""),
            "partido":         f"{teams['home']['name']} — {teams['away']['name']}",
            "local":           teams["home"]["name"],
            "visitante":       teams["away"]["name"],
            "minuto":          status.get("elapsed") or 0,
            "estado":          status.get("short", ""),
            "goles_local":     goals.get("home") or 0,
            "goles_visitante": goals.get("away") or 0,
        })

    if partidos:
        _guardar_cache_json(_CACHE_FILE_VIVO, partidos)

    return partidos


def obtener_proximos_partidos(nombre_liga: str, n: int = 10) -> list[dict]:
    """Obtiene los proximos N partidos de una liga. Sin 'season' para plan Free."""
    liga_id = LIGAS_IDS.get(nombre_liga)
    if not liga_id:
        return []

    # 'next' no requiere 'season' en plan Free
    data = _get("fixtures", _params_fixtures({
        "league": liga_id,
        "next":   n,
    }))

    partidos = []
    for f in data.get("response", []):
        teams   = f.get("teams", {})
        fixture = f.get("fixture", {})
        fecha   = fixture.get("date", "")

        partidos.append({
            "id":        fixture.get("id"),
            "partido":   f"{teams['home']['name']} — {teams['away']['name']}",
            "local":     teams["home"]["name"],
            "visitante": teams["away"]["name"],
            "fecha":     fecha[:10] if fecha else "",
            "hora":      fecha[11:16] if len(fecha) > 10 else "--:--",
            "liga":      nombre_liga,
        })
    return partidos


def obtener_partidos_por_fecha(fecha: str) -> list[dict]:
    """
    Obtiene TODOS los partidos de una fecha dada (formato YYYY-MM-DD)
    para todas las ligas en un solo request.
    El plan Free de API-Football permite consultas por fecha.
    """
    cache_local = _leer_cache_partidos_fecha(fecha)
    data = _get("fixtures", _params_fixtures({"date": fecha}))
    response = data.get("response") if isinstance(data, dict) else None
    if response is None:
        if cache_local:
            logger.warning(f"API no disponible para {fecha}. Usando cache local.")
        return cache_local
    if not isinstance(response, list):
        return cache_local

    partidos = []
    fecha_hoy = _hoy_lima().isoformat()
    usar_odds_por_fixture = str(fecha) == fecha_hoy
    odds_calls = 0
    max_odds_calls = 12

    # Mapa inverso: liga_id -> nombre_liga
    id_a_nombre = {v: k for k, v in LIGAS_IDS.items()}

    for f in response:
        teams   = f.get("teams", {})
        goals   = f.get("goals", {})
        fixture = f.get("fixture", {})
        status  = fixture.get("status", {})
        league  = f.get("league", {})
        liga_id = league.get("id")

        # Solo incluir ligas que nos interesan
        if liga_id not in id_a_nombre:
            continue

        nombre_liga = id_a_nombre[liga_id]
        fecha_fixture = fixture.get("date", "")
        minuto = status.get("elapsed") or 0
        gl = goals.get("home")
        gv = goals.get("away")
        # Usar status.short de la API para estado exacto
        status_short = status.get("short", "")  # FT, NS, 1H, 2H, HT, ET, PEN, BT, SUSP, INT, PST, CANC, ABD, AWD, WO, LIVE
        ESTADOS_FIN   = {"FT", "AET", "PEN", "AWD", "WO"}
        ESTADOS_VIVO  = {"1H", "2H", "HT", "ET", "BT", "LIVE", "P"}
        if status_short in ESTADOS_FIN:
            estado = "fin"
        elif status_short in ESTADOS_VIVO:
            estado = "vivo"
        else:
            estado = "prox"  # NS (Not Started), PST, SUSP, CANC, etc.

        # Convertir hora UTC -> hora Perú (UTC-5)
        hora_local = _hora_lima(fecha_fixture)

        # Predicción estadística local (histórico) para evitar probabilidades planas.
        pred_hist = _prediccion_desde_historico(
            nombre_liga,
            teams["home"]["name"],
            teams["away"]["name"],
        )

        # Si la API entrega odds embebidas, priorizarlas en 1X2.
        odds = f.get("odds", {})
        pl_val = None
        pe_val = None
        pv_val = None
        cuota_local = None
        cuota_empate = None
        cuota_visitante = None
        cuotas_reales = False
        over25_val_odds = None
        btts_val_odds = None
        match_winner_samples: dict[str, list[float]] = {"Home": [], "Draw": [], "Away": []}
        over_under_samples: dict[str, list[float]] = {"over": [], "under": []}
        btts_samples = {"Yes": [], "No": []}
        if odds:
            try:
                bookmakers = odds.get("bookmakers", [])
                if bookmakers:
                    for bk in bookmakers:
                        bets = bk.get("bets", [])
                        for bet in bets:
                            nombre = str(bet.get("name", "")).lower()
                            valores = bet.get("values", [])
                            if not isinstance(valores, list):
                                continue
                            if "match winner" in nombre:
                                for v in valores:
                                    odd_val = _normalizar_valor_odd(v.get("odd"))
                                    clave = str(v.get("value", ""))
                                    if clave in match_winner_samples and odd_val > 0:
                                        match_winner_samples[clave].append(odd_val)
                            if ("over" in nombre and "under" in nombre) or "goals" in nombre:
                                for v in valores:
                                    odd_val = _normalizar_valor_odd(v.get("odd"))
                                    tupla = _parse_over_under(v.get("value"))
                                    if not tupla or odd_val <= 0:
                                        continue
                                    direccion, umbral = tupla
                                    if abs(umbral - 2.5) <= 0.1:
                                        over_under_samples[direccion].append(odd_val)
                            if "both teams" in nombre and "score" in nombre:
                                for v in valores:
                                    odd_val = _normalizar_valor_odd(v.get("odd"))
                                    clave = str(v.get("value", "")).strip().lower()
                                    if not odd_val:
                                        continue
                                    if clave in ("yes", "si"):
                                        btts_samples["Yes"].append(odd_val)
                                    elif clave in ("no",):
                                        btts_samples["No"].append(odd_val)

                    if all(match_winner_samples.values()):
                        pl_prob = _promedio_probs_odds(match_winner_samples["Home"])
                        pe_prob = _promedio_probs_odds(match_winner_samples["Draw"])
                        pv_prob = _promedio_probs_odds(match_winner_samples["Away"])
                        total_1x2 = pl_prob + pe_prob + pv_prob
                        if total_1x2 > 0:
                            pl_val = pl_prob / total_1x2
                            pe_val = pe_prob / total_1x2
                            pv_val = pv_prob / total_1x2
                            cuota_local = _mediana_odds(match_winner_samples["Home"])
                            cuota_empate = _mediana_odds(match_winner_samples["Draw"])
                            cuota_visitante = _mediana_odds(match_winner_samples["Away"])
                            cuotas_reales = all(
                                c > 1.01 for c in (cuota_local, cuota_empate, cuota_visitante)
                            )

                    if over_under_samples["over"] and over_under_samples["under"]:
                        p_over = _promedio_probs_odds(over_under_samples["over"])
                        p_under = _promedio_probs_odds(over_under_samples["under"])
                        total_overunder = p_over + p_under
                        if total_overunder > 0:
                            over25_val_odds = p_over / total_overunder

                    if btts_samples["Yes"] and btts_samples["No"]:
                        p_btts = _promedio_probs_odds(btts_samples["Yes"])
                        p_nobtts = _promedio_probs_odds(btts_samples["No"])
                        total_btts = p_btts + p_nobtts
                        if total_btts > 0:
                            btts_val_odds = p_btts / total_btts
            except Exception:
                pl_val = pe_val = pv_val = None

        # Fallback: si no hubo odds embebidas, consultar /odds por fixture.
        fixture_id = fixture.get("id")
        if (
            usar_odds_por_fixture
            and estado == "prox"
            and fixture_id
            and odds_calls < max_odds_calls
            and (
                pl_val is None
                or pe_val is None
                or pv_val is None
                or over25_val_odds is None
                or btts_val_odds is None
            )
        ):
            odds_calls += 1
            odds_fx = _odds_por_fixture(int(fixture_id))
            if odds_fx:
                pl_val = float(odds_fx.get("pl", pl_val if pl_val is not None else 0.40))
                pe_val = float(odds_fx.get("pe", pe_val if pe_val is not None else 0.28))
                pv_val = float(odds_fx.get("pv", pv_val if pv_val is not None else 0.32))
                cuota_local = float(odds_fx.get("cuota_local", cuota_local or 0.0))
                cuota_empate = float(odds_fx.get("cuota_empate", cuota_empate or 0.0))
                cuota_visitante = float(odds_fx.get("cuota_visitante", cuota_visitante or 0.0))
                cuotas_reales = cuotas_reales or all(
                    c > 1.01 for c in (cuota_local, cuota_empate, cuota_visitante)
                )
                if "over25" in odds_fx:
                    over25_val_odds = float(odds_fx["over25"])
                if "btts" in odds_fx:
                    btts_val_odds = float(odds_fx["btts"])

        # Si no hubo odds, usar modelo histórico. Último fallback: base genérica.
        if pl_val is None:
            pl_val = (pred_hist or {}).get("pl", 0.40)
        if pe_val is None:
            pe_val = (pred_hist or {}).get("pe", 0.28)
        if pv_val is None:
            pv_val = (pred_hist or {}).get("pv", 0.32)

        # Probabilidades del modelo interno (historico local).
        pl_model = float((pred_hist or {}).get("pl", pl_val))
        pe_model = float((pred_hist or {}).get("pe", pe_val))
        pv_model = float((pred_hist or {}).get("pv", pv_val))

        # Si no hay cuotas reales del mercado, derivar cuotas estimadas para UI.
        if not cuota_local or cuota_local <= 1.01:
            cuota_local = round(1.0 / max(float(pl_val) * 1.06, 0.02), 2)
        if not cuota_empate or cuota_empate <= 1.01:
            cuota_empate = round(1.0 / max(float(pe_val) * 1.06, 0.02), 2)
        if not cuota_visitante or cuota_visitante <= 1.01:
            cuota_visitante = round(1.0 / max(float(pv_val) * 1.06, 0.02), 2)

        over25_val = (pred_hist or {}).get("over25", 0.55)
        if over25_val_odds is not None:
            over25_val = over25_val_odds
        btts_val = (pred_hist or {}).get("btts", 0.50)
        if btts_val_odds is not None:
            btts_val = btts_val_odds
        conf_val = (pred_hist or {}).get("confianza", "media")
        lambda_local = float((pred_hist or {}).get("lambda_local", max(0.25, 0.8 + float(pl_model) * 1.8)))
        lambda_visitante = float((pred_hist or {}).get("lambda_visitante", max(0.22, 0.7 + float(pv_model) * 1.6)))

        # EV real: solo mostrar como real cuando hay cuotas reales.
        ev_local = float(pl_model * float(cuota_local) - 1.0)
        ev_empate = float(pe_model * float(cuota_empate) - 1.0)
        ev_visitante = float(pv_model * float(cuota_visitante) - 1.0)
        ev_disponible = bool(cuotas_reales)

        mercados_sec = _estimar_mercados_secundarios(
            pl=float(pl_val),
            pe=float(pe_val),
            pv=float(pv_val),
            over25=float(over25_val),
            btts=float(btts_val),
            lambda_local=lambda_local,
            lambda_visitante=lambda_visitante,
        )

        # Para partidos no iniciados, goles deben ser None (no 0)
        gl_final = gl if estado in ('vivo', 'fin') else None
        gv_final = gv if estado in ('vivo', 'fin') else None

        partidos.append({
            "id":        fixture.get("id"),
            "liga":      nombre_liga,
            "local":     teams["home"]["name"],
            "visitante": teams["away"]["name"],
            "fecha":     fecha_fixture[:10] if fecha_fixture else fecha,
            "hora":      hora_local,
            "estado":    estado,
            "min":       minuto,
            "gl":        gl_final,
            "gv":        gv_final,
            "pl":        round(pl_val, 3),
            "pe":        round(pe_val, 3),
            "pv":        round(pv_val, 3),
            "prediccion_disponible": True,
            "pl_model":  round(pl_model, 3),
            "pe_model":  round(pe_model, 3),
            "pv_model":  round(pv_model, 3),
            "lambda_local": round(lambda_local, 3),
            "lambda_visitante": round(lambda_visitante, 3),
            "over25":    round(over25_val, 3),
            "btts":      round(btts_val, 3),
            "cuota_local": round(float(cuota_local), 2),
            "cuota_empate": round(float(cuota_empate), 2),
            "cuota_visitante": round(float(cuota_visitante), 2),
            "cuotas_reales": bool(cuotas_reales),
            "ev_local": round(ev_local, 3),
            "ev_empate": round(ev_empate, 3),
            "ev_visitante": round(ev_visitante, 3),
            "ev_disponible": ev_disponible,
            "origen_prob": "mercado" if cuotas_reales else "modelo_historico",
            "mercados_secundarios": mercados_sec,
            "confianza": conf_val,
        })

    if partidos:
        _guardar_cache_partidos_fecha(fecha, partidos)

    return partidos


def _float_cache(valor, default: float) -> float:
    try:
        if valor in (None, ""):
            return default
        return float(valor)
    except Exception:
        return default


def _partido_tiene_probabilidades(partido: dict) -> bool:
    try:
        pl = float(partido.get("pl") or 0)
        pe = float(partido.get("pe") or 0)
        pv = float(partido.get("pv") or 0)
    except Exception:
        return False
    total = pl + pe + pv
    return max(pl, pe, pv) > 0 and 0.85 <= total <= 1.15


def _marcar_prediccion_disponible(partido: dict) -> dict:
    if isinstance(partido, dict) and not partido.get("prediccion_disponible"):
        partido["prediccion_disponible"] = _partido_tiene_probabilidades(partido)
    return partido


def _partido_restante_a_proximo(partido: dict) -> dict:
    estado_raw = str(partido.get("estado") or "programado").lower()
    estado = "vivo" if estado_raw == "vivo" else "prox"
    return {
        "id": partido.get("id") or partido.get("fixture_id"),
        "liga": partido.get("liga"),
        "local": partido.get("local"),
        "visitante": partido.get("visitante"),
        "fecha": partido.get("fecha_lima") or partido.get("fecha"),
        "hora": partido.get("hora_lima") or partido.get("hora") or "--:--",
        "estado": estado,
        "min": partido.get("minuto") or 0,
        "gl": partido.get("marcador_local") if estado == "vivo" else None,
        "gv": partido.get("marcador_visitante") if estado == "vivo" else None,
        "pl": round(_float_cache(partido.get("pl"), 0.40), 3),
        "pe": round(_float_cache(partido.get("pe"), 0.28), 3),
        "pv": round(_float_cache(partido.get("pv"), 0.32), 3),
        "prediccion_disponible": bool(partido.get("prediccion_disponible")) or _partido_tiene_probabilidades(partido),
        "pl_model": round(_float_cache(partido.get("pl_model") or partido.get("pl"), 0.40), 3),
        "pe_model": round(_float_cache(partido.get("pe_model") or partido.get("pe"), 0.28), 3),
        "pv_model": round(_float_cache(partido.get("pv_model") or partido.get("pv"), 0.32), 3),
        "lambda_local": round(_float_cache(partido.get("lambda_local"), 1.35), 3),
        "lambda_visitante": round(_float_cache(partido.get("lambda_visitante"), 1.10), 3),
        "over25": round(_float_cache(partido.get("over25"), 0.55), 3),
        "btts": round(_float_cache(partido.get("btts"), 0.50), 3),
        "cuota_local": round(_float_cache(partido.get("cuota_local"), 0.0), 2),
        "cuota_empate": round(_float_cache(partido.get("cuota_empate"), 0.0), 2),
        "cuota_visitante": round(_float_cache(partido.get("cuota_visitante"), 0.0), 2),
        "cuotas_reales": bool(partido.get("cuotas_reales", False)),
        "ev_local": round(_float_cache(partido.get("ev_local"), 0.0), 3),
        "ev_empate": round(_float_cache(partido.get("ev_empate"), 0.0), 3),
        "ev_visitante": round(_float_cache(partido.get("ev_visitante"), 0.0), 3),
        "ev_disponible": bool(partido.get("ev_disponible", False)),
        "origen_prob": partido.get("origen_prob") or "fixtures_restantes",
        "mercados_secundarios": partido.get("mercados_secundarios") or {},
        "confianza": partido.get("confianza") or "baja",
    }


def _completar_con_fixtures_restantes(todos: list[dict], hoy: date, dias: int) -> list[dict]:
    try:
        from motor.fixtures_restantes import cargar_fixtures_restantes
    except Exception:
        return todos

    hasta = hoy + timedelta(days=dias - 1)
    try:
        extras = cargar_fixtures_restantes(
            desde=hoy.isoformat(),
            hasta=hasta.isoformat(),
            limite=5000,
        )
    except Exception:
        return todos

    claves = {
        (
            str(p.get("fecha") or ""),
            _normalizar_equipo(str(p.get("liga") or "")),
            _normalizar_equipo(str(p.get("local") or "")),
            _normalizar_equipo(str(p.get("visitante") or "")),
        )
        for p in todos
    }
    for extra in extras:
        convertido = _partido_restante_a_proximo(extra)
        clave = (
            str(convertido.get("fecha") or ""),
            _normalizar_equipo(str(convertido.get("liga") or "")),
            _normalizar_equipo(str(convertido.get("local") or "")),
            _normalizar_equipo(str(convertido.get("visitante") or "")),
        )
        if clave in claves:
            continue
        claves.add(clave)
        todos.append(convertido)
    return todos


def _es_partido_proximo(partido: dict, hoy: date, dias: int) -> bool:
    fecha_txt = str(partido.get("fecha") or "")[:10]
    try:
        fecha_partido = date.fromisoformat(fecha_txt)
    except ValueError:
        return False
    if fecha_partido < hoy or fecha_partido > hoy + timedelta(days=dias - 1):
        return False

    estado = str(partido.get("estado") or "").lower()
    if estado == "fin":
        return False
    if estado == "vivo":
        return True

    if fecha_partido == hoy:
        hora_txt = str(partido.get("hora") or "00:00")[:5]
        try:
            hora_partido = datetime.strptime(hora_txt, "%H:%M").time()
        except ValueError:
            return True
        ahora_lima = (datetime.utcnow() - timedelta(hours=5)).time().replace(second=0, microsecond=0)
        return hora_partido >= ahora_lima
    return True


def obtener_proximos_dias_todas_ligas(dias: int = 8, forzar: bool = False) -> list[dict]:
    """
    Obtiene los partidos de los próximos 7 días.
    Usa consultas por FECHA (compatible con plan Free).
    1 request por día = 7 requests total (en vez de 12 por liga).
    Guarda en cache datos/cache/proximos_7dias.json.
    """
    from pathlib import Path
    import json
    from datetime import datetime, timedelta

    dias = max(1, min(int(dias or 8), 14))
    cache_path = Path(f"datos/cache/proximos_{dias}dias.json")
    cache_path.parent.mkdir(parents=True, exist_ok=True)

    # Usar cache si es válido (menos de 6 horas)
    if not forzar and cache_path.exists():
        try:
            datos = json.loads(cache_path.read_text(encoding="utf-8"))
            generado = datetime.fromisoformat(datos.get("generado", "2000-01-01"))
            if datetime.now() - generado < timedelta(hours=6):
                return [_marcar_prediccion_disponible(p) for p in datos.get("partidos", []) if isinstance(p, dict)]
        except Exception:
            pass

    # 1 request por día x 7 días = 7 requests
    hoy = (datetime.utcnow() - timedelta(hours=5)).date()
    todos = []

    for dias_offset in range(0, dias):
        fecha = (hoy + timedelta(days=dias_offset)).isoformat()
        try:
            ps = obtener_partidos_por_fecha(fecha)
            todos.extend(ps)
            logger.info(f"Fecha {fecha}: {len(ps)} partidos encontrados")
        except Exception as e:
            logger.warning(f"Error fecha {fecha}: {e}")

    todos = _completar_con_fixtures_restantes(todos, hoy, dias)
    todos = [p for p in todos if _es_partido_proximo(p, hoy, dias)]
    todos = [_marcar_prediccion_disponible(p) for p in todos if isinstance(p, dict)]

    # Ordenar por fecha y hora
    todos.sort(key=lambda x: (x.get("fecha", ""), x.get("hora", "")))

    # Guardar cache
    try:
        cache_path.write_text(
            json.dumps({"generado": datetime.now().isoformat(), "partidos": todos},
                       ensure_ascii=False, indent=2),
            encoding="utf-8"
        )
        logger.info(f"Cache guardado: {len(todos)} partidos en {dias} dias")
    except Exception:
        pass

    return todos


def obtener_proximos_7dias_todas_ligas(forzar: bool = False) -> list[dict]:
    """Wrapper compatible para consumidores antiguos."""
    return obtener_proximos_dias_todas_ligas(dias=7, forzar=forzar)


def obtener_proximos_8dias_todas_ligas(forzar: bool = False) -> list[dict]:
    """Atajo para la ventana operativa usada por API y dashboard."""
    return obtener_proximos_dias_todas_ligas(dias=8, forzar=forzar)


def obtener_estadisticas_partido(fixture_id: int) -> dict:
    """Obtiene estadísticas detalladas de un partido (tiros, posesión, etc.)."""
    data = _get("fixtures/statistics", {"fixture": fixture_id})
    resultado = {}
    for equipo in data.get("response", []):
        nombre = equipo.get("team", {}).get("name", "")
        stats  = {s["type"]: s["value"] for s in equipo.get("statistics", [])}
        resultado[nombre] = stats
    return resultado
