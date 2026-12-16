"""Pruebas del notificador de Telegram con la red simulada."""

import logging

import pytest
import requests

from silencemonitor.telegram_notifier import TelegramNotifier

_FAKE_TOKEN = "token-falso-para-pruebas"
_FAKE_CHAT_ID = "999888777"


class FakeResponse:
    """Respuesta HTTP mínima con el formato que usa el notificador."""

    def __init__(
        self,
        statusCode: int,
        payload: dict[str, object] | None = None,
    ) -> None:
        """Guarda el código de estado y el cuerpo simulados."""
        self.status_code = statusCode
        self.payload: dict[str, object] = payload if payload is not None else {}

    def json(self) -> dict[str, object]:
        """Devuelve el cuerpo simulado como haría `requests`."""
        return self.payload


class FakeInvalidJsonResponse(FakeResponse):
    """Respuesta 200 cuyo cuerpo no es JSON válido."""

    def json(self) -> dict[str, object]:
        """Falla como una respuesta real con cuerpo no JSON."""
        raise ValueError("respuesta no JSON")


class FakeTelegramApi:
    """Sustituto de `requests.post` con resultados programados."""

    def __init__(self, outcomes: list[FakeResponse | BaseException]) -> None:
        """Guarda la secuencia de respuestas o excepciones a devolver."""
        self._outcomes = list(outcomes)
        self.calls: list[dict[str, object]] = []

    def post(
        self,
        url: str,
        data: dict[str, str],
        timeout: float,
    ) -> FakeResponse:
        """Registra la llamada y devuelve o lanza el siguiente resultado."""
        self.calls.append({"url": url, "data": dict(data), "timeout": timeout})
        if not self._outcomes:
            raise AssertionError("La API falsa recibió más llamadas de las esperadas.")
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


class FakeSleeper:
    """Registra las esperas pedidas sin dormir de verdad."""

    def __init__(self) -> None:
        """Crea el registro de esperas vacío."""
        self.delays: list[float] = []

    def __call__(self, seconds: float) -> None:
        """Anota la espera solicitada por el notificador."""
        self.delays.append(seconds)


def _createNotifier(
    monkeypatch: pytest.MonkeyPatch,
    outcomes: list[FakeResponse | BaseException],
    retryAttempts: int = 3,
    chatId: str = _FAKE_CHAT_ID,
) -> tuple[TelegramNotifier, FakeTelegramApi, FakeSleeper]:
    """Crea un notificador conectado a la API falsa y al sleeper falso."""
    api = FakeTelegramApi(outcomes)
    sleeper = FakeSleeper()
    monkeypatch.setattr(
        "silencemonitor.telegram_notifier.requests.post", api.post
    )
    logger = logging.getLogger("test-telegram-notifier")
    logger.setLevel(logging.DEBUG)
    notifier = TelegramNotifier(
        _FAKE_TOKEN, chatId, retryAttempts, logger, sleeper
    )
    return notifier, api, sleeper


def testReturnsTrueOnSuccessfulSend(monkeypatch: pytest.MonkeyPatch) -> None:
    """Un HTTP 200 con ok=true devuelve True en el primer intento."""
    notifier, api, sleeper = _createNotifier(
        monkeypatch, [FakeResponse(200, {"ok": True, "result": {}})]
    )

    assert notifier.sendMessage("hola") is True

    assert len(api.calls) == 1
    assert api.calls[0]["data"] == {"chat_id": _FAKE_CHAT_ID, "text": "hola"}
    assert api.calls[0]["timeout"] == 10
    assert str(api.calls[0]["url"]).endswith("/sendMessage")
    assert sleeper.delays == []


