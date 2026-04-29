"""
Esquema de base de datos del Sistema Probabilístico de Fútbol v3.0.

Define todos los modelos SQLAlchemy 2.0 (ORM declarativo) del sistema.
Compatible con SQLite (desarrollo local) y PostgreSQL 16 (producción).

Tablas implementadas:
 1. partidos              — Resultados históricos de partidos
 2. estadisticas_partido  — Estadísticas avanzadas por partido (1:1)
 3. esquemas_features     — Versiones del esquema de características
 4. features_partido      — Caché de features materializadas
 5. instantaneas_modelo   — Estado de modelos entrenados
 6. pesos_modelo          — Pesos BMA por liga × mercado
 7. predicciones          — Predicciones con metadata de riesgo
 8. evaluacion_diaria     — Métricas diarias para detección de deriva
 9. eventos_deriva        — Registro de alertas de deriva
10. ejecuciones_etl       — Auditoría del pipeline ETL
11. instantaneas_envivo   — Snapshots in-play para auditoría
12. usuarios              — Usuarios, roles y acceso al producto
13. suscripciones         — Planes freemium/pro y vigencia mensual

Uso desde línea de comandos:
    python -m motor.base_datos --crear           # Crea todas las tablas
    python -m motor.base_datos --crear --url URL # Crea con URL personalizada
    python -m motor.base_datos --info            # Muestra tablas existentes
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, timezone
from typing import Optional

import yaml
from loguru import logger
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    event,
    inspect,
)
from sqlalchemy import create_engine as _crear_motor_sa
from sqlalchemy.engine import Engine
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    Session,
    mapped_column,
    relationship,
    sessionmaker,
)


def _ahora_utc() -> datetime:
    """Retorna la fecha/hora actual en UTC (compatible con Python 3.12+)."""
    return datetime.now(timezone.utc)

# =============================================================================
# Base declarativa — todas las tablas heredan de esta clase
# =============================================================================


class Base(DeclarativeBase):
    """Base declarativa de SQLAlchemy 2.0 para todos los modelos del sistema."""


# =============================================================================
# Activar soporte de claves foráneas en SQLite (desactivado por defecto)
# =============================================================================


@event.listens_for(Engine, "connect")
def _activar_fk_sqlite(dbapi_conn, connection_record):
    """Activa PRAGMA foreign_keys=ON en cada conexión SQLite."""
    cursor = dbapi_conn.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
    except Exception:
        # No es SQLite — ignorar silenciosamente
        pass
    finally:
        cursor.close()


# =============================================================================
# TABLA 1: partidos
# =============================================================================


class Partido(Base):
    """
    Resultado histórico de un partido de fútbol.

    Cada fila representa un partido disputado con su resultado oficial.
    La combinación (competicion_id, fecha_utc, equipo_local_id, equipo_visitante_id)
    es única para evitar duplicados entre fuentes de datos.
    """

    __tablename__ = "partidos"

    __table_args__ = (
        # Restricción de unicidad: no se puede duplicar el mismo partido
        UniqueConstraint(
            "competicion_id",
            "fecha_utc",
            "equipo_local_id",
            "equipo_visitante_id",
            name="uq_partido_identificacion",
        ),
        # Restricción: los goles no pueden ser negativos
        CheckConstraint("goles_local >= 0", name="ck_goles_local_positivos"),
        CheckConstraint("goles_visitante >= 0", name="ck_goles_visitante_positivos"),
        # Índices compuestos para consultas frecuentes
        Index("ix_partidos_local_fecha", "equipo_local_id", "fecha_utc"),
        Index("ix_partidos_visitante_fecha", "equipo_visitante_id", "fecha_utc"),
        Index("ix_partidos_competicion_temporada", "competicion_id", "temporada"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    competicion_id: Mapped[str] = mapped_column(String(50), nullable=False)
    temporada: Mapped[str] = mapped_column(String(20), nullable=False)
    jornada: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    fecha_utc: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    equipo_local_id: Mapped[str] = mapped_column(String(100), nullable=False)
    equipo_visitante_id: Mapped[str] = mapped_column(String(100), nullable=False)
    goles_local: Mapped[int] = mapped_column(Integer, nullable=False)
    goles_visitante: Mapped[int] = mapped_column(Integer, nullable=False)

    # Campos de trazabilidad
    fuente: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    hash_origen: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_ahora_utc
    )
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_ahora_utc, onupdate=_ahora_utc
    )

    # Relaciones
    estadisticas: Mapped[Optional["EstadisticaPartido"]] = relationship(
        "EstadisticaPartido", back_populates="partido", uselist=False, cascade="all, delete-orphan"
    )
    features: Mapped[list["FeaturePartido"]] = relationship(
        "FeaturePartido", back_populates="partido", cascade="all, delete-orphan"
    )
    predicciones: Mapped[list["Prediccion"]] = relationship(
        "Prediccion", back_populates="partido", cascade="all, delete-orphan"
    )
    instantaneas_envivo: Mapped[list["InstantaneaEnVivo"]] = relationship(
        "InstantaneaEnVivo", back_populates="partido", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return (
            f"<Partido id={self.id} "
            f"{self.equipo_local_id} {self.goles_local}-{self.goles_visitante} "
            f"{self.equipo_visitante_id} [{self.competicion_id} {self.temporada}]>"
        )

    @property
    def resultado(self) -> str:
        """Retorna '1' (local), 'X' (empate) o '2' (visitante)."""
        if self.goles_local > self.goles_visitante:
            return "1"
        if self.goles_local < self.goles_visitante:
            return "2"
        return "X"


# =============================================================================
# TABLA 2: estadisticas_partido
# =============================================================================


class EstadisticaPartido(Base):
    """
    Estadísticas avanzadas de un partido (relación 1:1 con partidos).

    Almacena datos adicionales que no siempre están disponibles en todas
    las fuentes de datos (xG, corners, tarjetas, árbitro, condiciones).
    """

    __tablename__ = "estadisticas_partido"

    __table_args__ = (
        CheckConstraint("amarillas_local >= 0", name="ck_amarillas_local_positivas"),
        CheckConstraint("amarillas_visitante >= 0", name="ck_amarillas_visitante_positivas"),
        CheckConstraint("rojas_local >= 0", name="ck_rojas_local_positivas"),
        CheckConstraint("rojas_visitante >= 0", name="ck_rojas_visitante_positivas"),
        CheckConstraint("xg_local >= 0", name="ck_xg_local_positivo"),
        CheckConstraint("xg_visitante >= 0", name="ck_xg_visitante_positivo"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    partido_id: Mapped[int] = mapped_column(
        ForeignKey("partidos.id", ondelete="CASCADE"), unique=True, nullable=False
    )

    # Estadísticas de juego
    corners_local: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    corners_visitante: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    amarillas_local: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    amarillas_visitante: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    rojas_local: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    rojas_visitante: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    faltas_local: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    faltas_visitante: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Expected Goals
    xg_local: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    xg_visitante: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Contexto del partido
    arbitro: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    estadio: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    altitud_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    temperatura_c: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    lluvia_mm: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Relación
    partido: Mapped["Partido"] = relationship("Partido", back_populates="estadisticas")

    def __repr__(self) -> str:
        return (
            f"<EstadisticaPartido partido_id={self.partido_id} "
            f"xG={self.xg_local:.2f}-{self.xg_visitante:.2f} "
            f"árbitro='{self.arbitro}'>"
        )


# =============================================================================
# TABLA 3: esquemas_features
# =============================================================================


class EsquemaFeatures(Base):
    """
    Versiones del esquema de características del Feature Store.

    Cada versión representa un conjunto distinto de features calculadas.
    Solo un esquema puede estar activo a la vez.
    """

    __tablename__ = "esquemas_features"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    version: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_ahora_utc
    )
    descripcion: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    hash_formula: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Relación
    features_partido: Mapped[list["FeaturePartido"]] = relationship(
        "FeaturePartido", back_populates="esquema"
    )

    def __repr__(self) -> str:
        estado = "ACTIVO" if self.activo else "inactivo"
        return f"<EsquemaFeatures version='{self.version}' [{estado}]>"


# =============================================================================
# TABLA 4: features_partido
# =============================================================================


class FeaturePartido(Base):
    """
    Caché de features materializadas por partido y versión de esquema.

    Evita recálculo costoso de características en cada predicción.
    Las features se almacenan serializadas como JSON.
    """

    __tablename__ = "features_partido"

    __table_args__ = (
        UniqueConstraint(
            "partido_id", "version_esquema",
            name="uq_features_partido_version",
        ),
        Index("ix_features_partido_version", "version_esquema"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    partido_id: Mapped[int] = mapped_column(
        ForeignKey("partidos.id", ondelete="CASCADE"), nullable=False
    )
    version_esquema: Mapped[str] = mapped_column(
        ForeignKey("esquemas_features.version", ondelete="RESTRICT"),
        nullable=False,
    )
    features_json: Mapped[str] = mapped_column(Text, nullable=False)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_ahora_utc
    )

    # Relaciones
    partido: Mapped["Partido"] = relationship("Partido", back_populates="features")
    esquema: Mapped["EsquemaFeatures"] = relationship(
        "EsquemaFeatures", back_populates="features_partido"
    )

    def __repr__(self) -> str:
        return (
            f"<FeaturePartido partido_id={self.partido_id} "
            f"version='{self.version_esquema}'>"
        )


# =============================================================================
# TABLA 5: instantaneas_modelo
# =============================================================================


class InstantaneaModelo(Base):
    """
    Estado serializado de un modelo estadístico entrenado.

    Registra cada versión de modelo entrenado con sus parámetros
    y métricas de calidad del ajuste para trazabilidad completa.
    """

    __tablename__ = "instantaneas_modelo"

    __table_args__ = (
        Index("ix_instantaneas_modelo_nombre_liga", "nombre_modelo", "liga_id"),
        Index("ix_instantaneas_modelo_entrenado", "entrenado_en"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    nombre_modelo: Mapped[str] = mapped_column(String(50), nullable=False)
    version_modelo: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    liga_id: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    entrenado_en: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    # JSON con parámetros de ataque/defensa/rho/gamma por equipo
    parametros_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # JSON con métricas: log_lik, AIC, BIC, brier_validacion
    metricas_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Ruta al archivo de modelo serializado (pickle/netCDF)
    ruta_artefacto: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    def __repr__(self) -> str:
        return (
            f"<InstantaneaModelo '{self.nombre_modelo}' "
            f"liga='{self.liga_id}' v='{self.version_modelo}'>"
        )


# =============================================================================
# TABLA 6: pesos_modelo
# =============================================================================


class PesoModelo(Base):
    """
    Pesos del Bayesian Model Averaging (BMA) por liga × mercado.

    Se actualizan periódicamente (días_actualizacion) según el rendimiento
    reciente de cada modelo en el conjunto de validación.
    """

    __tablename__ = "pesos_modelo"

    __table_args__ = (
        Index(
            "ix_pesos_liga_mercado_fecha",
            "liga_id",
            "mercado",
            "actualizado_en",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    liga_id: Mapped[str] = mapped_column(String(50), nullable=False)
    mercado: Mapped[str] = mapped_column(String(30), nullable=False)
    # JSON: {'modelo_a': float, 'modelo_b': float} con pesos normalizados
    pesos_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    log_lik_validacion: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    actualizado_en: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    def __repr__(self) -> str:
        return (
            f"<PesoModelo liga='{self.liga_id}' mercado='{self.mercado}' "
            f"log_lik={self.log_lik_validacion}>"
        )


# =============================================================================
# TABLA 7: predicciones
# =============================================================================


class Prediccion(Base):
    """
    Predicción probabilística generada por el ensemble para un partido y mercado.

    Almacena las probabilidades de cada modelo individual y del ensemble,
    junto con metadatos de riesgo, calibración y Monte Carlo.
    """

    __tablename__ = "predicciones"

    __table_args__ = (
        CheckConstraint("p_dc BETWEEN 0 AND 1", name="ck_p_dc_rango"),
        CheckConstraint("p_bvp BETWEEN 0 AND 1", name="ck_p_bvp_rango"),
        CheckConstraint("p_b BETWEEN 0 AND 1", name="ck_p_b_rango"),
        CheckConstraint("p_ensamble BETWEEN 0 AND 1", name="ck_p_ensamble_rango"),
        CheckConstraint("p_calibrada BETWEEN 0 AND 1", name="ck_p_calibrada_rango"),
        CheckConstraint(
            "bandera IN ('VERDE', 'AMARILLO', 'ROJO')",
            name="ck_bandera_valores_validos",
        ),
        Index("ix_predicciones_partido_mercado", "partido_id", "mercado"),
        Index("ix_predicciones_creado_en", "creado_en"),
        Index("ix_predicciones_bandera", "bandera"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    partido_id: Mapped[int] = mapped_column(
        ForeignKey("partidos.id", ondelete="CASCADE"), nullable=False
    )
    version_modelo: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    version_esquema: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)

    # Identificación del mercado (ej: '1X2_local', 'btts', 'over25')
    mercado: Mapped[str] = mapped_column(String(30), nullable=False)

    # Probabilidades por modelo (DC=Dixon-Coles, BVP=Bivariate Poisson, B=Bayesiano)
    p_dc: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    p_bvp: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    p_b: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    p_ensamble: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    p_calibrada: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Metadatos de Monte Carlo
    error_mc_pp: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    N_MC: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Metadatos de riesgo
    riesgo_datos: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    riesgo_modelo: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    error_final: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    bandera: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)

    # Reproducibilidad
    semilla_aleatoria: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_ahora_utc
    )

    # Relación
    partido: Mapped["Partido"] = relationship("Partido", back_populates="predicciones")

    def __repr__(self) -> str:
        return (
            f"<Prediccion partido_id={self.partido_id} "
            f"mercado='{self.mercado}' p_calibrada={self.p_calibrada} "
            f"bandera='{self.bandera}'>"
        )


# =============================================================================
# TABLA 8: evaluacion_diaria
# =============================================================================


class EvaluacionDiaria(Base):
    """
    Métricas de rendimiento diarias del ensemble por liga.

    Se calculan al final de cada jornada con resultados conocidos.
    Alimentan el detector de deriva para identificar degradación del modelo.
    """

    __tablename__ = "evaluacion_diaria"

    __table_args__ = (
        UniqueConstraint("fecha", "liga_id", name="uq_evaluacion_fecha_liga"),
        Index("ix_evaluacion_fecha_liga", "fecha", "liga_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    fecha: Mapped[date] = mapped_column(Date, nullable=False)
    liga_id: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    # Métricas probabilísticas
    brier: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    log_loss: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    ece: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    nitidez: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    n_partidos: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    def __repr__(self) -> str:
        return (
            f"<EvaluacionDiaria fecha={self.fecha} liga='{self.liga_id}' "
            f"brier={self.brier:.4f} n={self.n_partidos}>"
        )


# =============================================================================
# TABLA 9: eventos_deriva
# =============================================================================


class EventoDeriva(Base):
    """
    Registro de alertas de deriva estadística detectadas por el sistema.

    Cada fila representa un evento de deriva con su nivel de severidad,
    la métrica afectada y la acción tomada (re-entrenamiento, alerta, etc.).
    """

    __tablename__ = "eventos_deriva"

    __table_args__ = (
        CheckConstraint(
            "nivel IN ('BAJO', 'MEDIO', 'ALTO')",
            name="ck_deriva_nivel_valido",
        ),
        Index("ix_deriva_nivel_fecha", "nivel", "detectado_en"),
        Index("ix_deriva_liga_fecha", "liga_id", "detectado_en"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    detectado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_ahora_utc
    )
    liga_id: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    metrica: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    nivel: Mapped[str] = mapped_column(String(10), nullable=False)
    valor: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    linea_base: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    accion_tomada: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    def __repr__(self) -> str:
        return (
            f"<EventoDeriva [{self.nivel}] liga='{self.liga_id}' "
            f"métrica='{self.metrica}' valor={self.valor}>"
        )


# =============================================================================
# TABLA 10: ejecuciones_etl
# =============================================================================


class EjecucionETL(Base):
    """
    Auditoría completa del pipeline ETL por archivo procesado.

    Registra cada archivo CSV procesado con su hash para evitar
    reprocesamiento y para auditoría de la procedencia de los datos.
    """

    __tablename__ = "ejecuciones_etl"

    __table_args__ = (
        CheckConstraint(
            "estado IN ('OK', 'ERROR', 'PARCIAL')",
            name="ck_etl_estado_valido",
        ),
        # Índice único sobre hash para evitar reprocesar el mismo archivo
        Index("ix_etl_hash_archivo", "hash_archivo", unique=True),
        Index("ix_etl_marca_tiempo", "marca_tiempo"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    marca_tiempo: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_ahora_utc
    )
    archivo: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    hash_archivo: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    filas_ok: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    filas_rechazadas: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # JSON con lista de motivos de rechazo y conteo por motivo
    motivos_rechazo: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    estado: Mapped[str] = mapped_column(String(20), nullable=False, default="OK")

    def __repr__(self) -> str:
        return (
            f"<EjecucionETL archivo='{self.archivo}' "
            f"estado='{self.estado}' ok={self.filas_ok} rechazadas={self.filas_rechazadas}>"
        )


# =============================================================================
# TABLA 11: instantaneas_envivo
# =============================================================================


class InstantaneaEnVivo(Base):
    """
    Snapshot de predicciones in-play capturado durante un partido en vivo.

    Permite auditar la evolución de las probabilidades minuto a minuto
    y reproducir exactamente qué vio el sistema en cada momento del juego.
    """

    __tablename__ = "instantaneas_envivo"

    __table_args__ = (
        CheckConstraint("minuto >= 0 AND minuto <= 120", name="ck_minuto_rango"),
        Index("ix_envivo_partido_minuto", "partido_id", "minuto"),
        Index("ix_envivo_marca_tiempo", "marca_tiempo_utc"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    partido_id: Mapped[int] = mapped_column(
        ForeignKey("partidos.id", ondelete="CASCADE"), nullable=False
    )
    marca_tiempo_utc: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_ahora_utc
    )
    minuto: Mapped[int] = mapped_column(Integer, nullable=False)
    operador_id: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    # JSON con el estado completo: marcador, expulsiones, condiciones
    estado_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # JSON con probabilidades recalculadas al minuto
    probabilidades_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # JSON con banderas de riesgo actualizadas
    banderas_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    N_MC: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    error_mc_pp: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Relación
    partido: Mapped["Partido"] = relationship(
        "Partido", back_populates="instantaneas_envivo"
    )

    def __repr__(self) -> str:
        return (
            f"<InstantaneaEnVivo partido_id={self.partido_id} "
            f"minuto={self.minuto} operador='{self.operador_id}'>"
        )


# =============================================================================
# TABLA 12: usuarios
# =============================================================================


class Usuario(Base):
    __tablename__ = "usuarios"

    __table_args__ = (
        CheckConstraint(
            "rol IN ('admin', 'pro', 'freemium')",
            name="ck_usuario_rol_valido",
        ),
        Index("ix_usuarios_email", "email", unique=True),
        Index("ix_usuarios_rol_activo", "rol", "activo"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    nombre: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    rol: Mapped[str] = mapped_column(String(20), nullable=False, default="freemium")
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_ahora_utc
    )
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_ahora_utc, onupdate=_ahora_utc
    )
    ultimo_login_en: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    suscripciones: Mapped[list["Suscripcion"]] = relationship(
        "Suscripcion", back_populates="usuario", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Usuario id={self.id} email='{self.email}' rol='{self.rol}'>"


# =============================================================================
# TABLA 13: suscripciones
# =============================================================================


class Suscripcion(Base):
    __tablename__ = "suscripciones"

    __table_args__ = (
        CheckConstraint(
            "plan IN ('freemium', 'pro')",
            name="ck_suscripcion_plan_valido",
        ),
        CheckConstraint(
            "estado IN ('activa', 'pendiente', 'cancelada', 'vencida')",
            name="ck_suscripcion_estado_valido",
        ),
        Index("ix_suscripciones_usuario_estado", "usuario_id", "estado"),
        Index("ix_suscripciones_fechas", "fecha_inicio", "fecha_fin"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    usuario_id: Mapped[int] = mapped_column(
        ForeignKey("usuarios.id", ondelete="CASCADE"), nullable=False
    )
    plan: Mapped[str] = mapped_column(String(20), nullable=False, default="freemium")
    estado: Mapped[str] = mapped_column(String(20), nullable=False, default="activa")
    proveedor: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    proveedor_ref: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    fecha_inicio: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_ahora_utc
    )
    fecha_fin: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_ahora_utc
    )
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_ahora_utc, onupdate=_ahora_utc
    )

    usuario: Mapped["Usuario"] = relationship("Usuario", back_populates="suscripciones")

    def __repr__(self) -> str:
        return (
            f"<Suscripcion usuario_id={self.usuario_id} "
            f"plan='{self.plan}' estado='{self.estado}'>"
        )


# =============================================================================
# Funciones utilitarias del módulo
# =============================================================================

# Nombres de todas las tablas del sistema (para documentación y auditoría)
TABLAS_DEL_SISTEMA = [
    "partidos",
    "estadisticas_partido",
    "esquemas_features",
    "features_partido",
    "instantaneas_modelo",
    "pesos_modelo",
    "predicciones",
    "evaluacion_diaria",
    "eventos_deriva",
    "ejecuciones_etl",
    "instantaneas_envivo",
    "usuarios",
    "suscripciones",
]


def obtener_motor(config: dict | None = None, url: str | None = None) -> Engine:
    """
    Crea y retorna un Engine de SQLAlchemy según la configuración.

    Si la URL apunta a SQLite, usa StaticPool para compartir la misma
    conexión en todos los threads (necesario para SQLite en memoria en tests).
    Para PostgreSQL usa los parámetros de pool configurados.

    Parámetros:
        config: Diccionario con sección 'base_datos' del config.yaml.
                Si es None, se carga desde config.yaml automáticamente.
        url: URL de conexión a usar directamente (sobreescribe config).

    Retorna:
        Engine de SQLAlchemy listo para usar.
    """
    if url is None:
        if config is None:
            config = _cargar_config_yaml()
        cfg_bd = config.get("base_datos", {})
        url = cfg_bd.get("url", "sqlite:///datos/base_datos.db")

    logger.debug(f"Conectando a base de datos: {_url_segura(url)}")

    # Configuración diferenciada por tipo de BD
    if url.startswith("sqlite"):
        kwargs: dict = {"echo": False}
        # SQLite en memoria: StaticPool para un único hilo de conexión
        if ":memory:" in url:
            from sqlalchemy.pool import StaticPool
            kwargs["connect_args"] = {"check_same_thread": False}
            kwargs["poolclass"] = StaticPool
        return _crear_motor_sa(url, **kwargs)

    # PostgreSQL: usar pool de conexiones configurado
    cfg_bd = config.get("base_datos", {}) if config else {}
    return _crear_motor_sa(
        url,
        pool_size=cfg_bd.get("pool_size", 10),
        max_overflow=cfg_bd.get("max_overflow", 5),
        pool_pre_ping=True,  # Verifica conexiones muertas antes de usarlas
        echo=False,
    )


def crear_todas_tablas(motor: Engine) -> None:
    """
    Crea todas las tablas del sistema si no existen (CREATE TABLE IF NOT EXISTS).

    Es seguro ejecutar múltiples veces; no destruye datos existentes.

    Parámetros:
        motor: Engine de SQLAlchemy obtenido con obtener_motor()
    """
    logger.info("Creando tablas del esquema del sistema...")
    Base.metadata.create_all(motor)

    # Verificar que todas las tablas se crearon correctamente
    inspector = inspect(motor)
    tablas_creadas = set(inspector.get_table_names())
    tablas_esperadas = set(TABLAS_DEL_SISTEMA)
    faltantes = tablas_esperadas - tablas_creadas

    if faltantes:
        raise RuntimeError(
            f"Tablas no creadas correctamente: {sorted(faltantes)}"
        )

    logger.success(
        f"Esquema listo: {len(tablas_creadas)} tablas disponibles — "
        f"{sorted(tablas_creadas)}"
    )


def obtener_sesion(motor: Engine) -> sessionmaker[Session]:
    """
    Retorna una SessionFactory enlazada al motor dado.

    Uso típico:
        FabricaSesion = obtener_sesion(motor)
        with FabricaSesion() as sesion:
            ...

    Parámetros:
        motor: Engine de SQLAlchemy obtenido con obtener_motor()

    Retorna:
        sessionmaker configurado (no una sesión activa, sino la fábrica).
    """
    return sessionmaker(bind=motor, expire_on_commit=False)


def listar_tablas(motor: Engine) -> list[str]:
    """
    Retorna la lista de tablas existentes en la base de datos.

    Parámetros:
        motor: Engine de SQLAlchemy

    Retorna:
        Lista con nombres de tablas presentes en la BD.
    """
    inspector = inspect(motor)
    return sorted(inspector.get_table_names())


# =============================================================================
# Funciones internas de ayuda
# =============================================================================


def _cargar_config_yaml() -> dict:
    """Carga config.yaml desde la raíz del proyecto."""
    from pathlib import Path

    # Buscar config.yaml subiendo desde este archivo
    raiz = Path(__file__).parent.parent
    ruta = raiz / "config.yaml"
    if not ruta.exists():
        raise FileNotFoundError(f"No se encontró config.yaml en {raiz}")
    with open(ruta, encoding="utf-8") as f:
        return yaml.safe_load(f)


def _url_segura(url: str) -> str:
    """Enmascara la contraseña de la URL de conexión para logs."""
    if "@" in url and "://" in url:
        partes = url.split("://", 1)
        credenciales_host = partes[1].split("@", 1)
        usuario_pass = credenciales_host[0].split(":", 1)
        if len(usuario_pass) == 2:
            return f"{partes[0]}://{usuario_pass[0]}:****@{credenciales_host[1]}"
    return url


# =============================================================================
# Clase de conveniencia BaseDatos (mantiene compatibilidad con otros módulos)
# =============================================================================


class BaseDatos:
    """
    Fachada de conveniencia para gestionar la conexión a la base de datos.

    Encapsula el Engine y la SessionFactory para usarlos desde otros módulos
    sin exponer directamente la API de SQLAlchemy.
    """

    def __init__(self, config: dict):
        """
        Inicializa la conexión a la base de datos con la configuración dada.

        Parámetros:
            config: Diccionario de configuración del sistema (o su sección 'base_datos').
                    Acepta tanto el config completo como solo la sección base_datos.
        """
        # Aceptar tanto el config completo como solo la sección base_datos
        cfg = config if "base_datos" in config else {"base_datos": config}
        self._motor = obtener_motor(cfg)
        self._fabrica_sesion = obtener_sesion(self._motor)
        logger.debug("BaseDatos inicializada correctamente.")

    @property
    def motor(self) -> Engine:
        """Engine de SQLAlchemy subyacente."""
        return self._motor

    def crear_tablas(self) -> None:
        """Crea todas las tablas del esquema si no existen."""
        crear_todas_tablas(self._motor)

    def obtener_sesion(self) -> Session:
        """
        Retorna una sesión de base de datos activa.

        La sesión debe cerrarse explícitamente o usarse como contexto:
            with bd.obtener_sesion() as sesion: ...

        Retorna:
            Sesión SQLAlchemy activa.
        """
        return self._fabrica_sesion()

    def listar_tablas(self) -> list[str]:
        """Retorna la lista de tablas existentes en la base de datos."""
        return listar_tablas(self._motor)

    def __repr__(self) -> str:
        url = _url_segura(str(self._motor.url))
        return f"<BaseDatos url='{url}' tablas={len(self.listar_tablas())}>"


# =============================================================================
# Punto de entrada de línea de comandos: python -m motor.base_datos --crear
# =============================================================================


def _main():
    """Ejecutable de línea de comandos para gestionar el esquema de base de datos."""
    parser = argparse.ArgumentParser(
        description="Gestión del esquema de base de datos — Sistema Fútbol v3.0",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Ejemplos:\n"
            "  python -m motor.base_datos --crear\n"
            "  python -m motor.base_datos --crear --url sqlite:///mi_bd.db\n"
            "  python -m motor.base_datos --info\n"
        ),
    )
    parser.add_argument(
        "--crear",
        action="store_true",
        help="Crear todas las tablas del esquema (seguro si ya existen)",
    )
    parser.add_argument(
        "--info",
        action="store_true",
        help="Mostrar tablas existentes en la base de datos",
    )
    parser.add_argument(
        "--url",
        type=str,
        default=None,
        help="URL de conexión (sobreescribe config.yaml)",
    )
    args = parser.parse_args()

    if not args.crear and not args.info:
        parser.print_help()
        sys.exit(0)

    try:
        config = _cargar_config_yaml()
        motor = obtener_motor(config, url=args.url)

        if args.crear:
            logger.info("Iniciando creación del esquema de base de datos...")
            crear_todas_tablas(motor)
            tablas = listar_tablas(motor)
            print(f"\n[OK] Esquema creado exitosamente. {len(tablas)} tablas disponibles:")
            for tabla in tablas:
                print(f"  - {tabla}")

        if args.info:
            tablas = listar_tablas(motor)
            if tablas:
                print(f"\nTablas en la base de datos ({len(tablas)}):")
                for tabla in tablas:
                    print(f"  - {tabla}")
            else:
                print("\nLa base de datos esta vacia (sin tablas).")
                print("Ejecuta --crear para inicializar el esquema.")

    except FileNotFoundError as e:
        logger.error(f"Error de configuración: {e}")
        sys.exit(1)
    except Exception as e:
        logger.exception(f"Error inesperado: {e}")
        sys.exit(1)


if __name__ == "__main__":
    _main()
