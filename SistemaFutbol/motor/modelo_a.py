"""
Modelo A — Wrapper del ensemble Dixon-Coles + Poisson Bivariado.

Combina los dos modelos frecuentistas (Dixon-Coles y Poisson Bivariado)
en un único objeto con interfaz unificada para el ensemble BMA.

Responsabilidades:
- Proveer interfaz común predecir(local, visitante) → dict de probabilidades
- Gestionar el ajuste coordinado de ambos modelos
- Calcular la distribución de probabilidad promedio ponderada entre los dos
- Almacenar y recuperar parámetros ajustados desde la base de datos
- Reportar métricas de calidad del ajuste (log-verosimilitud, AIC, BIC)
"""

# from motor.dixon_coles import ModeloDixonColes
# from motor.poisson_bivariado import ModeloPoissonBivariado
# import pandas as pd
# from loguru import logger


class ModeloA:
    """
    Wrapper del Modelo A: combina Dixon-Coles y Poisson Bivariado.
    Primer componente con interfaz unificada para el ensemble BMA.
    """

    def __init__(self, config: dict):
        """
        Inicializa el Modelo A con la configuración del sistema.

        Parámetros:
            config: Diccionario de configuración del sistema
        """
        raise NotImplementedError("Pendiente de implementar")

    def ajustar(self, df_partidos: "pd.DataFrame", liga: str) -> None:
        """
        Ajusta Dixon-Coles y Poisson Bivariado con los datos de la liga.

        Parámetros:
            df_partidos: DataFrame con historial de partidos
            liga: Identificador de la liga
        """
        raise NotImplementedError("Pendiente de implementar")

    def predecir(self, local: str, visitante: str) -> dict:
        """
        Genera predicción combinada como promedio ponderado de ambos sub-modelos.

        Parámetros:
            local: Nombre del equipo local
            visitante: Nombre del equipo visitante

        Retorna:
            Diccionario con probabilidades ponderadas para todos los mercados
        """
        raise NotImplementedError("Pendiente de implementar")

    def log_verosimilitud_validacion(self, df_validacion: "pd.DataFrame") -> float:
        """
        Calcula la log-verosimilitud del modelo en un conjunto de validación.

        Parámetros:
            df_validacion: DataFrame con partidos de validación (resultados conocidos)

        Retorna:
            Log-verosimilitud media por partido
        """
        raise NotImplementedError("Pendiente de implementar")
