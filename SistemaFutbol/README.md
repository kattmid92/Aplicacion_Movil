# Sistema Probabilístico Profesional de Fútbol v3.0

Sistema completo de estimación probabilística de mercados de fútbol mediante un ensemble de modelos estadísticos (BMA). Genera predicciones calibradas para mercados 1X2, Over/Under, BTTS y marcador exacto con intervalos de confianza y banderas de riesgo.

---

## Características principales

- **3 modelos en ensemble**: Dixon-Coles (1997), Poisson Bivariado Karlis-Ntzoufras, Modelo Bayesiano (PyMC v5)
- **BMA (Bayesian Model Averaging)**: pesos adaptativos por liga y mercado, actualizados semanalmente
- **Motor de riesgo**: bandera VERDE/AMARILLO/ROJO por predicción, basada en incertidumbre de datos + modelo + MC
- **Motor de cuotas**: Power Method (Štrumbelj 2014) con margen ajustado por riesgo
- **Backtest walk-forward** con bootstrap IC al 95% y criterios automáticos de promoción a producción
- **Panel en vivo**: recalibración heurística de probabilidades durante el partido
- **Simulador What-If**: ajuste interactivo de parámetros (Elo, xG, fatiga, ventaja local)
- **Detector de deriva**: PSI + KS-test con alertas push (Slack / Telegram)
- **Dashboard Streamlit** con 6 páginas interactivas
- Sin APIs externas de pago; datos desde CSV manuales o football-data.co.uk / FBref

---

## Arquitectura

```
┌─────────────────────────────────────────────────────────────┐
│  Fuentes de datos (CSV football-data.co.uk / FBref manual)  │
└────────────────────────┬────────────────────────────────────┘
                         │ ingesta_datos/
                         ▼
┌─────────────────────────────────────────────────────────────┐
│  ETL: carga → normalización → validación → feature store    │
│  motor/etl.py + motor/features.py + motor/almacen_features  │
└────────────────────────┬────────────────────────────────────┘
                         │
                         ▼
┌──────────────┐  ┌──────────────────┐  ┌──────────────────┐
│ Dixon-Coles  │  │ Poisson Bivariado │  │ Modelo B (PyMC5) │
└──────┬───────┘  └────────┬─────────┘  └────────┬─────────┘
       └──────────────────►▼◄──────────────────────┘
                    ┌──────────────┐
                    │  Ensemble BMA│
                    │ ensamble_bma │
                    └──────┬───────┘
                           │
              ┌────────────┴────────────┐
              ▼                         ▼
     ┌──────────────┐         ┌──────────────────┐
     │ Motor Riesgo │         │  Motor Cuotas    │
     └──────┬───────┘         └────────┬─────────┘
            └────────────┬─────────────┘
                         ▼
              ┌──────────────────────┐
              │   API FastAPI / DB   │
              └──────────┬───────────┘
                         ▼
              ┌──────────────────────┐
              │ Dashboard Streamlit  │
              └──────────────────────┘
```

---

## Estructura del proyecto

