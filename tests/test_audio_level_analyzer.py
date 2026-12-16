"""Pruebas del cálculo de nivel de audio."""

import math

import numpy as np
import pytest

from silencemonitor.audio_level_analyzer import AudioLevelAnalyzer


def testSilenceHasZeroRms() -> None:
    """Un bloque de ceros puros tiene RMS 0."""
    analyzer = AudioLevelAnalyzer()

    assert analyzer.calculateRms(np.zeros(1024, dtype=np.float32)) == 0.0


def testEmptyArrayReturnsZero() -> None:
    """Un arreglo vacío devuelve RMS 0 en lugar de fallar."""
    analyzer = AudioLevelAnalyzer()

    assert analyzer.calculateRms(np.array([], dtype=np.float32)) == 0.0


def testSineWaveRmsMatchesAmplitude() -> None:
    """Una senoidal de amplitud A tiene RMS A / raíz de 2."""
    analyzer = AudioLevelAnalyzer()
    amplitude = 0.5
    angles = np.linspace(0.0, 2.0 * math.pi, 4096, endpoint=False)
    samples = (amplitude * np.sin(angles)).astype(np.float32)

    expectedRms = amplitude / math.sqrt(2.0)

    assert analyzer.calculateRms(samples) == pytest.approx(expectedRms, abs=1e-5)


def testAcceptsColumnShapedSamples() -> None:
    """Las muestras con forma de columna (frames, 1) se aplanan bien."""
    analyzer = AudioLevelAnalyzer()
    samples = np.full((512, 1), 0.25, dtype=np.float32)

    assert analyzer.calculateRms(samples) == pytest.approx(0.25)


def testDbfsConversion() -> None:
    """Los valores conocidos de dBFS coinciden con 20 * log10(rms)."""
    analyzer = AudioLevelAnalyzer()

    assert analyzer.calculateDbfs(1.0) == pytest.approx(0.0)
    assert analyzer.calculateDbfs(0.1) == pytest.approx(-20.0)
    assert analyzer.calculateDbfs(0.01) == pytest.approx(-40.0)


def testDbfsFloorForZeroAndTinyRms() -> None:
    """El RMS nulo o ínfimo queda en el piso de -120 dBFS."""
    analyzer = AudioLevelAnalyzer()

    assert analyzer.calculateDbfs(0.0) == -120.0
    assert analyzer.calculateDbfs(-0.5) == -120.0
    assert analyzer.calculateDbfs(1e-9) == -120.0


def testIsSilentComparesAgainstThreshold() -> None:
    """El silencio es estrictamente un RMS por debajo del umbral."""
    analyzer = AudioLevelAnalyzer()

    assert analyzer.isSilent(0.001, 0.01) is True
    assert analyzer.isSilent(0.01, 0.01) is False
    assert analyzer.isSilent(0.5, 0.01) is False
