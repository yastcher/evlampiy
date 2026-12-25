"""Groq Whisper client for speech-to-text."""

from io import BytesIO

import httpx

from evlampiy import const, llm_proxy
from evlampiy.config import settings

GROQ_TIMEOUT = 30.0
_ERROR_BODY_CHARS = 200


class GroqUnavailableError(Exception):
    """Groq gave no transcription: an HTTP error (a rate limit included), a timeout, a network error or no key."""


async def transcribe_with_groq(audio_bytes: bytes, audio_format: str = "ogg") -> str:
    """Transcribe audio with Groq Whisper; an empty string means Groq heard no speech.

    No language is sent: with one, Whisper translates speech in another language (ADR-003).

    Raises:
        GroqUnavailableError: Groq did not answer with a transcription.
    """
    if not settings.groq_api_key:
        raise GroqUnavailableError("GROQ_API_KEY not configured")

    files = {
        "file": (f"audio.{audio_format}", BytesIO(audio_bytes), f"audio/{audio_format}"),
        "model": (None, settings.groq_model),
        "response_format": (None, "text"),
    }
    headers = {"Authorization": f"Bearer {settings.groq_api_key}"}

    # Built per-call so LLM_API_BASE (set at runtime) routes Groq Whisper through the
    # proxy Worker where api.groq.com is geo-blocked — same as the text providers.
    base = llm_proxy.api_base(const.PROVIDER_GROQ, const.GROQ_API_BASE)
    url = f"{base}/openai/v1/audio/transcriptions"

    try:
        async with httpx.AsyncClient(timeout=GROQ_TIMEOUT) as client:
            response = await client.post(url, files=files, headers=headers)  # type: ignore[arg-type]
            response.raise_for_status()
    except httpx.HTTPStatusError as e:
        body = e.response.text[:_ERROR_BODY_CHARS]
        raise GroqUnavailableError(f"HTTP {e.response.status_code}: {body}") from e
    except httpx.RequestError as e:
        raise GroqUnavailableError(f"{type(e).__name__}: {e}") from e
    return response.text.strip()
