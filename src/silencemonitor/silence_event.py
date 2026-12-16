"""Eventos que puede producir el detector de silencio."""

from enum import Enum


class SilenceEvent(Enum):
    """
    Evento devuelto por `SilenceTracker.update` tras cada bloque.

    `NONE` significa que no hay nada que notificar, `SILENCE_ALERT`
    que debe enviarse una alerta de silencio y `RECOVERY` que el audio
    volvió tras una alerta ya enviada.
    """

    NONE = "none"
    SILENCE_ALERT = "silence_alert"
    RECOVERY = "recovery"
