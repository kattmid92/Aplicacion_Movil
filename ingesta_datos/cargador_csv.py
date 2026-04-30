"""
Cargador de archivos CSV del Sistema Probabilístico de Fútbol v3.0.

Responsabilidades:
- Detectar automáticamente separador (, ; TAB) y encoding (utf-8, latin-1, cp1252)
- Calcular hash SHA-256 para evitar reprocesamiento de archivos ya ingestados
- Mapear columnas de football-data.co.uk al esquema estándar del sistema
- Limpiar filas completamente vacías y columnas sin nombre
- Retornar DataFrame con columnas en snake_case listo para normalización
"""

from __future__ import annotations

import hashlib
from io import BytesIO
from pathlib import Path
from typing import Optional

import pandas as pd
from loguru import logger

# =============================================================================
# Mapeo de columnas football-data.co.uk → esquema estándar del sistema
# =============================================================================

MAPA_COLUMNAS_FD: dict[str, str] = {
    "Date":     "fecha_utc",
    "HomeTeam": "equipo_local_id",
    "AwayTeam": "equipo_visitante_id",
    "FTHG":     "goles_local",
    "FTAG":     "goles_visitante",
    "HC":       "corners_local",
    "AC":       "corners_visitante",
    "HY":       "amarillas_local",
    "AY":       "amarillas_visitante",
    "HR":       "rojas_local",
    "AR":       "rojas_visitante",
    "HF":       "faltas_local",
    "AF":       "faltas_visitante",
    "Referee":  "arbitro",
    # Nombres alternativos que aparecen en algunas temporadas
    "HG":       "goles_local",
    "AG":       "goles_visitante",
    "LBH":      "cuota_local_lb",
    "LBD":      "cuota_empate_lb",
    "LBA":      "cuota_visitante_lb",
    "B365H":    "cuota_local_b365",
    "B365D":    "cuota_empate_b365",
    "B365A":    "cuota_visitante_b365",
    "BbMx>2.5": "cuota_over25_max",
    "BbMx<2.5": "cuota_under25_max",
}

# Encodings a probar en orden de probabilidad para CSVs de fútbol europeo
_ENCODINGS_A_PROBAR = ["utf-8", "latin-1", "cp1252", "iso-8859-1"]

# Separadores a probar
_SEPARADORES_A_PROBAR = [",", ";", "\t", "|"]

# Columnas mínimas que debe tener un CSV de football-data.co.uk
COLUMNAS_MINIMAS = {"Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG"}


# =============================================================================
# Funciones públicas del módulo
# =============================================================================


def calcular_hash_archivo(ruta: str) -> str:
    """
    Calcula el hash SHA-256 de un archivo en bloques de 64 KB.

    Parámetros:
        ruta: Ruta al archivo a hashear

    Retorna:
        Cadena hexadecimal con el hash SHA-256 del archivo completo
    """
    sha256 = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(65_536), b""):
            sha256.update(bloque)
    return sha256.hexdigest()


def cargar_csv(ruta: str) -> pd.DataFrame:
    """
    Carga un archivo CSV de football-data.co.uk con detección automática.

    Detecta separador y encoding probando las combinaciones más comunes.
    Mapea las columnas al esquema estándar del sistema (snake_case).
    Elimina filas y columnas completamente vacías.

    Parámetros:
        ruta: Ruta al archivo CSV a cargar

    Retorna:
        DataFrame con columnas renombradas al esquema estándar.
        Siempre incluye: fecha_utc, equipo_local_id, equipo_visitante_id,
        goles_local, goles_visitante.

    Lanza:
        FileNotFoundError: Si el archivo no existe
        ValueError: Si el CSV no contiene las columnas mínimas requeridas
    """
    ruta_path = Path(ruta)
    if not ruta_path.exists():
        raise FileNotFoundError(f"Archivo CSV no encontrado: {ruta}")

    logger.debug(f"Cargando CSV: {ruta_path.name}")

    df = _leer_csv_con_deteccion(ruta_path)
    df = _limpiar_dataframe(df)
    df = _renombrar_columnas(df)

    logger.info(
        f"CSV '{ruta_path.name}' cargado: {len(df)} filas, "
        f"{len(df.columns)} columnas → {list(df.columns[:6])}..."
    )
    return df


def cargar_csv_con_hash(ruta: str) -> tuple[pd.DataFrame, str]:
    """
    Carga un CSV y retorna también su hash SHA-256.

    Parámetros:
        ruta: Ruta al archivo CSV

    Retorna:
        Tupla (DataFrame, hash_sha256)
    """
    hash_archivo = calcular_hash_archivo(ruta)
    df = cargar_csv(ruta)
    return df, hash_archivo


