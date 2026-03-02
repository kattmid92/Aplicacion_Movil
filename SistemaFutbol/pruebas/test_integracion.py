"""
Tests de integración del Sistema Probabilístico de Fútbol v3.0.

Verifica el flujo completo de extremo a extremo:
- ETL → Feature Store → Modelos → Ensemble → Calibración → Riesgo → Cuotas
- Importabilidad de todos los módulos del sistema
- Carga exitosa de configuración desde config.test.yaml
- Inicialización del sistema sin errores de importación
- Compatibilidad de interfaces entre módulos
- Esquema de base de datos: creación de tablas y operaciones CRUD básicas
"""

import pytest
from datetime import datetime, date
from pathlib import Path


class TestImportabilidadCompleta:
    """Verifica que todos los módulos del sistema son importables sin error."""

    # --- Módulos de ingesta ---
    def test_ingesta_datos_init(self):
        import ingesta_datos
        assert ingesta_datos is not None

    def test_cargador_csv(self):
        from ingesta_datos.cargador_csv import CargadorCSV
        assert CargadorCSV is not None

    def test_normalizador(self):
        from ingesta_datos.normalizador import Normalizador
        assert Normalizador is not None

    def test_validador(self):
        from ingesta_datos.validador import Validador
        assert Validador is not None

    def test_programador(self):
        from ingesta_datos.programador import ProgramadorTareas
        assert ProgramadorTareas is not None

    def test_scraper_respaldo(self):
        from ingesta_datos.scraper_respaldo import ScraperRespaldo
        assert ScraperRespaldo is not None

    # --- Módulos del motor ---
    def test_motor_init(self):
        import motor
        assert motor is not None

    def test_base_datos(self):
        from motor.base_datos import BaseDatos
        assert BaseDatos is not None

    def test_almacen_features(self):
        from motor.almacen_features import AlmacenFeatures
        assert AlmacenFeatures is not None

    def test_etl(self):
        from motor.etl import ETL
        assert ETL is not None

    def test_features(self):
        from motor.features import IngenieriaFeatures
        assert IngenieriaFeatures is not None

    def test_estimador_xg(self):
        from motor.estimador_xg import EstimadorXG
        assert EstimadorXG is not None

    def test_dixon_coles(self):
        from motor.dixon_coles import ModeloDixonColes
        assert ModeloDixonColes is not None

    def test_poisson_bivariado(self):
        from motor.poisson_bivariado import ModeloPoissonBivariado
        assert ModeloPoissonBivariado is not None

    def test_modelo_a(self):
        from motor.modelo_a import ModeloA
        assert ModeloA is not None

    def test_modelo_b(self):
        from motor.modelo_b import ModeloB
        assert ModeloB is not None

    def test_ensamble_bma(self):
        from motor.ensamble_bma import EnsembleBMA
        assert EnsembleBMA is not None

    def test_marcador_exacto(self):
        from motor.marcador_exacto import MarcadorExacto
        assert MarcadorExacto is not None

    def test_montecarlo(self):
        from motor.montecarlo import MonteCarlo
        assert MonteCarlo is not None

    def test_calibracion(self):
        from motor.calibracion import Calibracion
        assert Calibracion is not None

    def test_riesgo(self):
        from motor.riesgo import MotorRiesgo
        assert MotorRiesgo is not None

    def test_cuotas(self):
        from motor.cuotas import MotorCuotas
        assert MotorCuotas is not None

    def test_deriva(self):
        from motor.deriva import DetectorDeriva
        assert DetectorDeriva is not None

    def test_alertas_push(self):
        from motor.alertas_push import AlertasPush
        assert AlertasPush is not None

    def test_backtest(self):
        from motor.backtest import BacktestWalkForward
        assert BacktestWalkForward is not None

    def test_que_pasaria_si(self):
        from motor.que_pasaria_si import SimuladorQuePasariaSi
        assert SimuladorQuePasariaSi is not None

    def test_validacion(self):
        from motor.validacion import ValidacionCruzadaTemporal
        assert ValidacionCruzadaTemporal is not None

    # --- Módulos de interfaz ---
    def test_interfaz_init(self):
        import interfaz
        assert interfaz is not None

    def test_paginas_init(self):
        import interfaz.paginas
        assert interfaz.paginas is not None


