"""Pruebas del servicio con dobles de stream y notificador."""

import logging
from dataclasses import replace
from datetime import datetime
from typing import cast

import numpy as np

from silencemonitor.app_config import AppConfig
from silencemonitor.audio_input_stream import AudioInputStream
from silencemonitor.audio_level_analyzer import AudioLevelAnalyzer
from silencemonitor.notifier_interface import NotifierInterface
from silencemonitor.silence_monitor_service import SilenceMonitorService
from silencemonitor.silence_tracker import SilenceTracker


class FakeClock:
    """Reloj monotónico manual para el tracker."""

    def __init__(self) -> None:
        """Crea el reloj en el instante 0."""
        self.currentTime = 0.0

    def __call__(self) -> float:
        """Devuelve el tiempo falso actual."""
        return self.currentTime

    def advance(self, seconds: float) -> None:
        """Avanza el tiempo falso la cantidad indicada."""
        self.currentTime += seconds


class FakeWallClock:
    """Reloj de pared manual para las marcas de fecha y hora."""

    def __init__(self, current: datetime) -> None:
        """Guarda el instante inicial del reloj falso."""
        self.current = current

    def __call__(self) -> datetime:
        """Devuelve el instante falso actual."""
        return self.current


class FakeSleeper:
    """Registra las esperas pedidas sin dormir de verdad."""

    def __init__(self) -> None:
        """Crea el registro de esperas vacío."""
        self.delays: list[float] = []

    def __call__(self, seconds: float) -> None:
        """Anota la espera solicitada por el servicio."""
        self.delays.append(seconds)


class FakeNotifier(NotifierInterface):
    """Notificador de prueba que guarda los mensajes enviados."""

    def __init__(self, result: bool = True) -> None:
        """Crea el notificador con el resultado de envío elegido."""
        self._result = result
        self.messages: list[str] = []

    def sendMessage(self, message: str) -> bool:
        """Registra el mensaje y devuelve el resultado programado."""
        self.messages.append(message)
        return self._result


class FakeAudioStream:
    """Stream falso que ejecuta las acciones programadas al leer."""

    def __init__(
        self,
        actions: list[np.ndarray | BaseException] | None = None,
        failuresOnStart: int = 0,
    ) -> None:
        """Guarda las acciones de lectura y los fallos de apertura."""
        if actions is None:
            self._actions: list[np.ndarray | BaseException] = []
        else:
            self._actions = list(actions)
        self._failuresOnStart = failuresOnStart
        self.startCount = 0
        self.stopCount = 0

    @property
    def blockDurationSeconds(self) -> float:
        """Duración de bloque que anuncia el stream falso."""
        return 1.0

    def start(self) -> None:
        """Cuenta la apertura y falla las veces programadas."""
        self.startCount += 1
        if self._failuresOnStart > 0:
            self._failuresOnStart -= 1
            raise RuntimeError("no se pudo abrir el dispositivo")

    def stop(self) -> None:
        """Cuenta los cierres del stream falso."""
        self.stopCount += 1

    def readBlock(self, timeoutSeconds: float) -> np.ndarray:
        """Ejecuta la siguiente acción programada o corta con Ctrl+C."""
        if not self._actions:
            raise KeyboardInterrupt()
        action = self._actions.pop(0)
        if isinstance(action, BaseException):
            raise action
        return action


def _createConfig() -> AppConfig:
    """Crea una configuración válida con los valores de la especificación."""
    return AppConfig(
        inputDeviceName=None,
        sampleRate=44100,
        blockDurationSeconds=1.0,
        silenceThresholdRms=0.01,
        silenceDurationSeconds=30.0,
        notificationCooldownSeconds=300.0,
        deviceRetrySeconds=15.0,
        telegramRetryAttempts=3,
        heartbeatEnabled=False,
        heartbeatHour=9,
        logDirectory="logs",
        logLevel="INFO",
        stationName="Radio UAS",
        telegramBotToken="token-falso",
        telegramChatId="12345",
    )


def _createService(
    stream: FakeAudioStream | None = None,
    config: AppConfig | None = None,
    notifierResult: bool = True,
    wallStart: datetime | None = None,
) -> tuple[
    SilenceMonitorService,
    FakeNotifier,
    FakeClock,
    FakeWallClock,
    FakeSleeper,
    FakeAudioStream,
]:
    """Ensambla un servicio con dobles y devuelve todas las piezas."""
    actualConfig = config if config is not None else _createConfig()
    actualStream = stream if stream is not None else FakeAudioStream()
    actualWallStart = (
        wallStart if wallStart is not None else datetime(2026, 12, 16, 14, 3, 10)
    )
    clock = FakeClock()
    tracker = SilenceTracker(
        actualConfig.silenceDurationSeconds,
        actualConfig.notificationCooldownSeconds,
        clock,
    )
    wallClock = FakeWallClock(actualWallStart)
    sleeper = FakeSleeper()
    notifier = FakeNotifier(notifierResult)
    logger = logging.getLogger("test-silence-monitor-service")
    service = SilenceMonitorService(
        actualConfig,
        cast(AudioInputStream, actualStream),
        AudioLevelAnalyzer(),
        tracker,
        notifier,
        logger,
        sleeper,
        wallClock,
    )
    return service, notifier, clock, wallClock, sleeper, actualStream


def _soundBlock() -> np.ndarray:
    """Crea un bloque con audio bien por encima del umbral."""
    return np.full(100, 0.5, dtype=np.float32)


