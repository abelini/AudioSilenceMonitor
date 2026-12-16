"""Pruebas de construcción e interacción de la ventana de configuración."""

import json
import time
import tkinter as tk
from pathlib import Path
from typing import Any, cast

import pytest

from silencemonitor.audio_device_info import AudioDeviceInfo
from silencemonitor.device_lister import DeviceLister
from silencemonitor.gui.monitor_child_process import MonitorChildProcess
from silencemonitor.gui.monitor_gui_app import MonitorGuiApp


class FakeTelegramNotifier:
    """Notificador falso que siempre reporta envío exitoso."""

    def __init__(self, *args: object) -> None:
        """Acepta los argumentos del notificador real sin usarlos."""
        self.args = args

    def sendMessage(self, message: str) -> bool:
        """Reporta éxito sin tocar la red."""
        return True


class FakeChildProcess:
    """Proceso hijo falso que registra inicio y detención."""

    def __init__(self) -> None:
        """Crea el registro del proceso falso en estado detenido."""
        self.startedWith: list[str] = []
        self.stopped = False
        self.running = False

    def start(self, configPath: str) -> bool:
        """Registra el inicio y marca el proceso como corriendo."""
        self.startedWith.append(configPath)
        self.running = True
        return True

    def stop(self) -> None:
        """Registra la detención y marca el proceso como parado."""
        self.stopped = True
        self.running = False

    def isRunning(self) -> bool:
        """Indica el estado de corrida registrado."""
        return self.running


def _writeConfigFiles(
    tmp_path: Path,
    inputDeviceName: object = None,
    envChatId: str = "12345",
) -> tuple[str, str]:
    """Escribe un config.json y un .env temporales válidos."""
    configPath = tmp_path / "config.json"
    envPath = tmp_path / ".env"
    configPath.write_text(
        json.dumps(
            {
                "stationName": "Radio UAS",
                "inputDeviceName": inputDeviceName,
                "sampleRate": 44100,
                "blockDurationSeconds": 1.0,
                "silenceThresholdRms": 0.01,
                "silenceDurationSeconds": 30,
                "notificationCooldownSeconds": 300,
                "deviceRetrySeconds": 15,
                "telegramRetryAttempts": 3,
                "heartbeatEnabled": False,
                "heartbeatHour": 9,
                "logDirectory": "logs",
                "logLevel": "INFO",
            }
        ),
        encoding="utf-8",
    )
    envPath.write_text(
        f"TELEGRAM_BOT_TOKEN=token-falso\nTELEGRAM_CHAT_ID={envChatId}\n",
        encoding="utf-8",
    )
    return str(configPath), str(envPath)


def _createApp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    inputDeviceName: object = None,
    envChatId: str = "12345",
) -> tuple[MonitorGuiApp, tk.Tk, str, str]:
    """Crea la ventana retirada con un único dispositivo falso listado."""
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("No hay pantalla disponible para crear la ventana.")
    root.withdraw()
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    monkeypatch.setattr(
        DeviceLister,
        "listInputDeviceInfos",
        lambda self: [
            AudioDeviceInfo(index=3, name="Fake Line In", inputChannels=2)
        ],
    )
    configPath, envPath = _writeConfigFiles(tmp_path, inputDeviceName, envChatId)
    app = MonitorGuiApp(configPath, envPath, Path("main.py"), root=root)
    return app, root, configPath, envPath


def _pumpUntil(root: tk.Tk, conditionText: str, statusVar: tk.StringVar) -> bool:
    """Procesa eventos de Tk hasta que un texto de estado aparece."""
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        root.update()
        if conditionText in statusVar.get():
            return True
        time.sleep(0.02)
    return conditionText in statusVar.get()


def testWindowListsDevicesAndSavesSelection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """La ventana lista dispositivos y guarda el elegido en config.json."""
    app, _root, configPath, _envPath = _createApp(tmp_path, monkeypatch)
    try:
        assert app._devices == [
            AudioDeviceInfo(index=3, name="Fake Line In", inputChannels=2)
        ]
        assert app._deviceListbox.size() == 1

        app._deviceListbox.selection_set(0)
        app._onDeviceListSelection(cast(tk.Event[Any], object()))
        assert app._selectedDevice is not None
        assert app._selectedDevice.name == "Fake Line In"

        app._saveSelection()

        savedContent = Path(configPath).read_text(encoding="utf-8")
        assert '"inputDeviceName": "Fake Line In"' in savedContent
    finally:
        app._onClose()