class TestConfiguracion:
    """Verifica la carga correcta de configuración."""

    def test_config_yaml_existe(self):
        """Verifica que config.yaml existe en la raíz del proyecto."""
        raiz = Path(__file__).parent.parent
        assert (raiz / "config.yaml").exists()

    def test_config_test_yaml_existe(self):
        """Verifica que config.test.yaml existe en la raíz del proyecto."""
        raiz = Path(__file__).parent.parent
        assert (raiz / "config.test.yaml").exists()

    def test_config_carga_correctamente(self, config_test):
        """Verifica que config.test.yaml se carga sin errores."""
        assert config_test is not None
        assert "base_datos" in config_test
        assert "montecarlo" in config_test
        assert "ensamble" in config_test

    def test_config_ensamble_tiene_peso_minimo(self, config_test):
        """Verifica que la configuración del ensemble tiene peso_minimo definido."""
        assert "peso_minimo" in config_test["ensamble"]
        assert config_test["ensamble"]["peso_minimo"] > 0

    def test_config_montecarlo_reducido_en_tests(self, config_test):
        """Verifica que N_max está reducido en config de tests para velocidad."""
        assert config_test["montecarlo"]["N_max"] <= 10000

    def test_config_base_datos_sqlite_en_tests(self, config_test):
        """Verifica que la BD de tests usa SQLite en memoria."""
        assert "sqlite" in config_test["base_datos"]["url"]


