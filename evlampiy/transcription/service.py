"""Voice transcription service — platform-agnostic."""

import asyncio
import logging
from io import BytesIO

import requests
from pydub import AudioSegment
from wit.wit import WitError

from evlampiy import const
from evlampiy.transcription.groq_client import transcribe_with_groq
from evlampiy.transcription.wit_client import voice_translators
from evlampiy.types import Language
from evlampiy.wit_tracking import release_wit_requests, reserve_wit_requests

logger = logging.getLogger(__name__)

CHUNK_LENGTH_MS = 19500  # Wit.ai limit: <20 sec
MS_PER_SECOND = 1000


class WitUnavailableError(Exception):
    """Wit gave no transcription: an error status, a network error, or no room under its monthly limit."""


def _decode(audio_bytes: bytes, audio_format: str) -> AudioSegment:
    return AudioSegment.from_file(BytesIO(audio_bytes), format=audio_format)


def get_audio_duration_seconds(audio_bytes: bytes, audio_format: str) -> int:
    """Get audio duration in seconds."""
    return len(_decode(audio_bytes, audio_format)) // MS_PER_SECOND


async def transcribe_audio(
    audio_bytes: bytes,
    audio_format: str,
    language: Language,
    provider: str = const.PROVIDER_WIT,
) -> tuple[str, int]:
    """
    Transcribe audio to text.

    Args:
        audio_bytes: Raw audio data
        audio_format: Format hint for pydub (e.g., "ogg", "opus", "mp4")
        language: Language code (en, ru, es, de)
        provider: Transcription provider (const.PROVIDER_WIT or const.PROVIDER_GROQ)

    Returns:
        Tuple of (transcribed text, duration in seconds).

    Raises:
        GroqUnavailableError: the provider is Groq and it gave no transcription.
        WitUnavailableError: the provider is Wit and it gave no transcription.
    """
    # ffmpeg decode, a piece's export and Wit's synchronous HTTP block; they run in worker threads,
    # so the shared event loop (Telegram polling + WhatsApp FastAPI webhook) stays responsive meanwhile.
    if provider == const.PROVIDER_GROQ:
        duration = await asyncio.to_thread(get_audio_duration_seconds, audio_bytes, audio_format)
        text = await transcribe_with_groq(audio_bytes, audio_format)
    else:
        audio = await asyncio.to_thread(_decode, audio_bytes, audio_format)
        duration = len(audio) // MS_PER_SECOND
        text = await _transcribe_with_wit(audio, language)
    logger.debug("Transcription result (%s): %s", provider, text)
    return text, duration


async def _transcribe_with_wit(audio: AudioSegment, language: Language) -> str:
    """Wit hears under 20 seconds a request; a voice note's requests come off the monthly limit before the first."""
    starts = range(0, len(audio), CHUNK_LENGTH_MS)
    month_key = await reserve_wit_requests(len(starts), language)
    if month_key is None:
        raise WitUnavailableError(f"the monthly limit has no room for {len(starts)} more")
    text, sent = "", 0
    try:
        for start in starts:
            mp3 = await asyncio.to_thread(_to_mp3, audio[start : start + CHUNK_LENGTH_MS])
            sent += 1
            text += await asyncio.to_thread(_ask_wit, mp3, language)
    finally:
        # A request counts once sent, whatever Wit answers; the ones a failure stopped go back (ADR-005).
        if sent < len(starts):
            await release_wit_requests(len(starts) - sent, language, month_key)
    return text


def _to_mp3(piece: AudioSegment) -> BytesIO:
    stream = BytesIO()
    piece.export(stream, format="mp3")
    stream.seek(0)
    return stream


def _ask_wit(mp3: BytesIO, language: Language) -> str:
    try:
        response = voice_translators[language].speech(audio_file=mp3, headers={"Content-Type": "audio/mpeg3"})
    except (WitError, requests.RequestException) as error:
        raise WitUnavailableError(str(error)) from error
    return response.get("text", "")
