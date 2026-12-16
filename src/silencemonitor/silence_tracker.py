"""Máquina de estados pura que decide cuándo alertar por silencio."""

import time
from collections.abc import Callable

from silencemonitor.silence_event import SilenceEvent

_STATE_SOUND = "SOUND"
_STATE_SILENT_PENDING = "SILENT_PENDING"
_STATE_ALERTED = "ALERTED"


class SilenceTracker:
    """
    Detecta silencios prolongados a partir del resultado de cada bloque.

    Es una máquina de estados sin entrada/salida: el reloj es inyectable
    para poder probarla sin esperar tiempo real.

    Transiciones: SOUND -> SILENT_PENDING al primer bloque silencioso,
    SILENT_PENDING -> ALERTED al cumplirse la duración configurada y
    ALERTED -> SOUND (con evento RECOVERY) cuando vuelve el audio.
    """

    def __init__(
        self,
        silenceDurationSeconds: float,
        cooldownSeconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """
        Crea el tracker con la duración de silencio y el cooldown.

        Lanza `ValueError` si algún valor es negativo.
        """
        if silenceDurationSeconds < 0:
            raise ValueError(
                "Campo 'silenceDurationSeconds': no puede ser negativo."
            )
        if cooldownSeconds < 0:
            raise ValueError("Campo 'cooldownSeconds': no puede ser negativo.")
        self._silenceDurationSeconds = float(silenceDurationSeconds)
        self._cooldownSeconds = float(cooldownSeconds)
        self._clock = clock
        self._state = _STATE_SOUND
        self._silenceStartedAt: float | None = None
        self._lastAlertAt: float | None = None
        self._lastSilenceSecondsValue = 0.0

    def update(self, isSilent: bool) -> SilenceEvent:
        """
        Registra un bloque y devuelve el evento que corresponda.

        Un silencio breve que termina antes del plazo nunca genera
        eventos. En estado de alerta solo se repite el aviso al cumplirse
        el cooldown, y la vuelta del audio produce RECOVERY.
        """
        now = self._clock()
        if isSilent:
            return self._updateWhileSilent(now)
        return self._updateWhileSound(now)

    def currentSilenceSeconds(self) -> float:
        """
        Devuelve la duración del silencio en curso, o 0 si hay audio.
        """
        if self._state == _STATE_SOUND or self._silenceStartedAt is None:
            return 0.0
        return max(0.0, self._clock() - self._silenceStartedAt)

    def lastSilenceSeconds(self) -> float:
        """
        Devuelve la duración del último silencio ya terminado.

        Se usa para informar en el mensaje de recuperación cuánto duró
        el silencio que terminó en una alerta.
        """
        return self._lastSilenceSecondsValue

    def _updateWhileSilent(self, now: float) -> SilenceEvent:
        """
        Aplica las transiciones correspondientes a un bloque silencioso.
        """
        if self._state == _STATE_SOUND:
            self._state = _STATE_SILENT_PENDING
            self._silenceStartedAt = now
            self._lastAlertAt = None

        if self._state == _STATE_SILENT_PENDING:
            if self._hasSilenceReachedDuration(now):
                self._state = _STATE_ALERTED
                self._lastAlertAt = now
                return SilenceEvent.SILENCE_ALERT
            return SilenceEvent.NONE

        if (
            self._lastAlertAt is not None
            and now - self._lastAlertAt >= self._cooldownSeconds
        ):
            self._lastAlertAt = now
            return SilenceEvent.SILENCE_ALERT
        return SilenceEvent.NONE

    def _updateWhileSound(self, now: float) -> SilenceEvent:
        """
        Aplica las transiciones correspondientes a un bloque con audio.

        Devuelve RECOVERY solo si el silencio anterior ya había alertado.
        """
        if self._state == _STATE_SOUND:
            return SilenceEvent.NONE

        wasAlerted = self._state == _STATE_ALERTED
        if self._silenceStartedAt is not None:
            self._lastSilenceSecondsValue = max(
                0.0, now - self._silenceStartedAt
            )
        self._state = _STATE_SOUND
        self._silenceStartedAt = None
        self._lastAlertAt = None
        return SilenceEvent.RECOVERY if wasAlerted else SilenceEvent.NONE

    def _hasSilenceReachedDuration(self, now: float) -> bool:
        """
        Indica si el silencio en curso ya alcanzó la duración configurada.
        """
        if self._silenceStartedAt is None:
            return False
        return now - self._silenceStartedAt >= self._silenceDurationSeconds
