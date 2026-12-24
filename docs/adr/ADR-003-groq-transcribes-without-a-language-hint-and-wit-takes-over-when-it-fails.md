# ADR-003 — Groq transcribes without a language hint, and Wit takes over when it fails

**Status:** accepted 2026-12-24 (`transcription/groq_client.py`: `transcribe_with_groq`,
`GroqUnavailableError`; `services/voice_pipeline.py`: `process_voice`;
`telegram/handlers/voice.py`; `whatsapp/handlers.py`). Scenarios:
`tests/features/transcription.feature`.

**Context.** Groq Whisper was sent the chat's language. Measured 2026-11-27 on ten clips
mixing Russian, English and Spanish: with a language set, speech in another language came
back translated into it; without one, Whisper kept each message in the language it was
spoken, though a switch of language inside one message stayed unhandled. Any Groq error,
a rate limit included, came back as an empty transcription, which ends in no reply.

**Decision.**
- Groq is sent the audio, the model and the response format; no language.
- An HTTP error status (429 included), a timeout, a network error or a missing key raise
  `GroqUnavailableError`. An empty transcription is an answer, not an error.
- The voice pipeline hands a voice note Groq failed on to Wit, in the chat's language, when
  Wit is within its monthly limit, and the reply ends with a note naming the Groq model;
  with Wit at its limit the speaker is told the service is unavailable.
- Accounting and Wit alerts follow the provider that transcribed.
- The self-test calls each provider directly, without the fallback.

**Why.**
- With a language hint Whisper translates instead of transcribing.
- Silence leaves the speaker guessing; a backup transcription keeps the note, and the note
  explains a worse text: Wit hears one language per request.
- Counting the planned provider would charge Groq for Wit's work and miss Wit's monthly cap.
- The self-test is there to show a broken provider; a fallback there would hide it.

**Consequences.** On short clips Whisper may confuse close languages (Russian and
Ukrainian, Spanish and Portuguese); not measured. A Groq outage moves its chats onto Wit's
free monthly limit.
