# ADR-005 — Every request sent to Wit counts against its monthly limit

**Status:** accepted 2026-12-25 (`wit_tracking.py`: `reserve_wit_requests`,
`release_wit_requests`; `transcription/service.py`: `transcribe_audio`;
`services/voice_access.py`: `settle_voice`; `telegram/handlers/voice.py`; `whatsapp/handlers.py`).
Scenarios: `tests/features/wit_limit.feature`.

**Context.** Wit's monthly limit, `WIT_FREE_MONTHLY_LIMIT` requests per language, was checked
once per voice note but counted in requests, one per 19.5-second piece, and only once a text
was delivered: an empty answer or a failure went uncounted, and a long note started under the
limit ran past it. The alerts on Wit's usage were checked only after Wit's text.

**Decision.**
- Every request sent to Wit is counted, whatever Wit answers: a text, silence or an error.
- A voice note's requests come off the month's limit before the first is sent, all of them or
  none. A note whose requests do not fit goes where a note past the limit goes (ADR-003).
- A request counts once it is sent. When a failure stops a voice note, the requests it did not
  send go back to the month they came off.
- The speaker is charged only for a delivered transcription: silence and a refusal are free.
- The alerts on Wit's usage are checked after every voice note whose transcription ended in a
  text, silence or a refusal.

**Why.**
- A counter that skips empty answers and failures falls behind what Wit received, and a note
  checked once runs past the limit by its other pieces.
- Taking a note's requests at once keeps two notes sent together from passing the limit
  between them.
- The speaker's tokens pay for a text, and silence is none.
- Silence and Wit's own failures spend its requests too, so alerts checked only after Wit's text
  could miss the limit being reached.

**Consequences.** Near the limit a long note is refused on the free plan while a short one
still fits. The self-test's Wit requests count too. A request Wit never answers holds its note's
requests: Wit's SDK sets no timeout (`docs/spec/BACKLOG.md`).
