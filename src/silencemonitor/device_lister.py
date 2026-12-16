"""Listado de dispositivos de entrada de audio disponibles."""

import sounddevice as sd

from silencemonitor.audio_device_info import AudioDeviceInfo


class DeviceLister:
    """
    Enumera los dispositivos de entrada que ofrece PortAudio.

    Solo incluye dispositivos con al menos un canal de entrada, que son
    los candidatos para conectar la línea de audio.
    """

    def listInputDevices(self) -> list[str]:
        """
        Devuelve una línea por dispositivo con índice, nombre y entradas.
        """
        lines: list[str] = []
        for device in self.listInputDeviceInfos():
            lines.append(
                f"{device.index}: {device.name} "
                f"(entradas: {device.inputChannels})"
            )
        return lines

    def listInputDeviceInfos(self) -> list[AudioDeviceInfo]:
        """
        Devuelve los dispositivos de entrada como datos estructurados.

        Es la fuente de la lista que muestra la interfaz gráfica.
        """
        devices: list[AudioDeviceInfo] = []
        for index, device in enumerate(sd.query_devices()):
            inputChannels = int(device.get("max_input_channels", 0))
            if inputChannels <= 0:
                continue
            deviceName = str(device.get("name", ""))
            devices.append(
                AudioDeviceInfo(
                    index=index,
                    name=deviceName,
                    inputChannels=inputChannels,
                )
            )
        return devices

    def printDevices(self) -> None:
        """
        Imprime los dispositivos de entrada disponibles por consola.
        """
        lines = self.listInputDevices()
        if not lines:
            print("No se encontraron dispositivos de entrada.")
            return
        for line in lines:
            print(line)
