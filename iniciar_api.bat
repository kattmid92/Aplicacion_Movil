@echo off
REM iniciar_api.bat — Levanta la API FastAPI en http://localhost:8000
REM Ejecutar desde la raiz de 01.Probabilidad_futbol

echo Iniciando API REST en http://localhost:8000
echo Documentacion en http://localhost:8000/docs
echo Presiona Ctrl+C para detener.
echo.

python -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload
