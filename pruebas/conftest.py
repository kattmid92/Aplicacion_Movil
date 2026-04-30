"""
Configuración de fixtures para la suite de tests del Sistema Probabilístico de Fútbol v3.0.

Provee fixtures reutilizables para todos los tests:
- config_test: Configuración de prueba embebida, sin archivo local dedicado
- sesion_db: Base de datos SQLite en memoria (sin esquema creado)
- sesion_db_con_esquema: SQLite en memoria con las 13 tablas del sistema creadas
- partidos_ejemplo: DataFrame con 100 partidos ficticios realistas (10 equipos, Poisson)
- features_ejemplo: DataFrame con features calculadas para los partidos ficticios
- csv_ejemplo: Archivo CSV temporal en formato football-data.co.uk
- csv_invalido: Archivo CSV temporal con datos inválidos para tests de rechazo
- df_normalizado_ejemplo: DataFrame ya normalizado listo para validar
"""

import pytest
import pandas as pd
import numpy as np
from pathlib import Path
from datetime import datetime, timedelta

# Directorio raíz del proyecto
DIRECTORIO_RAIZ = Path(__file__).parent.parent


@pytest.fixture(scope="session")
def config_test() -> dict:
    """
    Retorna la configuración de prueba reducida.

    Retorna:
        Diccionario con configuración reducida para tests (SQLite, N_MC mínimo)
    """
    return {
        "base_datos": {"url": "sqlite:///:memory:"},
        "ensamble": {"peso_minimo": 0.05},
        "montecarlo": {
            "N_min": 200,
            "N_max": 10_000,
            "error_objetivo_pp": 3.0,
            "epsilon_estable": 0.10,
        },
        "motor_riesgo": {
            "pesos_riesgo_datos": {
                "RD_norm": 0.25,
                "contraccion": 0.25,
                "incertidumbre_arbitro": 0.20,
                "fatiga": 0.20,
                "altitud": 0.10,
            },
            "umbrales_banderas": {
                "VERDE": 12.0,
                "AMARILLO": 20.0,
            },
        },
        "cuotas": {
            "margen_base": 0.045,
            "margen_maximo": 0.12,
        },
        "dixon_coles": {
            "limites_rho": [-0.99, 0.99],
        },
        "en_vivo": {
            "factor_roja": {
                0: 1.00,
                1: 0.85,
                2: 0.70,
                3: 0.55,
            },
        },
        "etl": {
            "directorio_crudos": "datos/incremental/2026/football_data",
            "verificar_hash": True,
            "percentil_atipico": 99,
        },
    }


@pytest.fixture(scope="function")
def sesion_db(config_test):
    """
    Crea una sesión de base de datos SQLite en memoria para tests aislados.

    Cada test obtiene una base de datos limpia e independiente.
    Se destruye automáticamente al finalizar el test.
    NO crea el esquema de tablas (usar sesion_db_con_esquema para eso).

    Retorna:
        Sesión SQLAlchemy activa con SQLite en memoria
    """
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    motor = create_engine("sqlite:///:memory:", echo=False)
    Sesion = sessionmaker(bind=motor)
    sesion = Sesion()

    yield sesion

    sesion.close()
    motor.dispose()


@pytest.fixture(scope="function")
def sesion_db_con_esquema(config_test):
    """
    Crea una sesión de base de datos SQLite en memoria con las 13 tablas del sistema.

    Cada test obtiene una base de datos limpia con el esquema completo.
    Se destruye automáticamente al finalizar el test.

    Retorna:
        Sesión SQLAlchemy activa con SQLite en memoria y esquema creado
    """
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from motor.base_datos import crear_todas_tablas

    motor = create_engine("sqlite:///:memory:", echo=False)
    crear_todas_tablas(motor)
    Sesion = sessionmaker(bind=motor)
    sesion = Sesion()

    yield sesion

    sesion.close()
    motor.dispose()


