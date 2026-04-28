"""
Tests del pipeline ETL del Sistema Probabilístico de Fútbol v3.0.

Verifica:
- Carga correcta de archivos CSV con formato football-data.co.uk
- Normalización de nombres de equipos (aliases) y fechas
- Validación con reglas duras: goles negativos, mismo equipo, duplicados, fecha nula
- Detección de duplicados por clave única del partido
- Hash SHA-256 consistente para el mismo archivo
- Pipeline ETL completo (cargar → normalizar → validar)
- Inferencia de competicion_id y temporada desde nombre de archivo
- Ligas disponibles en scraper
"""

import pytest
import pandas as pd
import numpy as np
from datetime import datetime


# =============================================================================
# Tests: CargadorCSV
# =============================================================================


class TestCargadorCSV:
    """Tests para el módulo cargador_csv."""

    def test_importar_modulo(self):
        """Verifica que el módulo es importable sin errores."""
        from ingesta_datos import cargador_csv
        assert cargador_csv is not None

    def test_clase_existe(self):
        """Verifica que la clase CargadorCSV está definida."""
        from ingesta_datos.cargador_csv import CargadorCSV
        assert CargadorCSV is not None

    def test_cargar_csv_columnas_minimas(self, csv_ejemplo):
        """Verifica que cargar_csv produce el esquema estándar con columnas mínimas."""
        from ingesta_datos.cargador_csv import cargar_csv

        df = cargar_csv(str(csv_ejemplo))

        assert "fecha_utc" in df.columns
        assert "equipo_local_id" in df.columns
        assert "equipo_visitante_id" in df.columns
        assert "goles_local" in df.columns
        assert "goles_visitante" in df.columns

    def test_cargar_csv_numero_filas(self, csv_ejemplo):
        """Verifica que se cargan todas las filas del CSV válido."""
        from ingesta_datos.cargador_csv import cargar_csv

        df = cargar_csv(str(csv_ejemplo))
        # csv_ejemplo tiene 10 filas de datos
        assert len(df) == 10

    def test_cargar_csv_goles_numericos(self, csv_ejemplo):
        """Verifica que goles_local y goles_visitante son numéricos."""
        from ingesta_datos.cargador_csv import cargar_csv

        df = cargar_csv(str(csv_ejemplo))

        assert pd.api.types.is_numeric_dtype(df["goles_local"])
        assert pd.api.types.is_numeric_dtype(df["goles_visitante"])

    def test_cargar_csv_detecta_separador_coma(self, tmp_path):
        """Verifica auto-detección de separador coma."""
        from ingesta_datos.cargador_csv import cargar_csv

        contenido = (
            "Date,HomeTeam,AwayTeam,FTHG,FTAG\n"
            "12/08/2023,Arsenal,Chelsea,2,1\n"
        )
        ruta = tmp_path / "test_coma.csv"
        ruta.write_text(contenido, encoding="utf-8")

        df = cargar_csv(str(ruta))
        assert len(df) == 1
        assert df.iloc[0]["goles_local"] == 2

    def test_cargar_csv_detecta_separador_punto_coma(self, tmp_path):
        """Verifica auto-detección de separador punto y coma."""
        from ingesta_datos.cargador_csv import cargar_csv

        contenido = (
            "Date;HomeTeam;AwayTeam;FTHG;FTAG\n"
            "12/08/2023;Arsenal;Chelsea;3;0\n"
        )
        ruta = tmp_path / "test_semicolon.csv"
        ruta.write_text(contenido, encoding="utf-8")

        df = cargar_csv(str(ruta))
        assert len(df) == 1
        assert df.iloc[0]["goles_local"] == 3

    def test_cargar_csv_no_existe_lanza_error(self):
        """Verifica que FileNotFoundError se lanza para rutas inexistentes."""
        from ingesta_datos.cargador_csv import cargar_csv

        with pytest.raises(FileNotFoundError):
            cargar_csv("/ruta/que/no/existe/archivo.csv")

    def test_cargar_csv_invalido_lanza_error(self, tmp_path):
        """Verifica que ValueError se lanza si faltan columnas mínimas."""
        from ingesta_datos.cargador_csv import cargar_csv

        contenido = "Columna1,Columna2\nvalor1,valor2\n"
        ruta = tmp_path / "sin_columnas.csv"
        ruta.write_text(contenido, encoding="utf-8")

        with pytest.raises(ValueError):
            cargar_csv(str(ruta))

    def test_hash_archivo_consistente(self, csv_ejemplo):
        """Verifica que el hash SHA-256 es determinista para el mismo archivo."""
        from ingesta_datos.cargador_csv import calcular_hash_archivo

        hash1 = calcular_hash_archivo(str(csv_ejemplo))
        hash2 = calcular_hash_archivo(str(csv_ejemplo))

        assert hash1 == hash2
        assert len(hash1) == 64  # SHA-256 = 64 caracteres hex

    def test_hash_archivo_diferente_para_archivos_distintos(self, csv_ejemplo, csv_invalido):
        """Verifica que archivos distintos producen hashes distintos."""
        from ingesta_datos.cargador_csv import calcular_hash_archivo

        hash_valido = calcular_hash_archivo(str(csv_ejemplo))
        hash_invalido = calcular_hash_archivo(str(csv_invalido))

        assert hash_valido != hash_invalido

    def test_cargar_csv_con_hash_retorna_tupla(self, csv_ejemplo):
        """Verifica que cargar_csv_con_hash retorna (DataFrame, str)."""
        from ingesta_datos.cargador_csv import cargar_csv_con_hash

        df, hash_sha256 = cargar_csv_con_hash(str(csv_ejemplo))

        assert isinstance(df, pd.DataFrame)
        assert isinstance(hash_sha256, str)
        assert len(hash_sha256) == 64

    def test_cargador_clase_instanciable(self, config_test):
        """Verifica que CargadorCSV es instanciable con config de prueba."""
        from ingesta_datos.cargador_csv import CargadorCSV

        cargador = CargadorCSV(config_test)
        assert cargador is not None

    def test_cargador_cargar_archivo(self, config_test, csv_ejemplo):
        """Verifica que CargadorCSV.cargar_archivo funciona correctamente."""
        from ingesta_datos.cargador_csv import CargadorCSV

        cargador = CargadorCSV(config_test)
        df = cargador.cargar_archivo(str(csv_ejemplo))

        assert isinstance(df, pd.DataFrame)
        assert len(df) > 0

    def test_elimina_filas_completamente_vacias(self, tmp_path):
        """Verifica que se eliminan filas completamente vacías al final del CSV."""
        from ingesta_datos.cargador_csv import cargar_csv

        # CSV típico de football-data.co.uk con filas vacías al final
        contenido = (
            "Date,HomeTeam,AwayTeam,FTHG,FTAG\n"
            "12/08/2023,Arsenal,Chelsea,2,1\n"
            "13/08/2023,Liverpool,Everton,3,0\n"
            ",,,,\n"  # fila vacía
            "\n"       # línea en blanco
        )
        ruta = tmp_path / "con_vacias.csv"
        ruta.write_text(contenido, encoding="utf-8")

        df = cargar_csv(str(ruta))
        assert len(df) == 2


