# Backlog

What is decided to do and not done yet. An item that is done leaves this list in the same
change; one that turns into work of its own gets a spec in `docs/spec/`.

## Speech recognition

- **Understand a voice message that mixes Russian, English and Spanish.** Wit.ai cannot: it
  has an app per language, picked by the chat's language. In a probe on mixed-language samples,
  Groq Whisper without a forced language wrote a message wholly in another language in that
  language, where today's call (`language` = the chat's) translated it, and left Russian as it
  was; a switch of language by whole phrases inside one message held in none of its variants.
  To settle first:
  - which recognizer: availability, price and quality on mixed speech, Spanish included;
  - no self-hosted recognizer;
  - the cleanup prompt says "Preserve the original language", singular: it may translate or
    "fix" a foreign phrase whatever the recognizer.
- **Wit.ai's chunks are glued without a space.** Audio goes to Wit.ai in 19.5 s chunks whose
  texts are joined with `+=` (`transcription/service.py:82`), so the words at every seam merge;
  on the free tier no LLM cleanup splits them.
- **A Wit.ai request has no timeout.** Wit's SDK calls `requests` without one, so a request Wit
  never answers holds its worker thread and its voice note's requests (ADR-005), and the
  speaker gets no reply; Groq's client has a timeout.
- **The reply does not say which language Wit.ai listened in.** A private chat with no language
  chosen takes its person's Telegram language (ADR-006), so someone who speaks another one gets
  a wrong transcription with nothing telling them to pick their language in `/settings`.

- **Tell the admins when Groq rejects its key.** A 401 or 403 now hands every voice note to
  Wit.ai with a note (ADR-003), so a revoked key shows only in the self-test after a deploy.
- **One token admits a voice note of any length.** Admission needs one token and the charge is
  cut to the balance (`credits.py`), so a long voice note on the last token goes through whole.

## Groups

- **The GPT trigger calls nothing.** A transcription that starts with the trigger only gets an
  English label (`telegram/handlers/voice.py`): call GPT with the rest, or drop the trigger —
  the owner decides; its prompt and case handling wait for that.
- **A group paid for by the admin who set it up.** Each speaker pays for their own voice notes,
  and a free speaker gets Wit.ai in a group that chose Groq (ADR-004).
- **Settings follow a group that becomes a supergroup.** The chat gets a new id and its
  settings stay under the old one.
- **Voice notes auto-forwarded from a linked channel.** They arrive as sent by the channel and
  are skipped with a log line.

## Operations

- **Hear when the bot is down.** Nothing tells the owner that the bot is down, and the bot
  cannot report its own death: the alarm has to live outside it. Two ways, the owner's call:
  - a dead man's switch (a healthchecks.io-style URL): the bot pings it every few minutes after
    a round trip to MongoDB, and silence raises the alarm — catches a dead bot, a dead database
    and a dead server alike;
  - an outside probe of `/health`, which then has to ask MongoDB too (today it answers without
    it: `deploy/common.sh`).
- **The deploy starts the database before the dump.** `deploy/deploy.sh` refuses a release
  while MongoDB is stopped, because `backup-db.sh` cannot dump it. Run
  `docker compose up -d --no-recreate --wait mongodb` before the dump: a stopped database no
  longer blocks a release, and the dump stays mandatory.

## Notes

- **A group chat's own vault** (asked by the owner). Today a group's note goes to the vault of
  whoever sent the voice message (`settings_chat_id` = `u_<sender>`), and a sender without one
  saves nothing (`test_group_uses_sender_settings`, `test_group_no_sender_settings_skips`).
  Wanted: a group connects a vault of its own, and its notes go there. To settle first:
  - who connects and disconnects it — a chat admin only?
  - whose GitHub token it is: the connecting admin's, so everyone in the group writes into
    that admin's repository through the bot;
  - the group's vault instead of the sender's, or both;
  - cleanup, language and auto-sort: the group's chat settings or the sender's (tokens stay
    the sender's: they hang on the user id);
  - the group's vault gathers several people's voice notes (152-FZ): say so when connecting.
- **The note's date is not ISO 8601.** `obsidian.py` writes `date: {now.isoformat()}Z`, and a
  UTC-aware time already ends in `+00:00`, so the note gets `…+00:00Z`; Obsidian and YAML may
  read it as a string, not a date.

## Code and tests

- **Dead or display-only code**: the `seconds_per_token` setting is never read;
  `groq_audio_daily_limit` is only shown in `/stats`; `ai_client.gpt_chat` is called by tests
  only; `grant_initial_credits_if_eligible` and `UsedTrial` are never called.
- **Revenue of early payments**: payments made before v0.10.0 recorded no Stars, so `/stats`
  shows less revenue for a month that had them.
- **Mutation survivors**: 194 survived and 49 untested in the v0.10.0 run
  (`uv run mutmut browse`); go through them and bring the ratchet's maximums down.
- **Files over the 500-line cap**: `localization.py`, `ai_client.py`, and the tests
  `telegram/test_user_flow.py`, `telegram/test_admin.py`, `test_categorization.py`,
  `test_ai_chat.py`; split them by topic.
- **The translation lookup is spelled out at each call**: `translates[key].get(language,
  translates[key]["en"])` repeats across the handlers, next to local helpers
  (`whatsapp/handlers._reply`, `admin._t`); one helper in `localization` would replace them.

## Showcase

- **CONTRIBUTING and a pull request template**: how to run the gate, where CHANGELOG entries
  go, what a pull request needs before review.
