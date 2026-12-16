"""Lanzamiento y detención del proceso de monitoreo desde la GUI."""

import contextlib
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

_STOP_TIMEOUT_SECONDS = 5


class MonitorChildProcess:
    """
    Gestiona el proceso hijo que corre el servicio en modo `--monitor`.

    Al lanzarlo como hijo separado, la ventana de configuración puede
    cerrarse sin detener el monitoreo, igual que con el Programador de
    tareas. En desarrollo se usa `pythonw.exe` para no abrir consola.
    """

    def __init__(
        self,
        mainScriptPath: Path,
        processFactory: Callable[[list[str]], subprocess.Popen[Any]] | None = None,
    ) -> None:
        """
        Guarda la ruta al `main.py` y la fábrica de procesos a usar.
        """
        self._mainScriptPath = mainScriptPath
        if processFactory is not None:
            self._processFactory = processFactory
        else:
            self._processFactory = lambda command: subprocess.Popen(command)
        self._process: subprocess.Popen[Any] | None = None

    def start(self, configPath: str) -> bool:
        """
        Inicia el monitoreo en un proceso separado y devuelve True.

        Devuelve False sin hacer nada si ya hay un monitoreo corriendo.
        """
        if self.isRunning():
            return False
        command = [
            self._serviceExecutable(),
            *self._scriptArgument(),
            "--monitor",
            "--config",
            configPath,
        ]
        self._process = self._processFactory(command)
        return True

    def stop(self) -> None:
        """
        Detiene el proceso de monitoreo si estaba corriendo.

        Termina con gracia primero y fuerza el cierre si no responde.
        """
        process = self._process
        self._process = None
        if process is None or process.poll() is not None:
            return
        process.terminate()
        try:
            process.wait(timeout=_STOP_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            process.kill()
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(timeout=_STOP_TIMEOUT_SECONDS)

    def isRunning(self) -> bool:
        """
        Indica si el proceso de monitoreo sigue activo.
        """
        return self._process is not None and self._process.poll() is None

    def _scriptArgument(self) -> list[str]:
        """
        Devuelve el argumento de script en desarrollo, o nada en el exe.
        """
        if getattr(sys, "frozen", False):
            return []
        return [str(self._mainScriptPath)]

    def _serviceExecutable(self) -> str:
        """
        Devuelve el ejecutable del hijo: el exe, o `pythonw` en desarrollo.
        """
        if getattr(sys, "frozen", False):
            return sys.executable
        pythonwPath = Path(sys.executable).with_name("pythonw.exe")
        if pythonwPath.is_file():
            return str(pythonwPath)
        return sys.executable
