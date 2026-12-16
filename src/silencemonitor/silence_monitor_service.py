"""Servicio principal que orquesta captura, detección y notificación."""

import logging
import time
from collections.abc import Callable
from datetime import date, datetime

import numpy as np
import sounddevice as sd

from silencemonitor.app_config import AppConfig
from silencemonitor.audio_input_stream import AudioInputStream
from silencemonitor.audio_level_analyzer import AudioLevelAnalyzer
from silencemonitor.notifier_interface import NotifierInterface
from silencemonitor.silence_event import SilenceEvent
from silencemonitor.silence_tracker import SilenceTracker

_UNEXPECTED_ERROR_WAIT_SECONDS = 5.0
_READ_TIMEOUT_EXTRA_SECONDS = 5.0


class SilenceMonitorService:
    """
    Orquesta el stream de audio, el análisis y las notificaciones.

    Recibe todas sus dependencias por constructor. Controla el inicio
    del silencio en hora de pared para los mensajes (el tracker usa un
    reloj monotónico para medir duraciones), notifica cada fallo de
    dispositivo una sola vez por incidente y nunca muere ante un error
    inesperado: registra, espera y reintenta.
    """

    def __init__(
        self,
        config: AppConfig,
        audioInputStream: AudioInputStream,
        audioLevelAnalyzer: AudioLevelAnalyzer,
        silenceTracker: SilenceTracker,
        notifier: NotifierInterface,
        logger: logging.Logger,
        sleeper: Callable[[float], None] = time.sleep,
        wallClock: Callable[[], datetime] = datetime.now,
    ) -> None:
        """
        Guarda las dependencias y el estado inicial del servicio.

        El `sleeper` y el `wallClock` son inyectables para probar el
        servicio sin esperas reales ni depender de la hora del sistema.
        """
        self._config = config
        self._audioInputStream = audioInputStream
        self._audioLevelAnalyzer = audioLevelAnalyzer
        self._silenceTracker = silenceTracker
        self._notifier = notifier
        self._logger = logger
        self._sleeper = sleeper
        self._wallClock = wallClock
        self._silenceStartedAt: datetime | None = None
        self._deviceFailureNotified = False
        self._lastHeartbeatDate: date | None = None

    def run(self) -> None:
        """
        Ejecuta el bucle principal con reconexión del dispositivo.

        Captura `KeyboardInterrupt` para cerrar el stream de forma
        ordenada y volver con código de salida 0 desde `main`.
        """
        self._logger.info(
            "Monitor de silencio iniciado para %s.", self._config.stationName
        )
        try:
            while True:
                try:
                    self._audioInputStream.start()
                except KeyboardInterrupt:
                    raise
                except Exception as error:
                    self._audioInputStream.stop()
                    self.handleDeviceFailure(error)
                    continue

                self._logger.info("Escuchando la línea de audio...")
                try:
                    while True:
                        samples = self._audioInputStream.readBlock(
                            self._config.blockDurationSeconds
                            + _READ_TIMEOUT_EXTRA_SECONDS
                        )
                        self.processBlock(samples)
                        self.sendHeartbeatIfDue()
                except KeyboardInterrupt:
                    raise
                except (TimeoutError, RuntimeError, OSError, sd.PortAudioError) as error:
                    self._audioInputStream.stop()
                    self.handleDeviceFailure(error)
                except Exception as error:
                    self._logger.error(
                        "Error inesperado en el bucle de monitoreo: %s",
                        self._maskSecrets(str(error)),
                        exc_info=True,
                    )
                    self._audioInputStream.stop()
                    self._sleeper(_UNEXPECTED_ERROR_WAIT_SECONDS)
        except KeyboardInterrupt:
            self._logger.info("Deteniendo el monitor de silencio...")
        finally:
            self._audioInputStream.stop()
            self._logger.info("Monitor de silencio detenido.")

    def processBlock(self, samples: np.ndarray) -> None:
        """
        Procesa un bloque: mide su nivel, actualiza el tracker y actúa.

        El primer bloque silencioso fija el instante de pared para el
        mensaje de alerta. Un bloque procesado con éxito limpia el aviso
        de fallo de dispositivo, porque el audio ya está llegando.
        """
        rms = self._audioLevelAnalyzer.calculateRms(samples)
        dbfs = self._audioLevelAnalyzer.calculateDbfs(rms)
        self._logger.debug("Bloque de audio: RMS %.4f (%.1f dBFS)", rms, dbfs)

        silent = self._audioLevelAnalyzer.isSilent(
            rms, self._config.silenceThresholdRms
        )
        if silent and self._silenceStartedAt is None:
            self._silenceStartedAt = self._wallClock()

        event = self._silenceTracker.update(silent)
        self._deviceFailureNotified = False

        if event is not SilenceEvent.NONE:
            self.handleEvent(event)
        if event is SilenceEvent.RECOVERY or (
            not silent and event is SilenceEvent.NONE
        ):
            self._silenceStartedAt = None

    def handleEvent(self, event: SilenceEvent) -> None:
        """
        Construye y envía el mensaje correspondiente a un evento.
        """
        if event is SilenceEvent.NONE:
            return
        if event is SilenceEvent.SILENCE_ALERT:
            message = self.buildSilenceMessage()
            self._logger.warning(message)
            if not self._sendMessage(message, "la alerta de silencio"):
                self._logger.error(
                    "No se pudo entregar la alerta de silencio a Telegram; "
                    "el monitoreo continúa."
                )
            return

        message = self.buildRecoveryMessage()
        self._logger.info(message)
        if not self._sendMessage(message, "el aviso de recuperación"):
            self._logger.error(
                "No se pudo entregar el aviso de recuperación a Telegram; "
                "el monitoreo continúa."
            )

    def buildSilenceMessage(self) -> str:
        """
        Arma el mensaje de alerta con la duración y el inicio del silencio.
        """
        durationSeconds = self._silenceTracker.currentSilenceSeconds()
        startedAt = (
            self._silenceStartedAt
            if self._silenceStartedAt is not None
            else self._wallClock()
        )
        return (
            f"⚠️ [{self._config.stationName}] Silencio en la línea de audio\n"
            f"Duración: {self._formatDuration(durationSeconds)}\n"
            f"Inicio: {startedAt.strftime('%Y-%m-%d %H:%M:%S')}"
        )

    def buildRecoveryMessage(self) -> str:
        """
        Arma el aviso de recuperación con la duración total del silencio.
        """
        durationSeconds = self._silenceTracker.lastSilenceSeconds()
        recoveredAt = self._wallClock()
        return (
            f"✅ [{self._config.stationName}] Audio recuperado\n"
            f"Duración del silencio: {self._formatDuration(durationSeconds)}\n"
            f"Hora: {recoveredAt.strftime('%Y-%m-%d %H:%M:%S')}"
        )

    def handleDeviceFailure(self, error: Exception) -> None:
        """
        Registra un fallo de audio, lo notifica una vez y espera.

        La espera es `deviceRetrySeconds` antes de que el bucle principal
        reintente abrir el dispositivo. Si el mismo incidente sigue, no
        se repite el aviso hasta que vuelva a llegar audio.
        """
        self._logger.error(
            "Fallo del dispositivo de audio: %s",
            self._maskSecrets(str(error)),
            exc_info=True,
        )
        if not self._deviceFailureNotified:
            self._deviceFailureNotified = True
            message = (
                f"❌ [{self._config.stationName}] Fallo en el dispositivo "
                f"de audio\nError: {self._maskSecrets(str(error))}\n"
                "Reintentando abrir el dispositivo..."
            )
            self._sendMessage(message, "el aviso de fallo de dispositivo")
        self._sleeper(self._config.deviceRetrySeconds)

    def sendHeartbeatIfDue(self) -> None:
        """
        Envía el mensaje diario de vida si está activado y toca hoy.

        Solo se envía una vez por fecha; si el proceso arranca ya pasada
        la hora configurada, lo envía en el primer bloque de ese día.
        """
        if not self._config.heartbeatEnabled:
            return
        now = self._wallClock()
        today = now.date()
        if now.hour != self._config.heartbeatHour:
            return
        if self._lastHeartbeatDate == today:
            return
        self._lastHeartbeatDate = today

        message = (
            f"💓 [{self._config.stationName}] Sigo activo\n"
            f"Hora: {now.strftime('%Y-%m-%d %H:%M:%S')}"
        )
        if self._sendMessage(message, "el heartbeat diario"):
            self._logger.info("Heartbeat diario enviado.")
        else:
            self._logger.error(
                "No se pudo entregar el heartbeat diario; el monitoreo continúa."
            )

    def _sendMessage(self, message: str, description: str) -> bool:
        """
        Envía un mensaje protegiendo el bucle ante errores del notificador.
        """
        try:
            return self._notifier.sendMessage(message)
        except Exception as error:
            self._logger.error(
                "Error al enviar %s a Telegram: %s",
                description,
                self._maskSecrets(str(error)),
            )
            return False

    def _maskSecrets(self, text: str) -> str:
        """
        Reemplaza el token de Telegram en un texto antes de registrarlo.
        """
        token = self._config.telegramBotToken
        if not token:
            return text
        return text.replace(token, "***")

    def _formatDuration(self, seconds: float) -> str:
        """
        Formatea una duración como `45 s`, `2 min 15 s` o `1 h 2 min 3 s`.
        """
        totalSeconds = int(round(max(0.0, seconds)))
        hours, remainder = divmod(totalSeconds, 3600)
        minutes, remainingSeconds = divmod(remainder, 60)
        if hours > 0:
            return f"{hours} h {minutes} min {remainingSeconds} s"
        if minutes > 0:
            return f"{minutes} min {remainingSeconds} s"
        return f"{remainingSeconds} s"