def _ultima_fecha_csv(ruta: Path) -> pd.Timestamp | None:
    if not ruta.exists():
        return None
    df = pd.read_csv(ruta, usecols=lambda col: col == "Date", dtype=str)
    if "Date" not in df.columns or df.empty:
        return None
    fechas = pd.to_datetime(df["Date"], dayfirst=True, errors="coerce")
    fechas = fechas.dropna()
    return None if fechas.empty else fechas.max()


def actualizar_csv_incremental(codigo: str, temporada: str = "2526") -> Path:
    """Descarga solo partidos nuevos de football-data.co.uk para la temporada viva."""
    from ingesta_datos.scraper_respaldo import _URL_BASE_FD, _descargar_url
    from motor.rutas_datos import FOOTBALL_DATA_INCREMENTAL_DIR

    codigo = codigo.strip().upper()
    destino = FOOTBALL_DATA_INCREMENTAL_DIR / f"{codigo}_{temporada}.csv"
    destino.parent.mkdir(parents=True, exist_ok=True)
    ultima_fecha = _ultima_fecha_csv(destino)

    url = _URL_BASE_FD.format(temporada=temporada, liga=codigo)
    contenido = _descargar_url(url)
    df_nuevo = pd.read_csv(BytesIO(contenido), dtype=str, on_bad_lines="skip")
    if "Date" not in df_nuevo.columns:
        raise ValueError(f"CSV descargado sin columna Date: {url}")

    fechas_nuevas = pd.to_datetime(df_nuevo["Date"], dayfirst=True, errors="coerce")
    df_nuevo = df_nuevo[fechas_nuevas.notna()].copy()
    fechas_nuevas = fechas_nuevas[fechas_nuevas.notna()]

    if ultima_fecha is not None:
        df_nuevo = df_nuevo[fechas_nuevas > ultima_fecha]

    if destino.exists():
        df_actual = pd.read_csv(destino, dtype=str, on_bad_lines="skip")
        if df_nuevo.empty:
            return destino
        df_total = pd.concat([df_actual, df_nuevo], ignore_index=True)
    else:
        df_total = df_nuevo

    df_total = df_total.drop_duplicates(
        subset=[col for col in ["Date", "HomeTeam", "AwayTeam"] if col in df_total.columns],
        keep="last",
    )
    df_total.to_csv(destino, index=False)
    return destino


# =============================================================================
# Funciones internas
# =============================================================================


def _leer_csv_con_deteccion(ruta: Path) -> pd.DataFrame:
    """
    Prueba combinaciones de separador × encoding hasta obtener un DataFrame válido.

    Estrategia: intenta cada (encoding, separador) y verifica si el resultado
    tiene al menos las columnas mínimas requeridas. Elige la combinación
    que produce más columnas reconocidas del mapeo estándar.

    Parámetros:
        ruta: Path al archivo CSV

    Retorna:
        DataFrame crudo sin renombrar

    Lanza:
        ValueError: Si ninguna combinación produce columnas válidas
    """
    mejor_df: Optional[pd.DataFrame] = None
    mejor_puntaje = -1
    mejor_combo = ""

    for encoding in _ENCODINGS_A_PROBAR:
        for sep in _SEPARADORES_A_PROBAR:
            try:
                df_candidato = pd.read_csv(
                    ruta,
                    sep=sep,
                    encoding=encoding,
                    dtype=str,           # Leer todo como texto; tipos se convierten después
                    on_bad_lines="skip", # Ignorar filas malformadas
                    skipinitialspace=True,
                )
                # Limpiar nombres de columnas (quitar espacios y BOM)
                df_candidato.columns = [
                    c.strip().lstrip("\ufeff") for c in df_candidato.columns
                ]
                # Calcular puntaje: columnas del mapa presentes
                cols_presentes = set(df_candidato.columns) & set(MAPA_COLUMNAS_FD.keys())
                puntaje = len(cols_presentes)

                if puntaje > mejor_puntaje:
                    mejor_puntaje = puntaje
                    mejor_df = df_candidato
                    mejor_combo = f"encoding={encoding}, sep='{sep}'"

            except Exception:
                continue

    if mejor_df is None or mejor_puntaje == 0:
        raise ValueError(
            f"No se pudo leer '{ruta.name}' con ninguna combinación de "
            f"encoding/separador. Verificar que sea un CSV válido."
        )

    cols_min_faltantes = COLUMNAS_MINIMAS - set(mejor_df.columns)
    if cols_min_faltantes:
        raise ValueError(
            f"CSV '{ruta.name}' no contiene columnas mínimas requeridas: "
            f"{sorted(cols_min_faltantes)}. Columnas encontradas: "
            f"{sorted(mejor_df.columns.tolist())}"
        )

    logger.debug(
        f"Detectado {mejor_combo} con {mejor_puntaje} columnas reconocidas"
    )
    return mejor_df


