# =============================================================================
# Makefile — Sistema Probabilístico de Fútbol v3.0
# Comandos de gestión del proyecto
# Uso: make <comando>
# =============================================================================

# Detectar sistema operativo para compatibilidad
ifdef OS
    # Windows
    PYTHON = .venv/Scripts/python
    PIP = .venv/Scripts/pip
    ACTIVATE = .venv/Scripts/activate
else
    # Linux / macOS
    PYTHON = .venv/bin/python
    PIP = .venv/bin/pip
    ACTIVATE = .venv/bin/activate
endif

PYTEST = $(PYTHON) -m pytest
RUFF = $(PYTHON) -m ruff

.PHONY: instalar etl features entrenar predecir backtest test test-propiedades lint servir deploy limpiar ayuda

## instalar: Crear entorno virtual e instalar todas las dependencias
instalar:
	@echo "Creando entorno virtual..."
	python -m venv .venv
	@echo "Instalando dependencias..."
	$(PIP) install --upgrade pip
	$(PIP) install -r requirements.txt
	@echo "Instalación completada. Activa el entorno con: source $(ACTIVATE)"

## etl: Ejecutar pipeline ETL completo (descarga → normalización → validación → features)
etl:
	@echo "Ejecutando pipeline ETL..."
	$(PYTHON) -m motor.etl

## features: Calcular y almacenar features para todos los partidos en la base de datos
features:
	@echo "Calculando features..."
	$(PYTHON) -m motor.features
	@echo "Features calculadas y almacenadas."

## entrenar: Entrenar los 3 modelos + ensemble BMA
entrenar:
	@echo "Entrenando modelos..."
	$(PYTHON) -m motor.dixon_coles
	$(PYTHON) -m motor.poisson_bivariado
	$(PYTHON) -m motor.modelo_b
	$(PYTHON) -m motor.ensamble_bma
	@echo "Entrenamiento completado."

## predecir: Generar predicciones para la jornada actual
predecir:
	@echo "Generando predicciones..."
	$(PYTHON) -c "from motor.montecarlo import ejecutar_predicciones; ejecutar_predicciones()"

## backtest: Ejecutar backtest walk-forward con bootstrap
backtest:
	@echo "Ejecutando backtest..."
	$(PYTHON) -m motor.backtest

## test: Ejecutar suite de tests con pytest
test:
	@echo "Ejecutando tests..."
	$(PYTEST) pruebas/ -v --tb=short

## test-propiedades: Ejecutar tests de propiedades con Hypothesis (property-based testing)
test-propiedades:
	@echo "Ejecutando tests de propiedades con Hypothesis..."
	$(PYTEST) pruebas/test_propiedades.py::TestPropiedadesMatematicas -v --tb=short -s

## test-cov: Ejecutar tests con reporte de cobertura
test-cov:
	@echo "Ejecutando tests con cobertura..."
	$(PYTEST) pruebas/ -v --tb=short --cov=. --cov-report=html --cov-report=term-missing

## lint: Verificar y formatear código con ruff
lint:
	@echo "Verificando código con ruff..."
	$(RUFF) check . --fix
	$(RUFF) format .

## lint-check: Verificar código sin modificar (para CI)
lint-check:
	$(RUFF) check .
	$(RUFF) format --check .

## servir: Levantar API FastAPI + Dashboard Streamlit en local
servir:
	@echo "Iniciando servicios locales..."
	@echo "API en: http://localhost:8000"
	@echo "Dashboard en: http://localhost:8501"
	$(PYTHON) -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload &
	$(PYTHON) -m streamlit run app_streamlit.py --server.port 8501

## deploy: Levantar todos los servicios con Docker Compose
deploy:
	@echo "Desplegando con Docker Compose..."
	docker-compose up --build -d
	@echo "Servicios disponibles:"
	@echo "  API: http://localhost:8000"
	@echo "  Docs: http://localhost:8000/docs"
	@echo "  Dashboard: http://localhost:8501"

## deploy-stop: Detener todos los servicios Docker
deploy-stop:
	docker-compose down

## deploy-logs: Ver logs de los servicios Docker
deploy-logs:
	docker-compose logs -f

## limpiar: Eliminar archivos temporales y caché
limpiar:
	@echo "Limpiando archivos temporales..."
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -name "*.pyc" -delete 2>/dev/null || true
	find . -name "*.pyo" -delete 2>/dev/null || true
	rm -rf .pytest_cache/ .ruff_cache/ htmlcov/ .coverage 2>/dev/null || true
	@echo "Limpieza completada."

## ayuda: Mostrar esta ayuda
ayuda:
	@echo ""
	@echo "Sistema Probabilístico de Fútbol v3.0"
	@echo "======================================"
	@grep -E '^## ' Makefile | sed 's/## /  make /' | sed 's/:/\t/'
	@echo ""

help: ayuda
