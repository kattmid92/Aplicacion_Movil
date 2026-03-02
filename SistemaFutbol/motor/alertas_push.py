"""
Sistema de Alertas Push del Sistema Probabilístico de Fútbol v3.0.

Envía notificaciones automáticas a través de:
- Slack: vía Incoming Webhooks (URL configurable en config.yaml)
- Telegram: vía Bot API (token + chat_id configurables)

Tipos de alertas:
  INFO   — información general del sistema
  BAJO   — deriva leve detectada
  MEDIO  — deriva moderada, acción recomendada
  ALTO   — deriva grave, re-entrenamiento urgente
  ERROR  — fallo en ETL u otro proceso crítico
  CRITICO— congelamiento de predicciones

Si ningún canal está configurado, las alertas se registran en el log
local sin lanzar excepciones (modo silencioso).
"""

from __future__ import annotations

import asyncio
from typing import Any

from loguru import logger

# httpx es opcional: si no está instalado, las alertas push se deshabilitan
try:
    import httpx as _httpx
    _HTTPX_DISPONIBLE = True
except ImportError:  # pragma: no cover
    _httpx = None  # type: ignore[assignment]
    _HTTPX_DISPONIBLE = False
    logger.warning("httpx no instalado: alertas push deshabilitadas.")


# Emojis por nivel
_EMOJIS: dict[str, str] = {
    "INFO":    "ℹ️",
    "OK":      "✅",
    "BAJO":    "🟡",
    "MEDIO":   "🟠",
    "ALTO":    "🔴",
    "ERROR":   "❌",
    "CRITICO": "🚨",
}


