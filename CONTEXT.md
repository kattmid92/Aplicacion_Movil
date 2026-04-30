# CONTEXT: FutbolIA

Actualizado: 2026-04-29

## Estado actual

Proyecto limpio orientado a producto web:

- Backend: `main.py` con FastAPI y rutas `/api/v1`.
- Frontend: `web/` con Next.js 14, Tailwind, NextAuth, dashboard y pantallas PRO/admin.
- Datos: historico congelado en `datos/historico_cerrado/` e incremental vivo en `datos/incremental/2026/`.
- Streamlit, interfaz legacy y mobile fueron retirados.
- Beta: registro solo email/password, acceso completo para testers y pagos desactivados hasta validar demanda.

## Prioridad de ligas

1. Top Europa: Premier League, La Liga, Serie A, Bundesliga, Ligue 1, Champions League, Europa League.
2. Peru y Sudamerica: Liga 1 Peru, Copa Libertadores, Copa Sudamericana.
3. Secundarias: Portugal, Eredivisie, Belgica, MLS, Mexico, Brasil y otras solo si ya estan soportadas.

## Carpetas clave

```text
motor/                          # Predictor, modelos y features
ingesta_datos/                  # CSV football-data, normalizacion y validacion
scrapers/                       # Fuentes activas/fallback
scripts/datos/                  # Entrenamiento y actualizacion diaria
web/                            # Next.js 14 + Tailwind
datos/historico_cerrado/        # Cerrado hasta 2025-12-31
datos/incremental/2026/         # Descargas y actualizaciones del anio actual
datos/cache/                    # Regenerable
datos/procesados/               # Salidas consolidadas
datos/modelos/                  # Modelos entrenados
datos/reportes/                 # Backtest y metricas
docs/DATOS_ORIGENES.md          # Catalogo de fuentes
```

## Scrapers y fuentes

Activos:

- `football_data_historico`: CSV football-data para ligas europeas soportadas.
- `espn_fixtures`: fixtures, estado, venue y metadatos.
- `espn_tablas`: posiciones y motivacion.
- `understat_xg`: xG Top 5 Europa.
- `api_football_live`: fallback para UEFA, Peru y Sudamerica.
- `clima_open_meteo`: clima por ciudad/fixture.
- `lesiones_espn`: fallback para ausencias.

Eliminado:

- `scrapers/fbref.py`: duplicaba xG, era fragil y queda reemplazado por Understat/proxy CSV/fallback documentado.

## Politica de datos

- `datos/historico_cerrado/`: no debe ser modificado por scrapers normales.
- `datos/incremental/2026/`: destino por defecto de descargas 2026.
- Deduplicacion canonica: `fecha`, `liga`, `local`, `visitante`, `fuente`.
- Si hay duplicados, se conserva el registro mas completo o la fuente prioritaria.

## Usuarios y beta

- Registro publico: email/password.
- Sin OAuth Google.
- Local: usuarios en `datos/base_datos.db`.
- Produccion: usuarios en la base configurada por `DATABASE_URL` o `FUTBOLIA_DATABASE_URL`.
- Testers normales: acceso efectivo `pro` por `producto.beta.acceso_total=true`.
- Admin: solo rol `admin`; protegido en frontend y backend.
- Pagos: endpoints y webhook quedan preparados, pero no visibles ni activos mientras `producto.pagos.activo=false`.

## Comandos

```powershell
# Backend
.venv\Scripts\python.exe -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload

# Frontend
cd web
npm run dev

# Full local
make servir

# Entrenamiento incremental
.venv\Scripts\python.exe scripts\datos\descargar_y_entrenar.py --solo-actual
```

## Verificacion esperada

```powershell
.venv\Scripts\python.exe -m py_compile main.py
.venv\Scripts\python.exe -c "import motor; print('OK')"
.venv\Scripts\pytest.exe pruebas -q
docker compose config --quiet
cd web; npm run build
```
