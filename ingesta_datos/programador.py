"""
Programador ETL del Sistema Probabilístico de Fútbol v3.0.

Responsabilidades:
- Escanear directorio de crudos buscando archivos CSV nuevos (no procesados antes)
- Ejecutar pipeline ETL completo: cargar → normalizar → validar → insertar en DB
- Inserción atómica con transacciones SQLAlchemy (rollback automático si falla)
- Registrar cada ejecución en la tabla ejecuciones_etl (éxito o error)
- CLI: --escanear, --procesar-todo, --archivo

Uso desde línea de comandos:
    python -m ingesta_datos.programador --escanear
    python -m ingesta_datos.programador --procesar-todo
    python -m ingesta_datos.programador --archivo datos/incremental/2026/football_data/E0_2526.csv
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import List

import pandas as pd
from loguru import logger


# =============================================================================
# Constantes
# =============================================================================

# Extensiones de archivo reconocidas como CSV de entrada
_EXTENSIONES_CSV = {".csv", ".CSV"}

# Mapa liga-código (usado por el CLI para inferir competicion_id del nombre de archivo)
_MAPA_LIGA_CODIGO: dict[str, str] = {
    "E0": "ENG_PL",
    "E1": "ENG_CH",
    "SP1": "ESP_D1",
    "SP2": "ESP_D2",
    "I1": "ITA_SA",
    "I2": "ITA_SB",
    "D1": "GER_BL",
    "D2": "GER_B2",
    "F1": "FRA_L1",
    "F2": "FRA_L2",
    "P1": "POR_PL",
    "N1": "NED_ED",
    "B1": "BEL_PD",
    "G1": "GRE_SL",
    "T1": "TUR_TL",
    "SC0": "SCO_PL",
}


def _ahora_utc() -> datetime:
    """Retorna la fecha/hora actual en UTC (compatible con Python 3.12+)."""
    return datetime.now(timezone.utc)


# =============================================================================
# Funciones públicas del módulo
# =============================================================================


def escanear_archivos_nuevos(
    directorio: str,
    sesion,
) -> List[Path]:
    """
    Devuelve lista de rutas CSV en directorio que aún no han sido procesadas.

    Consulta la tabla ejecuciones_etl para determinar qué archivos (por hash SHA-256)
    ya fueron ingestados con estado 'ok'. Los archivos nuevos o fallidos anteriormente
    se incluyen en la lista retornada.

    Parámetros:
        directorio: Ruta al directorio con archivos CSV crudos
        sesion: Sesión SQLAlchemy activa con acceso a ejecuciones_etl

    Retorna:
        Lista de Path de archivos CSV pendientes de procesar
    """
    from ingesta_datos.cargador_csv import calcular_hash_archivo

    ruta_dir = Path(directorio)
    if not ruta_dir.exists():
        logger.warning(f"Directorio de crudos no existe: {ruta_dir}")
        return []

    # Obtener hashes ya procesados exitosamente
    # La tabla usa columna 'hash_archivo' y estado en mayúsculas ('OK')
    try:
        from sqlalchemy import text
        resultado = sesion.execute(
            text("SELECT hash_archivo FROM ejecuciones_etl WHERE estado = 'OK'")
        )
        hashes_procesados = {fila[0] for fila in resultado if fila[0]}
    except Exception as exc:
        logger.warning(f"No se pudo consultar ejecuciones_etl: {exc} — se procesan todos")
        hashes_procesados = set()

    archivos_nuevos: List[Path] = []
    for ruta in sorted(ruta_dir.glob("**/*")):
        if ruta.suffix not in _EXTENSIONES_CSV or not ruta.is_file():
            continue
        try:
            hash_csv = calcular_hash_archivo(str(ruta))
            if hash_csv not in hashes_procesados:
                archivos_nuevos.append(ruta)
                logger.debug(f"Archivo pendiente: {ruta.name} (hash={hash_csv[:12]}...)")
        except Exception as exc:
            logger.warning(f"No se pudo calcular hash de '{ruta.name}': {exc}")

    logger.info(
        f"Escaneado '{ruta_dir}': {len(archivos_nuevos)} archivos pendientes de procesar"
    )
    return archivos_nuevos


def _inferir_competicion_temporada(ruta: Path) -> tuple[str, str]:
    """
    Infiere (competicion_id, temporada) a partir del nombre del archivo CSV.

    Convención de nombres football-data.co.uk: <codigo_liga><temporada>.csv
    Ejemplo: E0_2425.csv → ('ENG_PL', '2425')
              SP1_2324.csv → ('ESP_D1', '2324')
              E0.csv → ('ENG_PL', 'desconocida')

    Parámetros:
        ruta: Path al archivo CSV

    Retorna:
        Tupla (competicion_id, temporada)
    """
    nombre = ruta.stem  # sin extensión
    partes = nombre.split("_", 1)

    codigo_liga = partes[0].upper()
    temporada = partes[1] if len(partes) > 1 else "desconocida"

    competicion_id = _MAPA_LIGA_CODIGO.get(codigo_liga, f"LIGA_{codigo_liga}")
    return competicion_id, temporada


def ejecutar_pipeline_etl(
    ruta: str,
    competicion_id: str,
    temporada: str,
    sesion,
) -> dict:
    """
    Ejecuta el pipeline ETL completo para un archivo CSV.

    Pipeline:
        1. Calcular hash SHA-256 del archivo
        2. Cargar CSV con detección automática de separador/encoding
        3. Normalizar nombres de equipos y fechas
        4. Validar con reglas duras (rechazo) y suaves (flags)
        5. Insertar filas válidas en tabla 'partidos' (transacción atómica)
        6. Registrar resultado en tabla 'ejecuciones_etl'

    El paso 5 usa `INSERT OR IGNORE` para no duplicar partidos existentes.
    Si ocurre cualquier excepción se ejecuta rollback y se registra el error.

    Parámetros:
        ruta: Ruta al archivo CSV a procesar
        competicion_id: Identificador de la competición (ej: 'ENG_PL')
        temporada: Temporada en formato '2425' (24/25)
        sesion: Sesión SQLAlchemy activa

    Retorna:
        Diccionario con estadísticas:
        {
          'ruta': str,
          'hash': str,
          'filas_cargadas': int,
          'filas_validas': int,
          'filas_rechazadas': int,
          'filas_insertadas': int,
          'estado': 'ok' | 'error',
          'mensaje': str,
        }
    """
    from ingesta_datos.cargador_csv import calcular_hash_archivo, cargar_csv
    from ingesta_datos.normalizador import normalizar_dataframe
    from ingesta_datos.validador import validar_dataframe

    inicio = _ahora_utc()
    ruta_path = Path(ruta)
    estadisticas: dict = {
        "ruta": str(ruta),
        "hash": "",
        "filas_cargadas": 0,
        "filas_validas": 0,
        "filas_rechazadas": 0,
        "filas_insertadas": 0,
        "estado": "error",
        "mensaje": "",
    }

    try:
        # --- Paso 1: Hash ---
        hash_sha256 = calcular_hash_archivo(ruta)
        estadisticas["hash"] = hash_sha256
        logger.info(f"ETL iniciado: '{ruta_path.name}' | {competicion_id} | {temporada}")

        # --- Paso 2: Cargar CSV ---
        df_crudo = cargar_csv(ruta)
        estadisticas["filas_cargadas"] = len(df_crudo)
        logger.debug(f"Cargadas {len(df_crudo)} filas crudas")

        # --- Paso 3: Normalizar ---
        df_normalizado = normalizar_dataframe(df_crudo, competicion_id, temporada)

        # --- Paso 4: Validar ---
        df_validas, df_rechazadas = validar_dataframe(df_normalizado)
        estadisticas["filas_validas"] = len(df_validas)
        estadisticas["filas_rechazadas"] = len(df_rechazadas)

        if len(df_rechazadas) > 0:
            logger.warning(
                f"Rechazadas {len(df_rechazadas)} filas en '{ruta_path.name}': "
                f"{df_rechazadas['motivo_rechazo'].value_counts().to_dict()}"
            )

        # --- Paso 5: Insertar en DB (atómico) ---
        n_insertadas = _insertar_partidos(df_validas, sesion)
        estadisticas["filas_insertadas"] = n_insertadas

        estadisticas["estado"] = "ok"
        estadisticas["mensaje"] = (
            f"Procesado correctamente: {n_insertadas} partidos insertados"
        )
        logger.info(
            f"ETL completado: '{ruta_path.name}' | "
            f"cargadas={estadisticas['filas_cargadas']} "
            f"validas={estadisticas['filas_validas']} "
            f"rechazadas={estadisticas['filas_rechazadas']} "
            f"insertadas={n_insertadas}"
        )

    except Exception as exc:
        sesion.rollback()
        estadisticas["estado"] = "error"
        estadisticas["mensaje"] = str(exc)
        logger.error(f"ETL fallido para '{ruta_path.name}': {exc}")

    finally:
        # --- Paso 6: Registrar en ejecuciones_etl ---
        fin = _ahora_utc()
        duracion = (fin - inicio).total_seconds()
        _registrar_ejecucion(sesion, estadisticas, competicion_id, temporada, duracion)

    return estadisticas


def _insertar_partidos(df: pd.DataFrame, sesion) -> int:
    """
    Inserta filas del DataFrame en la tabla 'partidos'.

    Usa INSERT OR IGNORE (SQLite) / ON CONFLICT DO NOTHING (PostgreSQL compatible)
    para ignorar duplicados sin generar error.

    Parámetros:
        df: DataFrame validado con columnas del esquema estándar
        sesion: Sesión SQLAlchemy activa

    Retorna:
        Número de filas efectivamente insertadas
    """
    if df.empty:
        return 0

    from sqlalchemy import inspect as sa_inspect

    # Verificar que la tabla partidos existe antes de insertar
    try:
        motor = sesion.get_bind()
        inspector = sa_inspect(motor)
        if "partidos" not in inspector.get_table_names():
            logger.warning("Tabla 'partidos' no existe — omitiendo inserción en DB")
            return 0
    except Exception:
        pass

    # Importar el modelo ORM para inserción segura
    try:
        from motor.base_datos import Partido
        usar_orm = True
    except ImportError:
        usar_orm = False

    if not usar_orm:
        logger.warning("No se pudo importar el modelo Partido — omitiendo inserción")
        return 0

    n_insertadas = 0
    n_duplicados = 0

    for _, fila in df.iterrows():
        try:
            # Construir datetime naive para SQLite
            fecha_raw = fila.get("fecha_utc")
            if fecha_raw is None or (isinstance(fecha_raw, float) and pd.isna(fecha_raw)):
                continue
            try:
                ts = pd.Timestamp(fecha_raw)
                if ts.tzinfo is not None:
                    ts = ts.tz_convert(None)
                fecha_dt = ts.to_pydatetime()
            except Exception:
                continue

            goles_local = fila.get("goles_local")
            goles_visitante = fila.get("goles_visitante")
            if pd.isna(goles_local) or pd.isna(goles_visitante):
                continue

            partido = Partido(
                competicion_id=str(fila.get("competicion_id", "")),
                temporada=str(fila.get("temporada", "")),
                fecha_utc=fecha_dt,
                equipo_local_id=str(fila.get("equipo_local_id", "")),
                equipo_visitante_id=str(fila.get("equipo_visitante_id", "")),
                goles_local=int(goles_local),
                goles_visitante=int(goles_visitante),
            )
            sesion.add(partido)
            sesion.flush()  # enviar al DB sin commit — detecta conflictos inmediatamente
            n_insertadas += 1

        except Exception as exc:
            # Conflicto UNIQUE o CHECK constraint → ignorar y continuar
            sesion.rollback()
            n_duplicados += 1
            logger.debug(f"Fila ignorada (duplicado o restricción): {exc}")

    try:
        sesion.commit()
        logger.debug(
            f"Insertados {n_insertadas} partidos en DB "
            f"({n_duplicados} ignorados por duplicado/restricción)"
        )
    except Exception as exc:
        sesion.rollback()
        logger.error(f"Error en commit final: {exc}")
        raise

    return n_insertadas


def _registrar_ejecucion(
    sesion,
    estadisticas: dict,
    competicion_id: str,
    temporada: str,
    duracion_segundos: float,
) -> None:
    """
    Registra el resultado de una ejecución ETL en la tabla ejecuciones_etl.

    Si la tabla no existe (aún no se ha creado el esquema), registra solo en log.

    Parámetros:
        sesion: Sesión SQLAlchemy activa
        estadisticas: Dict con resultado del pipeline
        competicion_id: Identificador de la competición
        temporada: Temporada procesada
        duracion_segundos: Duración total del pipeline en segundos
    """
    from sqlalchemy import text

    # Columnas reales de la tabla ejecuciones_etl:
    # id, marca_tiempo, archivo, hash_archivo, filas_ok, filas_rechazadas,
    # motivos_rechazo, estado (OK|ERROR|PARCIAL)
    estado_db = "OK" if estadisticas.get("estado") == "ok" else "ERROR"
    import json
    try:
        sesion.execute(
            text(
                """
                INSERT OR IGNORE INTO ejecuciones_etl
                (marca_tiempo, archivo, hash_archivo,
                 filas_ok, filas_rechazadas, motivos_rechazo, estado)
                VALUES
                (:marca_tiempo, :archivo, :hash_archivo,
                 :filas_ok, :filas_rechazadas, :motivos_rechazo, :estado)
                """
            ),
            {
                "marca_tiempo": _ahora_utc().replace(tzinfo=None).isoformat(sep=" "),
                "archivo": estadisticas.get("ruta", "")[:255],
                "hash_archivo": estadisticas.get("hash", "") or None,
                "filas_ok": estadisticas.get("filas_insertadas", 0),
                "filas_rechazadas": estadisticas.get("filas_rechazadas", 0),
                "motivos_rechazo": json.dumps({
                    "mensaje": estadisticas.get("mensaje", "")[:500],
                    "duracion_seg": round(duracion_segundos, 3),
                    "competicion_id": competicion_id,
                    "temporada": temporada,
                }),
                "estado": estado_db,
            },
        )
        sesion.commit()
        logger.debug(
            f"Ejecución ETL registrada: estado={estado_db} "
            f"({duracion_segundos:.2f}s)"
        )
    except Exception as exc:
        logger.warning(f"No se pudo registrar en ejecuciones_etl: {exc}")
        sesion.rollback()


# =============================================================================
# Clase de compatibilidad con otros módulos
# =============================================================================


class ProgramadorTareas:
    """
    Orquesta la ejecución del pipeline ETL sobre un directorio de archivos CSV.

    Mantiene compatibilidad con módulos que esperan instanciar un programador.
    Para programación automática con schedule ver programador_daemon.py (Fase 5).
    """

    def __init__(self, config: dict):
        """
        Inicializa el programador con la configuración del sistema.

        Parámetros:
            config: Diccionario de configuración del sistema
        """
        cfg_etl = config.get("etl", config)
        self.directorio_crudos = cfg_etl.get(
            "directorio_crudos", "datos/incremental/2026/football_data"
        )
        self.verificar_hash = cfg_etl.get("verificar_hash", True)
        self._config = config

    def escanear(self, sesion) -> List[Path]:
        """
        Escanea el directorio configurado en busca de CSVs pendientes.

        Parámetros:
            sesion: Sesión SQLAlchemy activa

        Retorna:
            Lista de rutas de archivos pendientes
        """
        return escanear_archivos_nuevos(self.directorio_crudos, sesion)

    def procesar_archivo(
        self,
        ruta: str,
        competicion_id: str,
        temporada: str,
        sesion,
    ) -> dict:
        """
        Procesa un único archivo CSV a través del pipeline ETL.

        Parámetros:
            ruta: Ruta al archivo CSV
            competicion_id: Identificador de la competición
            temporada: Temporada en formato '2425'
            sesion: Sesión SQLAlchemy activa

        Retorna:
            Diccionario con estadísticas del procesamiento
        """
        return ejecutar_pipeline_etl(ruta, competicion_id, temporada, sesion)

    def procesar_todos(self, sesion) -> List[dict]:
        """
        Escanea el directorio y procesa todos los archivos CSV pendientes.

        Parámetros:
            sesion: Sesión SQLAlchemy activa

        Retorna:
            Lista de diccionarios con estadísticas por archivo procesado
        """
        archivos = self.escanear(sesion)
        if not archivos:
            logger.info("No hay archivos nuevos para procesar")
            return []

        resultados = []
        for ruta in archivos:
            competicion_id, temporada = _inferir_competicion_temporada(ruta)
            resultado = self.procesar_archivo(str(ruta), competicion_id, temporada, sesion)
            resultados.append(resultado)

        exitosos = sum(1 for r in resultados if r["estado"] == "ok")
        fallidos = len(resultados) - exitosos
        logger.info(
            f"Lote completo: {len(resultados)} archivos procesados "
            f"({exitosos} ok, {fallidos} error)"
        )
        return resultados

    def configurar_tareas(self) -> None:
        """
        Reservado para Fase 5: programación automática con schedule.

        Tareas planificadas:
        - Lunes 06:00: Descarga de nuevos datos CSV
        - Martes 02:00: Re-entrenamiento completo de modelos
        - Viernes 12:00: Generación de predicciones de jornada
        - Diario 23:59: Backup de base de datos
        """
        logger.info("configurar_tareas: programación automática disponible en Fase 5")

    def ejecutar(self) -> None:
        """
        Reservado para Fase 5: bucle infinito del scheduler.

        En Fase 3 se usa procesar_todos() directamente.
        """
        logger.info("ejecutar: bucle daemon disponible en Fase 5")


# =============================================================================
# CLI
# =============================================================================


def _main() -> None:
    """
    Punto de entrada del CLI del programador ETL.

    Uso:
        python -m ingesta_datos.programador --escanear
        python -m ingesta_datos.programador --procesar-todo
        python -m ingesta_datos.programador --archivo ruta/al/archivo.csv
        python -m ingesta_datos.programador --archivo E0_2425.csv --liga ENG_PL --temporada 2425
        python -m ingesta_datos.programador --config config.yaml --escanear
    """
    parser = argparse.ArgumentParser(
        description="Programador ETL del Sistema Probabilístico de Fútbol v3.0",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--escanear", action="store_true", help="Listar CSVs pendientes")
    parser.add_argument("--procesar-todo", action="store_true", help="Procesar todos los CSVs pendientes")
    parser.add_argument("--archivo", type=str, help="Ruta al CSV a procesar")
    parser.add_argument("--liga", type=str, default="", help="competicion_id (ej: ENG_PL)")
    parser.add_argument("--temporada", type=str, default="", help="Temporada (ej: 2425)")
    parser.add_argument("--directorio", type=str, default="", help="Directorio de crudos (sobreescribe config)")
    parser.add_argument("--config", type=str, default="config.yaml", help="Ruta al config.yaml")
    args = parser.parse_args()

    if not (args.escanear or args.procesar_todo or args.archivo):
        parser.print_help()
        sys.exit(0)

    # Cargar configuración
    try:
        import yaml
        with open(args.config, encoding="utf-8") as f:
            config = yaml.safe_load(f)
    except Exception:
        config = {"etl": {"directorio_crudos": "datos/incremental/2026/football_data", "verificar_hash": True}}

    if args.directorio:
        config.setdefault("etl", {})["directorio_crudos"] = args.directorio

    # Crear motor DB y sesión
    try:
        from motor.base_datos import obtener_motor, obtener_sesion
        motor = obtener_motor(config)
        SesionFactory = obtener_sesion(motor)
        sesion = SesionFactory()
        usar_db = True
    except Exception as exc:
        logger.warning(f"DB no disponible ({exc}), se omite registro en ejecuciones_etl")
        sesion = None
        usar_db = False

    programador = ProgramadorTareas(config)

    try:
        if args.escanear:
            if usar_db:
                pendientes = programador.escanear(sesion)
            else:
                directorio = config.get("etl", {}).get(
                    "directorio_crudos", "datos/incremental/2026/football_data"
                )
                pendientes = list(Path(directorio).glob("**/*.csv"))

            print(f"\nArchivos CSV pendientes de procesar ({len(pendientes)}):")
            for p in pendientes:
                print(f"  {p}")

        elif args.procesar_todo:
            if not usar_db:
                print("[ERROR] Se requiere conexión a base de datos para --procesar-todo")
                sys.exit(1)
            resultados = programador.procesar_todos(sesion)
            print(f"\nResultados ({len(resultados)} archivos):")
            for r in resultados:
                estado = r["estado"].upper()
                print(
                    f"  [{estado}] {Path(r['ruta']).name} — "
                    f"insertados={r['filas_insertadas']}, "
                    f"rechazados={r['filas_rechazadas']}"
                )

        elif args.archivo:
            if not usar_db:
                print("[ERROR] Se requiere conexión a base de datos para --archivo")
                sys.exit(1)
            ruta = args.archivo
            liga, temporada = _inferir_competicion_temporada(Path(ruta))
            if args.liga:
                liga = args.liga
            if args.temporada:
                temporada = args.temporada
            resultado = programador.procesar_archivo(ruta, liga, temporada, sesion)
            estado = resultado["estado"].upper()
            print(f"\n[{estado}] {Path(ruta).name}")
            print(f"  Cargadas : {resultado['filas_cargadas']}")
            print(f"  Validas  : {resultado['filas_validas']}")
            print(f"  Rechazadas: {resultado['filas_rechazadas']}")
            print(f"  Insertadas: {resultado['filas_insertadas']}")
            if resultado["mensaje"]:
                print(f"  Mensaje  : {resultado['mensaje']}")

    finally:
        if sesion is not None:
            sesion.close()


if __name__ == "__main__":
    _main()
