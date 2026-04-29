@echo off
REM INICIAR_SISTEMA.bat — Levanta todo el sistema de prediccion de futbol
REM Ejecutar desde cualquier ubicacion. El script resuelve la raiz del proyecto.

set "PROJECT_ROOT=%~dp0..\.."
cd /d "%PROJECT_ROOT%"

echo ============================================================
echo  SISTEMA PROBABILISTICO DE FUTBOL v4.0
echo ============================================================
echo.

REM Liberar puertos si hay procesos viejos
echo [0/3] Liberando puertos 8000 y 8501...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8000 " ^| findstr LISTENING 2^>nul') do (
    taskkill /PID %%a /F >nul 2>&1
)
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8501 " ^| findstr LISTENING 2^>nul') do (
    taskkill /PID %%a /F >nul 2>&1
)
timeout /t 1 /nobreak > nul
echo.

echo [1/3] Actualizando fixtures en segundo plano...
start /B "" .venv\Scripts\python scripts\datos\actualizar_fixtures_restantes.py > logs\fixtures_update.log 2>&1
echo.

echo [2/3] Iniciando API REST en http://localhost:8000 ...
start "FutbolIA API" cmd /k "cd /d ""%PROJECT_ROOT%"" && .venv\Scripts\python -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload"
timeout /t 3 /nobreak > nul

echo [3/3] Iniciando Dashboard en http://localhost:8501 ...
start "FutbolIA Dashboard" cmd /k "cd /d ""%PROJECT_ROOT%"" && .venv\Scripts\python -m streamlit run app_streamlit.py --server.port 8501"

echo.
echo ============================================================
echo  SERVICIOS ACTIVOS:
echo    API:       http://localhost:8000
echo    Docs API:  http://localhost:8000/docs
echo    Dashboard: http://localhost:8501
echo ============================================================
echo.
echo Fixtures actualizandose en segundo plano (ver logs\fixtures_update.log)
echo.
pause