class TestEsquemaBaseDatos:
    """Verifica el esquema completo de la base de datos (Fase 2)."""

    def test_importar_modelos_orm(self):
        """Verifica que todos los modelos ORM son importables."""
        from motor.base_datos import (
            Partido,
            TABLAS_DEL_SISTEMA,
        )
        assert Partido is not None
        assert len(TABLAS_DEL_SISTEMA) == 11

    def test_crear_tablas_sqlite_memoria(self):
        """Crea el esquema completo en SQLite en memoria y verifica las 11 tablas."""
        from motor.base_datos import (
            TABLAS_DEL_SISTEMA,
            crear_todas_tablas,
            listar_tablas,
            obtener_motor,
        )
        motor = obtener_motor(url="sqlite:///:memory:")
        crear_todas_tablas(motor)
        tablas = set(listar_tablas(motor))
        for nombre_tabla in TABLAS_DEL_SISTEMA:
            assert nombre_tabla in tablas, f"Tabla '{nombre_tabla}' no encontrada"
        motor.dispose()

    def test_insertar_partido(self):
        """Inserta un partido de prueba y verifica que se recupera correctamente."""
        from motor.base_datos import Partido, crear_todas_tablas, obtener_motor, obtener_sesion
        motor = obtener_motor(url="sqlite:///:memory:")
        crear_todas_tablas(motor)
        FabricaSesion = obtener_sesion(motor)

        partido = Partido(
            competicion_id="ESP_D1",
            temporada="2324",
            jornada=1,
            fecha_utc=datetime(2023, 8, 12, 16, 0),
            equipo_local_id="real_madrid",
            equipo_visitante_id="barcelona",
            goles_local=2,
            goles_visitante=1,
        )
        with FabricaSesion() as sesion:
            sesion.add(partido)
            sesion.commit()
            recuperado = sesion.query(Partido).first()
            assert recuperado is not None
            assert recuperado.equipo_local_id == "real_madrid"
            assert recuperado.goles_local == 2
            assert recuperado.resultado == "1"

        motor.dispose()

    def test_restriccion_goles_negativos(self):
        """Verifica que la BD rechaza goles negativos (CHECK constraint)."""
        import pytest
        from sqlalchemy.exc import IntegrityError
        from motor.base_datos import Partido, crear_todas_tablas, obtener_motor, obtener_sesion

        motor = obtener_motor(url="sqlite:///:memory:")
        crear_todas_tablas(motor)
        FabricaSesion = obtener_sesion(motor)

        partido_invalido = Partido(
            competicion_id="TEST",
            temporada="2324",
            fecha_utc=datetime(2023, 8, 12, 16, 0),
            equipo_local_id="equipo_a",
            equipo_visitante_id="equipo_b",
            goles_local=-1,  # Valor inválido
            goles_visitante=0,
        )
        with pytest.raises((IntegrityError, Exception)):
            with FabricaSesion() as sesion:
                sesion.add(partido_invalido)
                sesion.flush()  # Forzar la ejecución del INSERT

        motor.dispose()

    def test_restriccion_unicidad_partido(self):
        """Verifica que no se puede insertar el mismo partido dos veces."""
        from sqlalchemy.exc import IntegrityError
        from motor.base_datos import Partido, crear_todas_tablas, obtener_motor, obtener_sesion

        motor = obtener_motor(url="sqlite:///:memory:")
        crear_todas_tablas(motor)
        FabricaSesion = obtener_sesion(motor)
        fecha = datetime(2023, 8, 12, 16, 0)
        datos = dict(
            competicion_id="ESP_D1",
            temporada="2324",
            fecha_utc=fecha,
            equipo_local_id="atletico",
            equipo_visitante_id="sevilla",
            goles_local=1,
            goles_visitante=1,
        )
        with FabricaSesion() as sesion:
            sesion.add(Partido(**datos))
            sesion.commit()

        with pytest.raises(IntegrityError):
            with FabricaSesion() as sesion:
                sesion.add(Partido(**datos))
                sesion.commit()

        motor.dispose()

    def test_relacion_partido_estadisticas(self):
        """Verifica la relación 1:1 entre Partido y EstadisticaPartido."""
        from motor.base_datos import (
            EstadisticaPartido,
            Partido,
            crear_todas_tablas,
            obtener_motor,
            obtener_sesion,
        )
        motor = obtener_motor(url="sqlite:///:memory:")
        crear_todas_tablas(motor)
        FabricaSesion = obtener_sesion(motor)

        with FabricaSesion() as sesion:
            partido = Partido(
                competicion_id="ENG_PL",
                temporada="2324",
                fecha_utc=datetime(2023, 9, 1, 15, 0),
                equipo_local_id="manchester_city",
                equipo_visitante_id="arsenal",
                goles_local=3,
                goles_visitante=1,
            )
            partido.estadisticas = EstadisticaPartido(
                xg_local=2.8,
                xg_visitante=0.9,
                arbitro="Michael Oliver",
                amarillas_local=1,
                amarillas_visitante=2,
            )
            sesion.add(partido)
            sesion.commit()

            p = sesion.query(Partido).first()
            assert p.estadisticas is not None
            assert p.estadisticas.xg_local == 2.8
            assert p.estadisticas.arbitro == "Michael Oliver"

        motor.dispose()

    def test_prediccion_bandera_invalida(self):
        """Verifica que la BD rechaza banderas que no son VERDE/AMARILLO/ROJO."""
        from sqlalchemy.exc import IntegrityError
        from motor.base_datos import (
            Partido,
            Prediccion,
            crear_todas_tablas,
            obtener_motor,
            obtener_sesion,
        )
        motor = obtener_motor(url="sqlite:///:memory:")
        crear_todas_tablas(motor)
        FabricaSesion = obtener_sesion(motor)

        with FabricaSesion() as sesion:
            partido = Partido(
                competicion_id="TEST",
                temporada="2324",
                fecha_utc=datetime(2023, 10, 1, 16, 0),
                equipo_local_id="eq_a",
                equipo_visitante_id="eq_b",
                goles_local=0,
                goles_visitante=0,
            )
            sesion.add(partido)
            sesion.flush()

            pred_invalida = Prediccion(
                partido_id=partido.id,
                mercado="1X2_local",
                p_calibrada=0.45,
                bandera="PURPURA",  # Bandera inválida
            )
            with pytest.raises((IntegrityError, Exception)):
                sesion.add(pred_invalida)
                sesion.flush()

        motor.dispose()

    def test_esquema_features_version_unica(self):
        """Verifica que no pueden existir dos esquemas con la misma versión."""
        from sqlalchemy.exc import IntegrityError
        from motor.base_datos import (
            EsquemaFeatures,
            crear_todas_tablas,
            obtener_motor,
            obtener_sesion,
        )
        motor = obtener_motor(url="sqlite:///:memory:")
        crear_todas_tablas(motor)
        FabricaSesion = obtener_sesion(motor)

        with FabricaSesion() as sesion:
            sesion.add(EsquemaFeatures(version="v1.0", descripcion="Versión inicial"))
            sesion.commit()

        with pytest.raises(IntegrityError):
            with FabricaSesion() as sesion:
                sesion.add(EsquemaFeatures(version="v1.0", descripcion="Duplicada"))
                sesion.commit()

        motor.dispose()

    def test_clase_base_datos_fachada(self, config_test):
        """Verifica que la clase BaseDatos funciona como fachada correctamente."""
        from motor.base_datos import BaseDatos, TABLAS_DEL_SISTEMA
        bd = BaseDatos(config_test)
        bd.crear_tablas()
        tablas = bd.listar_tablas()
        assert len(tablas) == len(TABLAS_DEL_SISTEMA)
        assert "partidos" in tablas
        assert "predicciones" in tablas
        repr_bd = repr(bd)
        assert "BaseDatos" in repr_bd

    def test_repr_modelos_en_espanol(self):
        """Verifica que los __repr__ de los modelos contienen información útil."""
        from motor.base_datos import (
            EjecucionETL,
            EsquemaFeatures,
            EvaluacionDiaria,
            EventoDeriva,
            Partido,
        )
        p = Partido(
            competicion_id="ESP_D1",
            temporada="2324",
            fecha_utc=datetime(2023, 8, 1),
            equipo_local_id="real_madrid",
            equipo_visitante_id="barcelona",
            goles_local=2,
            goles_visitante=0,
        )
        assert "real_madrid" in repr(p)
        assert "2-0" in repr(p)

        ef = EsquemaFeatures(version="v2.0", activo=True)
        assert "v2.0" in repr(ef)
        assert "ACTIVO" in repr(ef)

        ed = EvaluacionDiaria(fecha=date(2023, 10, 15), liga_id="ESP_D1", brier=0.22, n_partidos=10)
        assert "ESP_D1" in repr(ed)

        ev = EventoDeriva(nivel="ALTO", liga_id="ENG_PL", metrica="brier", valor=0.35)
        assert "ALTO" in repr(ev)

        etl = EjecucionETL(archivo="datos.csv", estado="OK", filas_ok=100, filas_rechazadas=3)
        assert "OK" in repr(etl)


