"""Cálculo del nivel de audio de un bloque de muestras."""

import math

import numpy as np

_MIN_DBFS = -120.0


class AudioLevelAnalyzer:
    """
    Lógica pura de medición de nivel, sin acceso a hardware.

    Calcula el RMS de un bloque, su equivalente en dBFS y si el bloque
    cuenta como silencio según un umbral dado.
    """

    def calculateRms(self, samples: np.ndarray) -> float:
        """
        Calcula el valor RMS (nivel de energía) de un bloque de muestras.

        Devuelve 0.0 si el arreglo está vacío.
        """
        if samples.size == 0:
            return 0.0
        values = np.asarray(samples, dtype=np.float64).ravel()
        return float(np.sqrt(np.mean(values * values)))

    def calculateDbfs(self, rms: float) -> float:
        """
        Convierte un RMS a decibelios a escala completa (dBFS).

        Aplica un piso de -120.0 dBFS para RMS nulo o no positivo.
        """
        if rms <= 0:
            return _MIN_DBFS
        return max(20.0 * math.log10(rms), _MIN_DBFS)

    def isSilent(self, rms: float, thresholdRms: float) -> bool:
        """
        Indica si un RMS está por debajo del umbral de silencio.
        """
        return rms < thresholdRms
