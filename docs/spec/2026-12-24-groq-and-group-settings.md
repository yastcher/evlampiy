# Groq without a language hint, Wit when Groq fails, and group settings that answer

Status: accepted by the owner 2026-12-24, with logging (D7) added; code in progress. One pull
request.

## The request (owner, 2026-12-24)

- Call Groq Whisper without `language` (decided 2026-11-27, confirmed 2026-12-24).
- When Groq fails, transcribe with Wit instead of saying nothing.
- `/settings` sent in a group did nothing: review the group logic and fix what is wrong.

## What people get

- A voice note in a chat that chose Groq comes back in the language it was spoken, whatever
  the chat's language.
- When Groq refuses or breaks (rate limit, server error, timeout, network), the voice note is
  still transcribed, by Wit in the chat's language, and the reply ends with the owner's line
  "{Groq model} is unavailable, the backup was used". An empty transcription is not a failure.
- If Wit cannot take over either, the speaker is told the service is unavailable.
- In a group, its admins, an anonymous admin included, open `/settings` and change the
  group's language, provider and GPT trigger. Anyone else who tries is told that only the
  group's admins can, and nobody else can press the admin's buttons or set the trigger.
- Each speaker keeps their own cleanup and Obsidian vault; in a group the bot says these are
  set up in the private chat.
- The bot's own admin commands never answer inside a group.

## Understanding the task

- **The problem:** Groq with a language set translates speech in another language; any Groq
  error ends in silence; in groups the settings stay silent for whoever is refused, and
  several group paths let members change or see what they should not.
- **Clear from the request:** drop `language`; fall back to Wit with the owner's note; fix the
  group logic; one pull request; Gherkin scenarios start now.
- **Ambiguous, now decided:** who changes group settings; what a free speaker gets in a group
  that chose Groq; what is the group's and what is the speaker's.
- **Easy to get wrong:** accounting must follow the provider that actually transcribed (today
  both channels settle by the provider chosen beforehand); the self-test must still report a
  broken Groq rather than hide it behind Wit; anonymous admins arrive as a bot user.

## How it works today

- Groq is sent the chat's language (`evlampiy/transcription/groq_client.py:38-43`) and turns
  every error into an empty string (`groq_client.py:65-70`); an empty transcription means no
  reply (`evlampiy/services/voice_pipeline.py:63-64`).
- The provider is picked by the speaker's tier; a free speaker always gets Wit
  (`evlampiy/services/voice_access.py:58-59`). Both channels settle by the provider picked
  before transcription (`evlampiy/telegram/handlers/voice.py:115`,
  `evlampiy/whatsapp/handlers.py:131`).
- Group admin rights are the chat member status in Telegram (`evlampiy/telegram/chat_params.py:54-62`);
  the call is not guarded and there is no error handler (`evlampiy/telegram/setup.py:205-210`).
- A refused `/settings` returns silently (`evlampiy/telegram/handlers/settings.py:87-88`), and a
  test asserts the silence (`tests/telegram/test_user_flow.py:764-771`); ten admin-checked
  commands behave the same.
- The bot-sender guard drops an anonymous admin, who arrives as `GroupAnonymousBot`
  (`evlampiy/telegram/setup.py:134-139`), and logs it at DEBUG.
- The hub router, the language and provider menus and the GPT-trigger button and input check
  no rights (`evlampiy/telegram/handlers/common.py:70-86,125-135`,
  `evlampiy/telegram/handlers/settings.py:128-178`).
- In a group the cleanup toggle and the Obsidian commands write the group's record, which the
  voice path never reads: it reads the speaker's (`evlampiy/telegram/handlers/voice.py:100`,
  `docs/GLOSSARY.md`).
- Cleanup context is read by speaker across all their chats
  (`evlampiy/services/voice_pipeline.py:66-76`), while README promises "from the same chat".
- `/admin`, `/stats` and the role commands answer inside groups
  (`evlampiy/telegram/handlers/admin.py`); `/stats` shows revenue.
