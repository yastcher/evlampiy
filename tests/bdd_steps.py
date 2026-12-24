"""Gherkin steps: a scenario drives the real dispatcher against the real MongoDB.

Steps are synchronous, while the bot is async and its database client lives on the test's
event loop. So a Given only writes the scenario into `World`; the When asks for `delivered`,
an async fixture that pytest-asyncio runs on that same loop; a Then reads what the fake APIs
saw, or asks for `ledger`, what the database counted after the When.
"""

import dataclasses
import logging
import types
import typing
from collections.abc import AsyncIterator
from unittest.mock import MagicMock, patch

import httpx
import pytest
from aiogram import Bot
from aiogram.exceptions import TelegramNetworkError
from aiogram.methods import GetFile, SendMessage, TelegramMethod
from aiogram.types import File, Update, User
from pytest_bdd import given, parsers, then, when

from evlampiy import const
from evlampiy.config import settings
from evlampiy.credits import current_month_key
from evlampiy.dto import MonthlyStats
from evlampiy.mongo import add_user_role, set_chat_language, set_preferred_provider
from evlampiy.telegram.setup import build_dispatcher
from evlampiy.transcription import groq_client
from evlampiy.wit_tracking import get_wit_usage_this_month, increment_wit_usage

BOT_USER = User(id=42, is_bot=True, first_name="Evlampiy", username="evlampiy_scenario_bot")
SPEAKER = {"id": 555, "is_bot": False, "first_name": "Speaker"}
OTHER_BOT = {"id": 777, "is_bot": True, "first_name": "Other", "username": "other_bot"}
GROUP = {"id": -1001234567890, "type": "supergroup", "title": "Scenario group"}
VOICE_MS = 5000


class FakeWit:
    """Wit's SDK client: hears one phrase and counts the requests."""

    def __init__(self, heard: str) -> None:
        self.heard = heard
        self.requests = 0

    def speech(self, *_args: object, **_kwargs: object) -> dict[str, str]:
        self.requests += 1
        return {"text": self.heard}


class FakeGroq:
    """Groq's HTTP API: hears one phrase or fails the way the scenario says, and keeps requests."""

    def __init__(self) -> None:
        self.heard = ""
        self.failure: str | None = None
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        match self.failure:
            case None:
                return httpx.Response(200, text=self.heard)
            case "a rate limit":
                return httpx.Response(
                    429, headers={"retry-after": "7"}, json={"error": {"code": "rate_limit_exceeded"}}
                )
            case "a server error":
                return httpx.Response(500, text="Internal Server Error")
            case "a timeout":
                raise httpx.ReadTimeout("read timed out", request=request)
            case "a network error":
                raise httpx.ConnectError("connection refused", request=request)
            case unknown:
                raise AssertionError(f"no such Groq failure in the steps: {unknown}")

    def httpx_for_client(self) -> types.SimpleNamespace:
        """`httpx` as `groq_client` sees it: real errors, a client that talks to this fake."""

        def client(**kwargs: typing.Any) -> httpx.AsyncClient:
            return httpx.AsyncClient(transport=httpx.MockTransport(self.handle), **kwargs)

        return types.SimpleNamespace(
            AsyncClient=client, HTTPStatusError=httpx.HTTPStatusError, RequestError=httpx.RequestError
        )


@dataclasses.dataclass
class World:
    """What the Given steps set up for the When to act on."""

    language: str = "ru"
    group: bool = False
    sender_is_bot: bool = False
    roles: list[str] = dataclasses.field(default_factory=list)
    provider: str | None = None
    wit_at_limit: bool = False
    wit: FakeWit = dataclasses.field(default_factory=lambda: FakeWit(""))
    groq: FakeGroq = dataclasses.field(default_factory=FakeGroq)


@dataclasses.dataclass
class FakeTelegram:
    """The Bot API: records every call and answers the ones the bot reads."""

    calls: list[TelegramMethod[typing.Any]] = dataclasses.field(default_factory=list)
    fails_to_hand_over_files: bool = False

    async def make_request(
        self, _bot: Bot, method: TelegramMethod[typing.Any], timeout: int | None = None
    ) -> typing.Any:
        del timeout
        self.calls.append(method)
        if isinstance(method, GetFile):
            if self.fails_to_hand_over_files:
                raise TelegramNetworkError(method=method, message="connection reset")
            return File(file_id=method.file_id, file_unique_id="voice-unique", file_path="voice/1.oga")
        return True

    async def stream_content(self, *_args: object, **_kwargs: object) -> AsyncIterator[bytes]:
        yield b"voice"

    @property
    def replies(self) -> list[str]:
        return [call.text for call in self.calls if isinstance(call, SendMessage)]


@dataclasses.dataclass(frozen=True)
class Ledger:
    """What the database counted once the When is over."""

    wit_requests: int
    groq_seconds: int


@pytest.fixture
def world() -> World:
    return World()


@pytest.fixture
def telegram() -> FakeTelegram:
    return FakeTelegram()


def _bot(telegram: FakeTelegram) -> Bot:
    bot = Bot(token="42:SCENARIO")
    bot._me = BOT_USER
    bot.session.make_request = telegram.make_request  # ty: ignore[invalid-assignment]
    bot.session.stream_content = telegram.stream_content  # ty: ignore[invalid-assignment]
    return bot


def _chat_id(world: World) -> str:
    if world.group:
        return f"{const.CHAT_PREFIX_GROUP}{GROUP['id']}"
    return f"{const.CHAT_PREFIX_USER}{SPEAKER['id']}"


