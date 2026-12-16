"""Captura continua de audio con un stream de PortAudio."""

import logging
import queue
from types import TracebackType
from typing import Any

import numpy as np
import sounddevice as sd

_QUEUE_MAX_SIZE = 30


class AudioInputStream:
    """
    Encapsula un `sounddevice.InputStream` con una cola acotada.

    El stream se abre con los canales nativos del dispositivo (en WASAPI
    muchos endpoints estéreo no entregan audio si se les pide un solo
    canal) y el callback mezcla cada bloque a mono antes de encolarlo.
    Si la cola está llena descarta el bloque más antiguo y lo registra.
    Así la captura no tiene huecos ni crece sin límite.
    """

    def __init__(
        self,
        deviceName: str | None,
        sampleRate: int,
        blockDurationSeconds: float,
        logger: logging.Logger | None = None,
    ) -> None:
        """
        Guarda el dispositivo buscado y los parámetros del flujo.

        Lanza `ValueError` si la frecuencia o la duración son inválidas.
        """
        if sampleRate <= 0:
            raise ValueError("Campo 'sampleRate': debe ser un entero mayor que 0.")
        if blockDurationSeconds <= 0:
            raise ValueError(
                "Campo 'blockDurationSeconds': debe ser mayor que 0."
            )
        self._deviceName = deviceName
        self._sampleRate = sampleRate
        self._blockDurationSeconds = float(blockDurationSeconds)
        self._logger = (
            logger if logger is not None else logging.getLogger(__name__)
        )
        self._queue: queue.Queue[np.ndarray] = queue.Queue(
            maxsize=_QUEUE_MAX_SIZE
        )
        self._stream: Any | None = None
        self._inputChannels = 1

    @property
    def blockDurationSeconds(self) -> float:
        """Duración en segundos de cada bloque capturado."""
        return self._blockDurationSeconds

    def resolveDeviceIndex(self) -> int | None:
        """
        Busca el índice del dispositivo configurado por nombre.

        La comparación es parcial y no distingue mayúsculas, solo entre
        dispositivos con canales de entrada. Devuelve None para usar el
        dispositivo por defecto. Si no encuentra ninguno, lanza
        `RuntimeError` con la lista de dispositivos disponibles.
        """
        if self._deviceName is None:
            return None
        targetName = self._deviceName.strip().casefold()
        if not targetName:
            return None

        availableLines: list[str] = []
        for index, device in enumerate(sd.query_devices()):
            inputChannels = int(device.get("max_input_channels", 0))
            if inputChannels <= 0:
                continue
            deviceName = str(device.get("name", ""))
            availableLines.append(
                f"{index}: {deviceName} (entradas: {inputChannels})"
            )
            if targetName in deviceName.casefold():
                return index

        availableText = (
            "\n".join(availableLines) if availableLines else "(ninguno)"
        )
        raise RuntimeError(
            f"No se encontró ningún dispositivo de entrada parecido a "
            f"'{self._deviceName}'. Dispositivos disponibles:\n{availableText}"
        )

    def start(self) -> None:
        """
        Abre el stream `float32` con los canales nativos del dispositivo
        y comienza la captura continua; el callback mezcla a mono.

        Si el stream ya estaba abierto la llamada no hace nada, para
        poder reintentar la apertura sin duplicar capturas.
        """
        if self._stream is not None:
            return
        deviceIndex = self.resolveDeviceIndex()
        self._inputChannels = self._resolveChannelCount(deviceIndex)
        stream = sd.InputStream(
            samplerate=self._sampleRate,
            blocksize=self._blockSize(),
            device=deviceIndex,
            channels=self._inputChannels,
            dtype="float32",
            callback=self._audioCallback,
        )
        self._stream = stream
        try:
            stream.start()
        except Exception:
            self._stream = None
            raise

    def readBlock(self, timeoutSeconds: float) -> np.ndarray:
        """
        Toma el bloque de audio más antiguo de la cola.

        Lanza `TimeoutError` si no llega ningún bloque en el plazo, lo
        que se interpreta como un dispositivo colgado o desaparecido.
        """
        try:
            return self._queue.get(timeout=timeoutSeconds)
        except queue.Empty as error:
            raise TimeoutError(
                f"No llegó ningún bloque de audio en {timeoutSeconds:.1f} s; "
                "el dispositivo puede estar colgado o haber desaparecido."
            ) from error

    def stop(self) -> None:
        """
        Cierra el stream de forma segura y vacía la cola de bloques.

        Es seguro llamarlo varias veces o sin haber iniciado la captura.
        """
        stream = self._stream
        self._stream = None
        if stream is not None:
            try:
                stream.stop()
            except Exception:
                self._logger.debug(
                    "Error al detener el stream de audio.", exc_info=True
                )
            try:
                stream.close()
            except Exception:
                self._logger.debug(
                    "Error al cerrar el stream de audio.", exc_info=True
                )
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break

    def __enter__(self) -> "AudioInputStream":
        """
        Inicia la captura y devuelve el propio stream.

        Permite usar la clase como gestor de contexto.
        """
        self.start()
        return self

    def __exit__(
        self,
        excType: type[BaseException] | None,
        excValue: BaseException | None,
        tracebackObject: TracebackType | None,
    ) -> None:
        """
        Detiene la captura al salir del bloque `with`.
        """
        self.stop()

    def _blockSize(self) -> int:
        """
        Calcula el tamaño de bloque en muestras según la configuración.
        """
        return int(round(self._sampleRate * self._blockDurationSeconds))

    def _resolveChannelCount(self, deviceIndex: int | None) -> int:
        """
        Devuelve los canales de entrada nativos del dispositivo elegido.

        En WASAPI, pedir un canal a un endpoint estéreo puede hacer que
        PortAudio no entregue ningún bloque, así que se abre el stream
        con todos sus canales y se mezcla a mono en el callback. Si la
        consulta falla se devuelve 1 y la apertura ya reportará el error.
        """
        try:
            if deviceIndex is None:
                deviceInfo = sd.query_devices(kind="input")
            else:
                deviceInfo = sd.query_devices(deviceIndex)
        except Exception:
            return 1
        inputChannels = int(deviceInfo.get("max_input_channels", 1) or 1)
        return max(1, inputChannels)

    def _audioCallback(
        self,
        indata: np.ndarray,
        frames: int,
        timeInfo: Any,
        status: Any,
    ) -> None:
        """
        Copia cada bloque del hardware en la cola sin bloquearse,
        mezclando a mono si el dispositivo entrega varios canales.

        Corre en el hilo de audio: nunca debe esperar. Si la cola está
        llena descarta el bloque más antiguo y registra el desbordamiento.
        """
        if status:
            self._logger.warning("Estado del stream de audio: %s", status)
        values = np.asarray(indata, dtype=np.float32)
        if values.ndim == 2 and values.shape[1] > 1:
            monoSamples = np.mean(values, axis=1).astype(np.float32)
        elif values.ndim == 2:
            monoSamples = values[:, 0]
        else:
            monoSamples = values.reshape(-1)
        samples = monoSamples[:frames].copy()
        if samples.size == 0:
            return
        try:
            self._queue.put_nowait(samples)
            return
        except queue.Full:
            pass
        try:
            self._queue.get_nowait()
        except queue.Empty:
            return
        self._logger.warning(
            "La cola de audio estaba llena: se descartó el bloque más antiguo."
        )
        try:
            self._queue.put_nowait(samples)
        except queue.Full:
            self._logger.warning(
                "La cola de audio estaba llena: se descartó el bloque nuevo."
            )
