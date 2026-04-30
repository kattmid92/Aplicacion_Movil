"""
Scraper de respaldo del Sistema Probabilístico de Fútbol v3.0.

Responsabilidades:
- Descargar CSVs históricos de football-data.co.uk vía HTTP (sin coste, sin autenticación)
- Guardar archivos en datos/historico_cerrado/ o datos/incremental/2026/ con nombre estándar <codigo_liga>_<temporada>.csv
- Respetar rate limiting con pausa configurable entre descargas
- Verificar integridad del CSV descargado (tamaño mínimo y columnas obligatorias)
- CLI: --liga, --temporada, --todas-las-ligas

Uso desde línea de comandos:
    python -m ingesta_datos.scraper_respaldo --liga E0 --temporada 2425
    python -m ingesta_datos.scraper_respaldo --liga SP1 --temporada 2324
    python -m ingesta_datos.scraper_respaldo --todas-las-ligas --temporada 2425

URL base football-data.co.uk:
    https://www.football-data.co.uk/mmz4281/<temporada>/<codigo_liga>.csv
    Ejemplo: https://www.football-data.co.uk/mmz4281/2425/E0.csv
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import date
from pathlib import Path

from loguru import logger

from motor.rutas_datos import (
    ANIO_INCREMENTAL_ACTUAL,
    directorio_football_data_temporada,
    ensure_data_dirs,
    temporada_codigo_actual,
    temporadas_codigo_entre,
)


# =============================================================================
# Constantes
# =============================================================================

# URL base del servicio football-data.co.uk
_URL_BASE_FD = "https://www.football-data.co.uk/mmz4281/{temporada}/{liga}.csv"

# Ligas disponibles en football-data.co.uk con su código y nombre legible
LIGAS_DISPONIBLES: dict[str, str] = {
    "E0":  "Premier League (Inglaterra)",
    "E1":  "Championship (Inglaterra)",
    "SP1": "La Liga (España)",
    "SP2": "Segunda División (España)",
    "I1":  "Serie A (Italia)",
    "I2":  "Serie B (Italia)",
    "D1":  "Bundesliga (Alemania)",
    "D2":  "2. Bundesliga (Alemania)",
    "F1":  "Ligue 1 (Francia)",
    "F2":  "Ligue 2 (Francia)",
    "P1":  "Primeira Liga (Portugal)",
    "N1":  "Eredivisie (Países Bajos)",
    "B1":  "Pro League (Bélgica)",
    "G1":  "Super League (Grecia)",
    "T1":  "Süper Lig (Turquía)",
    "SC0": "Premiership (Escocia)",
}

# Columnas mínimas que debe contener un CSV válido de football-data.co.uk
_COLUMNAS_MINIMAS_FD = {"Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG"}

# Tamaño mínimo de archivo en bytes para considerarlo válido (1 KB)
_TAMANO_MINIMO_BYTES = 1024

# Pausa predeterminada entre descargas para no sobrecargar el servidor (segundos)
_PAUSA_ENTRE_DESCARGAS_SEG = 2.0


# =============================================================================
# Funciones públicas del módulo
# =============================================================================


def descargar_datos_futbol(
    codigo_liga: str,
    codigo_temporada: str,
    directorio_destino: str | None = None,
    pausa_seg: float = _PAUSA_ENTRE_DESCARGAS_SEG,
    sobreescribir: bool = False,
) -> str:
    """
    Descarga el CSV de football-data.co.uk para una liga y temporada.

    Construye la URL estándar, descarga el archivo con urllib.request (sin
    dependencias externas), verifica la integridad básica y lo guarda en
    datos/historico_cerrado/football_data/ o datos/incremental/2026/football_data/.

    Parámetros:
        codigo_liga: Código de liga de football-data.co.uk (ej: 'E0', 'SP1')
        codigo_temporada: Temporada en formato '2425' (24/25) o '2324' (23/24)
        directorio_destino: Directorio donde se guardará el CSV descargado
        pausa_seg: Pausa en segundos antes de la descarga (rate limiting)
        sobreescribir: Si True, descarga aunque el archivo ya exista

    Retorna:
        Ruta absoluta al archivo CSV guardado

    Lanza:
        ValueError: Si el código de liga no es reconocido
        RuntimeError: Si la descarga falla o el archivo descargado es inválido
    """
    codigo_liga = codigo_liga.strip().upper()
    if codigo_liga not in LIGAS_DISPONIBLES:
        raise ValueError(
            f"Liga '{codigo_liga}' no reconocida. "
            f"Ligas disponibles: {sorted(LIGAS_DISPONIBLES.keys())}"
        )

    url = _URL_BASE_FD.format(temporada=codigo_temporada, liga=codigo_liga)
    nombre_archivo = f"{codigo_liga}_{codigo_temporada}.csv"
    destino_dir = (
        Path(directorio_destino)
        if directorio_destino
        else directorio_football_data_temporada(codigo_temporada)
    )
    ruta_destino = destino_dir / nombre_archivo

    # Crear directorio si no existe
    ruta_destino.parent.mkdir(parents=True, exist_ok=True)

    # Verificar si ya existe (y no se fuerza sobreescritura)
    if ruta_destino.exists() and not sobreescribir:
        logger.info(
            f"Archivo ya existe (usar sobreescribir=True para reemplazar): "
            f"{ruta_destino}"
        )
        return str(ruta_destino.resolve())

    logger.info(
        f"Descargando {LIGAS_DISPONIBLES[codigo_liga]} temporada {codigo_temporada}..."
    )
    logger.debug(f"URL: {url}")

    # Pausa para respetar rate limiting
    if pausa_seg > 0:
        time.sleep(pausa_seg)

    # Descargar con urllib (sin dependencias externas)
    contenido = _descargar_url(url)

    # Guardar en disco
    ruta_destino.write_bytes(contenido)
    logger.debug(f"Archivo guardado: {ruta_destino} ({len(contenido):,} bytes)")

    # Verificar integridad
    _verificar_csv_descargado(ruta_destino)

    logger.info(
        f"Descarga completada: {nombre_archivo} "
        f"({len(contenido):,} bytes) → {ruta_destino}"
    )
    return str(ruta_destino.resolve())


def descargar_multiples_ligas(
    codigos_liga: list[str],
    codigo_temporada: str,
    directorio_destino: str | None = None,
    pausa_seg: float = _PAUSA_ENTRE_DESCARGAS_SEG,
    sobreescribir: bool = False,
) -> dict[str, str]:
    """
    Descarga CSVs para múltiples ligas en la misma temporada.

    Parámetros:
        codigos_liga: Lista de códigos de liga (ej: ['E0', 'SP1', 'I1'])
        codigo_temporada: Temporada en formato '2425'
        directorio_destino: Directorio de destino; si es None usa historicos/incremental.
        pausa_seg: Pausa entre descargas
        sobreescribir: Si True, reemplaza archivos existentes

    Retorna:
        Diccionario {codigo_liga: ruta_archivo} para descargas exitosas.
        Las ligas con error no aparecen en el diccionario.
    """
    resultados: dict[str, str] = {}
    errores = 0

    for i, codigo in enumerate(codigos_liga):
        try:
            ruta = descargar_datos_futbol(
                codigo, codigo_temporada, directorio_destino, pausa_seg, sobreescribir
            )
            resultados[codigo] = ruta
        except Exception as exc:
            errores += 1
            logger.error(f"Error descargando '{codigo}': {exc}")

    tasa_error = errores / max(len(codigos_liga), 1) * 100
    if tasa_error > 20:
        logger.warning(
            f"Tasa de error elevada: {errores}/{len(codigos_liga)} ligas fallaron "
            f"({tasa_error:.0f}%) — revisar conectividad o disponibilidad del servidor"
        )

    logger.info(
        f"Descarga masiva completada: {len(resultados)} exitosas, {errores} errores"
    )
    return resultados


# =============================================================================
# Funciones internas
# =============================================================================


def _descargar_url(url: str, timeout_seg: int = 30) -> bytes:
    """
    Descarga el contenido de una URL HTTP/HTTPS.

    Usa urllib.request de la biblioteca estándar para evitar dependencias externas.
    Configura User-Agent y timeout razonables.

    Parámetros:
        url: URL a descargar
        timeout_seg: Timeout de la conexión en segundos

    Retorna:
        Contenido del archivo como bytes

    Lanza:
        RuntimeError: Si la descarga falla o el servidor devuelve error HTTP
    """
    import urllib.error
    import urllib.request

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (compatible; ProbabilidadFutbolBot/3.0; "
            "+https://github.com/usuario/probabilidad-futbol)"
        ),
        "Accept": "text/csv,text/plain,*/*",
    }

    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout_seg) as respuesta:
            codigo_http = respuesta.getcode()
            if codigo_http != 200:
                raise RuntimeError(
                    f"Servidor devolvió HTTP {codigo_http} para URL: {url}"
                )
            return respuesta.read()
    except urllib.error.HTTPError as exc:
        raise RuntimeError(
            f"HTTP {exc.code} al descargar {url}: {exc.reason}"
        ) from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(
            f"Error de conexión al descargar {url}: {exc.reason}"
        ) from exc
    except Exception as exc:
        raise RuntimeError(f"Error inesperado al descargar {url}: {exc}") from exc


def _verificar_csv_descargado(ruta: Path) -> None:
    """
    Verifica que el archivo descargado sea un CSV válido de football-data.co.uk.

    Comprueba:
    1. Tamaño mínimo (> 1 KB)
    2. Que contenga al menos las columnas mínimas requeridas

    Parámetros:
        ruta: Path al archivo CSV a verificar

    Lanza:
        RuntimeError: Si el archivo no pasa alguna verificación
    """
    import pandas as pd

    tamano = ruta.stat().st_size
    if tamano < _TAMANO_MINIMO_BYTES:
        raise RuntimeError(
            f"Archivo descargado demasiado pequeño ({tamano} bytes): "
            f"probablemente la temporada/liga no existe en football-data.co.uk"
        )

    try:
        df = pd.read_csv(ruta, nrows=2, dtype=str, on_bad_lines="skip")
        columnas_presentes = set(df.columns)
        columnas_faltantes = _COLUMNAS_MINIMAS_FD - columnas_presentes
        if columnas_faltantes:
            raise RuntimeError(
                f"CSV descargado no tiene las columnas mínimas requeridas: "
                f"{sorted(columnas_faltantes)}. Columnas encontradas: "
                f"{sorted(columnas_presentes)}"
            )
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError(f"El archivo descargado no es un CSV válido: {exc}") from exc

    logger.debug(f"CSV verificado correctamente: {ruta.name} ({tamano:,} bytes)")


# =============================================================================
# Clase de compatibilidad con otros módulos
# =============================================================================


class ScraperRespaldo:
    """
    Descarga CSVs de football-data.co.uk como respaldo cuando no hay datos manuales.

    Mantiene compatibilidad con módulos que esperan instanciar un scraper.
    El scraping de FBref con Playwright está reservado para Fase 6.
    """

    def __init__(self, config: dict):
        """
        Inicializa el scraper con la configuración del sistema.

        Parámetros:
            config: Diccionario de configuración del sistema
        """
        cfg_etl = config.get("etl", config)
        self.directorio_crudos = cfg_etl.get("directorio_crudos")
        self.pausa_seg = cfg_etl.get("pausa_descarga_seg", _PAUSA_ENTRE_DESCARGAS_SEG)
        self._config = config

    def descargar_liga(
        self,
        codigo_liga: str,
        codigo_temporada: str,
        sobreescribir: bool = False,
    ) -> str:
        """
        Descarga el CSV de una liga y temporada específica.

        Parámetros:
            codigo_liga: Código de liga (ej: 'E0', 'SP1')
            codigo_temporada: Temporada en formato '2425'
            sobreescribir: Si True, descarga aunque el archivo ya exista

        Retorna:
            Ruta al archivo CSV guardado
        """
        return descargar_datos_futbol(
            codigo_liga,
            codigo_temporada,
            self.directorio_crudos,
            self.pausa_seg,
            sobreescribir,
        )

    def descargar_todas_las_ligas(
        self,
        codigo_temporada: str,
        sobreescribir: bool = False,
    ) -> dict[str, str]:
        """
        Descarga CSVs de todas las ligas disponibles para una temporada.

        Parámetros:
            codigo_temporada: Temporada en formato '2425'
            sobreescribir: Si True, reemplaza archivos existentes

        Retorna:
            Diccionario {codigo_liga: ruta_archivo} para descargas exitosas
        """
        return descargar_multiples_ligas(
            list(LIGAS_DISPONIBLES.keys()),
            codigo_temporada,
            self.directorio_crudos,
            self.pausa_seg,
            sobreescribir,
        )

    def listar_ligas_disponibles(self) -> dict[str, str]:
        """
        Retorna el catálogo de ligas disponibles en football-data.co.uk.

        Retorna:
            Diccionario {codigo: nombre_legible}
        """
        return dict(LIGAS_DISPONIBLES)

    def descargar_football_data(self, liga: str, temporada: str) -> str:
        """
        Alias de descargar_liga para compatibilidad con la interfaz del placeholder.

        Parámetros:
            liga: Código de liga (ej: 'E0')
            temporada: Temporada en formato '2425'

        Retorna:
            Ruta al archivo CSV guardado
        """
        return self.descargar_liga(liga, temporada)

    def scrape_fbref(self, url: str):
        """
        Reservado para Fase 6: extracción de xG y estadísticas avanzadas de FBref.

        Parámetros:
            url: URL de la página de estadísticas de FBref

        Retorna:
            DataFrame con estadísticas avanzadas (implementación futura)
        """
        logger.info(f"scrape_fbref: disponible en Fase 6 (URL recibida: {url})")
        import pandas as pd
        return pd.DataFrame()


# =============================================================================
# CLI
# =============================================================================


def _parse_fecha(valor: str) -> date:
    try:
        return date.fromisoformat(valor)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Usa formato YYYY-MM-DD") from exc


def _main() -> None:
    """
    Punto de entrada del CLI del scraper de respaldo.

    Uso:
        python -m ingesta_datos.scraper_respaldo --liga E0 --temporada 2425
        python -m ingesta_datos.scraper_respaldo --liga SP1 --temporada 2324
        python -m ingesta_datos.scraper_respaldo --todas-las-ligas --temporada 2425
        python -m ingesta_datos.scraper_respaldo --listar-ligas
    """
    parser = argparse.ArgumentParser(
        description="Scraper de respaldo — descarga CSVs de football-data.co.uk",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="\n".join(
            [f"  {k}: {v}" for k, v in LIGAS_DISPONIBLES.items()]
        ),
    )
    parser.add_argument("--liga", type=str, help="Código de liga (ej: E0, SP1, I1)")
    parser.add_argument("--temporada", type=str, help="Temporada en formato 2425 (24/25)")
    parser.add_argument("--desde", type=_parse_fecha, help="Fecha inicial explicita YYYY-MM-DD")
    parser.add_argument("--hasta", type=_parse_fecha, help="Fecha final explicita YYYY-MM-DD")
    parser.add_argument(
        "--solo-actual",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Por defecto descarga solo la temporada incremental actual.",
    )
    parser.add_argument("--forzar", action="store_true", help="Alias de --sobreescribir")
    parser.add_argument("--todas-las-ligas", action="store_true", help="Descargar todas las ligas disponibles")
    parser.add_argument("--listar-ligas", action="store_true", help="Mostrar ligas disponibles y salir")
    parser.add_argument("--directorio", type=str, help="Directorio de destino")
    parser.add_argument("--sobreescribir", action="store_true", help="Sobreescribir archivos existentes")
    parser.add_argument("--pausa", type=float, default=_PAUSA_ENTRE_DESCARGAS_SEG, help="Pausa entre descargas (segundos)")
    parser.add_argument("--config", type=str, default="config.yaml", help="Ruta al config.yaml")
    args = parser.parse_args()

    if args.listar_ligas:
        print("\nLigas disponibles en football-data.co.uk:")
        for codigo, nombre in LIGAS_DISPONIBLES.items():
            print(f"  {codigo:5s}  {nombre}")
        sys.exit(0)

    if not (args.liga or args.todas_las_ligas):
        parser.print_help()
        sys.exit(0)

    if args.temporada:
        temporadas = [args.temporada]
    elif args.desde or args.hasta:
        desde = args.desde or date(ANIO_INCREMENTAL_ACTUAL, 1, 1)
        hasta = args.hasta or date.today()
        temporadas = temporadas_codigo_entre(desde, hasta)
    elif args.solo_actual:
        temporadas = [temporada_codigo_actual()]
    else:
        temporadas = []

    if not temporadas:
        print("[ERROR] Pasa --temporada, --desde/--hasta o deja --solo-actual activo.")
        sys.exit(1)

    # Cargar configuración opcional
    try:
        import yaml
        with open(args.config, encoding="utf-8") as f:
            config = yaml.safe_load(f)
    except Exception:
        config = {"etl": {}}
    if not isinstance(config, dict):
        config = {"etl": {}}

    if args.directorio:
        config.setdefault("etl", {})["directorio_crudos"] = args.directorio
    config["etl"]["pausa_descarga_seg"] = args.pausa

    scraper = ScraperRespaldo(config)
    ensure_data_dirs()
    sobreescribir = args.sobreescribir or args.forzar

    for temporada in temporadas:
        if args.todas_las_ligas:
            print(f"\nDescargando todas las ligas para temporada {temporada}...")
            resultados = scraper.descargar_todas_las_ligas(temporada, sobreescribir)
            print(f"\nResultados ({len(resultados)} exitosas):")
            for liga, ruta in resultados.items():
                print(f"  [OK] {liga}: {ruta}")
            fallidas = set(LIGAS_DISPONIBLES.keys()) - set(resultados.keys())
            for liga in sorted(fallidas):
                print(f"  [ERROR] {liga}")
        else:
            try:
                ruta = scraper.descargar_liga(args.liga, temporada, sobreescribir)
                print(f"\n[OK] {args.liga} temporada {temporada}")
                print(f"     Guardado en: {ruta}")
            except Exception as exc:
                print(f"\n[ERROR] {exc}")
                sys.exit(1)


if __name__ == "__main__":
    _main()