# =============================================================================
# Tests: Normalizador
# =============================================================================


class TestNormalizador:
    """Tests para el módulo normalizador."""

    def test_importar_modulo(self):
        """Verifica que el módulo es importable sin errores."""
        from ingesta_datos import normalizador
        assert normalizador is not None

    def test_clase_existe(self):
        """Verifica que la clase Normalizador está definida."""
        from ingesta_datos.normalizador import Normalizador
        assert Normalizador is not None

    def test_normalizar_alias_equipos_premier_league(self):
        """Verifica normalización de aliases conocidos de la Premier League."""
        from ingesta_datos.normalizador import _nombre_canonico

        assert _nombre_canonico("Man United") == "manchester_united"
        assert _nombre_canonico("Manchester Utd") == "manchester_united"
        assert _nombre_canonico("Man City") == "manchester_city"
        assert _nombre_canonico("Spurs") == "tottenham"
        assert _nombre_canonico("Wolves") == "wolverhampton"
        assert _nombre_canonico("Nott'm Forest") == "nottingham_forest"

    def test_normalizar_alias_equipos_la_liga(self):
        """Verifica normalización de aliases de La Liga."""
        from ingesta_datos.normalizador import _nombre_canonico

        assert _nombre_canonico("Atl Madrid") == "atletico_madrid"
        assert _nombre_canonico("Betis") == "real_betis"
        assert _nombre_canonico("Sociedad") == "real_sociedad"
        assert _nombre_canonico("Ath Bilbao") == "athletic_bilbao"

    def test_normalizar_fallback_snake_case(self):
        """Verifica que equipos sin alias se convierten a snake_case."""
        from ingesta_datos.normalizador import _nombre_canonico

        assert _nombre_canonico("Equipo Nuevo FC") == "equipo_nuevo_fc"
        assert _nombre_canonico("Club Atlético") == "club_atletico"

    def test_parsear_fecha_formato_dd_mm_yy(self):
        """Verifica parseo de fecha en formato dd/mm/yy."""
        from ingesta_datos.normalizador import _parsear_fecha

        dt = _parsear_fecha("12/08/23")
        assert dt is not None
        assert dt.year == 2023
        assert dt.month == 8
        assert dt.day == 12
        assert dt.tzinfo is not None

    def test_parsear_fecha_formato_dd_mm_yyyy(self):
        """Verifica parseo de fecha en formato dd/mm/yyyy."""
        from ingesta_datos.normalizador import _parsear_fecha

        dt = _parsear_fecha("12/08/2023")
        assert dt is not None
        assert dt.year == 2023
        assert dt.month == 8
        assert dt.day == 12

    def test_parsear_fecha_formato_iso(self):
        """Verifica parseo de fecha en formato ISO yyyy-mm-dd."""
        from ingesta_datos.normalizador import _parsear_fecha

        dt = _parsear_fecha("2023-08-12")
        assert dt is not None
        assert dt.year == 2023

    def test_parsear_fecha_nula_retorna_none(self):
        """Verifica que fechas nulas o vacías retornan None."""
        from ingesta_datos.normalizador import _parsear_fecha

        assert _parsear_fecha("") is None
        assert _parsear_fecha("  ") is None
        assert _parsear_fecha(float("nan")) is None

    def test_parsear_fecha_invalida_retorna_none(self):
        """Verifica que fechas inválidas retornan None sin lanzar excepción."""
        from ingesta_datos.normalizador import _parsear_fecha

        resultado = _parsear_fecha("no-es-una-fecha")
        assert resultado is None

    def test_normalizar_dataframe_agrega_metadatos(self, csv_ejemplo):
        """Verifica que normalizar_dataframe añade competicion_id y temporada."""
        from ingesta_datos.cargador_csv import cargar_csv
        from ingesta_datos.normalizador import normalizar_dataframe

        df_crudo = cargar_csv(str(csv_ejemplo))
        df_norm = normalizar_dataframe(df_crudo, "ENG_PL", "2324")

        assert "competicion_id" in df_norm.columns
        assert "temporada" in df_norm.columns
        assert (df_norm["competicion_id"] == "ENG_PL").all()
        assert (df_norm["temporada"] == "2324").all()

    def test_normalizar_dataframe_convierte_fechas(self, csv_ejemplo):
        """Verifica que fecha_utc se convierte a datetime."""
        from ingesta_datos.cargador_csv import cargar_csv
        from ingesta_datos.normalizador import normalizar_dataframe

        df_crudo = cargar_csv(str(csv_ejemplo))
        df_norm = normalizar_dataframe(df_crudo, "ENG_PL", "2324")

        assert pd.api.types.is_datetime64_any_dtype(df_norm["fecha_utc"])
        # Al menos una fecha debe ser válida
        assert df_norm["fecha_utc"].notna().sum() > 0

    def test_normalizar_dataframe_normaliza_equipos(self, csv_ejemplo):
        """Verifica que los nombres de equipos se normalizan a snake_case."""
        from ingesta_datos.cargador_csv import cargar_csv
        from ingesta_datos.normalizador import normalizar_dataframe

        df_crudo = cargar_csv(str(csv_ejemplo))
        df_norm = normalizar_dataframe(df_crudo, "ENG_PL", "2324")

        # Arsenal no tiene alias pero debe convertirse a snake_case
        equipos = df_norm["equipo_local_id"].dropna().unique()
        for equipo in equipos:
            assert equipo == equipo.lower(), f"Equipo no en minúsculas: {equipo}"
            assert " " not in equipo, f"Equipo con espacio: {equipo}"

    def test_normalizador_clase_instanciable(self, config_test):
        """Verifica que Normalizador es instanciable con config de prueba."""
        from ingesta_datos.normalizador import Normalizador

        norm = Normalizador(config_test)
        assert norm is not None

    def test_normalizador_agregar_alias(self, config_test):
        """Verifica que se pueden añadir aliases dinámicamente."""
        from ingesta_datos.normalizador import Normalizador

        norm = Normalizador(config_test)
        norm.agregar_alias("Equipo Prueba", "equipo_prueba_canonico")
        # El alias se guarda en _aliases pero _nombre_canonico usa el dict global
        assert "Equipo Prueba" in norm._aliases


