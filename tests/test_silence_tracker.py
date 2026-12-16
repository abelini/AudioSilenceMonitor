"""Pruebas de la máquina de estados de silencio con un reloj falso."""

import pytest

from silencemonitor.silence_event import SilenceEvent
from silencemonitor.silence_tracker import SilenceTracker

_SILENCE_DURATION = 30.0
_COOLDOWN = 300.0


class FakeClock:
    """Reloj manual cuyo tiempo solo avanza cuando la prueba lo pide."""

    def __init__(self) -> None:
        """Crea el reloj en el instante 0."""
        self.currentTime = 0.0

    def __call__(self) -> float:
        """Devuelve el tiempo falso actual."""
        return self.currentTime

    def advance(self, seconds: float) -> None:
        """Avanza el tiempo falso la cantidad indicada."""
        self.currentTime += seconds


def _createTracker() -> tuple[SilenceTracker, FakeClock]:
    """Crea un tracker de 30 s / 300 s con su reloj falso asociado."""
    clock = FakeClock()
    tracker = SilenceTracker(_SILENCE_DURATION, _COOLDOWN, clock)
    return tracker, clock


def testShortSilenceDoesNotAlert() -> None:
    """Un silencio que termina antes del plazo no genera eventos."""
    tracker, clock = _createTracker()

    assert tracker.update(True) is SilenceEvent.NONE
    clock.advance(10.0)
    assert tracker.update(True) is SilenceEvent.NONE
    assert tracker.update(False) is SilenceEvent.NONE
    assert tracker.currentSilenceSeconds() == 0.0


def testLongSilenceAlertsExactlyAtDuration() -> None:
    """La alerta llega recién al cumplirse la duración configurada."""
    tracker, clock = _createTracker()

    assert tracker.update(True) is SilenceEvent.NONE
    clock.advance(29.0)
    assert tracker.update(True) is SilenceEvent.NONE
    clock.advance(1.0)
    assert tracker.update(True) is SilenceEvent.SILENCE_ALERT


def testAlertDoesNotRepeatBeforeCooldown() -> None:
    """Tras alertar, el silencio continuo no repite antes del cooldown."""
    tracker, clock = _createTracker()
    tracker.update(True)
    clock.advance(_SILENCE_DURATION)
    assert tracker.update(True) is SilenceEvent.SILENCE_ALERT

    clock.advance(_COOLDOWN - 1.0)
    assert tracker.update(True) is SilenceEvent.NONE


def testAlertRepeatsAfterCooldown() -> None:
    """Pasado el cooldown el silencio continuo vuelve a alertar."""
    tracker, clock = _createTracker()
    tracker.update(True)
    clock.advance(_SILENCE_DURATION)
    tracker.update(True)

    clock.advance(_COOLDOWN)
    assert tracker.update(True) is SilenceEvent.SILENCE_ALERT


def testRecoveryAfterAlertReportsTotalDuration() -> None:
    """El audio tras una alerta devuelve RECOVERY y su duración total."""
    tracker, clock = _createTracker()
    tracker.update(True)
    clock.advance(_SILENCE_DURATION)
    tracker.update(True)
    clock.advance(45.0)

    event = tracker.update(False)

    assert event is SilenceEvent.RECOVERY
    assert tracker.lastSilenceSeconds() == 75.0
    assert tracker.currentSilenceSeconds() == 0.0


def testRecoveryWithoutPreviousAlertReturnsNone() -> None:
    """Si nunca hubo alerta, el regreso del audio no notifica nada."""
    tracker, clock = _createTracker()

    assert tracker.update(False) is SilenceEvent.NONE
    tracker.update(True)
    clock.advance(5.0)
    assert tracker.update(False) is SilenceEvent.NONE


def testSeparateSilencesDoNotAccumulate() -> None:
    """Dos silencios breves separados no suman para llegar a la alerta."""
    tracker, clock = _createTracker()

    tracker.update(True)
    clock.advance(20.0)
    assert tracker.update(True) is SilenceEvent.NONE
    assert tracker.update(False) is SilenceEvent.NONE

    tracker.update(True)
    clock.advance(20.0)
    assert tracker.update(True) is SilenceEvent.NONE
    clock.advance(10.0)
    assert tracker.update(True) is SilenceEvent.SILENCE_ALERT


def testCurrentSilenceSecondsTracksOngoingSilence() -> None:
    """La duración en curso crece mientras el silencio continúa."""
    tracker, clock = _createTracker()

    assert tracker.currentSilenceSeconds() == 0.0
    tracker.update(True)
    clock.advance(12.0)

    assert tracker.currentSilenceSeconds() == 12.0


def testNewSilenceAfterRecoveryAlertsAgain() -> None:
    """Después de una recuperación el ciclo de detección vuelve a empezar."""
    tracker, clock = _createTracker()
    tracker.update(True)
    clock.advance(_SILENCE_DURATION)
    tracker.update(True)
    assert tracker.update(False) is SilenceEvent.RECOVERY

    tracker.update(True)
    clock.advance(_SILENCE_DURATION)
    assert tracker.update(True) is SilenceEvent.SILENCE_ALERT


def testRejectsNegativeDurations() -> None:
    """Los valores negativos de duración o cooldown se rechazan."""
    with pytest.raises(ValueError, match="silenceDurationSeconds"):
        SilenceTracker(-1.0, _COOLDOWN, FakeClock())
    with pytest.raises(ValueError, match="cooldownSeconds"):
        SilenceTracker(_SILENCE_DURATION, -1.0, FakeClock())
