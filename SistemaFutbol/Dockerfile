# =============================================================================
# Dockerfile — Sistema Probabilístico de Fútbol v3.0
# Imagen multi-stage basada en Python 3.12-slim
# Stage 1: builder (instala dependencias)
# Stage 2: producción (imagen final liviana)
# =============================================================================

# --- Stage 1: Builder ---
FROM python:3.12-slim AS builder

# Metadatos de la imagen
LABEL maintainer="Sistema Probabilístico de Fútbol v3.0"
LABEL description="Sistema de estimación probabilística de mercados de fútbol"

# Variables de entorno para Python
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Instalar dependencias del sistema necesarias para compilar paquetes
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    gcc \
    g++ \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Crear directorio de trabajo
WORKDIR /app

# Copiar solo requirements primero para aprovechar la caché de Docker
COPY requirements.txt .

# Instalar dependencias en directorio temporal
RUN pip install --upgrade pip && \
    pip install --prefix=/install -r requirements.txt


# --- Stage 2: Producción ---
FROM python:3.12-slim AS produccion

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

# Instalar solo dependencias de runtime
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    && rm -rf /var/lib/apt/lists/*

# Crear usuario no-root para seguridad
RUN groupadd -r futbol && useradd -r -g futbol futbol

WORKDIR /app

# Copiar dependencias instaladas desde el builder
COPY --from=builder /install /usr/local

# Copiar código fuente
COPY . .

# Crear directorios de datos con permisos correctos
RUN mkdir -p datos/crudos datos/procesados datos/instantaneas datos/registros && \
    chown -R futbol:futbol /app

# Cambiar a usuario no-root
USER futbol

# Exponer puertos
EXPOSE 8000 8501

# Comando por defecto: API FastAPI
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "4"]