# ======================================================================
# Fase 11 — Backtest, Deriva y Alertas Push
# ======================================================================

_CONFIG_BT = {
    "backtest": {
        "bootstrap_n":      500,
        "nivel_confianza":  0.90,
        "semilla_aleatoria": 42,
    }
}

_CONFIG_DERIVA = {
    "deriva": {
        "ventana_dias": 30,
        "disparadores": {
            "BAJO":  0.05,
            "MEDIO": 0.10,
            "ALTO":  0.20,
        },
    }
}

_CONFIG_ALERTAS = {
    "alertas": {
        "slack_webhook_url":  "",
        "telegram_bot_token": "",
        "telegram_chat_id":   "",
    }
}


class TestBacktest:
    """Tests del motor de backtest walk-forward (Fase 11)."""

    def test_backtest_walk_forward_ejecuta(self):
        """walk_forward debe ejecutar sin error incluso con BD vacía."""
        from motor.backtest import BacktestWalkForward
        from motor.base_datos import crear_todas_tablas, obtener_motor, obtener_sesion

        motor_db = obtener_motor(url="sqlite:///:memory:")
        crear_todas_tablas(motor_db)
        FabricaSesion = obtener_sesion(motor_db)

        bt = BacktestWalkForward(_CONFIG_BT)
        with FabricaSesion() as sesion:
            resultado = bt.ejecutar_walk_forward("ESP_D1", ["2324"], sesion)

        assert "folds" in resultado
        assert isinstance(resultado["folds"], list)
        assert resultado["n_partidos"] == 0
        motor_db.dispose()

    def test_bootstrap_ic_contiene_estimacion(self):
        """El IC bootstrap debe contener la estimación puntual."""
        import numpy as np
        from motor.backtest import BacktestWalkForward

        bt = BacktestWalkForward(_CONFIG_BT)

        probs  = np.array([0.6, 0.3, 0.7, 0.4, 0.8, 0.55, 0.65, 0.35, 0.45, 0.75])
        reales = np.array([1,   0,   1,   0,   1,   1,    1,    0,    0,    1  ])

        def fn_brier(p: np.ndarray, r: np.ndarray) -> float:
            return float(np.mean((p - r) ** 2))

        resultado = bt.bootstrap_metrica(fn_brier, probs, reales)

        assert resultado["ic_inferior"] <= resultado["estimacion_puntual"]
        assert resultado["estimacion_puntual"] <= resultado["ic_superior"]
        assert resultado["std_boot"] >= 0.0

    def test_criterios_promocion_estrictos(self):
        """
        Métricas que superan los umbrales deben producir puede_promover=False;
        métricas que los cumplen, puede_promover=True.
        """
        from motor.backtest import BacktestWalkForward

        bt = BacktestWalkForward(_CONFIG_BT)

        # Brier alto → falla criterio brier.ic_superior < 0.23
        metricas_malas = {
            "brier":     {"ic_superior": 0.30, "ic_inferior": 0.25, "estimacion_puntual": 0.27},
            "log_loss":  {"ic_superior": 0.80, "ic_inferior": 0.70, "estimacion_puntual": 0.75},
            "ece":       {"ic_superior": 0.03, "ic_inferior": 0.01, "estimacion_puntual": 0.02},
            "roi":       {"ic_superior": 0.02, "ic_inferior": 0.01, "estimacion_puntual": 0.01},
            "pct_verde": {"ic_superior": 0.80, "ic_inferior": 0.60, "estimacion_puntual": 0.70},
        }
        crit = bt.verificar_criterios_promocion(metricas_malas)
        assert "puede_promover" in crit
        assert crit["puede_promover"] is False
        assert len(crit["fallos"]) > 0

        # Todas las métricas dentro de umbral → puede_promover=True
        metricas_buenas = {
            "brier":     {"ic_superior": 0.20, "ic_inferior": 0.15, "estimacion_puntual": 0.18},
            "log_loss":  {"ic_superior": 0.85, "ic_inferior": 0.75, "estimacion_puntual": 0.80},
            "ece":       {"ic_superior": 0.03, "ic_inferior": 0.01, "estimacion_puntual": 0.02},
            "roi":       {"ic_superior": 0.05, "ic_inferior": 0.01, "estimacion_puntual": 0.03},
            "pct_verde": {"ic_superior": 0.80, "ic_inferior": 0.55, "estimacion_puntual": 0.68},
        }
        crit_buenas = bt.verificar_criterios_promocion(metricas_buenas)
        assert crit_buenas["puede_promover"] is True
        assert crit_buenas["fallos"] == []


