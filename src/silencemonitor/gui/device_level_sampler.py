"""Muestreo temporal del nivel de audio de un dispositivo candidato."""

import math
import time
from collections.abc import Callable

from silencemonitor.audio_input_stream import AudioInputStream
from silencemonitor.audio_level_analyzer import AudioLevelAnalyzer
from silencemonitor.gui.device_level_summary import DeviceLevelSummary

_TIMEOUT_SLICE_SECONDS = 0.5
_NO_BLOCK_GRACE_SECONDS = 5.0


class DeviceLevelSampler:
    """
    Lee bloques de un stream acotado en el tiempo y acumula niveles.

    Lo usa la interfaz gráfica para mostrar el medidor en vivo mientras
    se elige la fuente: cada bloque se reporta por el callback `onLevel`
    y al terminar se devuelve el resumen estadístico.
    """

    def __init__(
        self,
        audioInputStream: AudioInputStream,
        audioLevelAnalyzer: AudioLevelAnalyzer,
    ) -> None:
        """
        Guarda el stream a muestrear y el analizador de nivel.
        """
        self._audioInputStream = audioInputStream
        self._audioLevelAnalyzer = audioLevelAnalyzer

    def sample(
        self,
        durationSeconds: float,
        shouldStop: Callable[[], bool],
        onLevel: Callable[[float, float], None] | None = None,
    ) -> DeviceLevelSummary:
        """
        Captura durante `durationSeconds` o hasta que `shouldStop` lo pida.

        La espera por bloques se trocea para poder detenerse rápido. Si
        no llega ningún bloque durante el margen de gracia, el resumen
        vuelve con `timedOut=True`. Lanza `ValueError` si la duración
        no es positiva.
        """
        if durationSeconds <= 0:
            raise ValueError("Campo 'durationSeconds': debe ser mayor que 0.")

        blockCount = 0
        totalRms = 0.0
        minimumRms: float | None = None
        maximumRms: float | None = None
        lastRms = 0.0
        lastDbfs = self._audioLevelAnalyzer.calculateDbfs(0.0)
        timedOut = False
        consecutiveTimeouts = 0
        maxConsecutiveTimeouts = max(
            1,
            math.ceil(
                (
                    self._audioInputStream.blockDurationSeconds
                    + _NO_BLOCK_GRACE_SECONDS
                )
                / _TIMEOUT_SLICE_SECONDS
            ),
        )

        startedAt = time.monotonic()
        try:
            self._audioInputStream.start()
            while time.monotonic() - startedAt < durationSeconds:
                if shouldStop():
                    break
                remainingSeconds = durationSeconds - (
                    time.monotonic() - startedAt
                )
                sliceTimeout = min(_TIMEOUT_SLICE_SECONDS, remainingSeconds)
                if sliceTimeout <= 0:
                    break
                try:
                    samples = self._audioInputStream.readBlock(sliceTimeout)
                except TimeoutError:
                    consecutiveTimeouts += 1
                    if consecutiveTimeouts >= maxConsecutiveTimeouts:
                        timedOut = True
                        break
                    continue
                consecutiveTimeouts = 0

                rms = self._audioLevelAnalyzer.calculateRms(samples)
                dbfs = self._audioLevelAnalyzer.calculateDbfs(rms)
                blockCount += 1
                totalRms += rms
                minimumRms = rms if minimumRms is None else min(minimumRms, rms)
                maximumRms = rms if maximumRms is None else max(maximumRms, rms)
                lastRms = rms
                lastDbfs = dbfs
                if onLevel is not None:
                    onLevel(rms, dbfs)
        finally:
            self._audioInputStream.stop()

        return DeviceLevelSummary(
            blockCount=blockCount,
            minimumRms=minimumRms if minimumRms is not None else 0.0,
            maximumRms=maximumRms if maximumRms is not None else 0.0,
            averageRms=(totalRms / blockCount) if blockCount > 0 else 0.0,
            lastRms=lastRms,
            lastDbfs=lastDbfs,
            timedOut=timedOut,
        )