```
SistemaFutbol/
├── main.py                    # API FastAPI — health check en /salud
├── app_streamlit.py           # Dashboard Streamlit — 6 páginas
├── config.yaml                # Parámetros centralizados de todos los módulos
├── config.test.yaml           # Config para tests (SQLite :memory:, N_MC mínimo)
├── Makefile                   # Comandos de gestión del proyecto
├── docker-compose.yml         # Orquestación: db, api, tablero, programador
├── Dockerfile                 # Imagen Python 3.12-slim multi-stage
├── requirements.txt           # Dependencias con versiones fijas
├── .env.example               # Variables de entorno de ejemplo
│
├── ingesta_datos/             # Pipeline ETL de entrada de datos
│   ├── cargador_csv.py        # Carga CSV (auto-detect sep/encoding, SHA-256)
│   ├── normalizador.py        # 100+ aliases de equipos, parseo de fechas
│   ├── validador.py           # Reglas duras de rechazo + flags suaves
│   ├── programador.py         # Escaneo de archivos nuevos y ejecución ETL
│   └── scraper_respaldo.py    # Descarga CSVs de football-data.co.uk (16 ligas)
│
├── motor/                     # Núcleo del sistema
│   ├── base_datos.py          # ORM SQLAlchemy 2.0 — 11 tablas
│   ├── almacen_features.py    # CRUD del feature store
│   ├── etl.py                 # Coordinador ETL → base de datos
│   ├── features.py            # ~60 features por partido (Elo, fatiga, xG, H2H…)
│   ├── estimador_xg.py        # Estimación de xG cuando no está disponible
│   ├── dixon_coles.py         # Modelo Dixon-Coles con decay temporal exponencial
│   ├── poisson_bivariado.py   # Modelo Karlis-Ntzoufras (Poisson bivariado)
│   ├── modelo_b.py            # Modelo Bayesiano jerárquico (PyMC v5)
│   ├── ensamble_bma.py        # BMA — combinación ponderada de modelos
│   ├── marcador_exacto.py     # Probabilidades de marcador exacto
│   ├── montecarlo.py          # Simulador MC para intervalos de confianza
│   ├── calibracion.py         # Calibración isotónica / sigmoide / beta
│   ├── riesgo.py              # Motor de riesgo — banderas VERDE/AMARILLO/ROJO
│   ├── cuotas.py              # Motor de cuotas — Power Method
│   ├── deriva.py              # Detector de deriva PSI + KS-test
│   ├── alertas_push.py        # Alertas Slack / Telegram (sync + async)
│   ├── backtest.py            # Backtest walk-forward con bootstrap IC
│   └── que_pasaria_si.py      # Simulador What-If
│
├── interfaz/
│   └── paginas/               # Páginas del dashboard Streamlit
│       ├── tablero.py         # KPIs de jornada y tabla de predicciones
│       ├── detalle_partido.py # Heatmap marcador, BMA, Risk Engine
│       ├── panel_envivo.py    # Recalibración en tiempo real
│       ├── vista_backtest.py  # Resultados backtest + semáforo de promoción
│       ├── panel_que_pasaria.py # Simulador hipotético What-If
│       └── comparar_modelos.py  # Pesos BMA, diagnósticos Modelo B
│
├── pruebas/                   # Suite de tests
│   ├── conftest.py            # Fixtures: 100 partidos, 10 equipos, Poisson
│   ├── test_etl.py            # Tests del pipeline ETL
│   ├── test_modelos.py        # Tests de los 3 modelos + BMA
│   ├── test_riesgo.py         # Tests del motor de riesgo
│   ├── test_cuotas.py         # Tests del motor de cuotas
│   ├── test_integracion.py    # Tests de integración extremo a extremo
│   └── test_propiedades.py    # Tests de propiedades con Hypothesis
│
└── datos/
    ├── crudos/                # CSVs descargados sin procesar
    ├── procesados/            # CSVs normalizados y validados
    ├── instantaneas/          # Snapshots de modelos entrenados
    └── registros/             # Logs de ejecución ETL
```

---

## Configuración rápida (5 comandos)

```bash
# 1. Clonar el repositorio y entrar al directorio
git clone <url-repo> && cd SistemaFutbol

# 2. Crear entorno virtual e instalar dependencias
make instalar

# 3. Activar el entorno virtual
source .venv/bin/activate        # Linux / macOS
# .venv\Scripts\activate         # Windows

# 4. Configurar variables de entorno
cp .env.example .env
# Editar .env con tus credenciales de base de datos

# 5. Inicializar la base de datos y arrancar los servicios
python -m motor.base_datos --crear
make servir
```

El dashboard estará disponible en `http://localhost:8501` y la API en `http://localhost:8000`.

---

## Comandos `make` disponibles

| Comando | Descripción |
|---------|-------------|
| `make instalar` | Crear entorno virtual e instalar dependencias |
| `make etl` | Ejecutar pipeline ETL completo |
| `make entrenar` | Entrenar los 3 modelos + ensemble BMA |
| `make predecir` | Generar predicciones para la jornada actual |
| `make backtest` | Ejecutar backtest walk-forward con bootstrap IC |
| `make test` | Ejecutar suite de tests con pytest |
| `make test-propiedades` | Ejecutar tests de propiedades con Hypothesis |
| `make lint` | Verificar y formatear código con ruff |
| `make servir` | Levantar API + Dashboard en local |
| `make deploy` | Desplegar todos los servicios con Docker Compose |
| `make limpiar` | Eliminar archivos temporales y caché |
| `make ayuda` | Mostrar todos los comandos disponibles |

---

## Despliegue con Docker

```bash
# Copiar y editar variables de entorno
cp .env.example .env

# Construir y levantar todos los servicios
docker-compose up -d --build

# Ver logs en tiempo real
docker-compose logs -f

# Detener servicios
docker-compose down
```