# =============================================================================
# Tests: Validador
# =============================================================================


class TestValidador:
    """Tests para el módulo validador."""

    def test_importar_modulo(self):
        """Verifica que el módulo es importable sin errores."""
        from ingesta_datos import validador
        assert validador is not None

    def test_clase_existe(self):
        """Verifica que la clase Validador está definida."""
        from ingesta_datos.validador import Validador
        assert Validador is not None

    def test_acepta_filas_validas(self, df_normalizado_ejemplo):
        """Verifica que las filas válidas pasan la validación sin rechazo."""
        from ingesta_datos.validador import validar_dataframe

        df_validas, df_rechazadas = validar_dataframe(df_normalizado_ejemplo)

        assert len(df_validas) == 3
        assert len(df_rechazadas) == 0

    def test_rechaza_goles_locales_negativos(self):
        """Verifica que se rechazan filas con goles_local negativos."""
        from ingesta_datos.validador import validar_dataframe
        from datetime import timezone

        df = pd.DataFrame([{
            "fecha_utc": datetime(2023, 8, 12, tzinfo=timezone.utc),
            "equipo_local_id": "arsenal",
            "equipo_visitante_id": "chelsea",
            "goles_local": -1,
            "goles_visitante": 1,
            "competicion_id": "ENG_PL",
            "temporada": "2324",
        }])

        _, df_rechazadas = validar_dataframe(df)

        assert len(df_rechazadas) == 1
        assert "goles_local_invalido" in df_rechazadas.iloc[0]["motivo_rechazo"]

    def test_rechaza_goles_visitantes_negativos(self):
        """Verifica que se rechazan filas con goles_visitante negativos."""
        from ingesta_datos.validador import validar_dataframe
        from datetime import timezone

        df = pd.DataFrame([{
            "fecha_utc": datetime(2023, 8, 12, tzinfo=timezone.utc),
            "equipo_local_id": "arsenal",
            "equipo_visitante_id": "chelsea",
            "goles_local": 2,
            "goles_visitante": -3,
            "competicion_id": "ENG_PL",
            "temporada": "2324",
        }])

        _, df_rechazadas = validar_dataframe(df)

        assert len(df_rechazadas) == 1
        assert "goles_visitante_invalido" in df_rechazadas.iloc[0]["motivo_rechazo"]

    def test_rechaza_mismo_equipo_local_visitante(self):
        """Verifica que se rechaza cuando local y visitante son el mismo equipo."""
        from ingesta_datos.validador import validar_dataframe
        from datetime import timezone

        df = pd.DataFrame([{
            "fecha_utc": datetime(2023, 8, 12, tzinfo=timezone.utc),
            "equipo_local_id": "arsenal",
            "equipo_visitante_id": "Arsenal",  # distinto case, pero igual en lower()
            "goles_local": 2,
            "goles_visitante": 0,
            "competicion_id": "ENG_PL",
            "temporada": "2324",
        }])

        _, df_rechazadas = validar_dataframe(df)

        assert len(df_rechazadas) == 1
        assert "mismo_equipo_local_visitante" in df_rechazadas.iloc[0]["motivo_rechazo"]

    def test_rechaza_fecha_nula(self):
        """Verifica que se rechazan filas con fecha_utc nula."""
        from ingesta_datos.validador import validar_dataframe

        df = pd.DataFrame([{
            "fecha_utc": None,
            "equipo_local_id": "arsenal",
            "equipo_visitante_id": "chelsea",
            "goles_local": 2,
            "goles_visitante": 1,
            "competicion_id": "ENG_PL",
            "temporada": "2324",
        }])

        _, df_rechazadas = validar_dataframe(df)

        assert len(df_rechazadas) == 1
        assert "fecha_utc_nula" in df_rechazadas.iloc[0]["motivo_rechazo"]

    def test_rechaza_duplicados(self):
        """Verifica que se rechazan partidos duplicados (segunda ocurrencia)."""
        from ingesta_datos.validador import validar_dataframe
        from datetime import timezone

        fila = {
            "fecha_utc": datetime(2023, 8, 12, tzinfo=timezone.utc),
            "equipo_local_id": "arsenal",
            "equipo_visitante_id": "chelsea",
            "goles_local": 2,
            "goles_visitante": 1,
            "competicion_id": "ENG_PL",
            "temporada": "2324",
        }
        df = pd.DataFrame([fila, fila])  # dos filas idénticas

        df_validas, df_rechazadas = validar_dataframe(df)

        assert len(df_validas) == 1
        assert len(df_rechazadas) == 1
        assert "partido_duplicado" in df_rechazadas.iloc[0]["motivo_rechazo"]

    def test_rechaza_equipo_nulo(self):
        """Verifica que se rechazan filas con equipo_local_id nulo."""
        from ingesta_datos.validador import validar_dataframe
        from datetime import timezone

        df = pd.DataFrame([{
            "fecha_utc": datetime(2023, 8, 12, tzinfo=timezone.utc),
            "equipo_local_id": None,
            "equipo_visitante_id": "chelsea",
            "goles_local": 1,
            "goles_visitante": 0,
            "competicion_id": "ENG_PL",
            "temporada": "2324",
        }])

        _, df_rechazadas = validar_dataframe(df)

        assert len(df_rechazadas) == 1
        assert "equipo_local_id_nulo" in df_rechazadas.iloc[0]["motivo_rechazo"]

    def test_dataframe_vacio_retorna_ambos_vacios(self):
        """Verifica comportamiento con DataFrame vacío."""
        from ingesta_datos.validador import validar_dataframe

        df_vacio = pd.DataFrame(columns=["fecha_utc", "equipo_local_id", "equipo_visitante_id",
                                          "goles_local", "goles_visitante"])
        df_validas, df_rechazadas = validar_dataframe(df_vacio)

        assert df_validas.empty
        assert df_rechazadas.empty

    def test_multiples_motivos_en_misma_fila(self):
        """Verifica que múltiples motivos de rechazo se concatenan con '; '."""
        from ingesta_datos.validador import validar_dataframe
        from datetime import timezone

        df = pd.DataFrame([{
            "fecha_utc": datetime(2023, 8, 12, tzinfo=timezone.utc),
            "equipo_local_id": "arsenal",
            "equipo_visitante_id": "arsenal",  # mismo equipo
            "goles_local": -1,               # goles negativos
            "goles_visitante": 1,
            "competicion_id": "ENG_PL",
            "temporada": "2324",
        }])

        _, df_rechazadas = validar_dataframe(df)

        assert len(df_rechazadas) == 1
        motivos = df_rechazadas.iloc[0]["motivo_rechazo"]
        # Debe tener ambos motivos
        assert "mismo_equipo_local_visitante" in motivos
        assert "goles_local_invalido" in motivos

    def test_verificar_goles_validos(self):
        """Verifica la función auxiliar verificar_goles_validos."""
        from ingesta_datos.validador import verificar_goles_validos

        df = pd.DataFrame({
            "goles_local": [2, -1, 0, 3],
            "goles_visitante": [1, 1, 0, -2],
        })
        mascara = verificar_goles_validos(df)

        assert mascara[0] is np.bool_(True)   # 2, 1 — válido
        assert mascara[1] is np.bool_(False)  # -1, 1 — inválido
        assert mascara[2] is np.bool_(True)   # 0, 0 — válido
        assert mascara[3] is np.bool_(False)  # 3, -2 — inválido

    def test_verificar_sin_duplicados(self):
        """Verifica la función auxiliar verificar_sin_duplicados."""
        from ingesta_datos.validador import verificar_sin_duplicados
        from datetime import timezone

        df = pd.DataFrame([
            {"fecha_utc": datetime(2023, 8, 12, tzinfo=timezone.utc),
             "equipo_local_id": "arsenal", "equipo_visitante_id": "chelsea",
             "competicion_id": "ENG_PL"},
            {"fecha_utc": datetime(2023, 8, 13, tzinfo=timezone.utc),
             "equipo_local_id": "liverpool", "equipo_visitante_id": "everton",
             "competicion_id": "ENG_PL"},
            {"fecha_utc": datetime(2023, 8, 12, tzinfo=timezone.utc),
             "equipo_local_id": "arsenal", "equipo_visitante_id": "chelsea",
             "competicion_id": "ENG_PL"},  # duplicado del primero
        ])

        mascara = verificar_sin_duplicados(df)

        assert mascara[0] is np.bool_(True)
        assert mascara[1] is np.bool_(True)
        assert mascara[2] is np.bool_(False)

    def test_validador_clase_instanciable(self, config_test):
        """Verifica que Validador es instanciable con config de prueba."""
        from ingesta_datos.validador import Validador

        val = Validador(config_test)
        assert val is not None

    def test_validador_lote(self, config_test, df_normalizado_ejemplo):
        """Verifica que Validador.validar_lote retorna tupla correcta."""
        from ingesta_datos.validador import Validador

        val = Validador(config_test)
        df_validas, df_rechazadas = val.validar_lote(df_normalizado_ejemplo)

        assert isinstance(df_validas, pd.DataFrame)
        assert isinstance(df_rechazadas, pd.DataFrame)


