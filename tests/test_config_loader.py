"""Pruebas de carga y validación de la configuración."""

import json
from pathlib import Path

import pytest

from silencemonitor.config_loader import ConfigLoader


@pytest.fixture(autouse=True)
def cleanTelegramEnvironment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Aísla cada prueba de las variables de Telegram del entorno real."""
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)


def _validData() -> dict[str, object]:
    """Devuelve un conjunto completo y válido de parámetros."""
    return {
        "stationName": "Radio UAS",
        "inputDeviceName": "Line In",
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


def _writeConfigFiles(
    tmp_path: Path,
    configData: dict[str, object],
    envContent: str = "TELEGRAM_BOT_TOKEN=token-falso\nTELEGRAM_CHAT_ID=12345\n",
) -> tuple[str, str]:
    """Escribe `config.json` y `.env` temporales y devuelve sus rutas."""
    configPath = tmp_path / "config.json"
    envPath = tmp_path / ".env"
    configPath.write_text(json.dumps(configData), encoding="utf-8")
    envPath.write_text(envContent, encoding="utf-8")
    return str(configPath), str(envPath)


def testLoadsValidConfiguration(tmp_path: Path) -> None:
    """Una configuración completa se carga respetando cada valor."""
    configPath, envPath = _writeConfigFiles(tmp_path, _validData())

    config = ConfigLoader().load(configPath, envPath)

    assert config.stationName == "Radio UAS"
    assert config.inputDeviceName == "Line In"
    assert config.sampleRate == 44100
    assert config.blockDurationSeconds == 1.0
    assert config.silenceDurationSeconds == 30.0
    assert isinstance(config.silenceDurationSeconds, float)
    assert config.telegramBotToken == "token-falso"
    assert config.telegramChatId == "12345"


def testUsesDefaultsWhenFieldsAreMissing(tmp_path: Path) -> None:
    """Sin parámetros en el JSON se aplican los defaults de la tabla 7.1."""
    configPath, envPath = _writeConfigFiles(tmp_path, {})

    config = ConfigLoader().load(configPath, envPath)

    assert config.stationName == "Radio UAS"
    assert config.inputDeviceName is None
    assert config.sampleRate == 44100
    assert config.blockDurationSeconds == 1.0
    assert config.silenceThresholdRms == 0.01
    assert config.silenceDurationSeconds == 30.0
    assert config.notificationCooldownSeconds == 300.0
    assert config.deviceRetrySeconds == 15.0
    assert config.telegramRetryAttempts == 3
    assert config.heartbeatEnabled is False
    assert config.heartbeatHour == 9
    assert config.logDirectory == "logs"
    assert config.logLevel == "INFO"


def testAcceptsNullInputDevice(tmp_path: Path) -> None:
    """Un `inputDeviceName` nulo significa usar el dispositivo por defecto."""
    data = _validData()
    data["inputDeviceName"] = None
    configPath, envPath = _writeConfigFiles(tmp_path, data)

    config = ConfigLoader().load(configPath, envPath)

    assert config.inputDeviceName is None


@pytest.mark.parametrize(
    ("fieldName", "invalidValue"),
    [
        ("sampleRate", 0),
        ("sampleRate", -44100),
        ("sampleRate", "44100"),
        ("sampleRate", True),
        ("blockDurationSeconds", 0),
        ("blockDurationSeconds", -1.0),
        ("silenceThresholdRms", -0.1),
        ("silenceThresholdRms", 1.1),
        ("silenceDurationSeconds", 0.5),
        ("notificationCooldownSeconds", -1),
        ("deviceRetrySeconds", 0),
        ("telegramRetryAttempts", 0),
        ("heartbeatHour", 24),
        ("heartbeatHour", -1),
        ("heartbeatEnabled", "si"),
        ("logLevel", "TRACE"),
        ("logLevel", 3),
        ("stationName", "   "),
        ("logDirectory", ""),
        ("inputDeviceName", 42),
    ],
)
def testRejectsInvalidFieldValues(
    fieldName: str,
    invalidValue: object,
    tmp_path: Path,
) -> None:
    """Cada campo inválido produce un `ValueError` que lo nombra."""
    data = _validData()
    data[fieldName] = invalidValue
    configPath, envPath = _writeConfigFiles(tmp_path, data)

    with pytest.raises(ValueError, match=fieldName):
        ConfigLoader().load(configPath, envPath)


def testRejectsMissingBotToken(tmp_path: Path) -> None:
    """Sin token en `.env` la carga falla nombrando el secreto."""
    configPath, envPath = _writeConfigFiles(
        tmp_path, _validData(), envContent="TELEGRAM_CHAT_ID=12345\n"
    )

    with pytest.raises(ValueError, match="telegramBotToken"):
        ConfigLoader().load(configPath, envPath)


def testRejectsMissingChatId(tmp_path: Path) -> None:
    """Sin chat id en `.env` la carga falla nombrando el secreto."""
    configPath, envPath = _writeConfigFiles(
        tmp_path, _validData(), envContent="TELEGRAM_BOT_TOKEN=token-falso\n"
    )

    with pytest.raises(ValueError, match="telegramChatId"):
        ConfigLoader().load(configPath, envPath)


def testAllowsMissingSecretsWhenNotRequired(tmp_path: Path) -> None:
    """El modo calibración puede cargar sin secretos de Telegram."""
    configPath, envPath = _writeConfigFiles(tmp_path, _validData(), envContent="")

    config = ConfigLoader().load(
        configPath, envPath, requireTelegramSecrets=False
    )

    assert config.telegramBotToken == ""
    assert config.telegramChatId == ""


def testMissingConfigFileRaisesClearError(tmp_path: Path) -> None:
    """Si no existe `config.json` el error explica cómo crearlo."""
    missingPath = tmp_path / "config.json"

    with pytest.raises(ValueError, match="config.example.json"):
        ConfigLoader().load(str(missingPath), str(tmp_path / ".env"))


def testInvalidJsonRaisesClearError(tmp_path: Path) -> None:
    """Un JSON con formato inválido se reporta como error de configuración."""
    configPath = tmp_path / "config.json"
    configPath.write_text("{ esto no es json", encoding="utf-8")

    with pytest.raises(ValueError, match="JSON"):
        ConfigLoader().load(str(configPath), str(tmp_path / ".env"))


def testEnvironmentVariablesTakePrecedenceOverEnvFile(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Las variables ya presentes en el entorno no se pisan con `.env`."""
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "token-del-entorno")
    configPath, envPath = _writeConfigFiles(tmp_path, _validData())

    config = ConfigLoader().load(configPath, envPath)

    assert config.telegramBotToken == "token-del-entorno"


def testLoadsMultipleChatIdsNormalized(tmp_path: Path) -> None:
    """Varios ids separados por comas se cargan normalizados y sin repetidos."""
    configPath, envPath = _writeConfigFiles(
        tmp_path,
        _validData(),
        envContent=(
            "TELEGRAM_BOT_TOKEN=token-falso\n"
            "TELEGRAM_CHAT_ID=111, -222, 111, 333,\n"
        ),
    )

    config = ConfigLoader().load(configPath, envPath)

    assert config.telegramChatId == "111,-222,333"


def testRejectsInvalidChatIdSegment(tmp_path: Path) -> None:
    """Un id no numérico dentro de la lista se rechaza nombrando el campo."""
    configPath, envPath = _writeConfigFiles(
        tmp_path,
        _validData(),
        envContent=(
            "TELEGRAM_BOT_TOKEN=token-falso\n"
            "TELEGRAM_CHAT_ID=111,abc\n"
        ),
    )

    with pytest.raises(ValueError, match="telegramChatId"):
        ConfigLoader().load(configPath, envPath)
