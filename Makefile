# =============================================================================
# Makefile - Sistema Probabilistico de Futbol v3.0
# Comandos de gestion del proyecto en la raiz 01.Probabilidad_futbol
# Uso: make <comando>
# =============================================================================

ifdef OS
    PYTHON = .venv/Scripts/python
    PIP = .venv/Scripts/pip
    ACTIVATE = .venv/Scripts/activate
    POWERSHELL = powershell -NoProfile -ExecutionPolicy Bypass
else
    PYTHON = .venv/bin/python
    PIP = .venv/bin/pip
    ACTIVATE = .venv/bin/activate
endif

PYTEST = $(PYTHON) -m pytest
RUFF = $(PYTHON) -m ruff
MOBILE_DIR = mobile

.PHONY: instalar etl features entrenar predecir fixtures-restantes backtest test test-propiedades test-cov lint lint-check api web servir deploy deploy-stop deploy-logs mobile-get mobile-run mobile-build limpiar ayuda help

instalar:
	@echo "Creando entorno virtual..."
	python -m venv .venv
	@echo "Instalando dependencias..."
	$(PIP) install --upgrade pip
	$(PIP) install -r requirements.txt
	@echo "Instalacion completada. Activa el entorno con: source $(ACTIVATE)"

etl:
	@echo "Ejecutando pipeline ETL..."
	$(PYTHON) -m motor.etl

features:
	@echo "Calculando features..."
	$(PYTHON) -m motor.features
	@echo "Features calculadas y almacenadas."

entrenar:
	@echo "Entrenando modelos..."
	$(PYTHON) -m motor.dixon_coles
	$(PYTHON) -m motor.poisson_bivariado
	$(PYTHON) -m motor.modelo_b
	$(PYTHON) -m motor.ensamble_bma
	@echo "Entrenamiento completado."

predecir:
	@echo "Generando predicciones..."
	$(PYTHON) -c "from motor.montecarlo import ejecutar_predicciones; ejecutar_predicciones()"

fixtures-restantes:
	@echo "Actualizando fixtures restantes multi-fuente..."
	$(PYTHON) scripts/datos/actualizar_fixtures_restantes.py

backtest:
	@echo "Ejecutando backtest..."
	$(PYTHON) -m motor.backtest

test:
	@echo "Ejecutando tests..."
	$(PYTEST) pruebas/ -v --tb=short

test-propiedades:
	@echo "Ejecutando tests de propiedades con Hypothesis..."
	$(PYTEST) pruebas/test_propiedades.py::TestPropiedadesMatematicas -v --tb=short -s

test-cov:
	@echo "Ejecutando tests con cobertura..."
	$(PYTEST) pruebas/ -v --tb=short --cov=. --cov-report=html --cov-report=term-missing

lint:
	@echo "Verificando codigo con ruff..."
	$(RUFF) check . --fix
	$(RUFF) format .

lint-check:
	$(RUFF) check .
	$(RUFF) format --check .

api:
	@echo "Iniciando API en http://localhost:8000"
	$(PYTHON) -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload

web:
	@echo "Iniciando dashboard en http://localhost:8501"
	$(PYTHON) -m streamlit run app_streamlit.py --server.port 8501

servir:
	@echo "Iniciando servicios locales..."
	@echo "API en: http://localhost:8000"
	@echo "Dashboard en: http://localhost:8501"
ifdef OS
	start "FutbolIA API" cmd /k "$(PYTHON) -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload"
	start "FutbolIA Web" cmd /k "$(PYTHON) -m streamlit run app_streamlit.py --server.port 8501"
else
	$(PYTHON) -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload &
	$(PYTHON) -m streamlit run app_streamlit.py --server.port 8501
endif

mobile-get:
	@echo "Instalando dependencias Flutter..."
	cd $(MOBILE_DIR) && flutter pub get

mobile-run:
	@echo "Ejecutando app Flutter en modo dev..."
	cd $(MOBILE_DIR) && flutter run --dart-define=ENTORNO=dev --dart-define=API_BASE_URL=http://10.0.2.2:8000

mobile-build:
	@echo "Generando appbundle Android..."
	cd $(MOBILE_DIR) && flutter build appbundle --dart-define=ENTORNO=prod --dart-define=API_BASE_URL=https://tu-api-produccion.com

deploy:
	@echo "Desplegando con Docker Compose..."
	docker-compose up --build -d
	@echo "Servicios disponibles:"
	@echo "  API: http://localhost:8000"
	@echo "  Docs: http://localhost:8000/docs"
	@echo "  Dashboard: http://localhost:8501"

deploy-stop:
	docker-compose down

deploy-logs:
	docker-compose logs -f

limpiar:
	@echo "Limpiando archivos temporales..."
ifdef OS
	@$(POWERSHELL) -Command "Get-ChildItem -Path . -Recurse -Directory -Filter __pycache__ -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue; Get-ChildItem -Path . -Recurse -File -Include *.pyc,*.pyo -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue; Remove-Item .pytest_cache,.ruff_cache,htmlcov,.coverage -Recurse -Force -ErrorAction SilentlyContinue; exit 0"
else
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -name "*.pyc" -delete 2>/dev/null || true
	find . -name "*.pyo" -delete 2>/dev/null || true
	rm -rf .pytest_cache/ .ruff_cache/ htmlcov/ .coverage 2>/dev/null || true
endif
	@echo "Limpieza completada."

ayuda:
	@echo ""
	@echo "01.Probabilidad_futbol - Sistema Probabilistico de Futbol v3.0"
	@echo "======================================"
	@echo "  make instalar         Crear entorno virtual e instalar dependencias"
	@echo "  make api              Levantar solo la API FastAPI"
	@echo "  make web              Levantar solo el dashboard Streamlit"
	@echo "  make servir           Levantar API y web"
	@echo "  make etl              Ejecutar pipeline ETL"
	@echo "  make entrenar         Entrenar modelos"
	@echo "  make predecir         Generar predicciones"
	@echo "  make fixtures-restantes Actualizar partidos restantes multi-fuente"
	@echo "  make backtest         Ejecutar backtest"
	@echo "  make test             Ejecutar tests"
	@echo "  make test-propiedades Ejecutar tests de propiedades"
	@echo "  make lint             Ejecutar ruff"
	@echo "  make mobile-get       Instalar dependencias Flutter"
	@echo "  make mobile-run       Correr app Flutter contra backend local"
	@echo "  make mobile-build     Generar AAB Android"
	@echo "  make deploy           Levantar stack Docker"
	@echo "  make limpiar          Limpiar caches y temporales"
	@echo ""

help: ayuda