def testRetriesAfterNetworkErrorWithBackoff(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Un error de red se reintenta con espera creciente y luego funciona."""
    errorWithToken = requests.ConnectionError(
        "fallo al llamar https://api.telegram.org/"
        f"bot{_FAKE_TOKEN}/sendMessage"
    )
    notifier, api, sleeper = _createNotifier(
        monkeypatch, [errorWithToken, FakeResponse(200, {"ok": True})]
    )

    with caplog.at_level(logging.DEBUG, logger="test-telegram-notifier"):
        assert notifier.sendMessage("hola") is True

    assert len(api.calls) == 2
    assert sleeper.delays == [1.0]
    assert _FAKE_TOKEN not in caplog.text
    assert "***" in caplog.text


def testReturnsFalseAfterExhaustingHttpErrors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Los errores HTTP agotan los reintentos con backoff 1, 2 y devuelven False."""
    notifier, api, sleeper = _createNotifier(
        monkeypatch,
        [
            FakeResponse(500, {"ok": False}),
            FakeResponse(502, {"ok": False}),
            FakeResponse(503, {"ok": False}),
        ],
    )

    assert notifier.sendMessage("hola") is False

    assert len(api.calls) == 3
    assert sleeper.delays == [1.0, 2.0]


def testReturnsFalseWhenOkIsNotTrue(monkeypatch: pytest.MonkeyPatch) -> None:
    """Un 200 sin ok=true no cuenta como éxito."""
    notifier, api, _sleeper = _createNotifier(
        monkeypatch,
        [FakeResponse(200, {"ok": False}), FakeResponse(200, {"ok": False})],
        retryAttempts=2,
    )

    assert notifier.sendMessage("hola") is False
    assert len(api.calls) == 2


def testInvalidJsonCountsAsFailureThenSucceeds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Una respuesta sin JSON válido se reintenta como cualquier fallo."""
    notifier, api, sleeper = _createNotifier(
        monkeypatch,
        [FakeInvalidJsonResponse(200), FakeResponse(200, {"ok": True})],
    )

    assert notifier.sendMessage("hola") is True
    assert len(api.calls) == 2
    assert sleeper.delays == [1.0]


def testNetworkErrorsExhaustRetriesWithoutRaising(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Si la red nunca responde se devuelve False sin lanzar excepciones."""
    notifier, api, sleeper = _createNotifier(
        monkeypatch,
        [
            requests.Timeout("sin respuesta"),
            requests.ConnectionError("sin conexión"),
        ],
        retryAttempts=2,
    )

    assert notifier.sendMessage("hola") is False
    assert len(api.calls) == 2
    assert sleeper.delays == [1.0]


def testRejectsInvalidRetryAttempts() -> None:
    """Un número de reintentos menor que 1 se rechaza al construir."""
    logger = logging.getLogger("test-telegram-notifier")

    with pytest.raises(ValueError, match="retryAttempts"):
        TelegramNotifier(_FAKE_TOKEN, _FAKE_CHAT_ID, 0, logger)


def testSendsToEveryConfiguredChat(monkeypatch: pytest.MonkeyPatch) -> None:
    """Con varios ids el mensaje llega a cada chat, en orden."""
    notifier, api, sleeper = _createNotifier(
        monkeypatch,
        [FakeResponse(200, {"ok": True}), FakeResponse(200, {"ok": True})],
        chatId="111, 222",
    )

    assert notifier.sendMessage("hola") is True

    assert api.calls[0]["data"] == {"chat_id": "111", "text": "hola"}
    assert api.calls[1]["data"] == {"chat_id": "222", "text": "hola"}
    assert len(api.calls) == 2
    assert sleeper.delays == []


def testReturnsFalseWhenOneChatFailsButAttemptsAll(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Si un chat falla se intenta igual el resto y el resultado es False."""
    notifier, api, sleeper = _createNotifier(
        monkeypatch,
        [
            FakeResponse(200, {"ok": True}),
            FakeResponse(500, {"ok": False}),
            FakeResponse(500, {"ok": False}),
        ],
        retryAttempts=2,
        chatId="111,222",
    )

    assert notifier.sendMessage("hola") is False

    assert api.calls[0]["data"] == {"chat_id": "111", "text": "hola"}
    assert api.calls[1]["data"] == {"chat_id": "222", "text": "hola"}
    assert api.calls[2]["data"] == {"chat_id": "222", "text": "hola"}
    assert len(api.calls) == 3
    assert sleeper.delays == [1.0]


def testRejectsInvalidChatIdSegment() -> None:
    """Un id no numérico entre los chats se rechaza al construir."""
    logger = logging.getLogger("test-telegram-notifier")

    with pytest.raises(ValueError, match="telegramChatId"):
        TelegramNotifier(_FAKE_TOKEN, "111,abc", 1, logger)
