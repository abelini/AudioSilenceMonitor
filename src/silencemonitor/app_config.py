"""Configuración validada de la aplicación."""

from dataclasses import dataclass


@dataclass(frozen=True)
class AppConfig:
    """
    Configuración completa y ya validada del monitor de silencio.

    Los parámetros provienen de `config.json` y los secretos de Telegram
    del archivo `.env`. La instancia es inmutable una vez creada.
    """

    inputDeviceName: str | None
    sampleRate: int
    blockDurationSeconds: float
    silenceThresholdRms: float
    silenceDurationSeconds: float
    notificationCooldownSeconds: float
    deviceRetrySeconds: float
    telegramRetryAttempts: int
    heartbeatEnabled: bool
    heartbeatHour: int
    logDirectory: str
    logLevel: str
    stationName: str
    telegramBotToken: str
    telegramChatId: str