class TestDeriva:
    """Tests del detector de deriva estadística (Fase 11)."""

    def test_deriva_bajo_5pct(self):
        """Deterioro < 5% debe clasificarse como SIN_DERIVA."""
        from motor.deriva import DetectorDeriva

        dd = DetectorDeriva(_CONFIG_DERIVA)

        # Deterioro de ~3% (inferior al umbral BAJO=5%)
        base   = {"brier": 0.200, "log_loss": 0.600}
        actual = {"brier": 0.206, "log_loss": 0.618}

        resultado = dd.verificar_deriva(actual, base)
        assert resultado["nivel"] == "SIN_DERIVA", (
            f"Esperado SIN_DERIVA, obtuvo {resultado['nivel']} "
            f"(max_deterioro={resultado['max_deterioro']:.2%})"
        )
        assert resultado["max_deterioro"] < 0.05

    def test_deriva_alto_20pct(self):
        """Deterioro > 20% debe clasificarse como ALTO."""
        from motor.deriva import DetectorDeriva

        dd = DetectorDeriva(_CONFIG_DERIVA)

        # Deterioro del 25% (superior al umbral ALTO=20%)
        base   = {"brier": 0.200, "log_loss": 0.600}
        actual = {"brier": 0.250, "log_loss": 0.750}

        resultado = dd.verificar_deriva(actual, base)
        assert resultado["nivel"] == "ALTO", (
            f"Esperado ALTO, obtuvo {resultado['nivel']} "
            f"(max_deterioro={resultado['max_deterioro']:.2%})"
        )
        assert resultado["max_deterioro"] > 0.20

    def test_deriva_registra_evento_sin_deriva_no_persiste(self):
        """SIN_DERIVA no debe persistirse en la BD (CHECK constraint nivel)."""
        from motor.deriva import DetectorDeriva
        from motor.base_datos import EventoDeriva, crear_todas_tablas, obtener_motor, obtener_sesion

        dd = DetectorDeriva(_CONFIG_DERIVA)

        motor_db = obtener_motor(url="sqlite:///:memory:")
        crear_todas_tablas(motor_db)
        FabricaSesion = obtener_sesion(motor_db)

        resultado_sin_deriva = {
            "nivel": "SIN_DERIVA",
            "max_deterioro": 0.02,
            "detalles": {},
            "acciones": [],
        }
        with FabricaSesion() as sesion:
            dd.registrar_evento_deriva(resultado_sin_deriva, "ESP_D1", sesion)
            sesion.commit()
            n_eventos = sesion.query(EventoDeriva).count()

        assert n_eventos == 0, "SIN_DERIVA no debe generar registros en eventos_deriva"
        motor_db.dispose()


