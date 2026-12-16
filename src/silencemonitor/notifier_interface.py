"""Interfaz común para los canales de notificación."""

from abc import ABC, abstractmethod


class NotifierInterface(ABC):
    """
    Contrato de cualquier canal capaz de enviar un mensaje de texto.

    Permite sustituir Telegram por otro canal (correo, WhatsApp) sin
    modificar el servicio de monitoreo, y usar dobles en las pruebas.
    """

    @abstractmethod
    def sendMessage(self, message: str) -> bool:
        """
        Envía un mensaje y devuelve True solo si fue entregado.
        """
        raise NotImplementedError
