"""Pruebas del listado de dispositivos de entrada."""

import pytest

from silencemonitor.audio_device_info import AudioDeviceInfo
from silencemonitor.device_lister import DeviceLister


def _patchedDevices() -> list[dict[str, object]]:
    """Devuelve dispositivos de ejemplo con y sin entrada."""
    return [
        {"name": "Line In", "max_input_channels": 2},
        {"name": "Altavoces", "max_input_channels": 0},
        {"name": "Webcam Mic", "max_input_channels": 1},
    ]


def _patchQueryDevices(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sustituye la consulta de dispositivos por una lista fija."""
    monkeypatch.setattr(
        "silencemonitor.device_lister.sd.query_devices",
        lambda: _patchedDevices(),
    )


def testListsOnlyInputDevices(monkeypatch: pytest.MonkeyPatch) -> None:
    """Solo aparecen dispositivos con canales de entrada, con su índice."""
    _patchQueryDevices(monkeypatch)

    lines = DeviceLister().listInputDevices()

    assert lines == [
        "0: Line In (entradas: 2)",
        "2: Webcam Mic (entradas: 1)",
    ]


def testListsStructuredDeviceInfos(monkeypatch: pytest.MonkeyPatch) -> None:
    """La variante estructurada devuelve índice, nombre y canales tipados."""
    _patchQueryDevices(monkeypatch)

    devices = DeviceLister().listInputDeviceInfos()

    assert devices == [
        AudioDeviceInfo(index=0, name="Line In", inputChannels=2),
        AudioDeviceInfo(index=2, name="Webcam Mic", inputChannels=1),
    ]


def testPrintDevicesWritesLines(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """La impresión por consola vuelca exactamente las líneas listadas."""
    _patchQueryDevices(monkeypatch)

    DeviceLister().printDevices()

    output = capsys.readouterr().out
    assert "0: Line In (entradas: 2)" in output
    assert "Altavoces" not in output


def testPrintDevicesReportsWhenNoneFound(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Sin dispositivos de entrada se imprime un aviso claro."""
    monkeypatch.setattr(
        "silencemonitor.device_lister.sd.query_devices", lambda: []
    )

    DeviceLister().printDevices()

    assert "No se encontraron dispositivos" in capsys.readouterr().out
