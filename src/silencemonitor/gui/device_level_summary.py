"""Resumen estadístico de una medición temporal de nivel de audio."""

from dataclasses import dataclass


@dataclass(frozen=True)
class DeviceLevelSummary:
    """
    Estadísticas de los bloques medidos por `DeviceLevelSampler`.

    `timedOut` indica que no llegaron bloques dentro del plazo de
    gracia (dispositivo mudo o ausente), distinto de un silencio real,
    donde sí llegan bloques con RMS bajo.
    """

    blockCount: int
    minimumRms: float
    maximumRms: float
    averageRms: float
    lastRms: float
    lastDbfs: float
    timedOut: bool
