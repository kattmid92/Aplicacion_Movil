@echo off
REM iniciar_api.bat — Levanta la API FastAPI en http://localhost:8000
REM Ejecutar desde cualquier ubicacion. El script resuelve la raiz del proyecto.

set "PROJECT_ROOT=%~dp0..\.."
cd /d "%PROJECT_ROOT%"

echo Iniciando API REST en http://localhost:8000
echo Documentacion en http://localhost:8000/docs
echo Presiona Ctrl+C para detener.
echo.

.venv\Scripts\python -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload
