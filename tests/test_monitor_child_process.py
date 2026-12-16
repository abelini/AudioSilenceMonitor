"""Pruebas del lanzador del proceso hijo de monitoreo."""

import subprocess
from pathlib import Path
from typing import Any, cast

from silencemonitor.gui.monitor_child_process import MonitorChildProcess


class FakeProcess:
    """Proceso mínimo con el ciclo de vida que usa el lanzador."""

    def __init__(self) -> None:
        """Crea el proceso en estado corriendo y sin señales."""
        self.running = True
        self.terminated = False
        self.killed = False

    def poll(self) -> int | None:
        """Devuelve None mientras sigue corriendo y 0 al terminar."""
        return None if self.running else 0

    def terminate(self) -> None:
        """Marca el pedido de terminación y detiene el proceso."""
        self.terminated = True
        self.running = False

    def wait(self, timeout: float | None = None) -> int:
        """Asegura el detenido y devuelve el código de salida 0."""
        self.running = False
        return 0

    def kill(self) -> None:
        """Marca el cierre forzado y detiene el proceso."""
        self.killed = True
        self.running = False


def _createStarter(
    fakeProcess: FakeProcess,
) -> tuple[MonitorChildProcess, list[list[str]]]:
    """Crea el lanzador con una fábrica que captura los comandos."""
    commands: list[list[str]] = []

    def factory(command: list[str]) -> subprocess.Popen[Any]:
        """Registra el comando y devuelve el proceso falso."""
        commands.append(list(command))
        return cast(subprocess.Popen[Any], fakeProcess)

    starter = MonitorChildProcess(Path("main.py"), factory)
    return starter, commands


def testStartLaunchesMonitorModeOnce() -> None:
    """Iniciar dos veces no duplica procesos y usa --monitor/--config."""
    fakeProcess = FakeProcess()
    starter, commands = _createStarter(fakeProcess)

    assert starter.start("config.json") is True
    assert starter.start("config.json") is False

    assert len(commands) == 1
    assert "--monitor" in commands[0]
    assert "--config" in commands[0]
    assert "config.json" in commands[0]
    assert starter.isRunning() is True


def testStopTerminatesChildProcess() -> None:
    """Detener termina el hijo y permite volver a iniciarlo."""
    fakeProcess = FakeProcess()
    starter, _commands = _createStarter(fakeProcess)
    starter.start("config.json")

    starter.stop()

    assert fakeProcess.terminated is True
    assert starter.isRunning() is False

    assert starter.start("config.json") is True


def testStopWithoutStartIsSafe() -> None:
    """Detener sin haber iniciado no produce errores."""
    starter, _commands = _createStarter(FakeProcess())

    starter.stop()

    assert starter.isRunning() is False
