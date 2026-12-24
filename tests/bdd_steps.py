"""Gherkin steps: a scenario drives the real dispatcher against the real MongoDB.

Steps are synchronous, while the bot is async and its database client lives on the test's
event loop. So a Given only writes the scenario into `World` and a When only adds an action to
it; the first Then asks for `delivered`, an async fixture that pytest-asyncio runs on that same
loop and that feeds every action to one dispatcher; a Then reads what the fake APIs saw, or
what the database holds after it.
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
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError
from aiogram.methods import AnswerCallbackQuery, GetChatMember, GetFile, SendMessage, TelegramMethod
from aiogram.types import ChatMemberMember, ChatMemberOwner, File, InlineKeyboardMarkup, Update, User
from pytest_bdd import given, parsers, then, when

from evlampiy import const
from evlampiy.config import settings
from evlampiy.credits import current_month_key
from evlampiy.dto import MonthlyStats
from evlampiy.mongo import (
    add_user_role,
    get_gpt_command,
    get_preferred_provider,
    set_chat_language,
    set_preferred_provider,
)
from evlampiy.telegram.setup import build_dispatcher
from evlampiy.transcription import groq_client
from evlampiy.wit_tracking import get_wit_usage_this_month, increment_wit_usage

BOT_USER = User(id=42, is_bot=True, first_name="Evlampiy", username="evlampiy_scenario_bot")
SPEAKER = {"id": 555, "is_bot": False, "first_name": "Speaker"}
OTHER_BOT = {"id": 777, "is_bot": True, "first_name": "Other", "username": "other_bot"}
ANONYMOUS_ADMIN = {"id": 1087968824, "is_bot": True, "first_name": "Group", "username": "GroupAnonymousBot"}
GROUP = {"id": -1001234567890, "type": "supergroup", "title": "Scenario group"}
PRIVATE = {"id": SPEAKER["id"], "type": "private", "first_name": SPEAKER["first_name"]}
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
    """What the Given steps set up and the When steps do, in order."""

    language: str = "ru"
    group: bool = False
    sender: dict[str, typing.Any] = dataclasses.field(default_factory=lambda: SPEAKER)
    as_the_group: bool = False
    topic: int | None = None
    bot_admin: bool = False
    roles: list[str] = dataclasses.field(default_factory=list)
    provider: str | None = None
    wit_at_limit: bool = False
    wit: FakeWit = dataclasses.field(default_factory=lambda: FakeWit(""))
    groq: FakeGroq = dataclasses.field(default_factory=FakeGroq)
    actions: list[tuple[str, str]] = dataclasses.field(default_factory=list)
    gpt_command_before: str = ""

    @property
    def chat_id(self) -> str:
        if self.group:
            return f"{const.CHAT_PREFIX_GROUP}{GROUP['id']}"
        return f"{const.CHAT_PREFIX_USER}{SPEAKER['id']}"


@dataclasses.dataclass
class FakeTelegram:
    """The Bot API: records every call and answers the ones the bot reads."""

    calls: list[TelegramMethod[typing.Any]] = dataclasses.field(default_factory=list)
    fails_to_hand_over_files: bool = False
    member_status: str = "member"

    async def make_request(
        self, _bot: Bot, method: TelegramMethod[typing.Any], timeout: int | None = None
    ) -> typing.Any:
        del timeout
        self.calls.append(method)
        if isinstance(method, GetFile):
            if self.fails_to_hand_over_files:
                raise TelegramNetworkError(method=method, message="connection reset")
            return File(file_id=method.file_id, file_unique_id="voice-unique", file_path="voice/1.oga")
        if isinstance(method, GetChatMember):
            return self._member(method)
        return True

    def _member(self, method: GetChatMember) -> ChatMemberOwner | ChatMemberMember:
        user = User(id=method.user_id, is_bot=False, first_name="Speaker")
        match self.member_status:
            case "creator":
                return ChatMemberOwner(user=user, is_anonymous=False)
            case "member":
                return ChatMemberMember(user=user)
            case _:
                raise TelegramBadRequest(method=method, message="Bad Request: member list is inaccessible")

    async def stream_content(self, *_args: object, **_kwargs: object) -> AsyncIterator[bytes]:
        yield b"voice"

    @property
    def replies(self) -> list[str]:
        return [call.text for call in self.calls if isinstance(call, SendMessage)]

    @property
    def alerts(self) -> list[str | None]:
        return [call.text for call in self.calls if isinstance(call, AnswerCallbackQuery) and call.show_alert]

    @property
    def buttons(self) -> list[str | None]:
        return [
            button.callback_data
            for call in self.calls
            if isinstance(call, SendMessage) and isinstance(call.reply_markup, InlineKeyboardMarkup)
            for row in call.reply_markup.inline_keyboard
            for button in row
        ]


@dataclasses.dataclass(frozen=True)
class Ledger:
    """What the database holds once the actions are over."""

    wit_requests: int
    groq_seconds: int
    gpt_command: str
    provider: str | None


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


def _update(bot: Bot, world: World, update_id: int, kind: str, payload: str) -> Update:
    chat = ({**GROUP, "is_forum": True} if world.topic else GROUP) if world.group else PRIVATE
    if kind == "press":
        hub = {"message_id": 100, "date": 1, "chat": chat, "from": BOT_USER.model_dump(), "text": "hub"}
        query = {"id": f"q{update_id}", "from": SPEAKER, "chat_instance": "ci", "data": payload, "message": hub}
        return Update.model_validate({"update_id": update_id, "callback_query": query}, context={"bot": bot})
    message: dict[str, typing.Any] = {"message_id": update_id, "date": 1, "chat": chat, "from": world.sender}
    if world.as_the_group:
        message["sender_chat"] = GROUP
    if world.topic:
        message["message_thread_id"] = world.topic
        message["is_topic_message"] = True
    if kind == "voice":
        message["voice"] = {"file_id": "voice-1", "file_unique_id": "voice-unique", "duration": VOICE_MS // 1000}
    else:
        message["text"] = payload
        if payload.startswith("/"):
            message["entities"] = [{"type": "bot_command", "offset": 0, "length": len(payload.split(maxsplit=1)[0])}]
    return Update.model_validate({"update_id": update_id, "message": message}, context={"bot": bot})


def _audio(length_ms: int) -> MagicMock:
    segment = MagicMock()
    segment.__len__ = MagicMock(return_value=length_ms)
    segment.__getitem__ = MagicMock(return_value=segment)
    return segment


@pytest.fixture
async def delivered(world: World, telegram: FakeTelegram, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    await set_chat_language(world.chat_id, world.language)
    for role in world.roles:
        await add_user_role(str(SPEAKER["id"]), role, added_by="scenario")
    if world.provider:
        await set_preferred_provider(world.chat_id, world.provider)
    if world.wit_at_limit:
        await increment_wit_usage(settings.wit_free_monthly_limit, language=world.language)
    world.gpt_command_before = await get_gpt_command(world.chat_id)
    bot = _bot(telegram)
    dispatcher = build_dispatcher()
    with (
        patch.object(settings, "admin_user_ids_raw", str(SPEAKER["id"]) if world.bot_admin else ""),
        patch.object(settings, "groq_api_key", "gsk-scenario"),
        patch.object(groq_client, "httpx", world.groq.httpx_for_client()),
        patch("evlampiy.transcription.service.AudioSegment.from_file", return_value=_audio(VOICE_MS)),
        patch("evlampiy.transcription.service.voice_translators", {world.language: world.wit}),
    ):
        for update_id, (kind, payload) in enumerate(world.actions, start=1):
            if kind == "demote":
                telegram.member_status = "member"
            else:
                await dispatcher.feed_update(bot, _update(bot, world, update_id, kind, payload))
    await bot.session.close()


@pytest.fixture
async def ledger(world: World, delivered: None) -> Ledger:
    stats = await MonthlyStats.find_one(MonthlyStats.month_key == current_month_key())
    return Ledger(
        wit_requests=await get_wit_usage_this_month(world.language),
        groq_seconds=stats.groq_audio_seconds if stats else 0,
        gpt_command=await get_gpt_command(world.chat_id),
        provider=await get_preferred_provider(world.chat_id),
    )


@given(parsers.parse('a private chat in "{language}"'))
def private_chat(world: World, language: str) -> None:
    world.language = language


@given(parsers.parse('a group chat in "{language}"'))
def group_chat(world: World, language: str) -> None:
    world.group = True
    world.language = language


@given(parsers.parse('a forum group chat in "{language}"'))
def forum_group_chat(world: World, language: str) -> None:
    world.group = True
    world.topic = 77
    world.language = language


@given("the sender is another bot")
def sender_is_another_bot(world: World) -> None:
    world.sender = OTHER_BOT


@given("the speaker writes as the group")
def speaker_writes_as_the_group(world: World) -> None:
    world.sender = ANONYMOUS_ADMIN
    world.as_the_group = True


@given("the speaker is an admin of the group")
def speaker_is_admin(telegram: FakeTelegram) -> None:
    telegram.member_status = "creator"


@given("the speaker is a member of the group")
def speaker_is_member(telegram: FakeTelegram) -> None:
    telegram.member_status = "member"


@given("the speaker is the bot's admin")
def speaker_is_bot_admin(world: World) -> None:
    world.bot_admin = True


@given("Telegram cannot tell the speaker's status")
def telegram_cannot_tell(telegram: FakeTelegram) -> None:
    telegram.member_status = "unknown"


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
def speaker_sends_voice(world: World) -> None:
    world.actions.append(("voice", ""))


@when(parsers.parse('the speaker sends "{text}"'))
def speaker_sends_text(world: World, text: str) -> None:
    world.actions.append(("text", text))


@when(parsers.parse('the speaker presses "{data}"'))
def speaker_presses(world: World, data: str) -> None:
    world.actions.append(("press", data))


@when(parsers.parse('the speaker presses a forged "{data}" button that breaks the log line'))
def speaker_presses_forged(world: World, data: str) -> None:
    world.actions.append(("press", f"{data}\nERROR forged"))


@when("the speaker stops being an admin of the group")
def speaker_stops_being_admin(world: World) -> None:
    world.actions.append(("demote", ""))


@then(parsers.re(r'the bot replies "(?P<text>[^"]*)"$'))
def bot_replies(telegram: FakeTelegram, delivered: None, text: str) -> None:
    assert telegram.replies == [text]


@then(parsers.re(r'the bot replies "(?P<first>[^"]*)" and then "(?P<second>[^"]*)"$'))
def bot_replies_twice(telegram: FakeTelegram, delivered: None, first: str, second: str) -> None:
    assert telegram.replies == [first, second]


@then(parsers.re(r'the bot replies "(?P<text>[^"]*)" and notes "(?P<note>[^"]*)"$'))
def bot_replies_with_note(telegram: FakeTelegram, delivered: None, text: str, note: str) -> None:
    assert telegram.replies == [f"{text}\n\n{note}"]


@then(parsers.re(r'the bot replies "(?P<text>[^"]*)" in the topic$'))
def bot_replies_in_topic(telegram: FakeTelegram, world: World, delivered: None, text: str) -> None:
    sent = [call for call in telegram.calls if isinstance(call, SendMessage)]
    assert [call.text for call in sent] == [text]
    assert [call.message_thread_id for call in sent] == [world.topic]


@then("the bot does not reply")
def bot_does_not_reply(telegram: FakeTelegram, delivered: None) -> None:
    assert telegram.replies == []


@then("the bot shows the settings hub")
def bot_shows_hub(telegram: FakeTelegram, delivered: None) -> None:
    assert "hub_language" in telegram.buttons


@then(parsers.parse('the bot shows the settings hub without "{data}"'))
def bot_shows_hub_without(telegram: FakeTelegram, delivered: None, data: str) -> None:
    assert "hub_language" in telegram.buttons
    assert data not in telegram.buttons


@then(parsers.parse('the hub says "{text}"'))
def hub_says(telegram: FakeTelegram, delivered: None, text: str) -> None:
    assert [reply for reply in telegram.replies if text in reply]


@then(parsers.parse('the bot alerts "{text}"'))
def bot_alerts(telegram: FakeTelegram, delivered: None, text: str) -> None:
    assert telegram.alerts == [text]
    assert telegram.replies == []


@then(parsers.re(r'the log says at (?P<level>INFO|WARNING|ERROR) "(?P<text>[^"]*)"'))
def log_says(caplog: pytest.LogCaptureFixture, delivered: None, level: str, text: str) -> None:
    assert [record for record in caplog.records if record.levelname == level and text in record.getMessage()]


@then(parsers.parse('the log never mentions "{text}"'))
def log_never_mentions(caplog: pytest.LogCaptureFixture, delivered: None, text: str) -> None:
    assert [record.getMessage() for record in caplog.records if text in record.getMessage()] == []


@then("every log record stays on one line")
def log_records_stay_on_one_line(caplog: pytest.LogCaptureFixture, delivered: None) -> None:
    assert [record.getMessage() for record in caplog.records if "\n" in record.getMessage()] == []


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
def groq_asked_without_language(world: World, delivered: None) -> None:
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


@then("the group's provider is not set")
def group_provider_not_set(ledger: Ledger) -> None:
    assert ledger.provider is None


@then(parsers.parse('the group\'s provider is "{provider}"'))
def group_provider_is(ledger: Ledger, provider: str) -> None:
    assert ledger.provider == provider


@then("the group's GPT trigger is unchanged")
def group_trigger_unchanged(world: World, ledger: Ledger) -> None:
    assert ledger.gpt_command == world.gpt_command_before
    assert ledger.gpt_command != "hey bot"
