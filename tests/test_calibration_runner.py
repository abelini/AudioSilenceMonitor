"""Pruebas del modo de calibración con un stream falso."""

from typing import cast

import numpy as np
import pytest

from silencemonitor.audio_input_stream import AudioInputStream
from silencemonitor.audio_level_analyzer import AudioLevelAnalyzer
from silencemonitor.calibration_runner import CalibrationRunner


class FakeCalibrationStream:
    """Stream mínimo que entrega bloques prefijados y luego se agota."""

    def __init__(self, blocks: list[np.ndarray]) -> None:
        """Guarda los bloques a entregar y contadores de apertura/cierre."""
        self._blocks = list(blocks)
        self.startCount = 0
        self.stopCount = 0

    @property
    def blockDurationSeconds(self) -> float:
        """Duración de bloque que anuncia el stream falso."""
        return 1.0

    def start(self) -> None:
        """Marca que la calibración abrió el stream."""
        self.startCount += 1

    def stop(self) -> None:
        """Marca que la calibración cerró el stream."""
        self.stopCount += 1

    def readBlock(self, timeoutSeconds: float) -> np.ndarray:
        """Devuelve el siguiente bloque o agota como un TimeoutError."""
        if not self._blocks:
            raise TimeoutError("sin bloques")
        return self._blocks.pop(0)


def _createRunner(
    fakeStream: FakeCalibrationStream,
) -> CalibrationRunner:
    """Crea el runner con el stream falso tipado como el real."""
    return CalibrationRunner(
        cast(AudioInputStream, fakeStream), AudioLevelAnalyzer()
    )


def _block(value: float) -> np.ndarray:
    """Crea un bloque constante del nivel indicado."""
    return np.full(100, value, dtype=np.float32)


def testRunPrintsLevelsAndSummary(capsys: pytest.CaptureFixture[str]) -> None:
    """Cada bloque se imprime con RMS/dBFS y al final hay resumen y sugerencia."""
    fakeStream = FakeCalibrationStream([_block(0.001), _block(0.003), _block(0.1)])
    runner = _createRunner(fakeStream)

    runner.run(0.01)

    output = capsys.readouterr().out
    assert "RMS 0.0010" in output
    assert "RMS 0.1000" in output
    assert "dBFS" in output
    assert "RMS mínimo" in output
    assert "RMS máximo" in output
    assert "RMS promedio" in output
    assert "Sugerencia para silenceThresholdRms: 0.0020" in output
    assert fakeStream.startCount == 1
    assert fakeStream.stopCount == 1


def testRunSuggestsDefaultThresholdForDigitalSilence(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Con silencio digital total se sugiere el umbral por defecto."""
    fakeStream = FakeCalibrationStream([_block(0.0), _block(0.0)])
    runner = _createRunner(fakeStream)

    runner.run(0.01)

    assert "Sugerencia para silenceThresholdRms: 0.0100" in capsys.readouterr().out


def testRunReportsWhenNoBlocksArrive(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Si el dispositivo no entrega nada se avisa y el stream se cierra."""
    fakeStream = FakeCalibrationStream([])
    runner = _createRunner(fakeStream)

    runner.run(0.01)

    output = capsys.readouterr().out
    assert "No se recibieron bloques" in output
    assert fakeStream.stopCount == 1


def testRunRejectsNonPositiveDuration() -> None:
    """Una duración de calibración nula o negativa se rechaza."""
    runner = _createRunner(FakeCalibrationStream([]))

    with pytest.raises(ValueError, match="durationSeconds"):
        runner.run(0.0)
