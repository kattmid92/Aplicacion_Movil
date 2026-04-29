@echo off
REM instalar_deps.bat - Prepara .venv e instala dependencias clave del proyecto

setlocal
set "PROJECT_ROOT=%~dp0..\.."
cd /d "%PROJECT_ROOT%"

echo ============================================================
echo  FutbolIA v4.0 - Instalacion de dependencias
echo ============================================================

if not exist ".venv\Scripts\python.exe" (
    echo Creando entorno virtual .venv...
    python -m venv .venv
)

set PYTHON=.venv\Scripts\python.exe

echo.
echo Actualizando pip...
%PYTHON% -m pip install --upgrade pip

echo.
echo Instalando dependencias runtime...
%PYTHON% -m pip install fastapi uvicorn httpx loguru pyyaml python-dotenv streamlit plotly numpy pandas scipy scikit-learn sqlalchemy psycopg2-binary

echo.
echo Instalando dependencias de test y calidad...
%PYTHON% -m pip install pytest pytest-asyncio pytest-cov hypothesis ruff

echo.
echo Verificando instalacion base...
%PYTHON% -c "import fastapi; print('fastapi OK:', fastapi.__version__)"
%PYTHON% -c "import streamlit; print('streamlit OK:', streamlit.__version__)"
%PYTHON% -c "import pytest; print('pytest OK:', pytest.__version__)"

echo.
echo ============================================================
echo  Si quieres el stack completo de modelado:
echo    .venv\Scripts\python.exe -m pip install -r requirements.txt
echo ============================================================
pause