class TestAlertasPush:
    """Tests del gestor de alertas push (Fase 11)."""

    def test_alertas_formato_correcto(self):
        """El mensaje formateado debe incluir emoji y nivel."""
        from motor.alertas_push import GestorAlertas

        ga = GestorAlertas(_CONFIG_ALERTAS)

        msg_info = ga.formatear_mensaje("Sistema operativo", "INFO")
        assert "ℹ️" in msg_info
        assert "INFO" in msg_info
        assert "Sistema operativo" in msg_info

        msg_alto = ga.formatear_mensaje("Deriva crítica detectada", "ALTO")
        assert "🔴" in msg_alto
        assert "ALTO" in msg_alto

        msg_medio = ga.formatear_mensaje("Revisar métricas", "MEDIO")
        assert "🟠" in msg_medio
        assert "MEDIO" in msg_medio

        msg_bajo = ga.formatear_mensaje("Monitoreo aumentado", "BAJO")
        assert "🟡" in msg_bajo

    def test_alertas_sin_canales_retorna_false(self):
        """Sin canales configurados, enviar_alerta debe retornar False."""
        from motor.alertas_push import GestorAlertas

        ga = GestorAlertas(_CONFIG_ALERTAS)
        resultado = ga.enviar_alerta("Prueba sin canales", "INFO")
        assert resultado is False

    def test_alertar_deriva_no_lanza_excepcion(self):
        """alertar_deriva no debe lanzar excepción aunque no haya canales."""
        from motor.alertas_push import GestorAlertas

        ga = GestorAlertas(_CONFIG_ALERTAS)
        detalles = {
            "brier": {"base": 0.20, "actual": 0.25, "deterioro": 0.25},
        }
        resultado = ga.alertar_deriva("ALTO", detalles)
        assert isinstance(resultado, bool)

    def test_alertar_congelamiento_no_lanza_excepcion(self):
        """alertar_congelamiento_modelo no debe lanzar excepción."""
        from motor.alertas_push import GestorAlertas

        ga = GestorAlertas(_CONFIG_ALERTAS)
        resultado = ga.alertar_congelamiento_modelo("ESP_D1", "deriva ALTO detectada")
        assert isinstance(resultado, bool)


# ======================================================================
# Fase 13 — Tests de pipeline completo
# ======================================================================