def _voice_update(bot: Bot, world: World) -> Update:
    private = {"id": SPEAKER["id"], "type": "private", "first_name": SPEAKER["first_name"]}
    message = {
        "message_id": 1,
        "date": 1,
        "chat": GROUP if world.group else private,
        "from": OTHER_BOT if world.sender_is_bot else SPEAKER,
        "voice": {"file_id": "voice-1", "file_unique_id": "voice-unique", "duration": VOICE_MS // 1000},
    }
    return Update.model_validate({"update_id": 1, "message": message}, context={"bot": bot})


def _audio(length_ms: int) -> MagicMock:
    segment = MagicMock()
    segment.__len__ = MagicMock(return_value=length_ms)
    segment.__getitem__ = MagicMock(return_value=segment)
    return segment


@pytest.fixture
async def delivered(world: World, telegram: FakeTelegram, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    chat_id = _chat_id(world)
    await set_chat_language(chat_id, world.language)
    for role in world.roles:
        await add_user_role(str(SPEAKER["id"]), role, added_by="scenario")
    if world.provider:
        await set_preferred_provider(chat_id, world.provider)
    if world.wit_at_limit:
        await increment_wit_usage(settings.wit_free_monthly_limit, language=world.language)
    bot = _bot(telegram)
    with (
        patch.object(settings, "groq_api_key", "gsk-scenario"),
        patch.object(groq_client, "httpx", world.groq.httpx_for_client()),
        patch("evlampiy.transcription.service.AudioSegment.from_file", return_value=_audio(VOICE_MS)),
        patch("evlampiy.transcription.service.voice_translators", {world.language: world.wit}),
    ):
        await build_dispatcher().feed_update(bot, _voice_update(bot, world))
    await bot.session.close()


@pytest.fixture
async def ledger(world: World) -> Ledger:
    stats = await MonthlyStats.find_one(MonthlyStats.month_key == current_month_key())
    return Ledger(
        wit_requests=await get_wit_usage_this_month(world.language),
        groq_seconds=stats.groq_audio_seconds if stats else 0,
    )


@given(parsers.parse('a private chat in "{language}"'))
def private_chat(world: World, language: str) -> None:
    world.language = language


@given(parsers.parse('a group chat in "{language}"'))
def group_chat(world: World, language: str) -> None:
    world.group = True
    world.language = language


@given("the sender is another bot")
def sender_is_another_bot(world: World) -> None:
    world.sender_is_bot = True


@given("Telegram fails to hand over the voice file")
def telegram_fails_files(telegram: FakeTelegram) -> None:
    telegram.fails_to_hand_over_files = True


@given("the speaker is a tester")
def speaker_is_tester(world: World) -> None:
    world.roles.append(const.ROLE_TESTER)


@given("the chat chose Groq")
def chat_chose_groq(world: World) -> None:
    world.provider = const.PROVIDER_GROQ


@given(parsers.parse('Wit hears "{phrase}"'))
def wit_hears(world: World, phrase: str) -> None:
    world.wit = FakeWit(phrase)


@given(parsers.parse('Wit has used its monthly limit for "{language}"'))
def wit_at_limit(world: World, language: str) -> None:
    assert world.language == language
    world.wit_at_limit = True


@given(parsers.parse('Groq hears "{phrase}"'))
def groq_hears(world: World, phrase: str) -> None:
    world.groq.heard = phrase


@given("Groq hears nothing")
def groq_hears_nothing(world: World) -> None:
    world.groq.heard = ""


@given(parsers.parse("Groq fails with {failure}"))
def groq_fails(world: World, failure: str) -> None:
    world.groq.failure = failure


@when("the speaker sends a voice note")
def speaker_sends_voice(delivered: None) -> None:
    """The work happens in `delivered`."""


@then(parsers.re(r'the bot replies "(?P<text>[^"]*)"'))
def bot_replies(telegram: FakeTelegram, text: str) -> None:
    assert telegram.replies == [text]


@then(parsers.re(r'the bot replies "(?P<text>[^"]*)" and notes "(?P<note>[^"]*)"'))
def bot_replies_with_note(telegram: FakeTelegram, text: str, note: str) -> None:
    assert telegram.replies == [f"{text}\n\n{note}"]


@then("the bot does not reply")
def bot_does_not_reply(telegram: FakeTelegram) -> None:
    assert telegram.replies == []


@then(parsers.re(r'the log says at (?P<level>INFO|WARNING|ERROR) "(?P<text>[^"]*)"'))
def log_says(caplog: pytest.LogCaptureFixture, level: str, text: str) -> None:
    assert [record for record in caplog.records if record.levelname == level and text in record.getMessage()]


@then(parsers.parse('Wit is counted once for "{language}"'))
def wit_counted_once(world: World, ledger: Ledger, language: str) -> None:
    assert world.language == language
    assert world.wit.requests == 1
    assert ledger.wit_requests == 1


@then("Wit is not asked")
def wit_not_asked(world: World, ledger: Ledger) -> None:
    assert world.wit.requests == 0
    assert ledger.wit_requests == (settings.wit_free_monthly_limit if world.wit_at_limit else 0)


@then("Groq was asked without a language")
def groq_asked_without_language(world: World) -> None:
    assert len(world.groq.requests) == 1
    body = world.groq.requests[0].read()
    assert b'name="model"' in body
    assert b'name="language"' not in body


@then(parsers.parse("Groq is counted for {seconds:d} seconds"))
def groq_counted(ledger: Ledger, seconds: int) -> None:
    assert ledger.groq_seconds == seconds


@then("Groq is not counted")
def groq_not_counted(ledger: Ledger) -> None:
    assert ledger.groq_seconds == 0


@then("Groq is not asked")
def groq_not_asked(world: World, ledger: Ledger) -> None:
    assert world.groq.requests == []
    assert ledger.groq_seconds == 0
