
"""Feature store versionado para features por partido."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd
from loguru import logger
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from motor.base_datos import EsquemaFeatures, FeaturePartido, Partido
from motor.features import calcular_features_partido


def _json_default(valor: Any) -> Any:
    """Convierte tipos numpy a tipos serializables JSON."""
    if isinstance(valor, (np.floating,)):
        return float(valor)
    if isinstance(valor, (np.integer,)):
        return int(valor)
    if isinstance(valor, (np.bool_,)):
        return bool(valor)
    return valor


def obtener_version_activa(sesion: Session) -> str:
    """Retorna la version de esquema activa. Si no existe, usa fallback estable."""
    activo = sesion.scalars(
        select(EsquemaFeatures)
        .where(EsquemaFeatures.activo.is_(True))
        .order_by(EsquemaFeatures.creado_en.desc(), EsquemaFeatures.id.desc())
    ).first()
    if activo:
        return str(activo.version)

    ultimo = sesion.scalars(
        select(EsquemaFeatures)
        .order_by(EsquemaFeatures.creado_en.desc(), EsquemaFeatures.id.desc())
    ).first()
    if ultimo:
        logger.warning("No hay esquema activo; se usa la ultima version disponible: {}", ultimo.version)
        return str(ultimo.version)

    logger.warning("No hay esquemas registrados; se usa version por defecto v3.0")
    return "v3.0"


def guardar_features(
    partido_id: int,
    dict_features: dict[str, Any],
    version_esquema: str,
    sesion: Session,
) -> None:
    """Guarda features por (partido_id, version_esquema) con comportamiento upsert."""
    if not isinstance(dict_features, dict):
        raise TypeError("dict_features debe ser un diccionario")

    version = str(version_esquema)
    esquema = sesion.scalars(
        select(EsquemaFeatures).where(EsquemaFeatures.version == version)
    ).first()
    if esquema is None:
        esquema = EsquemaFeatures(
            version=version,
            descripcion="Creado automaticamente por guardar_features",
            activo=False,
        )
        sesion.add(esquema)
        sesion.flush()
        logger.info("Esquema de features creado automaticamente: {}", version)

    payload = json.dumps(dict_features, ensure_ascii=False, sort_keys=True, default=_json_default)

    existente = sesion.scalars(
        select(FeaturePartido).where(
            and_(
                FeaturePartido.partido_id == int(partido_id),
                FeaturePartido.version_esquema == version,
            )
        )
    ).first()

    if existente is None:
        sesion.add(
            FeaturePartido(
                partido_id=int(partido_id),
                version_esquema=version,
                features_json=payload,
            )
        )
    else:
        existente.features_json = payload

    sesion.flush()
    logger.debug("Features guardadas para partido_id={} version={}", partido_id, version)


def obtener_features(partido_id: int, version_esquema: str, sesion: Session) -> dict[str, Any] | None:
    """Obtiene features de un partido/version. Retorna None si no existe."""
    fila = sesion.scalars(
        select(FeaturePartido).where(
            and_(
                FeaturePartido.partido_id == int(partido_id),
                FeaturePartido.version_esquema == str(version_esquema),
            )
        )
    ).first()
    if fila is None:
        return None

    try:
        data = json.loads(fila.features_json)
        if isinstance(data, dict):
            return data
        logger.warning("features_json no es dict para partido_id={} version={}", partido_id, version_esquema)
        return None
    except json.JSONDecodeError:
        logger.exception("No se pudo decodificar features_json partido_id={} version={}", partido_id, version_esquema)
        return None

class AlmacenFeatures:
    """Clase de conveniencia sobre el feature store versionado."""

    def __init__(self, config: dict[str, Any], sesion_db: Session):
        self.config = config
        self.sesion = sesion_db

    def guardar_features(
        self,
        partido_id: int,
        dict_features: dict[str, Any],
        version_esquema: str | None = None,
    ) -> None:
        """Guarda features para un partido en la version indicada o activa."""
        version = version_esquema or obtener_version_activa(self.sesion)
        guardar_features(partido_id, dict_features, version, self.sesion)

    def obtener_features(self, equipo_id: int, fecha_corte: datetime, tipo: str) -> dict[str, Any]:
        """
        Compatibilidad con interfaz historica.

        Nota: `equipo_id` se interpreta como partido_id para mantener firma original.
        Si `tipo` se indica, retorna solo claves que comienzan con ese prefijo.
        """
        version = obtener_version_activa(self.sesion)
        data = obtener_features(int(equipo_id), version, self.sesion) or {}
        if not tipo:
            return data
        pref = str(tipo)
        filtrado = {k: v for k, v in data.items() if k.startswith(pref)}
        return filtrado if filtrado else data

    def materializar_features(self, df_partidos: pd.DataFrame, fecha_corte: datetime) -> None:
        """Materializa y guarda features hasta una fecha de corte para un conjunto de partidos."""
        if df_partidos.empty:
            logger.warning("materializar_features recibio DataFrame vacio")
            return
        if "partido_id" not in df_partidos.columns:
            logger.warning("materializar_features requiere columna partido_id")
            return

        corte = pd.Timestamp(fecha_corte)
        if corte.tzinfo is None:
            corte = corte.tz_localize("UTC")
        else:
            corte = corte.tz_convert("UTC")

        version = obtener_version_activa(self.sesion)
        ids = [int(x) for x in pd.to_numeric(df_partidos["partido_id"], errors="coerce").dropna().tolist()]

        procesados = 0
        for pid in ids:
            partido = self.sesion.get(Partido, pid)
            if partido is None:
                continue
            fecha_partido = pd.Timestamp(partido.fecha_utc)
            fecha_partido = fecha_partido.tz_localize("UTC") if fecha_partido.tzinfo is None else fecha_partido.tz_convert("UTC")
            if fecha_partido >= corte:
                continue
            feats = calcular_features_partido(pid, self.sesion, self.config)
            guardar_features(pid, feats, version, self.sesion)
            procesados += 1

        self.sesion.flush()
        logger.info("Materializacion completada: {} partidos en version {}", procesados, version)

    def invalidar_cache(self, liga_id: int | str) -> None:
        """Elimina features cacheadas de una liga para forzar recalculo."""
        liga = str(liga_id)
        partido_ids = self.sesion.scalars(
            select(Partido.id).where(Partido.competicion_id == liga)
        ).all()
        if not partido_ids:
            logger.info("No hay partidos para invalidar en liga {}", liga)
            return

        filas = self.sesion.scalars(
            select(FeaturePartido).where(FeaturePartido.partido_id.in_(partido_ids))
        ).all()
        for fila in filas:
            self.sesion.delete(fila)

        self.sesion.flush()
        logger.info("Cache invalidada para liga {}: {} filas", liga, len(filas))
