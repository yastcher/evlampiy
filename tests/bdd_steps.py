"""Gherkin steps: a scenario drives the real dispatcher against the real MongoDB.

Steps are synchronous, while the bot is async and its database client lives on the test's
event loop. So a Given only writes the scenario into `World` and a When only adds an action to
it; the first Then asks for `delivered`, an async fixture that pytest-asyncio runs on that same
loop and that feeds every action to one dispatcher; a Then reads what the fake APIs saw, or
what the database holds after it.
"""

import dataclasses
import logging
import typing
from unittest.mock import MagicMock, patch

import pytest
from aiogram import Bot
from aiogram.methods import SendInvoice, SendMessage
from aiogram.types import Update, User
from pytest_bdd import given, parsers, then, when

from evlampiy import alerts, const
from evlampiy.config import LANGUAGES, settings
from evlampiy.credits import current_month_key
from evlampiy.dto import MonthlyStats, UserCredits, UserMonthlyUsage, UserSettings, WitUsageStats
from evlampiy.mongo import (
    add_user_role,
    get_gpt_command,
    get_preferred_provider,
    set_chat_language,
    set_gpt_command,
    set_preferred_provider,
)
from evlampiy.telegram.setup import build_dispatcher
from evlampiy.transcription import groq_client
from evlampiy.wit_tracking import get_wit_usage_this_month
from tests.bdd_fakes import FakeGroq, FakeTelegram, FakeWit

BOT_USER = User(id=42, is_bot=True, first_name="Evlampiy", username="evlampiy_scenario_bot")
SPEAKER = {"id": 555, "is_bot": False, "first_name": "Speaker"}
OTHER_BOT = {"id": 777, "is_bot": True, "first_name": "Other", "username": "other_bot"}
ANONYMOUS_ADMIN = {"id": 1087968824, "is_bot": True, "first_name": "Group", "username": "GroupAnonymousBot"}
CHANNEL_BOT = {"id": 136817688, "is_bot": True, "first_name": "Channel", "username": "Channel_Bot"}
CHANNEL = {"id": -1009876543210, "type": "channel", "title": "Scenario channel"}
GROUP = {"id": -1001234567890, "type": "supergroup", "title": "Scenario group"}
PRIVATE = {"id": SPEAKER["id"], "type": "private", "first_name": SPEAKER["first_name"]}
VOICE_MS = 5000
TOPIC = 77
OTHER_TOPIC = 78


@dataclasses.dataclass
class World:
    """What the Given steps set up and the When steps do, in order."""

    language: str = "ru"
    language_chosen: bool = True
    telegram_language: str | None = None
    trigger_set_before: str | None = None
    group: bool = False
    sender: dict[str, typing.Any] = dataclasses.field(default_factory=lambda: SPEAKER)
    sender_chat: dict[str, typing.Any] | None = None
    topic: int | None = None
    reply_thread: int | None = None
    bot_admin: bool = False
    roles: list[str] = dataclasses.field(default_factory=list)
    provider: str | None = None
    voice_ms: int = VOICE_MS
    wit_used: int = 0
    wit: FakeWit = dataclasses.field(default_factory=FakeWit)
    groq: FakeGroq = dataclasses.field(default_factory=FakeGroq)
    actions: list[tuple[str, str]] = dataclasses.field(default_factory=list)
    gpt_command_before: str = ""

    @property
    def chat_id(self) -> str:
        if self.group:
            return f"{const.CHAT_PREFIX_GROUP}{GROUP['id']}"
        return f"{const.CHAT_PREFIX_USER}{SPEAKER['id']}"