Servicios disponibles:
- **db**: PostgreSQL 16 en `localhost:5432`
- **api**: FastAPI en `http://localhost:8000` — Docs: `http://localhost:8000/docs`
- **tablero**: Streamlit en `http://localhost:8501`
- **programador**: Contenedor de tareas ETL programadas

---

## Ejecutar el backtest

```bash
# Opción 1: mediante make
make backtest

# Opción 2: directamente
python -m motor.backtest

# Opción 3: desde Python (para personalizar ligas y temporadas)
python - <<'EOF'
import yaml
from motor.backtest import BacktestWalkForward
from motor.base_datos import obtener_motor, obtener_sesion

with open("config.yaml") as f:
    config = yaml.safe_load(f)

motor_db = obtener_motor()
FabricaSesion = obtener_sesion(motor_db)
bt = BacktestWalkForward(config)

with FabricaSesion() as sesion:
    resultado = bt.ejecutar_walk_forward("ESP_D1", ["2324", "2223"], sesion)

print(f"Partidos evaluados: {resultado['n_partidos']}")
crit = resultado.get("criterios_promocion", {})
print(f"Puede promover: {crit.get('puede_promover')}")
EOF
```

---

## Añadir una nueva liga

1. **Descargar datos históricos**:
   ```bash
   python -m ingesta_datos.scraper_respaldo --liga SP1 --temporada 2425
   ```

2. **Agregar la liga a `config.yaml`**:
   ```yaml
   ligas_activas:
     - id: ESP_D2
       nombre: Segunda División (ESP)
       codigo_fd: SP2
   ```

3. **Ejecutar ETL para procesar los datos**:
   ```bash
   make etl
   ```

4. **Entrenar modelos para la nueva liga**:
   ```bash
   python -m motor.dixon_coles --liga ESP_D2
   ```

5. **Verificar rendimiento con backtest**:
   ```bash
   make backtest
   ```

---

## Variables de entorno (`.env`)

```env
# Base de datos PostgreSQL
DB_HOST=localhost
DB_PORT=5432
DB_NAME=futbol_v3
DB_USER=futbol
DB_PASSWORD=cambia_esto

# Alertas push (opcional)
SLACK_WEBHOOK_URL=https://hooks.slack.com/services/...
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=

# Entorno y logging
APP_ENV=development
LOG_LEVEL=INFO
```

---

## Banderas de riesgo

| Bandera | Error final | Margen cuota | Significado |
|---------|-------------|--------------|-------------|
| 🟢 VERDE | ≤ 12.0 pp | +0% | Alta confianza — predicción fiable |
| 🟡 AMARILLO | ≤ 20.0 pp | +2.5% | Confianza media — usar con cautela |
| 🔴 ROJO | > 20.0 pp | +5.0% | Baja confianza — datos o modelo inciertos |

---

## Criterios de promoción a producción (backtest)

El sistema evalúa automáticamente si el modelo está listo para producción:

| Métrica | Criterio |
|---------|----------|
| Brier Score IC sup | < 0.23 |
| Log Loss IC sup | < 0.95 |
| ECE IC sup | < 0.04 |
| ROI IC inf | > -0.02 |
| % VERDE IC inf | > 50% |

---

## Stack tecnológico

| Componente | Tecnología |
|------------|------------|
| Lenguaje | Python 3.12 |
| API | FastAPI + Uvicorn |
| Dashboard | Streamlit |
| Base de datos | PostgreSQL 16 (prod) / SQLite (dev/test) |
| ORM | SQLAlchemy 2.0 |
| Modelado Bayesiano | PyMC v5 + ArviZ |
| Optimización | SciPy (L-BFGS-B, brentq) |
| Visualización | Plotly |
| Tests | pytest + Hypothesis |
| Linting | ruff |
| Contenedores | Docker + Docker Compose |
| CI/CD | GitHub Actions |

---

## Tests

```bash
# Suite completa (>200 tests)
make test

# Tests de propiedades matemáticas con Hypothesis (~3000 ejemplos)
make test-propiedades

# Tests con reporte de cobertura HTML
make test-cov

# Tests de un módulo específico
pytest pruebas/test_modelos.py -v
pytest pruebas/test_integracion.py::TestPipelineCompleto -v
```

---

## Licencia

Uso interno. Todos los derechos reservados.
