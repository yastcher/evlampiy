# ADR-003 — Groq transcribes without a language hint, and Wit takes over when it fails

**Status:** accepted 2026-12-24 (`transcription/groq_client.py`: `transcribe_with_groq`,
`GroqUnavailableError`; `transcription/service.py`: `WitUnavailableError`;
`services/voice_pipeline.py`: `process_voice`;
`telegram/handlers/voice.py`; `whatsapp/handlers.py`). Scenarios:
`tests/features/transcription.feature`.

**Context.** Groq Whisper was sent the chat's language. Measured 2026-11-27 on ten clips
mixing Russian, English and Spanish: with a language set, speech in another language came
back translated into it; without one, Whisper kept each message in the language it was
spoken, though a switch of language inside one message stayed unhandled. Any Groq error,
a rate limit included, came back as an empty transcription, which ends in no reply. A Wit
error left the pipeline: Telegram answered with a generic error, WhatsApp with nothing.

**Decision.**
- Groq is sent the audio, the model and the response format; no language.
- An HTTP error status (429 included), a timeout, a network error or a missing key raise
  `GroqUnavailableError`. An empty transcription is an answer, not an error.
- The voice pipeline hands a voice note Groq failed on to Wit, in the chat's language, when
  its requests fit under Wit's monthly limit (ADR-005), and the reply ends with a note naming
  the Groq model.
- An error status or a network error from Wit, or a voice note whose requests do not fit under
  the limit, raise `WitUnavailableError`. Such a note goes to Groq for a speaker off the free
  plan, with no note.
- When neither provider transcribes a voice note, the speaker is told the service is
  unavailable, on both channels.
- The speaker's tokens, Groq's seconds and the Wit alerts follow the provider that
  transcribed; Wit's requests are counted as they are sent (ADR-005).
- The self-test calls each provider directly, without the fallback.

**Why.**
- With a language hint Whisper translates instead of transcribing.
- Silence leaves the speaker guessing; a backup transcription keeps the note, and the note
  explains a worse text: Wit hears one language per request.
- Off the free plan a speaker goes to Groq once Wit is spent; a Wit outage leaves Wit just as
  unable to take the note, and Groq's text needs no note.
- Counting the planned provider would charge Groq for Wit's work and miss Wit's monthly cap.
- The self-test is there to show a broken provider; a fallback there would hide it.

**Consequences.** On short clips Whisper may confuse close languages (Russian and
Ukrainian, Spanish and Portuguese); not measured. A Groq outage moves its chats onto Wit's
free monthly limit, and a Wit outage moves the chats off the free plan onto Groq's daily
allowance.
