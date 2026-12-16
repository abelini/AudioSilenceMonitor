"""Carga y validación de la configuración desde disco."""

import json
import math
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from silencemonitor.app_config import AppConfig
from silencemonitor.telegram_chat_id_parser import TelegramChatIdParser

_ALLOWED_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR"}


class ConfigLoader:
    """
    Lee `config.json` y `.env`, los combina y valida cada campo.

    Los parámetros ausentes toman los valores por defecto de la
    especificación. Los secretos de Telegram son obligatorios salvo que
    se pida explícitamente lo contrario (modo de calibración).
    """

    def load(
        self,
        configPath: str,
        envPath: str,
        requireTelegramSecrets: bool = True,
    ) -> AppConfig:
        """
        Carga la configuración y devuelve un `AppConfig` validado.

        Lanza `ValueError` con un mensaje en español que nombra el campo
        ante cualquier valor inválido, ausente o secreto faltante.
        """
        data = self._readJsonFile(configPath)

        stationName = self._readString(data, "stationName", "Radio UAS").strip()
        if not stationName:
            raise ValueError("Campo 'stationName': no puede estar vacío.")

        inputDeviceName = self._readNullableString(data, "inputDeviceName")

        sampleRate = self._readInt(data, "sampleRate", 44100)
        if sampleRate <= 0:
            raise ValueError("Campo 'sampleRate': debe ser un entero mayor que 0.")

        blockDurationSeconds = self._readFloat(data, "blockDurationSeconds", 1.0)
        if blockDurationSeconds <= 0:
            raise ValueError("Campo 'blockDurationSeconds': debe ser mayor que 0.")

        silenceThresholdRms = self._readFloat(data, "silenceThresholdRms", 0.01)
        if silenceThresholdRms < 0 or silenceThresholdRms > 1:
            raise ValueError("Campo 'silenceThresholdRms': debe estar entre 0 y 1.")

        silenceDurationSeconds = self._readFloat(data, "silenceDurationSeconds", 30.0)
        if silenceDurationSeconds < blockDurationSeconds:
            raise ValueError(
                "Campo 'silenceDurationSeconds': debe ser mayor o igual que "
                "'blockDurationSeconds'."
            )

        notificationCooldownSeconds = self._readFloat(
            data, "notificationCooldownSeconds", 300.0
        )
        if notificationCooldownSeconds < 0:
            raise ValueError(
                "Campo 'notificationCooldownSeconds': no puede ser negativo."
            )

        deviceRetrySeconds = self._readFloat(data, "deviceRetrySeconds", 15.0)
        if deviceRetrySeconds <= 0:
            raise ValueError("Campo 'deviceRetrySeconds': debe ser mayor que 0.")

        telegramRetryAttempts = self._readInt(data, "telegramRetryAttempts", 3)
        if telegramRetryAttempts < 1:
            raise ValueError(
                "Campo 'telegramRetryAttempts': debe ser un entero mayor o igual que 1."
            )

        heartbeatEnabled = self._readBool(data, "heartbeatEnabled", False)

        heartbeatHour = self._readInt(data, "heartbeatHour", 9)
        if heartbeatHour < 0 or heartbeatHour > 23:
            raise ValueError("Campo 'heartbeatHour': debe estar entre 0 y 23.")

        logDirectory = self._readString(data, "logDirectory", "logs").strip()
        if not logDirectory:
            raise ValueError("Campo 'logDirectory': no puede estar vacío.")

        logLevel = self._readString(data, "logLevel", "INFO").strip().upper()
        if logLevel not in _ALLOWED_LOG_LEVELS:
            raise ValueError(
                "Campo 'logLevel': debe ser DEBUG, INFO, WARNING o ERROR."
            )

        load_dotenv(dotenv_path=envPath, override=False)
        telegramBotToken = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        rawTelegramChatId = os.getenv("TELEGRAM_CHAT_ID", "").strip()

        if requireTelegramSecrets and not telegramBotToken:
            raise ValueError(
                "Falta el secreto TELEGRAM_BOT_TOKEN para 'telegramBotToken': "
                "completa el archivo .env."
            )
        if requireTelegramSecrets and not rawTelegramChatId:
            raise ValueError(
                "Falta el secreto TELEGRAM_CHAT_ID para 'telegramChatId': "
                "completa el archivo .env."
            )
        telegramChatId = ",".join(
            TelegramChatIdParser().parse(rawTelegramChatId)
        )

        return AppConfig(
            inputDeviceName=inputDeviceName,
            sampleRate=sampleRate,
            blockDurationSeconds=blockDurationSeconds,
            silenceThresholdRms=silenceThresholdRms,
            silenceDurationSeconds=silenceDurationSeconds,
            notificationCooldownSeconds=notificationCooldownSeconds,
            deviceRetrySeconds=deviceRetrySeconds,
            telegramRetryAttempts=telegramRetryAttempts,
            heartbeatEnabled=heartbeatEnabled,
            heartbeatHour=heartbeatHour,
            logDirectory=logDirectory,
            logLevel=logLevel,
            stationName=stationName,
            telegramBotToken=telegramBotToken,
            telegramChatId=telegramChatId,
        )

    def _readJsonFile(self, configPath: str) -> dict[str, Any]:
        """
        Lee el archivo JSON de configuración y devuelve su contenido.

        Envuelve cualquier error de lectura o de formato en un
        `ValueError` con mensaje claro en español.
        """
        try:
            text = Path(configPath).read_text(encoding="utf-8")
        except FileNotFoundError as error:
            raise ValueError(
                f"No se encontró el archivo de configuración: {configPath}. "
                "Copia config.example.json a config.json."
            ) from error
        except OSError as error:
            raise ValueError(
                f"No se pudo leer el archivo de configuración {configPath}: {error}"
            ) from error

        try:
            data = json.loads(text)
        except json.JSONDecodeError as error:
            raise ValueError(
                f"El archivo de configuración {configPath} no es JSON válido: {error}"
            ) from error

        if not isinstance(data, dict):
            raise ValueError(
                "El archivo de configuración debe contener un objeto JSON en la raíz."
            )
        return {str(key): value for key, value in data.items()}

    def _readString(self, data: dict[str, Any], key: str, defaultValue: str) -> str:
        """
        Lee un campo de texto, o su valor por defecto si no está presente.
        """
        if key not in data:
            return defaultValue
        value = data[key]
        if not isinstance(value, str):
            raise ValueError(f"Campo '{key}': debe ser texto.")
        return value

    def _readNullableString(self, data: dict[str, Any], key: str) -> str | None:
        """
        Lee un campo de texto opcional que puede ser `null` en el JSON.
        """
        if key not in data or data[key] is None:
            return None
        value = data[key]
        if not isinstance(value, str):
            raise ValueError(f"Campo '{key}': debe ser texto o null.")
        stripped = value.strip()
        return stripped if stripped else None

    def _readInt(self, data: dict[str, Any], key: str, defaultValue: int) -> int:
        """
        Lee un campo entero, rechazando booleanos y números con decimales.
        """
        if key not in data:
            return defaultValue
        value = data[key]
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"Campo '{key}': debe ser un número entero.")
        return value

    def _readFloat(self, data: dict[str, Any], key: str, defaultValue: float) -> float:
        """
        Lee un campo numérico aceptando enteros y convirtiéndolo a float.
        """
        if key not in data:
            return defaultValue
        value = data[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"Campo '{key}': debe ser un número.")
        numericValue = float(value)
        if not math.isfinite(numericValue):
            raise ValueError(f"Campo '{key}': debe ser un número finito.")
        return numericValue

    def _readBool(self, data: dict[str, Any], key: str, defaultValue: bool) -> bool:
        """
        Lee un campo booleano, o su valor por defecto si no está presente.
        """
        if key not in data:
            return defaultValue
        value = data[key]
        if not isinstance(value, bool):
            raise ValueError(f"Campo '{key}': debe ser verdadero o falso.")
        return value
