"""Pruebas de la fábrica de loggers."""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

import pytest

from silencemonitor.logger_factory import LoggerFactory


def _closeHandlers(logger: logging.Logger) -> None:
    """Cierra y retira todos los manejadores del logger."""
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()


def testCreatesLogDirectoryAndRotatingFile(tmp_path: Path) -> None:
    """Se crea la carpeta, el archivo rotativo y la salida a consola."""
    logger = LoggerFactory().create(str(tmp_path / "logs"), "DEBUG")
    try:
        logFile = tmp_path / "logs" / "silence-monitor.log"
        fileHandlers = [
            handler
            for handler in logger.handlers
            if isinstance(handler, RotatingFileHandler)
        ]

        assert logFile.parent.is_dir()
        assert logger.name == "silencemonitor"
        assert logger.level == logging.DEBUG
        assert len(fileHandlers) == 1
        assert fileHandlers[0].maxBytes == 1_000_000
        assert fileHandlers[0].backupCount == 5
        assert len(logger.handlers) == 2
    finally:
        _closeHandlers(logger)


def testSecondCreateDoesNotDuplicateHandlers(tmp_path: Path) -> None:
    """Crear dos veces no duplica manejadores en el mismo logger."""
    logger = LoggerFactory().create(str(tmp_path / "logs"), "INFO")
    try:
        sameLogger = LoggerFactory().create(str(tmp_path / "logs"), "WARNING")

        assert sameLogger is logger
        assert len(logger.handlers) == 2
        assert logger.level == logging.WARNING
    finally:
        _closeHandlers(logger)


def testRejectsInvalidLogLevel(tmp_path: Path) -> None:
    """Un nivel de log desconocido produce un `ValueError` claro."""
    with pytest.raises(ValueError, match="logLevel"):
        LoggerFactory().create(str(tmp_path / "logs"), "TRACE")
