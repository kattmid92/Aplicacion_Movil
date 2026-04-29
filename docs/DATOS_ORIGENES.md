# Datos y origenes

## Politica

- Historicos congelados: hasta `2025-12-31`.
- Incremental vigente: `datos/incremental/2026/`.
- Los scrapers no deben redescargar historico completo por defecto.
- Para historico completo usar parametros explicitos: `--historico-completo`, `--temporada`, `--desde` o `--hasta`.
- Clave canonica de deduplicacion: `fecha`, `liga`, `local`, `visitante`, `fuente`.
- Para fusion entre fuentes se normalizan equipos y se conserva el registro con mas campos completos; ante empate gana la fuente prioritaria.

## Catalogo

| Script | Fuente | Informacion | Ligas | Frecuencia recomendada | Output | Estado | Prioridad producto |
|---|---|---|---|---|---|---|---|
| `ingesta_datos/scraper_respaldo.py` (`football_data_historico`) | football-data.co.uk | CSV historico e incremental con resultados, cuotas, tarjetas, corners | Top Europa + Portugal/Eredivisie/Belgica si existe soporte | Incremental semanal; historico solo manual | `datos/historicos/football_data/`, `datos/incremental/2026/football_data/` | activo | Top Europa |
| `scripts/datos/actualizar_fixtures_restantes.py` (`espn_fixtures`) | ESPN Site API | Fixtures, estado, venue, arbitro, links | Top Europa, UEFA, Liga 1 Peru, Libertadores, Sudamericana y secundarias soportadas | Diario | `datos/procesados/fixtures_restantes.csv`, `datos/cache/fixtures_restantes.json` | activo | Top Europa + Peru/Sudamerica |
| `scrapers/tabla_espn.py` (`espn_tablas`) | ESPN Site API | Tablas de posiciones y factor de motivacion | Ligas ESPN configuradas | Diario o antes de jornada | `datos/cache/tabla/*.json` | activo | Top Europa + Peru/Sudamerica |
| `scripts/datos/descargar_api_historicos.py` (`api_football_live`) | API-Football | Resultados de copas y ligas no cubiertas por football-data | Champions, Europa League, Libertadores, Sudamericana, Liga 1 Peru | Incremental 2026; historico solo explicito | `datos/historicos/api_football/`, `datos/incremental/2026/api_football/`, `datos/cache/api_football_historico/` | fallback | Peru/Sudamerica + UEFA |
| `scripts/datos/actualizar_datos.py` | football-data.co.uk + API-Football | Actualizacion incremental y reentrenamiento opcional | Mismo alcance que football-data/API-Football | Semanal o bajo demanda | `datos/incremental/2026/`, modelos/reportes generados | activo | Top Europa + Peru/Sudamerica |
| `scrapers/understat.py` (`understat_xg`) | Understat | xG por equipo/partido | Top 5 Europa | Semanal; historico solo explicito | Cache/modelo xG interno | activo | Top Europa |
| `scrapers/fbref.py` (`fbref_xg`) | FBref | xG fallback para ligas sin Understat | Championship, Eredivisie, Primeira Liga y secundarias | Semanal; historico solo explicito | Cache/modelo xG interno | fallback | Secundarias |
| `scrapers/clima.py` | Open-Meteo | Lluvia/viento por ciudad y fecha | Cualquier fixture con ciudad | Por fixture | `datos/cache/clima/*.json` | activo | Todas |
| `scrapers/lesiones_espn.py` | ESPN | Lesiones por equipo | Ligas ESPN con pagina de injuries | Antes de jornada | Integracion con `motor/importancia_jugadores.py` | fallback | Top Europa |

## Datos movidos

- `datos/historicos/football_data/`: CSVs cerrados por temporada hasta `2425`.
- `datos/incremental/2026/football_data/`: CSVs de temporada `2526`.
- `datos/historicos/api_football/`: historicos consolidados de copas/Liga 1.
- `datos/cache/api_football_historico/`: JSON crudos regenerables de API-Football.

Los artefactos tracked que ya tenian cambios locales antes del cleanup se mantienen en su ubicacion actual para no mezclar cambios generados en este commit.
