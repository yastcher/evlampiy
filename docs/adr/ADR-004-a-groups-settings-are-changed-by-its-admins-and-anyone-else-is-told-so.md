# ADR-004 — A group's settings are changed by its admins, and anyone else is told so

**Status:** accepted 2026-12-24 (`telegram/chat_params.py`: `check_admin`, `ensure_admin`,
`is_sent_as_the_chat`; `telegram/handlers/settings.py`; `telegram/handlers/common.py`;
`telegram/setup.py`: `BotSenderRejectMiddleware`; `telegram/handlers/voice.py`). Scenarios:
`tests/features/group_settings.feature`.

**Context.** In a group the bot keeps one record for the group: its language, transcription
provider and GPT trigger. Who may change it was the sender's status in Telegram, checked by
some handlers and not by others, and a refusal said nothing: the owner's `/settings` in a
group he was not an admin of got no answer at all. An anonymous admin's message arrives from
a placeholder bot account and was dropped before any handler.

**Decision.**
- A group's language, provider and GPT trigger are changed by its admins in Telegram; a
  message sent as the group is its admin's. The bot's own admins (`ADMIN_USER_IDS`) get no
  rights in groups.
- Every command, button and text that changes them checks the sender when it arrives.
- Anyone else is told so: a command gets a message, a button an alert; when Telegram does not
  say who the sender is, the answer says the rights could not be checked. Each refusal is
  logged at INFO.
- A voice note sent as the group is refused with a hint: it has no user to admit and bill.

**Why.**
- Silence looks like a broken bot.
- A setting saved by whoever pressed the button is not the group's setting.
- A group belongs to its admins, not to the bot's operator (owner's decision, 2026-12-24).

**Consequences.** Setting a group up takes its admin rights. `/start` from a member stays
unanswered: a group often has several bots.
