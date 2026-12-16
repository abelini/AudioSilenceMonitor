"""Guardado de la configuración y de los secretos en disco."""

import json
from pathlib import Path

from silencemonitor.app_config import AppConfig
from silencemonitor.telegram_chat_id_parser import TelegramChatIdParser


class ConfigWriter:
    """
    Escribe el `config.json` de parámetros y el `.env` de secretos.

    Los secretos jamás se escriben en `config.json`: al guardar la
    configuración solo se vuelcan los parámetros, y el token/chat van
    únicamente al archivo `.env` indicado.
    """

    def save(self, configPath: str, config: AppConfig) -> None:
        """
        Guarda los parámetros (sin secretos) en el `config.json` dado.

        Crea la carpeta destino si hace falta. El archivo resultante lo
        puede volver a leer `ConfigLoader` junto con su `.env` hermano.
        """
        data: dict[str, object] = {
            "stationName": config.stationName,
            "inputDeviceName": config.inputDeviceName,
            "sampleRate": config.sampleRate,
            "blockDurationSeconds": config.blockDurationSeconds,
            "silenceThresholdRms": config.silenceThresholdRms,
            "silenceDurationSeconds": config.silenceDurationSeconds,
            "notificationCooldownSeconds": config.notificationCooldownSeconds,
            "deviceRetrySeconds": config.deviceRetrySeconds,
            "telegramRetryAttempts": config.telegramRetryAttempts,
            "heartbeatEnabled": config.heartbeatEnabled,
            "heartbeatHour": config.heartbeatHour,
            "logDirectory": config.logDirectory,
            "logLevel": config.logLevel,
        }
        path = Path(configPath)
        path.parent.mkdir(parents=True, exist_ok=True)
        content = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        path.write_text(content, encoding="utf-8")

    def saveTelegramSecrets(
        self,
        envPath: str,
        botToken: str,
        chatId: str,
    ) -> None:
        """
        Guarda el token del bot y los chat ids en el archivo `.env` dado.

        El parámetro `chatId` admite varios ids separados por comas; se
        validan y se escriben normalizados. Lanza `ValueError` si el
        token está vacío o si algún id no es válido.
        """
        cleanedToken = botToken.strip()
        if not cleanedToken:
            raise ValueError("Campo 'botToken': no puede estar vacío.")
        if not chatId.strip():
            raise ValueError("Campo 'chatId': no puede estar vacío.")
        cleanedChatId = TelegramChatIdParser().formatForEnv(
            TelegramChatIdParser().parse(chatId)
        )
        path = Path(envPath)
        path.parent.mkdir(parents=True, exist_ok=True)
        content = (
            f"TELEGRAM_BOT_TOKEN={cleanedToken}\n"
            f"TELEGRAM_CHAT_ID={cleanedChatId}\n"
        )
        path.write_text(content, encoding="utf-8")
