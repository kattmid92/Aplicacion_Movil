# Datos y origenes

## Politica

- Historicos congelados: hasta `2025-12-31`.
- Incremental vigente: `datos/incremental/2026/`.
- Los scrapers normales no escriben en `datos/historico_cerrado/`.
- No se redescarga historico completo por defecto.
- Historico completo requiere parametros explicitos: `--temporada`, `--desde`, `--hasta`, `--forzar` o un modo historico dedicado.
- Clave canonica de deduplicacion: `fecha`, `liga`, `local`, `visitante`, `fuente`.
- Antes de deduplicar se normalizan nombres de equipos.
- Ante duplicado se conserva el registro con mas campos completos; ante empate gana la fuente prioritaria.

## Catalogo

| Script | Fuente | Informacion | Ligas | Frecuencia recomendada | Output | Estado | Prioridad producto |
|---|---|---|---|---|---|---|---|
| `ingesta_datos/scraper_respaldo.py` (`football_data_historico`) | football-data.co.uk | Resultados, cuotas, tarjetas y corners en CSV | Top Europa + secundarias soportadas | Semanal incremental; historico solo manual | `datos/historico_cerrado/football_data/`, `datos/incremental/2026/football_data/` | activo | Top Europa |
| `scripts/datos/actualizar_fixtures_restantes.py` (`espn_fixtures`) | ESPN Site API | Fixtures, estado, venue, arbitro y links | Top Europa, UEFA, Liga 1 Peru, Libertadores, Sudamericana | Diario | `datos/procesados/fixtures_restantes.csv`, `datos/cache/fixtures_restantes.json` | activo | Top Europa + Peru/Sudamerica |
| `scrapers/tabla_espn.py` (`espn_tablas`) | ESPN Site API | Posiciones y factor de motivacion | Ligas ESPN configuradas | Diario o antes de jornada | `datos/cache/tabla/*.json` | activo | Top Europa + Peru/Sudamerica |
| `scripts/datos/descargar_api_historicos.py` (`api_football_live`) | API-Football | Resultados de copas y ligas no cubiertas por football-data | Champions, Europa League, Libertadores, Sudamericana, Liga 1 Peru | Incremental 2026; historico solo explicito | `datos/historico_cerrado/api_football/`, `datos/incremental/2026/api_football/`, `datos/cache/api_football_historico/` | fallback | Peru/Sudamerica + UEFA |
| `scripts/datos/actualizar_datos.py` | football-data.co.uk + API-Football | Actualizacion incremental y reentrenamiento opcional | Mismo alcance que football-data/API-Football | Semanal o bajo demanda | `datos/incremental/2026/`, `datos/modelos/`, `datos/reportes/` | activo | Top Europa + Peru/Sudamerica |
| `scrapers/understat.py` (`understat_xg`) | Understat | xG por equipo/partido | Top 5 Europa | Semanal; historico solo explicito | Cache/modelo xG interno | activo | Top Europa |
| `scrapers/clima.py` (`clima_open_meteo`) | Open-Meteo | Lluvia y viento por ciudad/fecha | Cualquier fixture con ciudad | Por fixture | `datos/cache/clima/*.json` | activo | Todas |
| `scrapers/lesiones_espn.py` (`lesiones_espn`) | ESPN | Lesiones por equipo | Ligas ESPN con pagina de injuries | Antes de jornada | Integracion con `motor/importancia_jugadores.py` | fallback | Top Europa |
| `scrapers/fbref.py` (`fbref_xg`) | FBref | xG fallback legacy | Secundarias | No recomendado | Ninguno | eliminado | Secundarias |

## Datos congelados

- `datos/historico_cerrado/football_data/`: CSVs cerrados hasta temporada `2425`.
- `datos/historico_cerrado/api_football/`: historicos consolidados de copas/Liga 1 si existen.
- Estos archivos son base de entrenamiento y no deben ser modificados por jobs diarios.

## Datos vivos

- `datos/incremental/2026/football_data/`: temporada `2526`.
- `datos/incremental/2026/api_football/`: fixtures/resultados vivos de 2026.
- `datos/cache/`: cache regenerable.
- `datos/procesados/`: datasets y salidas consolidadas.
- `datos/reportes/`: backtest, validacion y metricas.