@pytest.fixture(scope="session")
def partidos_ejemplo() -> pd.DataFrame:
    """
    Genera DataFrame con 100 partidos ficticios realistas para tests de modelos.

    Los partidos cubren:
    - 3 ligas ficticias: 'Liga_A', 'Liga_B', 'Liga_C'
    - 10 equipos por liga (IDs numéricos para compatibilidad ORM)
    - Temporada completa 2022-2024
    - Goles con distribución Poisson(lambda_l=1.5, lambda_v=1.1)
    - Córners con distribución Poisson(lambda_l=5.5, lambda_v=4.5)
    - Amarillas con distribución Poisson(lambda_l=1.8, lambda_v=2.0)
    - Columnas en formato ORM: equipo_local_id, equipo_visitante_id, fecha_utc

    Retorna:
        DataFrame con columnas estándar del sistema (ORM-compatible)
    """
    rng = np.random.default_rng(42)
    n_partidos = 100

    ligas = ["Liga_A", "Liga_B", "Liga_C"]
    # 10 equipos por liga con IDs únicos tipo ORM
    equipos_por_liga = {
        "Liga_A": [f"liga_a_equipo_{i:02d}" for i in range(1, 11)],
        "Liga_B": [f"liga_b_equipo_{i:02d}" for i in range(1, 11)],
        "Liga_C": [f"liga_c_equipo_{i:02d}" for i in range(1, 11)],
    }

    filas = []
    fecha_inicio = datetime(2022, 8, 1)

    for i in range(n_partidos):
        liga = ligas[i % len(ligas)]
        equipos = equipos_por_liga[liga]
        indices = rng.choice(len(equipos), size=2, replace=False)
        local_id = equipos[indices[0]]
        visitante_id = equipos[indices[1]]

        # Lambdas por equipo (fuerza de ataque/defensa simplificada)
        lambda_local = float(rng.uniform(0.8, 2.2))
        lambda_visitante = float(rng.uniform(0.6, 1.8))

        # Goles con distribución Poisson(1.5 / 1.1) aproximada por lambdas individuales
        goles_local = int(rng.poisson(lambda_local))
        goles_visitante = int(rng.poisson(lambda_visitante))

        # xG proporcional a lambda con ruido gaussiano
        xg_local = float(max(0.1, lambda_local + rng.normal(0.0, 0.3)))
        xg_visitante = float(max(0.1, lambda_visitante + rng.normal(0.0, 0.3)))

        # Córners: Poisson(5.5) local, Poisson(4.5) visitante
        corners_local = int(rng.poisson(5.5))
        corners_visitante = int(rng.poisson(4.5))

        # Amarillas: Poisson(1.8) local, Poisson(2.0) visitante
        amarillas_local = int(rng.poisson(1.8))
        amarillas_visitante = int(rng.poisson(2.0))

        # Cuotas simuladas
        prob_local = float(rng.uniform(0.25, 0.60))
        prob_empate = float(rng.uniform(0.20, 0.35))
        prob_visitante = max(0.05, 1.0 - prob_local - prob_empate)
        total = prob_local + prob_empate + prob_visitante
        prob_local /= total
        prob_empate /= total
        prob_visitante /= total

        fecha = fecha_inicio + timedelta(days=i * 7 + int(rng.integers(0, 4)))

        filas.append({
            # Columnas ORM-compatible (usadas por modelos y tests de integración)
            "fecha_utc":           fecha,
            "equipo_local_id":     local_id,
            "equipo_visitante_id": visitante_id,
            "goles_local":         goles_local,
            "goles_visitante":     goles_visitante,
            "xg_local":            round(xg_local, 2),
            "xg_visitante":        round(xg_visitante, 2),
            "corners_local":       corners_local,
            "corners_visitante":   corners_visitante,
            "amarillas_local":     amarillas_local,
            "amarillas_visitante": amarillas_visitante,
            # Columnas legibles para compatibilidad con tests existentes
            "liga":                liga,
            "local":               local_id,
            "visitante":           visitante_id,
            "fecha":               fecha,
            "cuota_local":         round(1.0 / prob_local * 1.05, 2),
            "cuota_empate":        round(1.0 / prob_empate * 1.05, 2),
            "cuota_visitante":     round(1.0 / prob_visitante * 1.05, 2),
            "altitud_m":           int(rng.choice([0, 500, 1000, 2000, 3000])),
        })

    df = pd.DataFrame(filas)
    df["fecha_utc"] = pd.to_datetime(df["fecha_utc"])
    df["fecha"] = df["fecha_utc"]
    return df.sort_values("fecha_utc").reset_index(drop=True)


@pytest.fixture(scope="session")
def features_ejemplo(partidos_ejemplo) -> pd.DataFrame:
    """
    Genera DataFrame con features calculadas para los 100 partidos de ejemplo.

    Retorna:
        DataFrame con features estándar del sistema para tests de modelos
    """
    rng = np.random.default_rng(42)
    n = len(partidos_ejemplo)

    features = partidos_ejemplo[["fecha_utc", "liga", "equipo_local_id", "equipo_visitante_id"]].copy()
    features = features.rename(columns={"equipo_local_id": "local", "equipo_visitante_id": "visitante"})
    features["fecha"] = features["fecha_utc"]
    features["elo_local"] = rng.uniform(1400, 1600, n)
    features["elo_visitante"] = rng.uniform(1350, 1580, n)
    features["fatiga_local"] = rng.uniform(0.0, 0.8, n)
    features["fatiga_visitante"] = rng.uniform(0.0, 0.8, n)
    features["xg_ataque_local"] = rng.uniform(0.8, 2.2, n)
    features["xg_defensa_local"] = rng.uniform(0.6, 1.8, n)
    features["xg_ataque_visitante"] = rng.uniform(0.7, 2.0, n)
    features["xg_defensa_visitante"] = rng.uniform(0.5, 1.7, n)
    features["momento_local"] = rng.uniform(-1.0, 1.0, n)
    features["momento_visitante"] = rng.uniform(-1.0, 1.0, n)
    features["h2h_local"] = rng.uniform(0.2, 0.6, n)
    features["factor_altitud"] = partidos_ejemplo["altitud_m"] / 1500.0

    return features


