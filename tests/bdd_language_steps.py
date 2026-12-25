"""Gherkin steps about a chat's language: what the speaker's Telegram is in, and what the chat holds after.

They act on `World` and read `Ledger` from `tests/bdd_steps.py`, which holds the fixtures; the modules are
registered in `tests/conftest.py`.
"""

from pytest_bdd import given, parsers, then

from tests.bdd_fakes import FakeTelegram
from tests.bdd_steps import Ledger, World

# The line of the start message that names the chat's language, as each language writes it.
GREETING_LINES = {"en": "Language: en", "ru": "Язык: ru", "es": "Idioma: es", "de": "Sprache: de"}


@given("a private chat with no language chosen")
def private_chat_without_language(world: World) -> None:
    world.language_chosen = False


@given("a group chat with no language chosen")
def group_chat_without_language(world: World) -> None:
    world.group = True
    world.language_chosen = False


@given(parsers.parse('the speaker\'s Telegram is in "{code}"'))
def speakers_telegram_language(world: World, code: str) -> None:
    world.telegram_language = code


@given(parsers.parse('the speaker used the bot before and set the GPT trigger "{trigger}"'))
def speaker_used_the_bot_before(world: World, trigger: str) -> None:
    world.trigger_set_before = trigger


@then(parsers.parse('the chat\'s language is "{language}"'))
def chat_language_is(ledger: Ledger, language: str) -> None:
    assert ledger.chat_language == language


@then(parsers.parse('the chat\'s GPT trigger is still "{trigger}"'))
def chat_trigger_is_still(ledger: Ledger, trigger: str) -> None:
    assert ledger.gpt_command == trigger


@then("the chat has no language chosen")
def chat_has_no_language(ledger: Ledger) -> None:
    assert ledger.chat_language is None


@then(parsers.parse('the bot greets the speaker in "{language}"'))
def bot_greets_in(telegram: FakeTelegram, delivered: None, language: str) -> None:
    assert len(telegram.replies) == 1
    assert GREETING_LINES[language] in telegram.replies[0]


@then(parsers.parse('Wit listens in "{language}"'))
def wit_listens_in(world: World, ledger: Ledger, language: str) -> None:
    assert world.wit.asked_in == [language]
    assert ledger.wit_by_language == {language: 1}


@then("the speaker has no settings of their own")
def speaker_has_no_settings(ledger: Ledger) -> None:
    assert not ledger.own_settings
