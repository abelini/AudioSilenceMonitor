"""Pruebas del muestreador de nivel con un stream falso."""

from typing import cast

import numpy as np
import pytest

from silencemonitor.audio_input_stream import AudioInputStream
from silencemonitor.audio_level_analyzer import AudioLevelAnalyzer
from silencemonitor.gui.device_level_sampler import DeviceLevelSampler


class FakeSamplerStream:
    """Stream mínimo que entrega bloques prefijados y luego se agota."""

    def __init__(self, blocks: list[np.ndarray]) -> None:
        """Guarda los bloques a entregar y los contadores de uso."""
        self._blocks = list(blocks)
        self.startCount = 0
        self.stopCount = 0

    @property
    def blockDurationSeconds(self) -> float:
        """Duración de bloque que anuncia el stream falso."""
        return 0.25

    def start(self) -> None:
        """Marca que el muestreador abrió el stream."""
        self.startCount += 1

    def stop(self) -> None:
        """Marca que el muestreador cerró el stream."""
        self.stopCount += 1

    def readBlock(self, timeoutSeconds: float) -> np.ndarray:
        """Devuelve el siguiente bloque o lo agota como un TimeoutError."""
        if not self._blocks:
            raise TimeoutError("sin bloques")
        return self._blocks.pop(0)


def _createSampler(
    fakeStream: FakeSamplerStream,
) -> tuple[DeviceLevelSampler, AudioLevelAnalyzer]:
    """Crea el muestreador con el stream falso tipado como el real."""
    analyzer = AudioLevelAnalyzer()
    sampler = DeviceLevelSampler(
        cast(AudioInputStream, fakeStream), analyzer
    )
    return sampler, analyzer


def _block(value: float) -> np.ndarray:
    """Crea un bloque constante del nivel indicado."""
    return np.full(100, value, dtype=np.float32)


def testCollectsLevelStatistics() -> None:
    """Los niveles reportados coinciden con los bloques entregados."""
    fakeStream = FakeSamplerStream([_block(0.1), _block(0.3), _block(0.2)])
    sampler, analyzer = _createSampler(fakeStream)
    reported: list[tuple[float, float]] = []

    summary = sampler.sample(
        durationSeconds=30.0,
        shouldStop=lambda: False,
        onLevel=lambda rms, dbfs: reported.append((rms, dbfs)),
    )

    assert summary.blockCount == 3
    assert summary.minimumRms == pytest.approx(0.1)
    assert summary.maximumRms == pytest.approx(0.3)
    assert summary.averageRms == pytest.approx(0.2)
    assert summary.lastRms == pytest.approx(0.2)
    assert summary.lastDbfs == pytest.approx(analyzer.calculateDbfs(0.2))
    assert summary.timedOut is True
    assert [rms for rms, _dbfs in reported] == pytest.approx([0.1, 0.3, 0.2])
    assert fakeStream.startCount == 1
    assert fakeStream.stopCount == 1


def testStopsWhenAskedBeforeReading() -> None:
    """Con la señal de detención activa no se lee ningún bloque."""
    fakeStream = FakeSamplerStream([_block(0.5)])
    sampler, _analyzer = _createSampler(fakeStream)

    summary = sampler.sample(
        durationSeconds=30.0, shouldStop=lambda: True
    )

    assert summary.blockCount == 0
    assert summary.timedOut is False
    assert fakeStream.startCount == 1
    assert fakeStream.stopCount == 1


def testReportsTimeoutWhenNoBlocksArrive() -> None:
    """Sin bloques el resumen indica timeout en lugar de silencio."""
    fakeStream = FakeSamplerStream([])
    sampler, _analyzer = _createSampler(fakeStream)

    summary = sampler.sample(durationSeconds=30.0, shouldStop=lambda: False)

    assert summary.blockCount == 0
    assert summary.timedOut is True
    assert summary.minimumRms == 0.0


def testRejectsNonPositiveDuration() -> None:
    """Una duración de muestreo nula se rechaza sin abrir el stream."""
    fakeStream = FakeSamplerStream([])
    sampler, _analyzer = _createSampler(fakeStream)

    with pytest.raises(ValueError, match="durationSeconds"):
        sampler.sample(durationSeconds=0.0, shouldStop=lambda: False)

    assert fakeStream.startCount == 0
