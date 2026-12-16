"""Pruebas de guardado de configuración y secretos."""

from dataclasses import replace
from pathlib import Path

import pytest

from silencemonitor.app_config import AppConfig
from silencemonitor.config_loader import ConfigLoader
from silencemonitor.config_writer import ConfigWriter


@pytest.fixture(autouse=True)
def cleanTelegramEnvironment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Aísla cada prueba de las variables de Telegram del entorno real."""
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)


def _createConfig() -> AppConfig:
    """Crea una configuración válida con un token falso incorporado."""
    return AppConfig(
        inputDeviceName="Mezcla estéreo",
        sampleRate=44100,
        blockDurationSeconds=1.0,
        silenceThresholdRms=0.02,
        silenceDurationSeconds=30.0,
        notificationCooldownSeconds=300.0,
        deviceRetrySeconds=15.0,
        telegramRetryAttempts=3,
        heartbeatEnabled=False,
        heartbeatHour=9,
        logDirectory="logs",
        logLevel="INFO",
        stationName="Radio UAS",
        telegramBotToken="token-falso",
        telegramChatId="12345",
    )


def testSaveWritesParametersWithoutSecrets(tmp_path: Path) -> None:
    """El JSON guardado trae los parámetros y ningún secreto."""
    configPath = tmp_path / "config.json"

    ConfigWriter().save(str(configPath), _createConfig())

    content = configPath.read_text(encoding="utf-8")
    assert '"inputDeviceName": "Mezcla estéreo"' in content
    assert '"silenceThresholdRms": 0.02' in content
    assert "token-falso" not in content
    assert "telegramBotToken" not in content
    assert "telegramChatId" not in content


def testSavedConfigLoadsBackWithLoader(tmp_path: Path) -> None:
    """Lo guardado por ConfigWriter lo lee ConfigLoader junto al `.env`."""
    configPath = tmp_path / "config.json"
    envPath = tmp_path / ".env"
    config = _createConfig()
    ConfigWriter().save(str(configPath), config)
    ConfigWriter().saveTelegramSecrets(
        str(envPath), config.telegramBotToken, config.telegramChatId
    )

    loaded = ConfigLoader().load(str(configPath), str(envPath))

    assert loaded == config


def testSaveTelegramSecretsWritesEnvFile(tmp_path: Path) -> None:
    """Los secretos quedan solo en el `.env`, con espacios recortados."""
    envPath = tmp_path / ".env"

    ConfigWriter().saveTelegramSecrets(str(envPath), "  token-x  ", " 999 ")

    assert envPath.read_text(encoding="utf-8") == (
        "TELEGRAM_BOT_TOKEN=token-x\nTELEGRAM_CHAT_ID=999\n"
    )


@pytest.mark.parametrize(
    ("botToken", "chatId", "fieldName"),
    [
        ("", "999", "botToken"),
        ("   ", "999", "botToken"),
        ("token-x", "", "chatId"),
    ],
)
def testSaveTelegramSecretsRejectsEmptyValues(
    botToken: str,
    chatId: str,
    fieldName: str,
    tmp_path: Path,
) -> None:
    """Un secreto vacío se rechaza nombrando el campo."""
    with pytest.raises(ValueError, match=fieldName):
        ConfigWriter().saveTelegramSecrets(
            str(tmp_path / ".env"), botToken, chatId
        )


def testSaveUpdatesSelectedDevice(tmp_path: Path) -> None:
    """Cambiar la fuente elegida se refleja al volver a cargar."""
    configPath = tmp_path / "config.json"
    envPath = tmp_path / ".env"
    writer = ConfigWriter()
    writer.save(str(configPath), _createConfig())
    writer.saveTelegramSecrets(str(envPath), "token-falso", "12345")
    updated = replace(
        _createConfig(),
        inputDeviceName="Line In",
        silenceThresholdRms=0.005,
    )

    writer.save(str(configPath), updated)
    loaded = ConfigLoader().load(str(configPath), str(envPath))

    assert loaded.inputDeviceName == "Line In"
    assert loaded.silenceThresholdRms == 0.005


def testSaveTelegramSecretsNormalizesMultipleChatIds(tmp_path: Path) -> None:
    """Varios ids se escriben normalizados, separados por comas sin espacios."""
    envPath = tmp_path / ".env"

    ConfigWriter().saveTelegramSecrets(str(envPath), "token-x", "111, -222, 111")

    assert envPath.read_text(encoding="utf-8") == (
        "TELEGRAM_BOT_TOKEN=token-x\nTELEGRAM_CHAT_ID=111,-222\n"
    )


def testSaveTelegramSecretsRejectsInvalidChatId(tmp_path: Path) -> None:
    """Un segmento no numérico se rechaza al guardar los secretos."""
    with pytest.raises(ValueError, match="telegramChatId"):
        ConfigWriter().saveTelegramSecrets(
            str(tmp_path / ".env"), "token-x", "111,abc"
        )