- Command menus exist only for private chats (`evlampiy/telegram/setup.py:146-157`); replies to
  voice notes in a forum land in General (`evlampiy/telegram/bot.py:37-44`); a stored language
  is not validated (`evlampiy/telegram/handlers/settings.py:59,68-70`).
- The GPT trigger calls nothing: a matching transcription only gets an English label
  (`evlampiy/telegram/handlers/voice.py:26`).

## Decisions

- **D1. Groq gets no language hint, in every chat** — owner 2026-11-27, confirmed 2026-12-24.
  ADR-003.
- **D2. Any Groq error hands the voice note to Wit**, with the owner's note under the reply;
  an empty transcription does not — owner 2026-12-24. ADR-003.
  Rejected: fallback on 429 only (other errors would still end in silence).
- **D3. Gherkin scenarios start now** (pytest-bdd), driven through the real aiogram dispatcher
  — owner 2026-12-24.
- **D4. One pull request** — owner 2026-12-24.
- **D5. A group's settings are changed by its Telegram admins, an anonymous admin included;
  the bot's own admins get no rights in groups** — owner 2026-12-24. ADR-004.
  Rejected: bot admins in any group they are in.
- **D6. A free speaker in a group that chose Groq still gets Wit; the provider menu says so**
  — owner 2026-12-24. Rejected: Groq within their 200 seconds a month (changes the tariff rule
  and opens the one-token admission gap on Groq). A group paid for by the admin who set it up
  goes to the backlog.
- **D7. No refusal, dropped update or failed update goes unrecorded** — owner 2026-12-24.
  Refusals and dropped updates are logged at INFO with the reason and the command (a group's
  id, never a user's message); a failed update is logged at ERROR with its traceback; a Groq
  failure handed to Wit at WARNING with its status; aiogram's dispatcher at INFO (start,
  reconnects). Container logs go to the host journal (`journald` driver), so a deploy that
  recreates the container no longer erases them. Today `aiogram.*` is held at WARNING
  (`evlampiy/main.py:14-25`) and each deploy starts the log from scratch.

Defaults (agent, open to veto):

- The group owns its language, provider and GPT trigger; the speaker owns cleanup and the
  Obsidian vault, as the glossary already says. ADR-004.
- In a group the hub has no cleanup toggle; the Obsidian commands, `/obsidian` and old
  `hub_toggle_*` buttons answer that these are set up in the private chat.
- Cleanup context comes only from the chat the voice note was sent in.
- An anonymous admin may change settings; a voice note sent as the group is refused with a
  hint to turn off "Remain anonymous".
- Refusals answer: commands with a short message, buttons with an alert; a failed rights check
  says the rights could not be checked. The bot's admin commands in a group: a bot admin is
  told to use the private chat, anyone else gets nothing.
- Every group admin sees the provider button; the tier is checked when it is pressed: only a
  paid or tester admin can choose Groq.
- Buttons and the trigger input check rights again when they arrive.
- An error handler logs any failed update and answers briefly where it can.
- Group admins get a command menu (`BotCommandScopeAllChatAdministrators`).
- Replies stay in the forum topic of the message they answer.
- A stored language must be one the bot speaks; otherwise the default is used.
- A dropped update is not reported to aiogram as handled.
- At startup the bot warns if it cannot read group messages (privacy mode on); README says how
  to set a group up.

## Design

- **Groq client** (`transcription/groq_client.py`): `transcribe_with_groq(audio_bytes,
  audio_format)` sends `file`, `model` and `response_format` only, returns the text, and raises
  `GroqUnavailableError` on an HTTP error, a timeout, a network error or a missing key.
- **Transcription** (`transcription/service.py`): unchanged contract per provider; the
  self-test keeps calling each provider directly, so a broken Groq shows up there as an error.
- **Pipeline** (`services/voice_pipeline.py`): for Groq, a `GroqUnavailableError` leads to Wit
  if `is_wit_available(language)`, else to `Refusal.NO_PROVIDER`. `VoicePipelineResult` gains
  `provider` (the one that transcribed); the reply text gets the note, the Obsidian note does
  not. Both channels settle and raise Wit alerts by `result.provider`.
