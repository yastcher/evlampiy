# ADR-006 — A private chat starts in its person's Telegram language

**Status:** accepted 2026-12-25 (`telegram/setup.py`: `TelegramLanguageMiddleware`;
`telegram/chat_params.py`: `language_from_telegram`; `mongo.py`: `adopt_chat_language`).
Scenarios: `tests/features/language.feature`.

**Context.** A chat's language is at once the language of the bot's interface and the language
Wit transcribes in; Groq finds the language itself (ADR-003). A private chat with no language
chosen got `DEFAULT_LANGUAGE`, Russian by default, so a newcomer who speaks another language was
greeted in Russian and had their voice notes transcribed as Russian speech.

**Decision.**
- A message or a button press in a private chat whose stored language is none of the bot's
  gives the chat the person's Telegram language (`language_code`), taken by its primary subtag in
  any case: one of the bot's languages as it is, English for any other.
- This holds for a private chat that used the bot before without choosing a language too: it
  takes its person's Telegram language on their next update.
- Telegram sending no language changes nothing, and the next update tries again.
- The language is written once and stays when the person's Telegram language changes; a
  language the person chose is never replaced.
- A group's language and an unlinked WhatsApp number's stay on `DEFAULT_LANGUAGE`, and a
  message in a group writes no settings for its sender.

**Why.**
- The language is read in many places by chat id; writing it once, where an update comes in,
  leaves those readers as they are.
- English is the bot's widest language, so it takes a language the bot does not speak. A wrong
  guess costs the person a wrong transcription until they pick their language in `/settings`,
  which `/start` names next to the language.
- The bot reads every message of a group, so settings written from group messages would make a
  record for each member who never spoke to it.

**Consequences.**
- An update in a private chat costs one more read of the chat's settings.
- A person who relied on `DEFAULT_LANGUAGE` in a private chat needs their language written there
  before the change is deployed, or picks it in `/settings` afterwards.
- A private chat can take any of the bot's languages, and English for every language the bot
  lacks, so each needs its Wit token; the self-test names a missing one.
- A Russian speaker whose Telegram is in another language is greeted in that language and needs
  `/settings` → Русский, and the reply to a voice note does not say which language Wit listened
  in (`docs/spec/BACKLOG.md`).