def _limpiar_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """
    Elimina filas y columnas completamente vacías y columnas sin nombre.

    Parámetros:
        df: DataFrame crudo del CSV

    Retorna:
        DataFrame limpio
    """
    # Eliminar columnas sin nombre (artefactos de CSV mal formateado)
    df = df.loc[:, ~df.columns.str.match(r"^Unnamed")]

    # Eliminar filas completamente vacías
    df = df.dropna(how="all")

    # Eliminar filas sin equipo local o visitante (frecuente al final de CSVs de fd.co.uk)
    if "HomeTeam" in df.columns:
        df = df[df["HomeTeam"].notna() & (df["HomeTeam"].str.strip() != "")]
    if "AwayTeam" in df.columns:
        df = df[df["AwayTeam"].notna() & (df["AwayTeam"].str.strip() != "")]

    return df.reset_index(drop=True)


def _renombrar_columnas(df: pd.DataFrame) -> pd.DataFrame:
    """
    Renombra columnas usando el mapa estándar; deja las no mapeadas en su nombre original.

    Parámetros:
        df: DataFrame con columnas originales del CSV

    Retorna:
        DataFrame con columnas renombradas al esquema estándar
    """
    # Solo renombrar las columnas que están en el mapa (sin tocar las demás)
    renombrar = {col: nuevo for col, nuevo in MAPA_COLUMNAS_FD.items() if col in df.columns}
    df = df.rename(columns=renombrar)

    # Convertir columnas numéricas conocidas de texto a número
    columnas_numericas = [
        "goles_local", "goles_visitante",
        "corners_local", "corners_visitante",
        "amarillas_local", "amarillas_visitante",
        "rojas_local", "rojas_visitante",
        "faltas_local", "faltas_visitante",
    ]
    for col in columnas_numericas:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    return df


# =============================================================================
# Clase de compatibilidad con otros módulos
# =============================================================================


class CargadorCSV:
    """
    Clase de conveniencia que encapsula las funciones de carga de CSV.
    Mantiene compatibilidad con módulos que esperan instanciar un cargador.
    """

    def __init__(self, config: dict):
        """
        Inicializa el cargador con la configuración del sistema.

        Parámetros:
            config: Diccionario de configuración (usa sección 'etl')
        """
        cfg_etl = config.get("etl", config)
        self.directorio_crudos = Path(
            cfg_etl.get("directorio_crudos", "datos/incremental/2026/football_data")
        )
        self.verificar_hash = cfg_etl.get("verificar_hash", True)
        self.percentil_atipico = cfg_etl.get("percentil_atipico", 99)

    def cargar_archivo(self, ruta_csv: str) -> pd.DataFrame:
        """
        Carga un archivo CSV y retorna DataFrame con columnas estándar.

        Parámetros:
            ruta_csv: Ruta al archivo CSV a cargar

        Retorna:
            DataFrame con columnas del esquema estándar del sistema
        """
        return cargar_csv(ruta_csv)

    def calcular_hash(self, ruta_csv: str) -> str:
        """
        Calcula el hash SHA-256 de un archivo CSV.

        Parámetros:
            ruta_csv: Ruta al archivo

        Retorna:
            Hash hexadecimal SHA-256
        """
        return calcular_hash_archivo(ruta_csv)

    def detectar_atipicos(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Elimina filas atípicas extremas según el percentil configurado.

        Aplica el filtro solo a columnas numéricas: goles, corners, tarjetas.
        Una fila se considera atípica si CUALQUIER métrica supera el percentil.

        Parámetros:
            df: DataFrame de partidos normalizados

        Retorna:
            DataFrame sin filas con valores extremos
        """
        columnas_filtro = [
            c for c in ["goles_local", "goles_visitante",
                        "corners_local", "corners_visitante"]
            if c in df.columns
        ]
        if not columnas_filtro:
            return df

        mascara_valida = pd.Series(True, index=df.index)
        for col in columnas_filtro:
            serie = pd.to_numeric(df[col], errors="coerce")
            umbral = serie.quantile(self.percentil_atipico / 100)
            mascara_valida &= (serie <= umbral) | serie.isna()

        n_eliminadas = (~mascara_valida).sum()
        if n_eliminadas > 0:
            logger.warning(
                f"Eliminadas {n_eliminadas} filas atípicas "
                f"(percentil {self.percentil_atipico})"
            )
        return df[mascara_valida].reset_index(drop=True)