class GestorAlertas:
    """
    Gestiona el envío de alertas push a Slack y Telegram.

    Proporciona versiones síncronas y asíncronas (httpx).
    Si las URLs/tokens no están configurados, las alertas se registran
    en el log local sin error ni excepción.
    """

    def __init__(self, config: dict):
        """
        Inicializa el gestor con la configuración de alertas.

        Parámetros:
            config: Diccionario de configuración. Acepta el dict completo
                    (con clave 'alertas') o directamente la sección.
        """
        cfg = config.get("alertas", config)

        self._slack_url   = str(cfg.get("slack_webhook_url",  "") or "").strip()
        self._tg_token    = str(cfg.get("telegram_bot_token", "") or "").strip()
        self._tg_chat_id  = str(cfg.get("telegram_chat_id",  "") or "").strip()
        self._timeout     = float(cfg.get("timeout_segundos", 10.0))

        logger.debug(
            f"GestorAlertas: slack={'✓' if self._slack_url else '✗'}, "
            f"telegram={'✓' if (self._tg_token and self._tg_chat_id) else '✗'}"
        )

    # ------------------------------------------------------------------
    # Formateo de mensajes
    # ------------------------------------------------------------------

    def formatear_mensaje(self, mensaje: str, nivel: str = "INFO") -> str:
        """
        Añade emoji y nivel al mensaje.

        Parámetros:
            mensaje: Texto de la alerta.
            nivel:   Nivel de la alerta ('INFO', 'BAJO', 'MEDIO', 'ALTO', …).

        Retorna:
            Cadena con formato: «{emoji} [{NIVEL}] {mensaje}»
        """
        emoji = _EMOJIS.get(nivel.upper(), "ℹ️")
        return f"{emoji} [{nivel.upper()}] {mensaje}"

    # ------------------------------------------------------------------
    # Envío síncrono
    # ------------------------------------------------------------------

    def enviar_alerta(self, mensaje: str, nivel: str = "INFO") -> bool:
        """
        Envía una alerta a todos los canales configurados (versión síncrona).

        Parámetros:
            mensaje: Texto de la alerta.
            nivel:   Nivel de alerta ('INFO', 'BAJO', 'MEDIO', 'ALTO', 'ERROR').

        Retorna:
            True si al menos un canal recibió el mensaje exitosamente.
            False si ningún canal está configurado o todos fallaron.
        """
        texto = self.formatear_mensaje(mensaje, nivel)
        logger.info(f"Alerta [{nivel}]: {mensaje}")

        if not _HTTPX_DISPONIBLE:
            return False

        resultados: list[bool] = []

        if self._slack_url:
            resultados.append(self._enviar_slack_sync(texto))

        if self._tg_token and self._tg_chat_id:
            resultados.append(self._enviar_telegram_sync(texto))

        return any(resultados) if resultados else False

    def _enviar_slack_sync(self, texto: str) -> bool:
        """Envía texto a Slack de forma síncrona mediante httpx."""
        try:
            resp = _httpx.post(
                self._slack_url,
                json={"text": texto},
                timeout=self._timeout,
            )
            exito = resp.status_code == 200
            if not exito:
                logger.warning(f"Slack: código HTTP {resp.status_code}")
            return exito
        except Exception as exc:
            logger.warning(f"Slack error: {exc}")
            return False

    def _enviar_telegram_sync(self, texto: str) -> bool:
        """Envía texto a Telegram de forma síncrona mediante httpx."""
        url = f"https://api.telegram.org/bot{self._tg_token}/sendMessage"
        try:
            resp = _httpx.post(
                url,
                json={"chat_id": self._tg_chat_id, "text": texto},
                timeout=self._timeout,
            )
            exito = resp.status_code == 200
            if not exito:
                logger.warning(f"Telegram: código HTTP {resp.status_code}")
            return exito
        except Exception as exc:
            logger.warning(f"Telegram error: {exc}")
            return False

    # ------------------------------------------------------------------
    # Versiones asíncronas
    # ------------------------------------------------------------------

    async def enviar_alerta_async(self, mensaje: str, nivel: str = "INFO") -> bool:
        """
        Envía una alerta a todos los canales configurados (versión asíncrona).

        Parámetros:
            mensaje: Texto de la alerta.
            nivel:   Nivel de alerta.

        Retorna:
            True si al menos un canal recibió el mensaje exitosamente.
        """
        texto = self.formatear_mensaje(mensaje, nivel)
        logger.info(f"Alerta async [{nivel}]: {mensaje}")

        if not _HTTPX_DISPONIBLE:
            return False

        tareas: list[Any] = []

        async with _httpx.AsyncClient(timeout=self._timeout) as cliente:
            if self._slack_url:
                tareas.append(self._enviar_slack_async(cliente, texto))
            if self._tg_token and self._tg_chat_id:
                tareas.append(self._enviar_telegram_async(cliente, texto))

            if not tareas:
                return False

            resultados = await asyncio.gather(*tareas, return_exceptions=True)
            return any(r is True for r in resultados)

    async def _enviar_slack_async(
        self, cliente: Any, texto: str
    ) -> bool:
        """Envía texto a Slack de forma asíncrona."""
        try:
            resp = await cliente.post(self._slack_url, json={"text": texto})
            return resp.status_code == 200
        except Exception as exc:
            logger.warning(f"Slack async error: {exc}")
            return False

    async def _enviar_telegram_async(
        self, cliente: Any, texto: str
    ) -> bool:
        """Envía texto a Telegram de forma asíncrona."""
        url = f"https://api.telegram.org/bot{self._tg_token}/sendMessage"
        try:
            resp = await cliente.post(
                url, json={"chat_id": self._tg_chat_id, "text": texto}
            )
            return resp.status_code == 200
        except Exception as exc:
            logger.warning(f"Telegram async error: {exc}")
            return False

    # ------------------------------------------------------------------
    # Helpers de alto nivel
    # ------------------------------------------------------------------

    def alertar_deriva(
        self,
        nivel: str,
        detalles: dict[str, Any],
    ) -> bool:
        """
        Envía alerta de deriva estadística detectada.

        Parámetros:
            nivel:    Nivel de deriva ('BAJO', 'MEDIO', 'ALTO').
            detalles: Dict {metrica: {base, actual, deterioro}} con las
                      métricas que presentan deriva.

        Retorna:
            True si al menos un canal recibió el mensaje.
        """
        metricas_afectadas = list(detalles.keys()) if detalles else []
        n_afectadas = len(metricas_afectadas)

        if n_afectadas > 0:
            partes = []
            for metrica, info in detalles.items():
                if isinstance(info, dict):
                    det = info.get("deterioro", 0.0)
                    partes.append(f"{metrica}: {det:.1%}")
            detalle_str = ", ".join(partes) if partes else ", ".join(metricas_afectadas)
            mensaje = (
                f"Deriva detectada — Nivel: {nivel}\n"
                f"Métricas afectadas ({n_afectadas}): {detalle_str}"
            )
        else:
            mensaje = f"Deriva detectada — Nivel: {nivel} (sin métricas específicas)"

        return self.enviar_alerta(mensaje, nivel)

    def alertar_error_etl(
        self,
        error: str,
        contexto: dict[str, Any] | None = None,
    ) -> bool:
        """
        Envía alerta de error en el pipeline ETL.

        Parámetros:
            error:    Descripción del error.
            contexto: Información adicional (archivo, filas procesadas, etc.).

        Retorna:
            True si al menos un canal recibió el mensaje.
        """
        ctx_str = ""
        if contexto:
            partes = [f"{k}: {v}" for k, v in contexto.items()]
            ctx_str = f"\nContexto: {' | '.join(partes)}"

        mensaje = f"Error en pipeline ETL: {error}{ctx_str}"
        return self.enviar_alerta(mensaje, "ERROR")

    def alertar_congelamiento_modelo(
        self,
        liga_id: str,
        razon: str,
    ) -> bool:
        """
        Envía alerta de congelamiento de predicciones para una liga.

        Parámetros:
            liga_id: Identificador de la liga afectada.
            razon:   Motivo del congelamiento (p. ej. 'deriva ALTO detectada').

        Retorna:
            True si al menos un canal recibió el mensaje.
        """
        mensaje = (
            f"Predicciones CONGELADAS — Liga: {liga_id}\n"
            f"Razón: {razon}\n"
            "Se requiere validación manual antes de reanudar predicciones."
        )
        return self.enviar_alerta(mensaje, "CRITICO")

    # ------------------------------------------------------------------
    # Compatibilidad con el placeholder original
    # ------------------------------------------------------------------

    async def enviar_slack(self, mensaje: str, nivel: str = "info") -> bool:
        """Alias asíncrono para compatibilidad con el placeholder original."""
        texto = self.formatear_mensaje(mensaje, nivel.upper())
        if not _HTTPX_DISPONIBLE or not self._slack_url:
            return False
        async with _httpx.AsyncClient(timeout=self._timeout) as cliente:
            return await self._enviar_slack_async(cliente, texto)

    async def enviar_telegram(self, mensaje: str) -> bool:
        """Alias asíncrono para compatibilidad con el placeholder original."""
        texto = self.formatear_mensaje(mensaje, "INFO")
        if not _HTTPX_DISPONIBLE or not (self._tg_token and self._tg_chat_id):
            return False
        async with _httpx.AsyncClient(timeout=self._timeout) as cliente:
            return await self._enviar_telegram_async(cliente, texto)

    def enviar_alerta_etl(self, metricas: dict) -> None:
        """Alias para compatibilidad con el placeholder original."""
        self.alertar_error_etl("ETL completado", metricas)

    def enviar_alerta_deriva(self, nivel: str, detalle: dict) -> None:
        """Alias para compatibilidad con el placeholder original."""
        self.alertar_deriva(nivel, detalle)


# Alias para compatibilidad con test_integracion.py y el placeholder original
AlertasPush = GestorAlertas