# =============================================================================
# Tests: Pipeline ETL completo
# =============================================================================


class TestPipelineETL:
    """Tests de integración del pipeline ETL completo."""

    def test_pipeline_cargar_normalizar_validar(self, csv_ejemplo):
        """Verifica el pipeline completo: cargar → normalizar → validar."""
        from ingesta_datos.cargador_csv import cargar_csv
        from ingesta_datos.normalizador import normalizar_dataframe
        from ingesta_datos.validador import validar_dataframe

        # Paso 1: cargar
        df_crudo = cargar_csv(str(csv_ejemplo))
        assert len(df_crudo) == 10

        # Paso 2: normalizar
        df_norm = normalizar_dataframe(df_crudo, "ENG_PL", "2324")
        assert "competicion_id" in df_norm.columns
        assert "temporada" in df_norm.columns

        # Paso 3: validar
        df_validas, df_rechazadas = validar_dataframe(df_norm)

        # Todas las filas del csv_ejemplo son válidas
        assert len(df_validas) == 10
        assert len(df_rechazadas) == 0

    def test_pipeline_rechaza_datos_invalidos(self, csv_invalido):
        """Verifica que el pipeline rechaza correctamente las filas inválidas."""
        from ingesta_datos.cargador_csv import cargar_csv
        from ingesta_datos.normalizador import normalizar_dataframe
        from ingesta_datos.validador import validar_dataframe

        df_crudo = cargar_csv(str(csv_invalido))
        df_norm = normalizar_dataframe(df_crudo, "ENG_PL", "2324")
        df_validas, df_rechazadas = validar_dataframe(df_norm)

        # csv_invalido tiene: 1 válida, 1 mismo equipo, 1 goles neg, 1 fecha inv, 1 duplicado
        assert len(df_rechazadas) > 0
        motivos = df_rechazadas["motivo_rechazo"].str.cat(sep=";")
        # Debe detectar al menos alguno de los errores inyectados
        errores_esperados = [
            "mismo_equipo_local_visitante",
            "goles_local_invalido",
            "fecha_utc_nula",
            "partido_duplicado",
        ]
        assert any(err in motivos for err in errores_esperados)

    def test_inferir_competicion_temporada_premier_league(self, tmp_path):
        """Verifica inferencia de competicion_id desde nombre de archivo E0_2425.csv."""
        from ingesta_datos.programador import _inferir_competicion_temporada

        ruta = tmp_path / "E0_2425.csv"
        ruta.touch()

        competicion_id, temporada = _inferir_competicion_temporada(ruta)

        assert competicion_id == "ENG_PL"
        assert temporada == "2425"

    def test_inferir_competicion_temporada_la_liga(self, tmp_path):
        """Verifica inferencia de competicion_id desde nombre de archivo SP1_2324.csv."""
        from ingesta_datos.programador import _inferir_competicion_temporada

        ruta = tmp_path / "SP1_2324.csv"
        ruta.touch()

        competicion_id, temporada = _inferir_competicion_temporada(ruta)

        assert competicion_id == "ESP_D1"
        assert temporada == "2324"

    def test_ejecutar_pipeline_etl_sin_db(self, csv_ejemplo, sesion_db):
        """Verifica que ejecutar_pipeline_etl funciona aunque no haya tabla partidos."""
        from ingesta_datos.programador import ejecutar_pipeline_etl

        resultado = ejecutar_pipeline_etl(
            str(csv_ejemplo), "ENG_PL", "2324", sesion_db
        )

        # Debe completarse (ok o con advertencia de tabla inexistente)
        assert resultado["filas_cargadas"] == 10
        assert resultado["filas_validas"] == 10
        assert resultado["filas_rechazadas"] == 0
        # estado puede ser 'ok' (si ejecuciones_etl no existe, se captura la excepción)
        assert resultado["estado"] in ("ok", "error")

    def test_ejecutar_pipeline_etl_con_esquema(self, csv_ejemplo, sesion_db_con_esquema):
        """Verifica pipeline ETL completo con esquema de base de datos creado."""
        from ingesta_datos.programador import ejecutar_pipeline_etl

        resultado = ejecutar_pipeline_etl(
            str(csv_ejemplo), "ENG_PL", "2324", sesion_db_con_esquema
        )

        assert resultado["estado"] == "ok"
        assert resultado["filas_cargadas"] == 10
        assert resultado["filas_validas"] == 10
        assert resultado["filas_rechazadas"] == 0
        assert resultado["filas_insertadas"] == 10

    def test_programador_escanear_directorio_vacio(self, tmp_path, sesion_db_con_esquema):
        """Verifica que escanear un directorio vacío retorna lista vacía."""
        from ingesta_datos.programador import escanear_archivos_nuevos

        pendientes = escanear_archivos_nuevos(str(tmp_path), sesion_db_con_esquema)

        assert pendientes == []

    def test_programador_escanear_detecta_csv(self, csv_ejemplo, sesion_db_con_esquema):
        """Verifica que el escáner detecta CSVs nuevos en el directorio."""
        from ingesta_datos.programador import escanear_archivos_nuevos

        # csv_ejemplo ya está en su propio directorio temporal — escaneamos ese directorio
        directorio = str(csv_ejemplo.parent)
        pendientes = escanear_archivos_nuevos(directorio, sesion_db_con_esquema)

        assert len(pendientes) == 1
        assert pendientes[0].name == csv_ejemplo.name