@pytest.fixture(scope="function")
def csv_ejemplo(tmp_path) -> Path:
    """
    Crea un archivo CSV temporal en formato football-data.co.uk con datos válidos.

    Contiene 10 partidos de ejemplo con las columnas mínimas requeridas más
    algunas estadísticas opcionales (corners, tarjetas, árbitro).

    Retorna:
        Path al archivo CSV temporal (se elimina automáticamente al finalizar el test)
    """
    contenido = (
        "Date,HomeTeam,AwayTeam,FTHG,FTAG,HC,AC,HY,AY,HR,AR,Referee\n"
        "12/08/2023,Arsenal,Nottingham Forest,2,1,7,3,1,2,0,0,M.Oliver\n"
        "12/08/2023,Bournemouth,West Ham,1,1,5,6,2,1,0,0,C.Kavanagh\n"
        "12/08/2023,Everton,Fulham,0,1,4,8,3,1,0,0,S.Attwell\n"
        "13/08/2023,Manchester City,Newcastle,1,0,8,2,1,3,0,1,A.Taylor\n"
        "13/08/2023,Brighton,Luton,4,1,6,4,0,2,0,0,P.Bankes\n"
        "13/08/2023,Chelsea,Liverpool,1,1,5,7,2,1,1,0,M.Dean\n"
        "14/08/2023,Brentford,Tottenham,2,2,4,5,1,2,0,0,D.Coote\n"
        "14/08/2023,Wolves,Manchester Utd,1,0,3,6,2,3,0,1,J.Moss\n"
        "19/08/2023,Crystal Palace,Arsenal,0,1,4,6,2,1,0,0,M.Oliver\n"
        "19/08/2023,Sheffield Utd,Crystal Palace,2,1,5,3,1,1,0,0,G.Scott\n"
    )
    ruta = tmp_path / "E0_2324.csv"
    ruta.write_text(contenido, encoding="utf-8")
    return ruta


@pytest.fixture(scope="function")
def csv_invalido(tmp_path) -> Path:
    """
    Crea un archivo CSV temporal con datos inválidos para tests de validación.

    Contiene filas con:
    - Goles negativos
    - Fechas inválidas
    - Mismo equipo en local y visitante
    - Filas duplicadas

    Retorna:
        Path al archivo CSV temporal
    """
    contenido = (
        "Date,HomeTeam,AwayTeam,FTHG,FTAG,Referee\n"
        "12/08/2023,Arsenal,Chelsea,2,1,M.Oliver\n"         # fila válida
        "12/08/2023,Liverpool,Liverpool,1,0,C.Kavanagh\n"  # mismo equipo
        "13/08/2023,Everton,Fulham,-1,1,S.Attwell\n"        # goles negativos
        "invalida,Manchester City,Newcastle,1,0,A.Taylor\n"  # fecha inválida
        "12/08/2023,Arsenal,Chelsea,2,1,M.Oliver\n"         # duplicado
    )
    ruta = tmp_path / "csv_invalido.csv"
    ruta.write_text(contenido, encoding="utf-8")
    return ruta


@pytest.fixture(scope="function")
def df_normalizado_ejemplo() -> pd.DataFrame:
    """
    Genera DataFrame ya normalizado (como si hubiera pasado por el normalizador).

    Útil para tests del validador que esperan datos ya normalizados.

    Retorna:
        DataFrame con columnas del esquema estándar listo para validar
    """
    from datetime import timezone

    filas = [
        {
            "fecha_utc": datetime(2023, 8, 12, tzinfo=timezone.utc),
            "equipo_local_id": "arsenal",
            "equipo_visitante_id": "chelsea",
            "goles_local": 2,
            "goles_visitante": 1,
            "competicion_id": "ENG_PL",
            "temporada": "2324",
            "arbitro": "M.Oliver",
        },
        {
            "fecha_utc": datetime(2023, 8, 13, tzinfo=timezone.utc),
            "equipo_local_id": "manchester_city",
            "equipo_visitante_id": "newcastle",
            "goles_local": 1,
            "goles_visitante": 0,
            "competicion_id": "ENG_PL",
            "temporada": "2324",
            "arbitro": "A.Taylor",
        },
        {
            "fecha_utc": datetime(2023, 8, 14, tzinfo=timezone.utc),
            "equipo_local_id": "liverpool",
            "equipo_visitante_id": "bournemouth",
            "goles_local": 3,
            "goles_visitante": 1,
            "competicion_id": "ENG_PL",
            "temporada": "2324",
            "arbitro": None,
        },
    ]
    return pd.DataFrame(filas)
