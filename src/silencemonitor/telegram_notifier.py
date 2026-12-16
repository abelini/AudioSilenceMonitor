"""Envío de mensajes a Telegram mediante la Bot API."""

import logging
import time
from collections.abc import Callable

import requests

from silencemonitor.notifier_interface import NotifierInterface
from silencemonitor.telegram_chat_id_parser import TelegramChatIdParser

_TELEGRAM_API_BASE_URL = "https://api.telegram.org"
_REQUEST_TIMEOUT_SECONDS = 10
_INITIAL_RETRY_WAIT_SECONDS = 1.0


class TelegramNotifier(NotifierInterface):
    """
    Implementa `NotifierInterface` usando la API HTTP de Telegram.

    El parámetro de chats admite uno o varios ids separados por comas:
    el mensaje se intenta entregar a cada uno, con reintentos y espera
    exponencial (1 s, 2 s, 4 s...) por destinatario, y el resultado es
    positivo solo si reciben todos. Nunca propaga excepciones de red y
    el token jamás se escribe en los logs.
    """

    def __init__(
        self,
        botToken: str,
        chatId: str,
        retryAttempts: int,
        logger: logging.Logger,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        """
        Guarda las credenciales, los reintentos y el logger.

        El `sleeper` es inyectable para poder probar los reintentos sin
        esperar tiempo real. Lanza `ValueError` ante datos inválidos.
        """
        if not botToken.strip():
            raise ValueError("Campo 'botToken': no puede estar vacío.")
        if not chatId.strip():
            raise ValueError("Campo 'chatId': no puede estar vacío.")
        if retryAttempts < 1:
            raise ValueError(
                "Campo 'retryAttempts': debe ser un entero mayor o igual que 1."
            )
        self._botToken = botToken
        self._chatIds = TelegramChatIdParser().parse(chatId)
        self._retryAttempts = retryAttempts
        self._logger = logger
        self._sleeper = sleeper

    def sendMessage(self, message: str) -> bool:
        """
        Envía el mensaje a todos los chats configurados.

        Cada chat se intenta con reintentos y backoff exponencial.
        Devuelve True solo si todos respondieron HTTP 200 con
        `"ok": true`; ante cualquier fallo devuelve False tras agotar
        los reintentos de ese chat, sin lanzar excepciones.
        """
        url = f"{_TELEGRAM_API_BASE_URL}/bot{self._botToken}/sendMessage"
        allSucceeded = True
        for chatId in self._chatIds:
            if not self._sendToChat(chatId, url, message):
                allSucceeded = False

        if allSucceeded:
            self._logger.info(
                "Mensaje de Telegram enviado a %d chat(s).", len(self._chatIds)
            )
        else:
            self._logger.error(
                "No se pudo entregar el mensaje a todos los chats de "
                "Telegram (%d configurados).",
                len(self._chatIds),
            )
        return allSucceeded

    def _sendToChat(self, chatId: str, url: str, message: str) -> bool:
        """
        Entrega el mensaje a un chat con reintentos y backoff exponencial.
        """
        waitSeconds = _INITIAL_RETRY_WAIT_SECONDS
        for attempt in range(1, self._retryAttempts + 1):
            if self._trySendOnce(chatId, url, message, attempt):
                return True
            if attempt < self._retryAttempts:
                self._sleeper(waitSeconds)
                waitSeconds *= 2

        self._logger.error(
            "No se pudo enviar el mensaje a uno de los chats de Telegram "
            "tras %d intentos.",
            self._retryAttempts,
        )
        return False

    def _trySendOnce(
        self, chatId: str, url: str, message: str, attempt: int
    ) -> bool:
        """
        Intenta un único envío y registra el fallo sin filtrar el token.
        """
        try:
            response = requests.post(
                url,
                data={"chat_id": chatId, "text": message},
                timeout=_REQUEST_TIMEOUT_SECONDS,
            )
        except requests.RequestException as error:
            self._logger.warning(
                "Intento %d de envío a Telegram falló: %s",
                attempt,
                self._maskToken(str(error)),
            )
            return False

        if response.status_code != 200:
            self._logger.warning(
                "Intento %d de envío a Telegram: HTTP %d.",
                attempt,
                response.status_code,
            )
            return False

        try:
            payload = response.json()
        except ValueError:
            self._logger.warning(
                "Intento %d de envío a Telegram: respuesta sin JSON válido.",
                attempt,
            )
            return False

        if isinstance(payload, dict) and payload.get("ok") is True:
            return True

        self._logger.warning(
            "Intento %d de envío a Telegram: respuesta sin ok=true.", attempt
        )
        return False

    def _maskToken(self, text: str) -> str:
        """
        Reemplaza el token del bot en un texto antes de registrarlo.
        """
        if not self._botToken:
            return text
        return text.replace(self._botToken, "***")