# =============================================================================
# Tests: ScraperRespaldo
# =============================================================================


class TestScraperRespaldo:
    """Tests para el módulo scraper_respaldo."""

    def test_importar_modulo(self):
        """Verifica que el módulo es importable sin errores."""
        from ingesta_datos import scraper_respaldo
        assert scraper_respaldo is not None

    def test_clase_existe(self):
        """Verifica que la clase ScraperRespaldo está definida."""
        from ingesta_datos.scraper_respaldo import ScraperRespaldo
        assert ScraperRespaldo is not None

    def test_ligas_disponibles_contiene_principales(self):
        """Verifica que las 5 grandes ligas están en el catálogo."""
        from ingesta_datos.scraper_respaldo import LIGAS_DISPONIBLES

        ligas_esperadas = {"E0", "SP1", "I1", "D1", "F1"}
        assert ligas_esperadas.issubset(set(LIGAS_DISPONIBLES.keys()))

    def test_ligas_disponibles_tiene_nombres(self):
        """Verifica que cada código de liga tiene un nombre legible."""
        from ingesta_datos.scraper_respaldo import LIGAS_DISPONIBLES

        for codigo, nombre in LIGAS_DISPONIBLES.items():
            assert len(codigo) > 0
            assert len(nombre) > 0

    def test_descargar_liga_invalida_lanza_error(self, config_test):
        """Verifica que liga desconocida lanza ValueError."""
        from ingesta_datos.scraper_respaldo import ScraperRespaldo

        scraper = ScraperRespaldo(config_test)
        with pytest.raises(ValueError):
            scraper.descargar_liga("LIGA_INEXISTENTE", "2425")

    def test_scraper_clase_instanciable(self, config_test):
        """Verifica que ScraperRespaldo es instanciable con config de prueba."""
        from ingesta_datos.scraper_respaldo import ScraperRespaldo

        scraper = ScraperRespaldo(config_test)
        assert scraper is not None

    def test_listar_ligas_disponibles(self, config_test):
        """Verifica que listar_ligas_disponibles retorna un diccionario."""
        from ingesta_datos.scraper_respaldo import ScraperRespaldo

        scraper = ScraperRespaldo(config_test)
        ligas = scraper.listar_ligas_disponibles()

        assert isinstance(ligas, dict)
        assert len(ligas) >= 16

    def test_url_base_formato_correcto(self):
        """Verifica que la URL base produce URLs válidas."""
        from ingesta_datos.scraper_respaldo import _URL_BASE_FD

        url = _URL_BASE_FD.format(temporada="2425", liga="E0")
        assert url.startswith("https://")
        assert "football-data.co.uk" in url
        assert "2425" in url
        assert "E0" in url

    def test_scrape_fbref_retorna_dataframe(self, config_test):
        """Verifica que scrape_fbref retorna DataFrame vacío (Fase 6 pendiente)."""
        from ingesta_datos.scraper_respaldo import ScraperRespaldo

        scraper = ScraperRespaldo(config_test)
        resultado = scraper.scrape_fbref("https://fbref.com/dummy")

        assert isinstance(resultado, pd.DataFrame)