def testWindowPreselectsConfiguredDevice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """La fuente ya configurada queda seleccionada y midiéndose al abrir."""
    app, _root, _configPath, _envPath = _createApp(
        tmp_path, monkeypatch, inputDeviceName="Fake"
    )
    try:
        assert app._selectedDevice is not None
        assert app._selectedDevice.name == "Fake Line In"
    finally:
        app._onClose()


def testWindowShowsLevelsAndOperatesTelegramAndMonitor(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Nivel en vivo, guardado de secretos, prueba y arranque funcionan."""
    app, root, configPath, envPath = _createApp(tmp_path, monkeypatch)
    fakeChild = FakeChildProcess()
    try:
        assert app._botTokenVar.get() == "token-falso"
        assert app._chatIdVar.get() == "12345"

        app._showLevel(0.25, -12.0)
        assert "RMS 0.2500" in app._levelTextVar.get()
        assert "Con audio" in app._stateTextVar.get()

        app._showLevel(0.001, -60.0)
        assert "Silencio" in app._stateTextVar.get()

        app._thresholdVar.set("no-es-numero")
        app._showLevel(0.25, -12.0)
        assert "Umbral inválido" in app._stateTextVar.get()
        app._thresholdVar.set("0.01")

        app._showSamplingError("dispositivo ausente")
        assert "dispositivo ausente" in app._stateTextVar.get()

        app._botTokenVar.set("token-de-la-gui")
        app._chatIdVar.set("777")
        app._saveTelegramSecrets()
        envContent = Path(envPath).read_text(encoding="utf-8")
        assert "TELEGRAM_BOT_TOKEN=token-de-la-gui" in envContent
        assert app._botTokenVar.get() == "token-de-la-gui"
        assert app._chatIdVar.get() == "777"

        monkeypatch.setattr(
            "silencemonitor.gui.monitor_gui_app.TelegramNotifier",
            FakeTelegramNotifier,
        )
        app._testTelegram()
        assert _pumpUntil(root, "enviada correctamente", app._statusVar)

        app._childProcess = cast(MonitorChildProcess, fakeChild)
        app._deviceListbox.selection_set(0)
        app._onDeviceListSelection(cast(tk.Event[Any], object()))
        app._saveSelection()
        app._startMonitor()
        assert fakeChild.startedWith == [configPath]
        assert "iniciado en segundo plano" in app._statusVar.get()

        app._stopMonitor()
        assert fakeChild.stopped is True
        assert "detenido" in app._statusVar.get()
    finally:
        app._onClose()


def testWindowReportsMissingConfigFile(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Sin config.json la ventana abre, muestra el problema y bloquea guardar."""
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("No hay pantalla disponible para crear la ventana.")
    root.withdraw()
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    monkeypatch.setattr(
        DeviceLister,
        "listInputDeviceInfos",
        lambda self: [
            AudioDeviceInfo(index=3, name="Fake Line In", inputChannels=2)
        ],
    )
    envPath = tmp_path / ".env"
    envPath.write_text(
        "TELEGRAM_BOT_TOKEN=token-desde-env\n"
        "TELEGRAM_CHAT_ID=111, -222, 111\n",
        encoding="utf-8",
    )
    app = MonitorGuiApp(
        str(tmp_path / "config.json"),
        str(envPath),
        Path("main.py"),
        root=root,
    )
    try:
        assert app._config is None
        assert app._botTokenVar.get() == "token-desde-env"
        assert app._chatIdVar.get() == "111, -222"
        assert "problema" in app._configInfoVar.get()
        assert str(app._saveButton.cget("state")) == "disabled"
    finally:
        app._onClose()


def testWindowShowsMultipleChatIdsLoadedFromEnv(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Los chats ya guardados se ven visibles, normalizados y contados."""
    app, _root, _configPath, _envPath = _createApp(
        tmp_path, monkeypatch, envChatId="111, -222, 111"
    )
    try:
        assert app._botTokenVar.get() == "token-falso"
        assert app._chatIdVar.get() == "111, -222"
        assert "(2 chats)" in app._configInfoVar.get()
    finally:
        app._onClose()
