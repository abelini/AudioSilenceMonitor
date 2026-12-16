"""Creación del logger de la aplicación con rotación de archivos."""

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

_LEVELS = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
}

_LOGGER_NAME = "silencemonitor"
_LOG_FILE_NAME = "silence-monitor.log"
_LOG_FORMAT = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"


class LoggerFactory:
    """
    Crea el logger único de la aplicación.

    Si el logger ya tenía manejadores (por ejemplo en pruebas), los
    reemplaza para no duplicar líneas en cada llamada.
    """

    def create(self, logDirectory: str, logLevel: str) -> logging.Logger:
        """
        Crea la carpeta de logs si hace falta y devuelve el logger.

        Escribe en un archivo rotativo (1 MB × 5 copias) y en consola.
        Lanza `ValueError` si el nivel de log no es válido.
        """
        levelName = logLevel.strip().upper()
        if levelName not in _LEVELS:
            raise ValueError(
                "Campo 'logLevel': debe ser DEBUG, INFO, WARNING o ERROR."
            )
        level = _LEVELS[levelName]

        directory = Path(logDirectory)
        directory.mkdir(parents=True, exist_ok=True)

        logger = logging.getLogger(_LOGGER_NAME)
        logger.setLevel(level)
        logger.propagate = False

        for handler in list(logger.handlers):
            logger.removeHandler(handler)
            handler.close()

        formatter = logging.Formatter(_LOG_FORMAT)
        fileHandler = RotatingFileHandler(
            directory / _LOG_FILE_NAME,
            maxBytes=1_000_000,
            backupCount=5,
            encoding="utf-8",
        )
        fileHandler.setLevel(level)
        fileHandler.setFormatter(formatter)

        consoleHandler = logging.StreamHandler(sys.stdout)
        consoleHandler.setLevel(level)
        consoleHandler.setFormatter(formatter)

        logger.addHandler(fileHandler)
        logger.addHandler(consoleHandler)
        return logger
