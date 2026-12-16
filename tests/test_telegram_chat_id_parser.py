"""Pruebas del parser de varios chat ids separados por comas."""

import pytest

from silencemonitor.telegram_chat_id_parser import TelegramChatIdParser


def testParsesSingleChatId() -> None:
    """Un solo id se devuelve tal cual."""
    parser = TelegramChatIdParser()

    assert parser.parse("12345") == ("12345",)


def testParsesMultipleChatIdsWithSpacesAndDuplicates() -> None:
    """Los espacios y duplicados se normalizan conservando el orden."""
    parser = TelegramChatIdParser()

    assert parser.parse(" 111, -222, 111, 333,") == ("111", "-222", "333")


def testParsesEmptyTextToNoChatIds() -> None:
    """Un texto vacío o solo con comas no produce ningún id."""
    parser = TelegramChatIdParser()

    assert parser.parse("") == ()
    assert parser.parse(" , ,") == ()


def testNormalizesLeadingZeros() -> None:
    """Los ceros a la izquierda se eliminan al normalizar."""
    parser = TelegramChatIdParser()

    assert parser.parse("-00123") == ("-123",)


@pytest.mark.parametrize("invalidText", ["abc", "12a", "1.5", "-", "0"])
def testRejectsInvalidChatIds(invalidText: str) -> None:
    """Cada segmento no numérico se rechaza nombrando el campo."""
    parser = TelegramChatIdParser()

    with pytest.raises(ValueError, match="telegramChatId"):
        parser.parse(invalidText)


def testFormatsForEnvAndDisplay() -> None:
    """El formato para .env no lleva espacios; el de pantalla sí."""
    parser = TelegramChatIdParser()
    chatIds = ("111", "-222")

    assert parser.formatForEnv(chatIds) == "111,-222"
    assert parser.formatForDisplay(chatIds) == "111, -222"
