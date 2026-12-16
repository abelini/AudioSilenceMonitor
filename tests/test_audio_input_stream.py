"""Pruebas del stream de audio con PortAudio simulado."""

import logging

import numpy as np
import pytest

from silencemonitor.audio_input_stream import AudioInputStream


class FakeSoundDeviceStream:
    """Sustituto de `sounddevice.InputStream` que solo registra llamadas."""

    instances: list["FakeSoundDeviceStream"] = []

    def __init__(self, **kwargs: object) -> None:
        """Guarda los argumentos de apertura y se registra a sí mismo."""
        self.kwargs = kwargs
        self.startCount = 0
        self.stopCount = 0
        self.closeCount = 0
        type(self).instances.append(self)

    def start(self) -> None:
        """Marca que el stream falso inició."""
        self.startCount += 1

    def stop(self) -> None:
        """Marca que el stream falso se detuvo."""
        self.stopCount += 1

    def close(self) -> None:
        """Marca que el stream falso se cerró."""
        self.closeCount += 1


def _fakeDevices() -> list[dict[str, object]]:
    """Devuelve dispositivos de ejemplo con y sin entrada."""
    return [
        {"name": "Line In USB", "max_input_channels": 2},
        {"name": "Microphone Array", "max_input_channels": 1},
        {"name": "Altavoces", "max_input_channels": 0},
    ]


def _patchQueryDevices(
    monkeypatch: pytest.MonkeyPatch,
    devices: list[dict[str, object]],
) -> None:
    """Sustituye la consulta de dispositivos de PortAudio."""
    monkeypatch.setattr(
        "silencemonitor.audio_input_stream.sd.query_devices",
        lambda: devices,
    )


def testDefaultDeviceResolvesToNone(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sin nombre configurado se usa el dispositivo por defecto."""
    def failQuery() -> list[dict[str, object]]:
        """Falla si algo consulta los dispositivos sin necesidad."""
        raise AssertionError("No debía consultar dispositivos.")

    monkeypatch.setattr(
        "silencemonitor.audio_input_stream.sd.query_devices", failQuery
    )
    stream = AudioInputStream(None, 44100, 1.0)

    assert stream.resolveDeviceIndex() is None


def testResolveMatchesPartialNameIgnoringCase(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """La búsqueda es parcial y no distingue mayúsculas ni espacios."""
    _patchQueryDevices(monkeypatch, _fakeDevices())
    streamByUsb = AudioInputStream("  usb ", 44100, 1.0)
    streamByMic = AudioInputStream("MICROPHONE", 44100, 1.0)

    assert streamByUsb.resolveDeviceIndex() == 0
    assert streamByMic.resolveDeviceIndex() == 1


def testResolveNotFoundListsAvailableDevices(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Si no hay coincidencia el error lista los dispositivos de entrada."""
    _patchQueryDevices(monkeypatch, _fakeDevices())
    stream = AudioInputStream("TarjetaInexistente", 44100, 1.0)

    with pytest.raises(RuntimeError, match="Line In USB") as errorInfo:
        stream.resolveDeviceIndex()

    assert "Microphone Array" in str(errorInfo.value)
    assert "Altavoces" not in str(errorInfo.value)


def testCallbackDiscardsOldestBlockWhenQueueIsFull() -> None:
    """Con la cola llena se descarta el bloque más antiguo, no el nuevo."""
    stream = AudioInputStream(None, 44100, 1.0)

    for value in range(32):
        block = np.full((4, 1), float(value), dtype=np.float32)
        stream._audioCallback(block, 4, None, None)

    assert stream._queue.qsize() == 30
    oldestBlock = stream.readBlock(0.1)
    assert float(oldestBlock[0]) == 2.0


def testCallbackLogsStreamStatus(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """El estado reportado por PortAudio queda registrado como aviso."""
    logger = logging.getLogger("test-audio-stream")
    logger.setLevel(logging.DEBUG)
    stream = AudioInputStream(None, 44100, 1.0, logger)

    with caplog.at_level(logging.WARNING, logger="test-audio-stream"):
        stream._audioCallback(
            np.zeros((4, 1), dtype=np.float32), 4, None, "desbordamiento"
        )

    assert "desbordamiento" in caplog.text


def testCallbackDownmixesStereoBlocksToMono() -> None:
    """Un bloque estéreo se mezcla a mono promediando los canales."""
    stream = AudioInputStream(None, 44100, 1.0)
    stereoBlock = np.array(
        [[1.0, -1.0], [0.5, 0.5], [-0.25, 0.75]], dtype=np.float32
    )

    stream._audioCallback(stereoBlock, 3, None, None)

    monoBlock = stream.readBlock(0.1)
    assert monoBlock.shape == (3,)
    assert float(monoBlock[0]) == 0.0
    assert float(monoBlock[1]) == 0.5
    assert float(monoBlock[2]) == 0.25


def testResolveChannelCountUsesNativeDeviceChannels(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """La cantidad de canales de apertura es la nativa del dispositivo."""
    monkeypatch.setattr(
        "silencemonitor.audio_input_stream.sd.query_devices",
        lambda *args, **kwargs: {"name": "Fake Stereo", "max_input_channels": 2},
    )
    stream = AudioInputStream(None, 44100, 1.0)

    assert stream._resolveChannelCount(12) == 2
    assert stream._resolveChannelCount(None) == 2


def testReadBlockTimesOutWhenNoAudioArrives() -> None:
    """Sin bloques en la cola se lanza TimeoutError de forma rápida."""
    stream = AudioInputStream(None, 44100, 1.0)

    with pytest.raises(TimeoutError, match="bloque"):
        stream.readBlock(0.01)


def testContextManagerOpensAndClosesStream(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """El gestor de contexto abre el stream y lo cierra al salir."""
    FakeSoundDeviceStream.instances.clear()
    monkeypatch.setattr(
        "silencemonitor.audio_input_stream.sd.InputStream",
        FakeSoundDeviceStream,
    )
    monkeypatch.setattr(
        "silencemonitor.audio_input_stream.sd.query_devices",
        lambda **kwargs: {"name": "Fake Mono", "max_input_channels": 1},
    )
    stream = AudioInputStream(None, 44100, 1.0)

    with stream as entered:
        assert entered is stream
        stream.start()
        fakeStream = FakeSoundDeviceStream.instances[-1]
        assert fakeStream.startCount == 1
        assert fakeStream.kwargs["samplerate"] == 44100
        assert fakeStream.kwargs["blocksize"] == 44100
        assert fakeStream.kwargs["channels"] == 1
        assert fakeStream.kwargs["dtype"] == "float32"
        assert fakeStream.kwargs["device"] is None
        assert callable(fakeStream.kwargs["callback"])

    assert fakeStream.stopCount == 1
    assert fakeStream.closeCount == 1
    assert len(FakeSoundDeviceStream.instances) == 1


def testStopWithoutStartIsSafe() -> None:
    """Detener un stream nunca iniciado no produce errores."""
    stream = AudioInputStream(None, 44100, 1.0)

    stream.stop()
    stream.stop()


def testRejectsInvalidParameters() -> None:
    """La frecuencia y la duración deben ser positivas."""
    with pytest.raises(ValueError, match="sampleRate"):
        AudioInputStream(None, 0, 1.0)
    with pytest.raises(ValueError, match="blockDurationSeconds"):
        AudioInputStream(None, 44100, 0.0)
