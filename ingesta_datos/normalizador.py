"""
Normalizador de datos del Sistema Probabilístico de Fútbol v3.0.

Responsabilidades:
- Normalizar nombres de equipos con diccionario de aliases (≥ 20 equipos cubiertos)
- Convertir fechas al formato ISO 8601 UTC (maneja dd/mm/yy, dd/mm/yyyy, yyyy-mm-dd)
- Añadir columnas de metadatos: competicion_id, temporada
- Convertir tipos numéricos y rellenar valores faltantes con None
- Eliminar espacios en blanco de campos de texto
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

import pandas as pd
from loguru import logger

# =============================================================================
# Diccionario de aliases de equipos (fuente → nombre canónico en el sistema)
# Cubre los equipos más frecuentes de las 5 grandes ligas europeas en fd.co.uk
# =============================================================================

ALIASES_EQUIPOS: dict[str, str] = {
    # --- Premier League (Inglaterra) ---
    "Man United":       "manchester_united",
    "Manchester Utd":   "manchester_united",
    "Manchester United":"manchester_united",
    "Man City":         "manchester_city",
    "Manchester City":  "manchester_city",
    "Spurs":            "tottenham",
    "Tottenham":        "tottenham",
    "Tottenham Hotspur":"tottenham",
    "Wolves":           "wolverhampton",
    "Wolverhampton":    "wolverhampton",
    "West Ham":         "west_ham",
    "West Ham United":  "west_ham",
    "Leicester":        "leicester",
    "Leicester City":   "leicester",
    "Brighton":         "brighton",
    "Brighton & Hove":  "brighton",
    "Newcastle":        "newcastle",
    "Newcastle United": "newcastle",
    "Sheffield United": "sheffield_united",
    "Sheffield Utd":    "sheffield_united",
    "Nott'm Forest":    "nottingham_forest",
    "Nottingham Forest":"nottingham_forest",
    "Luton":            "luton",
    "Luton Town":       "luton",
    "Ipswich":          "ipswich",
    "Ipswich Town":     "ipswich",
    "Bournemouth":      "bournemouth",
    "Brentford":        "brentford",
    "Fulham":           "fulham",
    "Crystal Palace":   "crystal_palace",
    "Everton":          "everton",
    "Arsenal":          "arsenal",
    "Chelsea":          "chelsea",
    "Liverpool":        "liverpool",
    "Aston Villa":      "aston_villa",
    "Southampton":      "southampton",

    # --- La Liga (España) ---
    "Barcelona":        "barcelona",
    "Real Madrid":      "real_madrid",
    "Atletico Madrid":  "atletico_madrid",
    "Atl Madrid":       "atletico_madrid",
    "Ath Madrid":       "atletico_madrid",
    "Sevilla":          "sevilla",
    "Valencia":         "valencia",
    "Villarreal":       "villarreal",
    "Betis":            "real_betis",
    "Real Betis":       "real_betis",
    "Sociedad":         "real_sociedad",
    "Real Sociedad":    "real_sociedad",
    "Bilbao":           "athletic_bilbao",
    "Ath Bilbao":       "athletic_bilbao",
    "Athletic Club":    "athletic_bilbao",
    "Celta":            "celta_vigo",
    "Celta Vigo":       "celta_vigo",
    "Espanol":          "espanyol",
    "Espanyol":         "espanyol",
    "Getafe":           "getafe",
    "Girona":           "girona",
    "Osasuna":          "osasuna",
    "Rayo Vallecano":   "rayo_vallecano",
    "Vallecano":        "rayo_vallecano",
    "Mallorca":         "mallorca",
    "Alaves":           "alaves",
    "Las Palmas":       "las_palmas",
    "Valladolid":       "valladolid",

    # --- Serie A (Italia) ---
    "Juventus":         "juventus",
    "Inter":            "inter",
    "Inter Milan":      "inter",
    "Milan":            "ac_milan",
    "AC Milan":         "ac_milan",
    "Napoli":           "napoli",
    "Roma":             "roma",
    "Lazio":            "lazio",
    "Fiorentina":       "fiorentina",
    "Atalanta":         "atalanta",
    "Torino":           "torino",
    "Bologna":          "bologna",
    "Genoa":            "genoa",
    "Cagliari":         "cagliari",
    "Udinese":          "udinese",
    "Sampdoria":        "sampdoria",
    "Parma":            "parma",
    "Como":             "como",
    "Venezia":          "venezia",
    "Verona":           "hellas_verona",
    "Hellas Verona":    "hellas_verona",
    "Empoli":           "empoli",
    "Lecce":            "lecce",
    "Monza":            "monza",
    "Sassuolo":         "sassuolo",

    # --- Bundesliga (Alemania) ---
    "Bayern Munich":    "bayern_munich",
    "Bayern":           "bayern_munich",
    "Dortmund":         "borussia_dortmund",
    "Borussia Dortmund":"borussia_dortmund",
    "Leverkusen":       "bayer_leverkusen",
    "Bayer Leverkusen": "bayer_leverkusen",
    "RB Leipzig":       "rb_leipzig",
    "Leipzig":          "rb_leipzig",
    "Wolfsburg":        "wolfsburg",
    "Gladbach":         "borussia_m_gladbach",
    "Ein Frankfurt":    "eintracht_frankfurt",
    "Eintracht Frankfurt": "eintracht_frankfurt",
    "Union Berlin":     "union_berlin",
    "Hertha":           "hertha_berlin",
    "Hertha Berlin":    "hertha_berlin",
    "Werder Bremen":    "werder_bremen",
    "Bremen":           "werder_bremen",
    "Hamburg":          "hamburger_sv",
    "Hamburger SV":     "hamburger_sv",
    "Freiburg":         "freiburg",
    "Stuttgart":        "vfb_stuttgart",
    "Augsburg":         "fc_augsburg",
    "Mainz":            "mainz_05",
    "Mainz 05":         "mainz_05",
    "Bochum":           "vfl_bochum",
    "Holstein Kiel":    "holstein_kiel",
    "St Pauli":         "st_pauli",

    # --- Ligue 1 (Francia) ---
    "Paris SG":         "paris_saint_germain",
    "PSG":              "paris_saint_germain",
    "Paris Saint-Germain": "paris_saint_germain",
    "Marseille":        "olympique_marseille",
    "Lyon":             "olympique_lyonnais",
    "Monaco":           "as_monaco",
    "Lille":            "lille",
    "Nice":             "nice",
    "Rennes":           "rennes",
    "Lens":             "lens",
    "Strasbourg":       "strasbourg",
    "Nantes":           "nantes",
    "Reims":            "reims",
    "Toulouse":         "toulouse",
    "Montpellier":      "montpellier",
    "Brest":            "brest",
    "Le Havre":         "le_havre",
    "Angers":           "angers",
    "Auxerre":          "auxerre",
    "Saint-Etienne":    "saint_etienne",
}


def _nombre_canonico(nombre: str) -> str:
    """
    Convierte un nombre de equipo a su forma canónica del sistema.

    Si tiene alias definido, usa el alias; si no, convierte a snake_case:
    minúsculas, espacios → guiones bajos, caracteres especiales eliminados.

    Parámetros:
        nombre: Nombre del equipo tal como viene en el CSV

    Retorna:
        Nombre canónico en snake_case
    """
    nombre_limpio = nombre.strip()
    if nombre_limpio in ALIASES_EQUIPOS:
        return ALIASES_EQUIPOS[nombre_limpio]
    # Fallback: snake_case genérico
    return (
        nombre_limpio.lower()
        .replace(" ", "_")
        .replace("-", "_")
        .replace(".", "")
        .replace("'", "")
        .replace("á", "a").replace("é", "e").replace("í", "i")
        .replace("ó", "o").replace("ú", "u").replace("ñ", "n")
    )


def _parsear_fecha(valor: str) -> Optional[datetime]:
    """
    Convierte una cadena de fecha a datetime UTC.

    Maneja los formatos más comunes en CSVs de football-data.co.uk:
    - dd/mm/yy  (ej: 12/08/23 → 2023-08-12)
    - dd/mm/yyyy (ej: 12/08/2023)
    - yyyy-mm-dd (ej: 2023-08-12)
    - mm/dd/yyyy (formato US poco frecuente)

    Parámetros:
        valor: Cadena de texto con la fecha

    Retorna:
        datetime con tzinfo UTC o None si no se pudo parsear
    """
    if pd.isna(valor) or str(valor).strip() == "":
        return None

    cadena = str(valor).strip()
    formatos = [
        "%d/%m/%y",    # 12/08/23
        "%d/%m/%Y",    # 12/08/2023
        "%Y-%m-%d",    # 2023-08-12
        "%d-%m-%Y",    # 12-08-2023
        "%d-%m-%y",    # 12-08-23
        "%m/%d/%Y",    # 08/12/2023 (formato US)
        "%d.%m.%Y",    # 12.08.2023
    ]
    for fmt in formatos:
        try:
            dt = datetime.strptime(cadena, fmt)
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    logger.warning(f"No se pudo parsear la fecha: '{cadena}'")
    return None


def normalizar_dataframe(
    df: pd.DataFrame,
    competicion_id: str,
    temporada: str,
) -> pd.DataFrame:
    """
    Normaliza un DataFrame cargado por el CargadorCSV al esquema estándar.

    Operaciones realizadas:
    1. Añade columnas de metadatos (competicion_id, temporada)
    2. Normaliza nombres de equipos usando el diccionario de aliases
    3. Convierte fechas a datetime UTC
    4. Convierte columnas numéricas a tipos numéricos (Int64 para enteros nullable)
    5. Limpia espacios en blanco de campos de texto

    Parámetros:
        df: DataFrame cargado por cargar_csv() con columnas estándar del sistema
        competicion_id: Identificador de la competición (ej: 'ESP_D1', 'ENG_PL')
        temporada: Temporada en formato '2324' (2023/24)

    Retorna:
        DataFrame normalizado listo para el validador
    """
    df = df.copy()

    # --- 1. Metadatos de la fuente ---
    df["competicion_id"] = competicion_id
    df["temporada"] = temporada

    # --- 2. Normalizar nombres de equipos ---
    for col in ["equipo_local_id", "equipo_visitante_id"]:
        if col in df.columns:
            df[col] = df[col].apply(
                lambda v: _nombre_canonico(str(v)) if pd.notna(v) and str(v).strip() else None
            )

    # --- 3. Convertir fechas a datetime UTC ---
    if "fecha_utc" in df.columns:
        df["fecha_utc"] = df["fecha_utc"].apply(_parsear_fecha)
    else:
        logger.error("Columna 'fecha_utc' no encontrada en el DataFrame")

    # --- 4. Convertir columnas numéricas ---
    columnas_int = [
        "goles_local", "goles_visitante",
        "corners_local", "corners_visitante",
        "amarillas_local", "amarillas_visitante",
        "rojas_local", "rojas_visitante",
        "faltas_local", "faltas_visitante",
    ]
    columnas_float = ["xg_local", "xg_visitante"]

    for col in columnas_int:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    for col in columnas_float:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    # --- 5. Limpiar espacios en texto ---
    for col in ["arbitro", "estadio"]:
        if col in df.columns:
            df[col] = df[col].apply(
                lambda v: str(v).strip() if pd.notna(v) and str(v).strip() else None
            )

    n_con_fecha = df["fecha_utc"].notna().sum() if "fecha_utc" in df.columns else 0
    logger.info(
        f"Normalizado: {len(df)} filas, {n_con_fecha} fechas válidas, "
        f"liga='{competicion_id}', temporada='{temporada}'"
    )
    return df


# =============================================================================
# Clase de compatibilidad con otros módulos
# =============================================================================


class Normalizador:
    """
    Clase de conveniencia que encapsula las funciones de normalización.
    Mantiene compatibilidad con módulos que esperan instanciar un normalizador.
    """

    def __init__(self, config: dict):
        """
        Inicializa el normalizador con la configuración del sistema.

        Parámetros:
            config: Diccionario de configuración del sistema
        """
        self._config = config
        self._aliases = dict(ALIASES_EQUIPOS)  # Copia mutable para añadir aliases

    def normalizar_dataframe(
        self, df: pd.DataFrame, competicion_id: str, temporada: str
    ) -> pd.DataFrame:
        """
        Normaliza un DataFrame al esquema estándar del sistema.

        Parámetros:
            df: DataFrame cargado por CargadorCSV
            competicion_id: Identificador de la competición
            temporada: Temporada en formato '2324'

        Retorna:
            DataFrame normalizado
        """
        return normalizar_dataframe(df, competicion_id, temporada)

    def normalizar_equipos(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Aplica el diccionario de aliases a las columnas de equipos.

        Parámetros:
            df: DataFrame con columnas equipo_local_id y equipo_visitante_id

        Retorna:
            DataFrame con nombres de equipos normalizados
        """
        df = df.copy()
        for col in ["equipo_local_id", "equipo_visitante_id"]:
            if col in df.columns:
                df[col] = df[col].apply(
                    lambda v: _nombre_canonico(str(v)) if pd.notna(v) else None
                )
        return df

    def normalizar_fechas(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Convierte la columna fecha_utc a datetime UTC.

        Parámetros:
            df: DataFrame con columna fecha_utc como texto

        Retorna:
            DataFrame con fecha_utc como datetime
        """
        df = df.copy()
        if "fecha_utc" in df.columns:
            df["fecha_utc"] = df["fecha_utc"].apply(_parsear_fecha)
        return df

    def normalizar_columnas(self, df: pd.DataFrame, fuente: str) -> pd.DataFrame:
        """
        Mapea columnas específicas de cada fuente al esquema estándar.

        Parámetros:
            df: DataFrame en formato de la fuente original
            fuente: 'football-data', 'fbref' o 'manual'

        Retorna:
            DataFrame con columnas en esquema estándar
        """
        from ingesta_datos.cargador_csv import MAPA_COLUMNAS_FD, _renombrar_columnas
        if fuente == "football-data":
            return _renombrar_columnas(df)
        # Para FBref y manual: retornar sin cambios (implementación futura)
        return df

    def agregar_alias(self, nombre_original: str, nombre_canonico: str) -> None:
        """
        Añade un alias de equipo al diccionario de normalización.

        Parámetros:
            nombre_original: Nombre tal como aparece en los datos
            nombre_canonico: Nombre canónico que debe usar el sistema
        """
        self._aliases[nombre_original] = nombre_canonico
        logger.debug(f"Alias añadido: '{nombre_original}' → '{nombre_canonico}'")
