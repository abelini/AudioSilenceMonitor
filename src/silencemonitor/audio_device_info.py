"""Información estructurada de un dispositivo de entrada de audio."""

from dataclasses import dataclass


@dataclass(frozen=True)
class AudioDeviceInfo:
    """
    Datos de un dispositivo de entrada tal como los devuelve PortAudio.

    Se usa para mostrar la lista de fuentes en la interfaz gráfica sin
    depender del formato de texto de `DeviceLister.listInputDevices`.
    """

    index: int
    name: str
    inputChannels: int