- **Rights** (`telegram/chat_params.py`): the admin check answers admin, not admin, or unknown
  (Telegram refused); a message sent as its own group counts as an admin. The bot-sender guard
  lets such messages through and drops other bots at INFO.
- **No data changes**, no migration: nothing stores the group record's cleanup or vault for
  reading, and no group holds a GitHub token in production.

New texts, all four languages (Russian and English shown; to approve):

- `groq_fallback_note`: "{model} недоступен, использовался резервный" / "{model} is
  unavailable, the backup was used"
- `group_admins_only`: "Настройки группы меняют только её админы." / "Only this group's
  admins can change its settings."
- `admin_check_failed`: "Не удалось проверить права в группе, попробуйте ещё раз." /
  "Couldn't check your rights in this group, try again."
- `set_up_in_private`: "Очистка текста и заметки Obsidian настраиваются в личном чате с
  ботом." / "Text cleanup and Obsidian notes are set up in a private chat with the bot."
- `anonymous_voice_refused`: "Голосовые от имени группы не расшифровываются: выключите
  «Оставаться анонимным» в правах админа." / "Voice messages sent as the group are not
  transcribed: turn off "Remain anonymous" in your admin rights."
- `private_chat_only`: "Эта команда работает только в личном чате с ботом." / "This command
  works only in a private chat with the bot."
- `provider_paid_only_note`: "Groq действует на платных и тестеров, остальным — Wit." /
  "Groq applies to paid users and testers; everyone else gets Wit."
- `groq_needs_paid`: "Выбрать Groq может админ с платным тарифом." / "Only an admin on a paid
  plan can choose Groq."
- `something_went_wrong`: "Что-то пошло не так, попробуйте ещё раз." / "Something went wrong,
  please try again."

## Checks and tests

Scenarios (pytest-bdd), each naming its ADR; integration tests with the real MongoDB, mocks
only at the Groq, Wit and Telegram APIs:

- `transcription_fallback.feature` (ADR-003): Groq answers → its text, Groq seconds counted;
  Groq 429, 500, timeout → Wit's text with the note, Wit counted, Groq not; Groq answers empty
  → no reply, no Wit call; Groq fails and Wit is capped → "service unavailable"; a free speaker
  in a Groq chat → Wit, no note.
- `group_settings.feature` (ADR-004), through the dispatcher: group admin, anonymous admin,
  member, failed rights check × `/settings`, hub buttons, trigger input, provider choice by a
  free and a paid admin; `/stats` in a group by a bot admin and by a member; `/obsidian` and the
  cleanup toggle in a group.
- Groq client: the outgoing form has no `language` field; 429, 500, timeout and network
  errors raise `GroqUnavailableError`.
- Logging (D7): a refused `/settings`, a dropped bot sender and a failed update each leave a
  record at their level with the reason; the compose file sends logs to `journald`.
- The test that asserts a silent refusal changes to assert the answer.

## Order

1. pytest-bdd harness with the first scenario: Wit transcribes a free speaker's voice note.
2. ADR-003 and its scenarios, then Groq without `language` and the fallback to Wit.
3. Logging (D7): levels, the error handler, the bot-sender guard's record, `journald`.
4. Rights: the three-way admin check, anonymous admin, answers to refusals, rechecks on
   buttons and trigger input; ADR-004 and the group scenarios.
5. Group and speaker: the hub without cleanup, the Obsidian commands in groups, cleanup context
   from the same chat, the provider button with the tier checked on press, admin commands in
   private only.
6. Menus for group admins, forum topics, language validation, the startup privacy check,
   README and the four help texts.

## Open

- The GPT trigger calls nothing; call GPT or remove it — backlog, the owner decides; its
  prompt and case handling wait for that.
- A group paid for by the admin who set it up — backlog.
- Moving a group's settings when it becomes a supergroup — backlog: the one group in
  production is already a supergroup.
- Voice notes auto-forwarded from a linked channel — backlog.
- One token admits a voice note of any length — backlog.
- Telling admins when Groq rejects the key (401/403) — backlog; the self-test reports it
  after each deploy.
