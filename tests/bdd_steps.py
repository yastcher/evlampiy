"""Gherkin steps: a scenario drives the real dispatcher against the real MongoDB.

Steps are synchronous, while the bot is async and its database client lives on the test's
event loop. So a Given only writes the scenario into `World`; the When asks for `delivered`,
an async fixture that pytest-asyncio runs on that same loop; a Then reads what the fake APIs
saw, or asks for `ledger`, what the database counted after the When.
"""

import dataclasses
import typing
from collections.abc import AsyncIterator
from unittest.mock import MagicMock, patch

import pytest
from aiogram import Bot
from aiogram.methods import GetFile, SendMessage, TelegramMethod
from aiogram.types import File, Update, User
from pytest_bdd import given, parsers, then, when

from evlampiy import const
from evlampiy.mongo import set_chat_language
from evlampiy.telegram.setup import build_dispatcher
from evlampiy.wit_tracking import get_wit_usage_this_month

BOT_USER = User(id=42, is_bot=True, first_name="Evlampiy", username="evlampiy_scenario_bot")
SPEAKER = {"id": 555, "is_bot": False, "first_name": "Speaker"}
VOICE_MS = 5000


class FakeWit:
    """Wit's SDK client: hears one phrase and counts the requests."""

    def __init__(self, heard: str) -> None:
        self.heard = heard
        self.requests = 0

    def speech(self, *_args: object, **_kwargs: object) -> dict[str, str]:
        self.requests += 1
        return {"text": self.heard}


@dataclasses.dataclass
class World:
    """What the Given steps set up for the When to act on."""

    language: str = "ru"
    wit: FakeWit = dataclasses.field(default_factory=lambda: FakeWit(""))


@dataclasses.dataclass
class FakeTelegram:
    """The Bot API: records every call and answers the ones the bot reads."""

    calls: list[TelegramMethod[typing.Any]] = dataclasses.field(default_factory=list)

    async def make_request(
        self, _bot: Bot, method: TelegramMethod[typing.Any], timeout: int | None = None
    ) -> typing.Any:
        del timeout
        self.calls.append(method)
        if isinstance(method, GetFile):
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


def _voice_update(bot: Bot) -> Update:
    message = {
        "message_id": 1,
        "date": 1,
        "chat": {"id": SPEAKER["id"], "type": "private", "first_name": SPEAKER["first_name"]},
        "from": SPEAKER,
        "voice": {"file_id": "voice-1", "file_unique_id": "voice-unique", "duration": VOICE_MS // 1000},
    }
    return Update.model_validate({"update_id": 1, "message": message}, context={"bot": bot})


def _audio(length_ms: int) -> MagicMock:
    segment = MagicMock()
    segment.__len__ = MagicMock(return_value=length_ms)
    segment.__getitem__ = MagicMock(return_value=segment)
    return segment


@pytest.fixture
async def delivered(world: World, telegram: FakeTelegram) -> None:
    await set_chat_language(f"{const.CHAT_PREFIX_USER}{SPEAKER['id']}", world.language)
    bot = _bot(telegram)
    with (
        patch("evlampiy.transcription.service.AudioSegment.from_file", return_value=_audio(VOICE_MS)),
        patch("evlampiy.transcription.service.voice_translators", {world.language: world.wit}),
    ):
        await build_dispatcher().feed_update(bot, _voice_update(bot))
    await bot.session.close()


@pytest.fixture
async def ledger(world: World) -> Ledger:
    return Ledger(wit_requests=await get_wit_usage_this_month(world.language))


@given(parsers.parse('a private chat in "{language}"'))
def private_chat(world: World, language: str) -> None:
    world.language = language


@given(parsers.parse('Wit hears "{phrase}"'))
def wit_hears(world: World, phrase: str) -> None:
    world.wit = FakeWit(phrase)


@when("the speaker sends a voice note")
def speaker_sends_voice(delivered: None) -> None:
    """The work happens in `delivered`."""


@then(parsers.parse('the bot replies "{text}"'))
def bot_replies(telegram: FakeTelegram, text: str) -> None:
    assert telegram.replies == [text]


@then(parsers.parse('Wit is counted once for "{language}"'))
def wit_counted_once(world: World, ledger: Ledger, language: str) -> None:
    assert world.language == language
    assert world.wit.requests == 1
    assert ledger.wit_requests == 1