def _silentBlock() -> np.ndarray:
    """Crea un bloque de silencio total."""
    return np.zeros(100, dtype=np.float32)


def testAudioPresentSendsNoNotifications() -> None:
    """Con audio continuo no se envía ningún mensaje."""
    service, notifier, _clock, _wall, _sleeper, _stream = _createService()

    for _index in range(5):
        service.processBlock(_soundBlock())

    assert notifier.messages == []


def testShortSilenceSendsNoNotifications() -> None:
    """Un silencio breve que termina antes del plazo no avisa nada."""
    service, notifier, clock, _wall, _sleeper, _stream = _createService()

    service.processBlock(_silentBlock())
    clock.advance(10.0)
    service.processBlock(_silentBlock())
    service.processBlock(_soundBlock())

    assert notifier.messages == []


def testSilenceAlertReminderAndRecoveryMessages() -> None:
    """La secuencia completa produce alerta, recordatorio y recuperación."""
    service, notifier, clock, wallClock, _sleeper, _stream = _createService()

    service.processBlock(_soundBlock())
    service.processBlock(_silentBlock())
    clock.advance(29.0)
    service.processBlock(_silentBlock())
    assert notifier.messages == []

    clock.advance(1.0)
    service.processBlock(_silentBlock())
    assert len(notifier.messages) == 1
    assert "Silencio en la línea de audio" in notifier.messages[0]
    assert "[Radio UAS]" in notifier.messages[0]
    assert "Duración: 30 s" in notifier.messages[0]
    assert "Inicio: 2026-12-16 14:03:10" in notifier.messages[0]

    clock.advance(299.0)
    service.processBlock(_silentBlock())
    assert len(notifier.messages) == 1

    clock.advance(1.0)
    service.processBlock(_silentBlock())
    assert len(notifier.messages) == 2
    assert "Duración: 5 min 30 s" in notifier.messages[1]

    wallClock.current = datetime(2026, 12, 16, 14, 5, 25)
    service.processBlock(_soundBlock())
    assert len(notifier.messages) == 3
    assert "Audio recuperado" in notifier.messages[2]
    assert "Duración del silencio: 5 min 30 s" in notifier.messages[2]
    assert "Hora: 2026-12-16 14:05:25" in notifier.messages[2]


def testFailedSendDoesNotRaise() -> None:
    """Si Telegram falla, el procesamiento del bloque continúa sin romper."""
    service, notifier, clock, _wall, _sleeper, _stream = _createService(
        notifierResult=False
    )

    service.processBlock(_silentBlock())
    clock.advance(30.0)
    service.processBlock(_silentBlock())

    assert len(notifier.messages) == 1


def testDeviceFailureNotifiesOncePerIncident() -> None:
    """El mismo incidente avisa una vez; al volver el audio se rearma."""
    service, notifier, _clock, _wall, sleeper, _stream = _createService()

    service.handleDeviceFailure(RuntimeError("dispositivo desconectado"))
    service.handleDeviceFailure(RuntimeError("sigue desconectado"))

    assert len(notifier.messages) == 1
    assert "Fallo en el dispositivo" in notifier.messages[0]
    assert sleeper.delays == [15.0, 15.0]

    service.processBlock(_soundBlock())
    service.handleDeviceFailure(RuntimeError("otra vez desconectado"))

    assert len(notifier.messages) == 2
    assert sleeper.delays == [15.0, 15.0, 15.0]


def testHeartbeatSentOncePerDay() -> None:
    """El heartbeat sale una vez por fecha a la hora configurada."""
    config = replace(
        _createConfig(), heartbeatEnabled=True, heartbeatHour=9
    )
    service, notifier, _clock, wallClock, _sleeper, _stream = _createService(
        config=config, wallStart=datetime(2026, 12, 16, 9, 0, 0)
    )

    service.sendHeartbeatIfDue()
    service.sendHeartbeatIfDue()
    assert len(notifier.messages) == 1
    assert "Sigo activo" in notifier.messages[0]

    wallClock.current = datetime(2026, 12, 17, 9, 0, 0)
    service.sendHeartbeatIfDue()
    assert len(notifier.messages) == 2


def testHeartbeatDisabledByDefault() -> None:
    """Sin heartbeat activado nunca se envía el mensaje diario."""
    service, notifier, _clock, _wall, _sleeper, _stream = _createService(
        wallStart=datetime(2026, 12, 16, 9, 0, 0)
    )

    service.sendHeartbeatIfDue()

    assert notifier.messages == []


def testRunReconnectsAfterReadTimeout() -> None:
    """Un TimeoutError de lectura notifica una vez y reabre el stream."""
    stream = FakeAudioStream(
        actions=[TimeoutError("dispositivo colgado"), KeyboardInterrupt()]
    )
    service, notifier, _clock, _wall, sleeper, _stream = _createService(
        stream=stream
    )

    service.run()

    assert stream.startCount == 2
    assert len(notifier.messages) == 1
    assert "Fallo en el dispositivo" in notifier.messages[0]
    assert sleeper.delays == [15.0]


def testRunRetriesAfterOpenFailure() -> None:
    """Si abrir el dispositivo falla, se espera y se reintenta sin morir."""
    stream = FakeAudioStream(
        actions=[KeyboardInterrupt()], failuresOnStart=1
    )
    service, notifier, _clock, _wall, sleeper, _stream = _createService(
        stream=stream
    )

    service.run()

    assert stream.startCount == 2
    assert len(notifier.messages) == 1
    assert sleeper.delays == [15.0]
