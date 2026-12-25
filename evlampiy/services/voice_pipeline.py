"""Voice processing pipeline: framework-agnostic core for transcription handlers.

Used by both `evlampiy/telegram/voice.py` and `evlampiy/whatsapp/handlers.py::handle_voice_message`.
Does not import aiogram or pywa — receives already-downloaded `audio_bytes`.
"""

import dataclasses
import logging

from evlampiy import const
from evlampiy.categorization import categorize_note
from evlampiy.config import settings
from evlampiy.dto import UserTier
from evlampiy.localization import translates
from evlampiy.mongo import (
    get_auto_categorize,
    get_auto_cleanup,
    get_github_settings,
    get_recent_transcriptions,
    save_recent_transcription,
)
from evlampiy.obsidian import save_transcription_to_obsidian
from evlampiy.services.voice_access import Refusal, select_provider
from evlampiy.transcript_cleanup import cleanup_transcript
from evlampiy.transcription.groq_client import GroqUnavailableError
from evlampiy.transcription.service import WitUnavailableError, transcribe_audio
from evlampiy.types import ChatId, Language
from evlampiy.wit_tracking import is_wit_available

logger = logging.getLogger(__name__)


@dataclasses.dataclass(frozen=True, slots=True)
class VoicePipelineResult:
    """Outcome of the voice pipeline. `None` means no reply should be sent."""

    text: str  # the reply: raw or cleaned (tier + auto_cleanup), ending with a note when Wit stood in for Groq
    duration: int  # seconds — caller uses this for credits/usage accounting
    wit_requests: int  # number of wit.ai requests — caller uses for usage tracking
    provider: str  # the provider that transcribed, which accounting follows (ADR-003)


def _providers(provider: str, tier: UserTier) -> tuple[str, ...]:
    """The provider chosen at admission, then the one that takes a voice note it cannot (ADR-003)."""
    if provider == const.PROVIDER_GROQ:
        return const.PROVIDER_GROQ, const.PROVIDER_WIT
    # What Wit cannot take goes where a speaker past Wit's limit goes: to Groq, off the free plan.
    stand_in = select_provider(tier, wit_available=False)
    return (const.PROVIDER_WIT,) if stand_in is None else (const.PROVIDER_WIT, stand_in)


async def _transcribe(
    audio_bytes: bytes, audio_format: str, language: Language, provider: str, tier: UserTier
) -> VoicePipelineResult | Refusal:
    """Transcribe with the provider chosen at admission, or with the one that stands in for it (ADR-003)."""
    for candidate in _providers(provider, tier):
        if candidate == const.PROVIDER_WIT and not await is_wit_available(language):
            logger.warning("Wit is at its monthly limit for %s", language)
            continue
        try:
            text, duration, wit_requests = await transcribe_audio(
                audio_bytes, audio_format=audio_format, language=language, provider=candidate
            )
        except GroqUnavailableError as error:
            logger.warning("Groq unavailable (%s) in %s", error, language)
            continue
        except WitUnavailableError as error:
            logger.warning("Wit unavailable (%s) in %s", error, language)
            continue
        return VoicePipelineResult(text, duration, wit_requests, candidate)
    return Refusal.NO_PROVIDER


async def process_voice(  # noqa: PLR0913 — single-purpose pipeline; bundling args into a DTO would only add ceremony
    *,
    audio_bytes: bytes,
    audio_format: str,
    source: str,
    chat_id: ChatId,
    language: Language,
    provider: str | None = None,
    tier: UserTier = UserTier.FREE,
    settings_chat_id: ChatId | None = None,
) -> VoicePipelineResult | Refusal | None:
    """Run transcription → optional cleanup → Obsidian save → optional categorize.

    Returns ``None`` if transcription is empty (caller should skip reply), and
    `Refusal.NO_PROVIDER` when neither the chosen provider nor its stand-in transcribed it.
    Cleanup runs only for non-FREE tiers (matches telegram + whatsapp legacy behavior).
    The user-facing text is the cleaned text only when ``auto_cleanup`` is on for the
    chat; otherwise the raw transcription is returned and Obsidian receives the cleaned
    version side-by-side via ``original_text``.
    """
    requested = provider if provider is not None else const.PROVIDER_WIT
    transcription = await _transcribe(audio_bytes, audio_format, language, requested, tier)
    if isinstance(transcription, Refusal):
        return transcription
    text = transcription.text
    logger.debug("Voice transcription (%s, %s): %s", source, transcription.provider, text)
    if not text:
        return None

    settings_id = settings_chat_id or chat_id
    raw_text = text
    obsidian_text = text
    if tier != UserTier.FREE:
        # The context is the chat's: a group's reply must not draw on the speaker's private notes.
        recent_context = await get_recent_transcriptions(chat_id)
        if await get_auto_cleanup(settings_id):
            text = await cleanup_transcript(raw_text, context=recent_context)
            obsidian_text = text
        else:
            obsidian_text = await cleanup_transcript(raw_text, context=recent_context)
        await save_recent_transcription(chat_id, obsidian_text)

    original_for_obsidian = raw_text if raw_text != obsidian_text else None
    saved, filename = await save_transcription_to_obsidian(
        chat_id,
        obsidian_text,
        source,
        language,
        settings_chat_id=settings_chat_id,
        original_text=original_for_obsidian,
    )
    if saved and filename and await get_auto_categorize(settings_id):
        repo_info = await get_github_settings(settings_id)
        if repo_info:
            await categorize_note(
                repo_info=repo_info,
                filename=filename,
                content=obsidian_text,
            )

    if requested == const.PROVIDER_GROQ and transcription.provider == const.PROVIDER_WIT:
        note = translates["groq_fallback_note"].get(language, translates["groq_fallback_note"]["en"])
        text = f"{text}\n\n{note.format(model=settings.groq_model)}"
    return dataclasses.replace(transcription, text=text)
