"""Modo de calibración: medición del nivel de audio en tiempo real."""

import statistics
import time

from silencemonitor.audio_input_stream import AudioInputStream
from silencemonitor.audio_level_analyzer import AudioLevelAnalyzer

_BAR_LENGTH = 30
_DEFAULT_SUGGESTED_THRESHOLD_RMS = 0.01
_READ_TIMEOUT_EXTRA_SECONDS = 5.0


class CalibrationRunner:
    """
    Imprime el nivel de cada bloque sin enviar ninguna notificación.

    Sirve para medir el RMS con audio normal y en silencio real, y
    obtener una sugerencia de `silenceThresholdRms` antes de poner el
    monitor en marcha.
    """

    def __init__(
        self,
        audioInputStream: AudioInputStream,
        audioLevelAnalyzer: AudioLevelAnalyzer,
    ) -> None:
        """
        Guarda el stream de captura y el analizador de nivel.
        """
        self._audioInputStream = audioInputStream
        self._audioLevelAnalyzer = audioLevelAnalyzer

    def run(self, durationSeconds: float) -> None:
        """
        Captura durante `durationSeconds` imprimiendo cada nivel.

        Al terminar muestra mínimo, máximo y promedio, y sugiere un
        valor de `silenceThresholdRms`. Lanza `ValueError` si la
        duración no es positiva.
        """
        if durationSeconds <= 0:
            raise ValueError("Campo 'durationSeconds': debe ser mayor que 0.")

        rmsValues: list[float] = []
        timeoutSeconds = (
            self._audioInputStream.blockDurationSeconds
            + _READ_TIMEOUT_EXTRA_SECONDS
        )
        startedAt = time.monotonic()
        try:
            self._audioInputStream.start()
            while time.monotonic() - startedAt < durationSeconds:
                try:
                    samples = self._audioInputStream.readBlock(timeoutSeconds)
                except TimeoutError:
                    print(
                        "Aviso: no llegó audio del dispositivo; "
                        "se detiene la calibración."
                    )
                    break
                rms = self._audioLevelAnalyzer.calculateRms(samples)
                rmsValues.append(rms)
                dbfs = self._audioLevelAnalyzer.calculateDbfs(rms)
                print(
                    f"RMS {rms:.4f} | {dbfs:6.1f} dBFS | "
                    f"{self._buildLevelBar(dbfs)}"
                )
        finally:
            self._audioInputStream.stop()

        self._printSummary(rmsValues)

    def _printSummary(self, rmsValues: list[float]) -> None:
        """
        Imprime el resumen estadístico y la sugerencia de umbral.
        """
        if not rmsValues:
            print(
                "No se recibieron bloques de audio. Revisa que el "
                "dispositivo de entrada exista y esté habilitado."
            )
            return
        minimumRms = min(rmsValues)
        maximumRms = max(rmsValues)
        averageRms = statistics.fmean(rmsValues)
        suggestedThreshold = self._suggestThresholdRms(rmsValues)
        print(f"\nResumen de la calibración ({len(rmsValues)} bloques):")
        print(
            f"  RMS mínimo:    {minimumRms:.4f} "
            f"({self._audioLevelAnalyzer.calculateDbfs(minimumRms):.1f} dBFS)"
        )
        print(
            f"  RMS máximo:    {maximumRms:.4f} "
            f"({self._audioLevelAnalyzer.calculateDbfs(maximumRms):.1f} dBFS)"
        )
        print(f"  RMS promedio:  {averageRms:.4f}")
        print(f"Sugerencia para silenceThresholdRms: {suggestedThreshold:.4f}")
        print(
            "Calculada desde los niveles más bajos observados (percentil 10). "
            "Si calibraste en silencio real, el umbral debe quedar por "
            "encima de esos valores."
        )

    def _suggestThresholdRms(self, rmsValues: list[float]) -> float:
        """
        Sugiere un umbral a partir de los bloques más silenciosos.

        Se toma el percentil 10 de los RMS medidos (aproximadamente el
        piso de ruido) y se sugiere el doble, acotado entre 0.0001 y 1.
        Con silencio digital total se sugiere el valor por defecto.
        """
        if not rmsValues:
            return _DEFAULT_SUGGESTED_THRESHOLD_RMS
        sortedValues = sorted(rmsValues)
        quietIndex = int(0.10 * (len(sortedValues) - 1))
        quietReference = sortedValues[quietIndex]
        if quietReference > 0:
            suggested = quietReference * 2.0
        else:
            positiveValues = [value for value in sortedValues if value > 0]
            if positiveValues:
                suggested = positiveValues[0] * 0.5
            else:
                suggested = _DEFAULT_SUGGESTED_THRESHOLD_RMS
        return min(1.0, max(0.0001, suggested))

    def _buildLevelBar(self, dbfs: float) -> str:
        """
        Construye una barra de nivel de 30 caracteres entre -60 y 0 dBFS.
        """
        normalized = min(1.0, max(0.0, (dbfs + 60.0) / 60.0))
        filledCount = int(round(normalized * _BAR_LENGTH))
        return "#" * filledCount + "-" * (_BAR_LENGTH - filledCount)
