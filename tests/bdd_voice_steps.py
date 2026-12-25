"""Gherkin steps about a voice note's providers: what Wit and Groq hear, how they fail, and what is counted.

They act on `World` and read `Ledger` from `tests/bdd_steps.py`, which holds the fixtures; both modules are
registered in `tests/conftest.py`.
"""

from pytest_bdd import given, parsers, then

from evlampiy import const
from evlampiy.config import settings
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