@dataclasses.dataclass(frozen=True)
class Ledger:
    """What the database holds once the actions are over."""

    wit_requests: int
    groq_seconds: int
    speaker_tokens: int
    gpt_command: str
    provider: str | None
    chat_language: str | None
    own_settings: bool
    wit_by_language: dict[str, int]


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
    language = {"language_code": world.telegram_language} if world.telegram_language else {}
    if kind == "press":
        hub = {"message_id": 100, "date": 1, "chat": chat, "from": BOT_USER.model_dump(), "text": "hub"}
        if world.topic:
            hub |= {"message_thread_id": world.topic, "is_topic_message": True}
        query = {
            "id": f"q{update_id}",
            "from": SPEAKER | language,
            "chat_instance": "ci",
            "data": payload,
            "message": hub,
        }
        return Update.model_validate({"update_id": update_id, "callback_query": query}, context={"bot": bot})
    message: dict[str, typing.Any] = {"message_id": update_id, "date": 1, "chat": chat, "from": world.sender | language}
    if world.sender_chat:
        message["sender_chat"] = world.sender_chat
    if world.topic:
        message["message_thread_id"] = world.topic
        message["is_topic_message"] = True
    if world.reply_thread:
        message["message_thread_id"] = world.reply_thread
    if kind == "voice":
        message["voice"] = {"file_id": "voice-1", "file_unique_id": "voice-unique", "duration": world.voice_ms // 1000}
    elif kind == "payment":
        message["successful_payment"] = {
            "currency": "XTR",
            "total_amount": 25,
            "invoice_payload": payload,
            "telegram_payment_charge_id": f"charge-{update_id}",
            "provider_payment_charge_id": "",
        }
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
    if world.language_chosen:
        await set_chat_language(world.chat_id, world.language)
    if world.trigger_set_before:
        await UserCredits(user_id=str(SPEAKER["id"]), total_transcriptions=3).insert()
        await set_gpt_command(world.chat_id, world.trigger_set_before)
    for role in world.roles:
        await add_user_role(str(SPEAKER["id"]), role, added_by="scenario")
    if world.provider:
        await set_preferred_provider(world.chat_id, world.provider)
    if world.wit_used:
        await WitUsageStats(
            month_key=current_month_key(), language=world.language, request_count=world.wit_used
        ).insert()
    world.gpt_command_before = await get_gpt_command(world.chat_id)
    bot = _bot(telegram)
    dispatcher = build_dispatcher()
    with (
        patch.object(settings, "admin_user_ids_raw", str(SPEAKER["id"]) if world.bot_admin else ""),
        patch.object(alerts.admin_bot, "bot", bot),
        patch.object(settings, "groq_api_key", "gsk-scenario"),
        patch.object(groq_client, "httpx", world.groq.httpx_for_client()),
        patch("evlampiy.transcription.service.AudioSegment.from_file", return_value=_audio(world.voice_ms)),
        # One fake for every language: which language Wit was asked in is read from its counters.
        patch("evlampiy.transcription.service.voice_translators", dict.fromkeys(LANGUAGES, world.wit)),
    ):
        for update_id, (kind, payload) in enumerate(world.actions, start=1):
            if kind == "demote":
                telegram.member_status = "member"
            elif kind == "move":
                world.topic = OTHER_TOPIC
            else:
                await dispatcher.feed_update(bot, _update(bot, world, update_id, kind, payload))
    await bot.session.close()


@pytest.fixture
async def ledger(world: World, delivered: None) -> Ledger:
    stats = await MonthlyStats.find_one(MonthlyStats.month_key == current_month_key())
    usage = await UserMonthlyUsage.find_one(
        UserMonthlyUsage.user_id == str(SPEAKER["id"]), UserMonthlyUsage.month_key == current_month_key()
    )
    chat = await UserSettings.find_one(UserSettings.chat_id == world.chat_id)
    own = await UserSettings.find_one(UserSettings.chat_id == f"{const.CHAT_PREFIX_USER}{SPEAKER['id']}")
    wit_by_language = {}
    for language in LANGUAGES:
        if requests := await get_wit_usage_this_month(language):
            wit_by_language[language] = requests
    return Ledger(
        wit_requests=await get_wit_usage_this_month(world.language),
        groq_seconds=stats.groq_audio_seconds if stats else 0,
        speaker_tokens=usage.tokens_used if usage else 0,
        gpt_command=await get_gpt_command(world.chat_id),
        provider=await get_preferred_provider(world.chat_id),
        chat_language=chat.language if chat else None,
        own_settings=own is not None,
        wit_by_language=wit_by_language,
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
    world.topic = TOPIC
    world.language = language


@given("the sender is another bot")
def sender_is_another_bot(world: World) -> None:
    world.sender = OTHER_BOT


@given("the speaker writes as the group")
def speaker_writes_as_the_group(world: World) -> None:
    world.sender = ANONYMOUS_ADMIN
    world.sender_chat = GROUP


@given("the speaker writes as a channel")
def speaker_writes_as_a_channel(world: World) -> None:
    world.sender = CHANNEL_BOT
    world.sender_chat = CHANNEL


@given("the speaker writes in a reply thread")
def speaker_writes_in_a_reply_thread(world: World) -> None:
    world.reply_thread = 88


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


@given("the speaker is blocked")
def speaker_is_blocked(world: World) -> None:
    world.roles.append(const.ROLE_BLOCKED)


@when("the speaker sends a voice note")
def speaker_sends_voice(world: World) -> None:
    world.actions.append(("voice", ""))


@when(parsers.parse('the speaker sends "{text}"'))
def speaker_sends_text(world: World, text: str) -> None:
    world.actions.append(("text", text))


@when(parsers.parse('the speaker pays the "{payload}" invoice'))
def speaker_pays(world: World, payload: str) -> None:
    world.actions.append(("payment", payload))


@when(parsers.parse('the speaker presses "{data}"'))
def speaker_presses(world: World, data: str) -> None:
    world.actions.append(("press", data))


@when(parsers.parse('the speaker presses a forged "{data}" button that breaks the log line'))
def speaker_presses_forged(world: World, data: str) -> None:
    world.actions.append(("press", f"{data}\nERROR forged"))


@when("the speaker stops being an admin of the group")
def speaker_stops_being_admin(world: World) -> None:
    world.actions.append(("demote", ""))


@when("the speaker goes to another topic")
def speaker_goes_to_another_topic(world: World) -> None:
    world.actions.append(("move", ""))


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


@then(parsers.re(r'the bot replies "(?P<text>[^"]*)" outside any topic$'))
def bot_replies_outside_topics(telegram: FakeTelegram, delivered: None, text: str) -> None:
    sent = [call for call in telegram.calls if isinstance(call, SendMessage)]
    assert [(call.text, call.message_thread_id) for call in sent] == [(text, None)]


@then("the bot does not reply")
def bot_does_not_reply(telegram: FakeTelegram, delivered: None) -> None:
    assert telegram.replies == []


@then("the bot shows the settings hub")
def bot_shows_hub(telegram: FakeTelegram, delivered: None) -> None:
    assert "hub_language" in telegram.buttons


@then(parsers.parse('the bot shows the settings hub with "{data}"'))
def bot_shows_hub_with(telegram: FakeTelegram, delivered: None, data: str) -> None:
    assert "hub_language" in telegram.buttons
    assert data in telegram.buttons


@then(parsers.parse('the bot shows the settings hub without "{data}"'))
def bot_shows_hub_without(telegram: FakeTelegram, delivered: None, data: str) -> None:
    assert "hub_language" in telegram.buttons
    assert data not in telegram.buttons


@then(parsers.parse('the hub says "{text}"'))
def hub_says(telegram: FakeTelegram, delivered: None, text: str) -> None:
    assert [reply for reply in telegram.replies if text in reply]


@then(parsers.parse('the menu says "{text}"'))
def menu_says(telegram: FakeTelegram, delivered: None, text: str) -> None:
    assert [edit for edit in telegram.edits if edit and text in edit]


@then(parsers.parse("the bot confirms {tokens:d} tokens and a balance of {balance:d}"))
def bot_confirms_tokens_and_balance(telegram: FakeTelegram, delivered: None, tokens: int, balance: int) -> None:
    assert telegram.replies == [f"Tokens added: +{tokens}\nBalance: {balance}"]


@then(parsers.parse("the bot confirms {tokens:d} tokens without the balance"))
def bot_confirms_tokens_only(telegram: FakeTelegram, delivered: None, tokens: int) -> None:
    assert telegram.replies == [f"Tokens added: +{tokens}"]


@then(parsers.parse('the bot alerts "{text}"'))
def bot_alerts(telegram: FakeTelegram, delivered: None, text: str) -> None:
    assert telegram.alerts == [text]
    assert telegram.replies == []


@then("the bot sends no invoice")
def bot_sends_no_invoice(telegram: FakeTelegram, delivered: None) -> None:
    assert [call for call in telegram.calls if isinstance(call, SendInvoice)] == []


@then(parsers.re(r'the log says at (?P<level>INFO|WARNING|ERROR) "(?P<text>[^"]*)"'))
def log_says(caplog: pytest.LogCaptureFixture, delivered: None, level: str, text: str) -> None:
    assert [record for record in caplog.records if record.levelname == level and text in record.getMessage()]


@then(parsers.parse('the log never mentions "{text}"'))
def log_never_mentions(caplog: pytest.LogCaptureFixture, delivered: None, text: str) -> None:
    assert [record.getMessage() for record in caplog.records if text in record.getMessage()] == []


@then("no update failed")
def no_update_failed(caplog: pytest.LogCaptureFixture, delivered: None) -> None:
    assert [record.getMessage() for record in caplog.records if record.levelname == "ERROR"] == []


@then("every log record stays on one line")
def log_records_stay_on_one_line(caplog: pytest.LogCaptureFixture, delivered: None) -> None:
    assert [record.getMessage() for record in caplog.records if "\n" in record.getMessage()] == []


@then("the group's provider is not set")
def group_provider_not_set(ledger: Ledger) -> None:
    assert ledger.provider is None


@then(parsers.parse('the group\'s provider is "{provider}"'))
def group_provider_is(ledger: Ledger, provider: str) -> None:
    assert ledger.provider == provider


@then(parsers.parse('the group\'s GPT trigger is "{trigger}"'))
def group_trigger_is(ledger: Ledger, trigger: str) -> None:
    assert ledger.gpt_command == trigger


@then("the group's GPT trigger is unchanged")
def group_trigger_unchanged(world: World, ledger: Ledger) -> None:
    assert ledger.gpt_command == world.gpt_command_before
    assert ledger.gpt_command != "hey bot"
