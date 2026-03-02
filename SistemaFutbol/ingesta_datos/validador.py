"""
Validador de datos del Sistema Probabilístico de Fútbol v3.0.

Responsabilidades:
- Reglas duras (rechazan la fila): goles negativos, fecha inválida, mismo equipo, duplicados
- Flags suaves (elevan DataRisk pero no rechazan): árbitro nulo, corners/tarjetas atípicos
- Genera columna 'motivo_rechazo' en el DataFrame de rechazadas
- Emite log estructurado (loguru) por cada tipo de rechazo con conteos
- Retorna tupla (df_validas, df_rechazadas)
"""

from __future__ import annotations

from typing import Tuple

import numpy as np
import pandas as pd
from loguru import logger


# =============================================================================
# Funciones públicas del módulo
# =============================================================================


def validar_dataframe(
    df: pd.DataFrame,
    percentil_atipico: int = 99,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    Aplica todas las reglas de validación al DataFrame de partidos.

    Reglas DURAS (rechazan la fila):
    1. Fecha inválida o nula
    2. Equipo local o visitante nulo/vacío
    3. Mismo equipo en local y visitante
    4. Goles locales negativos o no numéricos
    5. Goles visitantes negativos o no numéricos
    6. Duplicados exactos por (fecha_utc, equipo_local_id, equipo_visitante_id, competicion_id)

    Flags SUAVES (se registran en 'advertencias', no rechazan):
    - Árbitro nulo
    - Corners/tarjetas encima del percentil_atipico

    Parámetros:
        df: DataFrame normalizado por normalizar_dataframe()
        percentil_atipico: Percentil para detectar valores atípicos en stats opcionales

    Retorna:
        Tupla (df_validas, df_rechazadas)
        - df_validas: filas que pasan todas las reglas duras
        - df_rechazadas: filas rechazadas con columna 'motivo_rechazo' añadida
    """
    if df.empty:
        logger.warning("validar_dataframe recibió un DataFrame vacío")
        cols_rechazo = list(df.columns) + ["motivo_rechazo"]
        return df.copy(), pd.DataFrame(columns=cols_rechazo)

    df = df.copy()
    # Máscara acumulada de rechazo (True = rechazar) y lista de motivos por fila
    mascara_rechazo = pd.Series(False, index=df.index)
    motivos: dict[int, list[str]] = {i: [] for i in df.index}

    # --- Regla 1: fecha_utc inválida o nula ---
    if "fecha_utc" in df.columns:
        sin_fecha = df["fecha_utc"].isna()
        _acumular(mascara_rechazo, motivos, sin_fecha, "fecha_utc_nula")
        logger.debug(f"Regla fecha_utc_nula: {sin_fecha.sum()} rechazadas")
    else:
        logger.error("Columna 'fecha_utc' ausente; todas las filas rechazadas")
        df["motivo_rechazo"] = "columna_fecha_utc_faltante"
        return pd.DataFrame(columns=df.columns), df

    # --- Regla 2: equipos nulos ---
    for col in ["equipo_local_id", "equipo_visitante_id"]:
        if col in df.columns:
            nulos = df[col].isna() | (df[col].astype(str).str.strip() == "")
            _acumular(mascara_rechazo, motivos, nulos, f"{col}_nulo")
            logger.debug(f"Regla {col}_nulo: {nulos.sum()} rechazadas")

    # --- Regla 3: mismo equipo en ambos campos ---
    if "equipo_local_id" in df.columns and "equipo_visitante_id" in df.columns:
        mismo_equipo = (
            df["equipo_local_id"].str.lower() == df["equipo_visitante_id"].str.lower()
        )
        _acumular(mascara_rechazo, motivos, mismo_equipo, "mismo_equipo_local_visitante")
        logger.debug(f"Regla mismo_equipo: {mismo_equipo.sum()} rechazadas")

    # --- Regla 4-5: goles negativos o no numéricos ---
    for col in ["goles_local", "goles_visitante"]:
        if col in df.columns:
            serie = pd.to_numeric(df[col], errors="coerce")
            invalidos = serie.isna() | (serie < 0)
            _acumular(mascara_rechazo, motivos, invalidos, f"{col}_invalido")
            logger.debug(f"Regla {col}_invalido: {invalidos.sum()} rechazadas")

    # --- Regla 6: duplicados por clave única del partido ---
    claves_disponibles = [
        c for c in ["fecha_utc", "equipo_local_id", "equipo_visitante_id", "competicion_id"]
        if c in df.columns
    ]
    if len(claves_disponibles) >= 3:
        # Convertir fecha a string para comparación segura
        df_clave = df[claves_disponibles].copy()
        if "fecha_utc" in df_clave.columns:
            df_clave["fecha_utc"] = df_clave["fecha_utc"].astype(str)
        duplicados = df_clave.duplicated(keep="first")
        _acumular(mascara_rechazo, motivos, duplicados, "partido_duplicado")
        logger.debug(f"Regla partido_duplicado: {duplicados.sum()} rechazadas")

    # --- Construir DataFrames de salida ---
    df["motivo_rechazo"] = pd.Series(
        {i: "; ".join(ms) if ms else "" for i, ms in motivos.items()},
        index=df.index,
    )

    df_validas = df[~mascara_rechazo].drop(columns=["motivo_rechazo"]).reset_index(drop=True)
    df_rechazadas = df[mascara_rechazo].reset_index(drop=True)

    # --- Flags suaves: árbitro nulo ---
    if "arbitro" in df_validas.columns:
        sin_arbitro = df_validas["arbitro"].isna().sum()
        if sin_arbitro > 0:
            logger.warning(
                f"Advertencia: {sin_arbitro} partidos sin árbitro registrado "
                f"(aumenta DataRisk pero no se rechazan)"
            )

    # --- Flags suaves: corners/tarjetas atípicos ---
    for col in ["corners_local", "corners_visitante", "amarillas_local", "amarillas_visitante"]:
        if col in df_validas.columns:
            serie = pd.to_numeric(df_validas[col], errors="coerce").dropna()
            if len(serie) > 10:
                umbral = serie.quantile(percentil_atipico / 100)
                atipicos = (serie > umbral).sum()
                if atipicos > 0:
                    logger.warning(
                        f"Flag suave: {atipicos} filas con {col} > p{percentil_atipico} "
                        f"(umbral={umbral:.1f}) — no se rechazan"
                    )

    logger.info(
        f"Validación completada: {len(df_validas)} válidas, "
        f"{len(df_rechazadas)} rechazadas "
        f"({len(df_rechazadas)/max(len(df),1)*100:.1f}% tasa rechazo)"
    )
    return df_validas, df_rechazadas


def _acumular(
    mascara: pd.Series,
    motivos: dict[int, list[str]],
    nueva_mascara: pd.Series,
    motivo: str,
) -> None:
    """
    Actualiza la máscara de rechazo acumulada y los motivos por fila.

    Parámetros:
        mascara: Máscara booleana acumulada (se modifica in-place)
        motivos: Diccionario de motivos por índice (se modifica in-place)
        nueva_mascara: Nueva condición de rechazo
        motivo: Nombre del motivo para registrar
    """
    mascara |= nueva_mascara
    for idx in nueva_mascara[nueva_mascara].index:
        motivos[idx].append(motivo)


# =============================================================================
# Funciones auxiliares de validación individual
# =============================================================================


def verificar_goles_validos(df: pd.DataFrame) -> pd.Series:
    """
    Retorna máscara True donde goles_local y goles_visitante son válidos (≥ 0).

    Parámetros:
        df: DataFrame con columnas goles_local y goles_visitante

    Retorna:
        Serie booleana True = fila con goles válidos
    """
    mascara = pd.Series(True, index=df.index)
    for col in ["goles_local", "goles_visitante"]:
        if col in df.columns:
            serie = pd.to_numeric(df[col], errors="coerce")
            mascara &= (serie >= 0) & serie.notna()
    return mascara


def verificar_sin_duplicados(df: pd.DataFrame) -> pd.Series:
    """
    Retorna máscara True donde la fila NO es un duplicado.

    Considera duplicado si (fecha_utc, equipo_local_id, equipo_visitante_id,
    competicion_id) ya aparece anteriormente en el DataFrame.

    Parámetros:
        df: DataFrame normalizado

    Retorna:
        Serie booleana True = fila única (primera ocurrencia)
    """
    claves = [
        c for c in ["fecha_utc", "equipo_local_id", "equipo_visitante_id", "competicion_id"]
        if c in df.columns
    ]
    if len(claves) < 2:
        return pd.Series(True, index=df.index)
    df_clave = df[claves].copy()
    if "fecha_utc" in df_clave.columns:
        df_clave["fecha_utc"] = df_clave["fecha_utc"].astype(str)
    return ~df_clave.duplicated(keep="first")


# =============================================================================
# Clase de compatibilidad con otros módulos
# =============================================================================


class Validador:
    """
    Clase de conveniencia para validar lotes de datos del pipeline ETL.
    Mantiene compatibilidad con módulos que esperan instanciar un validador.
    """

    def __init__(self, config: dict):
        """
        Inicializa el validador con la configuración del sistema.

        Parámetros:
            config: Diccionario de configuración del sistema
        """
        cfg_etl = config.get("etl", config)
        self.percentil_atipico = cfg_etl.get("percentil_atipico", 99)

    def validar_lote(
        self, df: pd.DataFrame
    ) -> Tuple[pd.DataFrame, pd.DataFrame]:
        """
        Valida un lote de partidos normalizados.

        Parámetros:
            df: DataFrame normalizado por Normalizador

        Retorna:
            Tupla (df_validas, df_rechazadas)
        """
        return validar_dataframe(df, self.percentil_atipico)

    def validar_rangos(self, df: pd.DataFrame) -> pd.Series:
        """
        Retorna máscara de filas con valores en rango válido.

        Parámetros:
            df: DataFrame a validar

        Retorna:
            Serie booleana True = fila válida
        """
        return verificar_goles_validos(df)

    def detectar_duplicados(self, df: pd.DataFrame) -> pd.Series:
        """
        Retorna máscara de filas únicas (sin duplicados).

        Parámetros:
            df: DataFrame de partidos

        Retorna:
            Serie booleana True = fila única
        """
        return verificar_sin_duplicados(df)
