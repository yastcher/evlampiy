# ADR-004 — A group's settings are changed by its admins, and anyone else is told so

**Status:** accepted 2026-12-24 (`telegram/chat_params.py`: `check_admin`, `ensure_admin`,
`is_sent_as_the_chat`; `telegram/handlers/settings.py`; `telegram/handlers/common.py`;
`telegram/setup.py`: `BotSenderRejectMiddleware`, `build_dispatcher`; `telegram/handlers/voice.py`;
`gpt_commands.py`; `telegram/handlers/obsidian.py`; `telegram/handlers/account.py`;
`telegram/handlers/payments.py`; `telegram/handlers/admin.py`; `services/voice_pipeline.py`).
Scenarios: `tests/features/group_settings.feature`.

**Context.** In a group the bot keeps one record for the group: its language, transcription
provider and GPT trigger. Who may change it was the sender's status in Telegram, checked by
some handlers and not by others, and a refusal said nothing: the owner's `/settings` in a
group they were not an admin of got no answer at all. An anonymous admin's message arrives from
a placeholder bot account and was dropped before any handler.

**Decision.**
- A group's language, provider and GPT trigger are changed by its admins in Telegram; a
  message sent as the group is its admin's, while a post sent as a channel has no admin behind
  it and is dropped like any other bot's. The bot's own admins (`ADMIN_USER_IDS`) get no rights
  in groups.
- Every command, button and text that changes them checks the sender when it arrives.
- In a forum, a prompt takes its answer only from the topic it was asked in.
- Anyone else is told so: a command gets a message, a button an alert, which is the press's
  only answer; when Telegram does not say who the sender is, the answer says the rights could
  not be checked. Each refusal is logged at INFO, without the text the user typed.
- A voice note or a question to GPT sent as the group is refused with a hint: it has no user
  to admit and bill, and a blocked user could hide behind the group.
- Cleanup, the Obsidian vault and the account are the speaker's own: in a group their commands
  and buttons point to the private chat, and a voice note there is cleaned with the group's
  context, never the speaker's private notes. Every group admin may open the provider menu;
  choosing Groq takes an admin off the free plan, and the menu says Groq reaches every speaker
  off the free plan. A payment made in a group confirms the tokens without the balance.
- The bot's own admin commands work in a private chat only.

**Why.**
- Silence looks like a broken bot.
- A setting saved by whoever pressed the button is not the group's setting.
- A message in another topic belongs to another conversation.
- A group belongs to its admins, not to the bot's operator (owner's decision, 2026-12-24).
- A group's reply drawing on the speaker's private notes would leak them into the group.

**Consequences.** Setting a group up takes its admin rights. `/start` from a member stays
unanswered: a group often has several bots.
