"""Interpretación de uno o varios chat ids de Telegram separados por comas."""

import re
from collections.abc import Iterable

_CHAT_ID_PATTERN = re.compile(r"-?\d+")


class TelegramChatIdParser:
    """
    Convierte el texto de chats configurado en ids individuales válidos.

    El formato admitido es uno o varios ids numéricos separados por
    comas (los de grupo llevan signo menos). Se recortan espacios, se
    ignoran segmentos vacíos y se eliminan duplicados conservando el
    orden de aparición.
    """

    def parse(self, chatIdText: str) -> tuple[str, ...]:
        """
        Parte un texto de chats por comas y devuelve los ids normalizados.

        Lanza `ValueError` si algún segmento no es un entero válido.
        Un texto vacío o solo con comas devuelve una tupla vacía.
        """
        chatIds: list[str] = []
        seen: set[str] = set()
        for segment in chatIdText.split(","):
            cleanedSegment = segment.strip()
            if not cleanedSegment:
                continue
            if _CHAT_ID_PATTERN.fullmatch(cleanedSegment) is None:
                raise ValueError(
                    "Campo 'telegramChatId': el id "
                    f"'{cleanedSegment}' no es un número entero válido."
                )
            normalizedId = str(int(cleanedSegment))
            if normalizedId == "0":
                raise ValueError(
                    "Campo 'telegramChatId': el id '0' no es válido."
                )
            if normalizedId not in seen:
                seen.add(normalizedId)
                chatIds.append(normalizedId)
        return tuple(chatIds)

    def formatForEnv(self, chatIds: Iterable[str]) -> str:
        """
        Une los ids con comas sin espacios, listo para el archivo `.env`.
        """
        return ",".join(chatIds)

    def formatForDisplay(self, chatIds: Iterable[str]) -> str:
        """
        Une los ids con coma y espacio, para mostrarlos en la ventana.
        """
        return ", ".join(chatIds)
