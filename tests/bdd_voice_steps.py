"""Gherkin steps about a voice note's providers: what Wit and Groq hear, how they fail, and what is counted.

They act on `World` and read `Ledger` from `tests/bdd_steps.py`, which holds the fixtures; both modules are
registered in `tests/conftest.py`.
"""

from pytest_bdd import given, parsers, then

from evlampiy import const
from evlampiy.config import settings
from tests.bdd_fakes import FakeTelegram
from tests.bdd_steps import Ledger, World


@given("the chat chose Groq")
def chat_chose_groq(world: World) -> None:
    world.provider = const.PROVIDER_GROQ


@given(parsers.parse('Wit hears "{phrase}"'))
def wit_hears(world: World, phrase: str) -> None:
    world.wit.heard = phrase


@given(parsers.parse("Wit fails with {failure}"))
def wit_fails(world: World, failure: str) -> None:
    world.wit.failure = failure


@given(parsers.parse('Wit has used its monthly limit for "{language}"'))
def wit_at_limit(world: World, language: str) -> None:
    assert world.language == language
    world.wit_used = settings.wit_free_monthly_limit


@given(parsers.parse('Wit has room for one more request in "{language}"'))
def wit_has_room_for_one(world: World, language: str) -> None:
    assert world.language == language
    world.wit_used = settings.wit_free_monthly_limit - 1


@given(parsers.parse("Wit answers once, then fails with {failure}"))
def wit_fails_after_one_answer(world: World, failure: str) -> None:
    world.wit.failure = failure
    world.wit.fails_from = 2


@given(parsers.parse("the voice note lasts {seconds:d} seconds"))
def voice_note_lasts(world: World, seconds: int) -> None:
    world.voice_ms = seconds * 1000


@given(parsers.parse('Groq hears "{phrase}"'))
def groq_hears(world: World, phrase: str) -> None:
    world.groq.heard = phrase


@given("Groq hears nothing")
def groq_hears_nothing(world: World) -> None:
    world.groq.heard = ""


@given(parsers.parse("Groq fails with {failure}"))
def groq_fails(world: World, failure: str) -> None:
    world.groq.failure = failure


@then(parsers.parse('Wit is counted once for "{language}"'))
def wit_counted_once(world: World, ledger: Ledger, language: str) -> None:
    wit_counted(world, ledger, 1, language)


@then(parsers.parse('Wit is counted {count:d} times for "{language}"'))
def wit_counted(world: World, ledger: Ledger, count: int, language: str) -> None:
    assert world.language == language
    assert world.wit.requests == count
    assert ledger.wit_requests == world.wit_used + count


@then("Wit is not asked")
def wit_not_asked(world: World, ledger: Ledger) -> None:
    assert world.wit.requests == 0
    assert ledger.wit_requests == world.wit_used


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


@then("the speaker is not charged")
def speaker_not_charged(ledger: Ledger) -> None:
    assert ledger.speaker_tokens == 0


@then(parsers.parse("the speaker is charged {tokens:d} token"))
def speaker_charged(ledger: Ledger, tokens: int) -> None:
    assert ledger.speaker_tokens == tokens


@then(parsers.parse("the bot's admin is warned that Wit's requests in \"{language}\" are spent"))
def admin_warned_wit_spent(telegram: FakeTelegram, delivered: None, language: str) -> None:
    assert telegram.replies == [
        f"🚨 <b>Wit.ai CRITICAL ({language})</b>\n\nUsage: 500 / 500 (100.0%)\n\nFree tier almost exhausted!"
    ]
