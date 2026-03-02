"""
Punto de entrada principal de la API REST del Sistema Probabilístico de Fútbol v3.0.

Expone endpoints FastAPI para:
- Health check del sistema
- Predicciones de partidos
- Consulta de cuotas y mercados
- Estado del modelo y calibración
"""

from fastapi import FastAPI
from fastapi.responses import JSONResponse
import datetime

# Crear aplicación FastAPI
app = FastAPI(
    title="Sistema Probabilístico de Fútbol v3.0",
    description="API REST para predicciones probabilísticas de mercados de fútbol",
    version="3.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)


@app.get("/", response_class=JSONResponse)
async def raiz():
    """Endpoint raíz que confirma que la API está activa."""
    return {
        "sistema": "Sistema Probabilístico de Fútbol v3.0",
        "estado": "activo",
        "version": "3.0.0",
        "timestamp": datetime.datetime.utcnow().isoformat(),
    }


@app.get("/salud", response_class=JSONResponse)
async def health_check():
    """
    Endpoint de health check para verificar el estado del sistema.

    Devuelve el estado de los componentes principales:
    - API: estado de la aplicación FastAPI
    - Base de datos: conectividad con PostgreSQL/SQLite
    - Modelos: disponibilidad de los modelos entrenados
    """
    return {
        "estado": "saludable",
        "componentes": {
            "api": "ok",
            "base_datos": "pendiente",
            "modelos": "pendiente",
        },
        "timestamp": datetime.datetime.utcnow().isoformat(),
    }


@app.get("/prediccion/{partido_id}", response_class=JSONResponse)
async def obtener_prediccion(partido_id: str):
    """
    Obtiene la predicción probabilística para un partido dado.

    Parámetros:
        partido_id: Identificador único del partido

    Devuelve:
        Probabilidades para mercados 1X2, BTTS, Over/Under y cuotas ajustadas
    """
    raise NotImplementedError("Pendiente de implementar")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
