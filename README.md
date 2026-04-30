# FutbolIA

Sistema de prediccion de futbol con backend FastAPI, frontend Next.js y pipeline de datos incremental.

## Prioridad de producto

1. Top Europa: Premier League, La Liga, Serie A, Bundesliga, Ligue 1, Champions League, Europa League.
2. Peru y Sudamerica: Liga 1 Peru, Copa Libertadores, Copa Sudamericana.
3. Secundarias: Portugal, Eredivisie, Belgica, MLS, Mexico, Brasil y otras solo si ya estan soportadas.

## Estructura principal

```text
01.Probabilidad_futbol/
  main.py                         # API FastAPI
  config.yaml                     # config central de datos, ligas y scrapers
  web/                            # Frontend Next.js 14 + Tailwind + NextAuth
  motor/                          # Modelos, predictor y logica de negocio
  ingesta_datos/                  # Carga CSV, normalizacion y football-data
  scrapers/                       # Fuentes activas/fallback
  scripts/datos/                  # Pipelines operativos
  datos/
    historico_cerrado/            # Base congelada hasta 2025-12-31
    incremental/2026/             # Datos vivos del anio actual
    cache/                        # Cache regenerable
    procesados/                   # Datasets consolidados
    modelos/                      # Modelos entrenados
    reportes/                     # Backtest, validacion y metricas
  docs/
    DATOS_ORIGENES.md             # Catalogo de fuentes
  pruebas/                        # Pytest
```

## Backend

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

Rutas principales:

- `GET /api/v1/health`
- `GET /api/v1/partidos/hoy`
- `GET /api/v1/partidos/proximos`
- `GET /api/v1/partidos/{partido_id}`
- `GET /api/v1/ligas`
- `GET /api/v1/value-picks`
- `POST /api/v1/auth/register`
- `POST /api/v1/auth/login`
- `POST /api/v1/subscriptions/create`

## Frontend

```powershell
cd web
npm install
npm run dev
```

Frontend local: `http://localhost:3000`.

Variables relevantes:

```env
NEXT_PUBLIC_API_URL=http://localhost:8000
BACKEND_URL=http://backend:8000
NEXTAUTH_URL=http://localhost:3000
NEXTAUTH_SECRET=
NEXT_PUBLIC_MERCADOPAGO_PUBLIC_KEY=
MERCADOPAGO_ACCESS_TOKEN=
```

## Beta, usuarios y pagos

- El registro es solo con email/password; no hay login directo con Google.
- En local los usuarios se guardan en `datos/base_datos.db`.
- En produccion se guardan en la base definida por `DATABASE_URL` o `FUTBOLIA_DATABASE_URL`.
- Durante la beta `producto.beta.acceso_total=true`: todos los usuarios normales ven funciones completas.
- El admin queda separado y se crea con `POST /auth/bootstrap-admin`.
- Los pagos estan preparados con Mercado Pago, pero desactivados por `producto.pagos.activo=false`.

## Datos y scrapers

- Los historicos hasta `2025-12-31` viven en `datos/historico_cerrado/`.
- Los scrapers normales escriben en `datos/incremental/2026/`.
- No se redescarga historico completo por defecto.
- Para forzar historico hay que pasar parametros explicitos como `--temporada`, `--desde`, `--hasta` o `--forzar`.
- La deduplicacion usa la clave canonica `fecha`, `liga`, `local`, `visitante`, `fuente`.

Mas detalle: `docs/DATOS_ORIGENES.md`.

## Comandos utiles

```powershell
make api
make web
make servir
make entrenar
```

## Verificacion

```powershell
.venv\Scripts\python.exe -m py_compile main.py
.venv\Scripts\python.exe -c "import motor; print('OK')"
.venv\Scripts\ruff.exe check .
.venv\Scripts\pytest.exe pruebas -q
docker compose config --quiet
```