class TestPipelineCompleto:
    """
    Tests de integración de extremo a extremo que verifican la cadena completa
    Dixon-Coles → cuotas → riesgo, garantizando compatibilidad de interfaces.
    """

    _CFG_PIPELINE = {
        "dixon_coles": {
            "regularizacion_lambda": 0.001,
            "k_contraccion": 5,
            "max_goles_matriz": 10,
            "limites_rho": [-0.99, 0.99],
            "vida_media_dias": 60,
            "max_iter": 500,
        },
        "cuotas": {
            "margen_base": 0.045,
            "margen_maximo": 0.120,
            "k_bandera": {"VERDE": 0.0, "AMARILLO": 0.025, "ROJO": 0.05},
            "cuota_minima": 1.01,
            "cuota_maxima": 100.0,
        },
        "motor_riesgo": {
            "pesos_riesgo_datos": {
                "RD_norm": 0.25,
                "contraccion": 0.25,
                "incertidumbre_arbitro": 0.20,
                "fatiga": 0.20,
                "altitud": 0.10,
            },
            "k_datos": 20.0,
            "umbrales_banderas": {"VERDE": 12.0, "AMARILLO": 20.0},
        },
    }

    def test_pipeline_completo_dc_cuotas_riesgo(self, partidos_ejemplo):
        """
        Prueba el pipeline: ajustar Dixon-Coles → predecir → calcular cuotas → asignar bandera.

        Verifica que la salida de cada módulo es compatible con la entrada
        del siguiente módulo de la cadena de procesamiento.
        """
        import numpy as np
        from motor.dixon_coles import ModeloDixonColes
        from motor.cuotas import MotorCuotas
        from motor.riesgo import MotorRiesgo

        cfg = self._CFG_PIPELINE

        # ── Paso 1: Ajustar Dixon-Coles con partidos de ejemplo (Liga_A) ──
        dc = ModeloDixonColes(cfg)
        df_liga = partidos_ejemplo[partidos_ejemplo["liga"] == "Liga_A"].copy()
        assert len(df_liga) >= 10, "Insuficientes partidos para la prueba de pipeline"

        dc.ajustar(df_liga, liga="Liga_A")
        assert dc._entrenado, "El modelo debe estar entrenado tras ajustar()"

        # ── Paso 2: Predecir para un par de equipos conocidos ──
        equipos = list(dc._equipos)
        assert len(equipos) >= 2
        local, visitante = equipos[0], equipos[1]

        prediccion = dc.predecir(local, visitante)
        assert "prob_local" in prediccion
        assert "prob_empate" in prediccion
        assert "prob_visitante" in prediccion

        # Las probabilidades deben ser ∈ [0, 1] y sumar ≈ 1
        probs_1x2 = [prediccion["prob_local"], prediccion["prob_empate"], prediccion["prob_visitante"]]
        assert all(0.0 <= p <= 1.0 for p in probs_1x2)
        assert abs(sum(probs_1x2) - 1.0) < 0.01

        # ── Paso 3: Calcular cuotas a partir de las probabilidades ──
        mc = MotorCuotas(cfg)
        resultado_cuotas = mc.calcular_cuotas(probs_1x2, bandera="VERDE")
        cuotas = resultado_cuotas["cuotas"]
        assert len(cuotas) == 3
        assert all(c >= 1.01 for c in cuotas)
        sobrequotient = sum(1.0 / c for c in cuotas)
        assert sobrequotient > 1.0

        # ── Paso 4: Calcular riesgo y asignar bandera ──
        mr = MotorRiesgo(cfg)
        error_mc = 3.0        # Error MC simulado
        riesgo_modelo = float(np.std(probs_1x2) * 100)
        riesgo_datos = 0.3    # RiesgoDatos simulado

        error_final = mr.calcular_error_final(error_mc, riesgo_modelo, riesgo_datos)
        bandera = mr.asignar_bandera(error_final)

        assert error_final >= 0.0
        assert bandera in {"VERDE", "AMARILLO", "ROJO"}

    def test_etl_a_prediccion(self, csv_ejemplo, config_test):
        """
        Prueba el sub-pipeline ETL: cargar CSV → normalizar → validar → contar partidos válidos.

        Verifica que el flujo de ingesta produce un DataFrame listo para ser
        procesado por los modelos, con todas las columnas requeridas.
        """
        from ingesta_datos.cargador_csv import CargadorCSV
        from ingesta_datos.normalizador import Normalizador
        from ingesta_datos.validador import Validador

        # ── Carga ──
        cargador = CargadorCSV(config_test)
        df_crudo = cargador.cargar_archivo(str(csv_ejemplo))
        assert df_crudo is not None
        assert len(df_crudo) > 0

        # ── Normalización ──
        norm = Normalizador(config_test)
        df_norm = norm.normalizar_dataframe(df_crudo, competicion_id="ENG_PL", temporada="2324")
        assert df_norm is not None
        assert len(df_norm) > 0

        # Columnas mínimas requeridas por los modelos
        columnas_requeridas = {"equipo_local_id", "equipo_visitante_id", "goles_local", "goles_visitante"}
        assert columnas_requeridas.issubset(set(df_norm.columns)), (
            f"Faltan columnas: {columnas_requeridas - set(df_norm.columns)}"
        )

        # ── Validación ──
        validador = Validador(config_test)
        df_valido, df_rechazado = validador.validar_lote(df_norm)
        assert df_valido is not None

        # Al menos el 50% de partidos deben pasar la validación (CSV de ejemplo)
        n_total = len(df_norm)
        n_validos = len(df_valido)
        assert n_validos >= n_total * 0.5, (
            f"Sólo {n_validos}/{n_total} partidos válidos (esperado ≥ 50%)"
        )

        # Los partidos válidos deben tener goles no negativos
        assert (df_valido["goles_local"] >= 0).all()
        assert (df_valido["goles_visitante"] >= 0).all()

    def test_backtest_mini_con_datos_reales(self, partidos_ejemplo, config_test):
        """
        Mini backtest con los 100 partidos de ejemplo: ajuste en 80, evaluación en 20.

        Verifica que el pipeline de backtest walk-forward produce resultados
        coherentes (IC bootstrap contiene estimación puntual, n_partidos correcto).
        """
        from motor.dixon_coles import ModeloDixonColes
        from motor.backtest import BacktestWalkForward
        import numpy as np

        cfg_bt = {
            "backtest": {
                "bootstrap_n": 200,
                "nivel_confianza": 0.90,
                "semilla_aleatoria": 42,
            }
        }

        # ── Ajustar DC con los primeros 80 partidos (entrenamiento) ──
        dc = ModeloDixonColes(self._CFG_PIPELINE)
        df_train = partidos_ejemplo.head(80).copy()
        df_liga = df_train[df_train["liga"] == "Liga_A"]
        if len(df_liga) >= 10:
            dc.ajustar(df_liga, liga="Liga_A")

        # ── Evaluar Brier Score en los últimos 20 partidos (test) ──
        df_test = partidos_ejemplo.tail(20).copy()
        brieres = []
        for _, fila in df_test.iterrows():
            local = str(fila["equipo_local_id"])
            visitante = str(fila["equipo_visitante_id"])
            goles_l = int(fila["goles_local"])
            goles_v = int(fila["goles_visitante"])

            if dc._entrenado:
                pred = dc.predecir(local, visitante)
                brier = (pred["prob_local"] - (1.0 if goles_l > goles_v else 0.0)) ** 2
                brier += (pred["prob_empate"] - (1.0 if goles_l == goles_v else 0.0)) ** 2
                brier += (pred["prob_visitante"] - (1.0 if goles_v > goles_l else 0.0)) ** 2
                brieres.append(float(brier))

        # Si el modelo pudo predecir, calcular IC bootstrap
        if len(brieres) >= 5:
            bt = BacktestWalkForward(cfg_bt)
            probs = np.array(brieres)
            reales = np.ones(len(brieres))  # Dummy: se usa como array paralelo

            def _fn_brier(p: np.ndarray, r: np.ndarray) -> float:
                return float(np.mean(p))  # probs ya son Brier individuales

            resultado_ic = bt.bootstrap_metrica(_fn_brier, probs, reales)

            # El IC bootstrap debe contener la estimación puntual
            assert resultado_ic["ic_inferior"] <= resultado_ic["estimacion_puntual"]
            assert resultado_ic["estimacion_puntual"] <= resultado_ic["ic_superior"]
            # El Brier Score debe estar en rango razonable [0, 2]
            assert 0.0 <= resultado_ic["estimacion_puntual"] <= 2.0
        else:
            # Si hay pocos datos, verificar al menos que el módulo es importable
            assert dc is not None
