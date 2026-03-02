"""
Paquete de ingesta de datos del Sistema Probabilístico de Fútbol v3.0.

Contiene todos los módulos responsables de la carga, normalización,
validación y programación de la ingestión de datos de partidos de fútbol.

Módulos:
    cargador_csv: Carga archivos CSV desde football-data.co.uk y FBref
    normalizador: Normaliza nombres de equipos y ligas entre fuentes
    validador: Valida integridad y consistencia de los datos ingestados
    programador: Scheduler de tareas ETL automáticas
    scraper_respaldo: Scraper de respaldo vía Playwright cuando no hay CSV
"""
