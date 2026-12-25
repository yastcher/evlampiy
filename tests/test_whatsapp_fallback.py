"""A WhatsApp voice note is settled by the provider that transcribed it, and a refusal is told and recorded.

The rules live in ADR-003 and in decision D7 of the spec "Groq without a language hint, Wit when
Groq fails, and group settings that answer".
"""

import logging
from unittest.mock import patch

from evlampiy.config import settings
from evlampiy.credits import current_month_key
from evlampiy.dto import MonthlyStats, WitUsageStats
from evlampiy.mongo import add_user_role, set_chat_language, set_preferred_provider
from evlampiy.services.admin_service import block_user
from evlampiy.transcription.groq_client import GroqUnavailableError
from evlampiy.transcription.service import transcribe_audio
from evlampiy.whatsapp.handlers import handle_voice_message
from evlampiy.wit_tracking import get_wit_usage_this_month


async def _a_tester_who_chose_groq(link_whatsapp, phone: str, user_id: str) -> None:
    await link_whatsapp(phone, user_id)
    await add_user_role(user_id, "tester", added_by="test")
    await set_chat_language(f"u_{user_id}", "en")
    await set_preferred_provider(f"u_{user_id}", "groq")


async def test_wit_takes_over_and_is_counted_when_groq_fails(
    mock_whatsapp_client, mock_whatsapp_message, whatsapp_voice_external_mocks, link_whatsapp
):
    await _a_tester_who_chose_groq(link_whatsapp, "5234567890", "70021")
    mock_whatsapp_message.from_user.wa_id = "5234567890"
    whatsapp_voice_external_mocks["transcribe"].side_effect = [
        GroqUnavailableError("HTTP 429"),
        ("Hello world", 5, 1),
    ]

    with patch.object(settings, "groq_api_key", "gsk-test"):
        await handle_voice_message(mock_whatsapp_client, mock_whatsapp_message)

    mock_whatsapp_client.send_message.assert_called_once_with(
        to="5234567890", text="Hello world\n\nwhisper-large-v3-turbo is unavailable, the backup was used"
    )
    assert await get_wit_usage_this_month("en") == 1
    stats = await MonthlyStats.find_one(MonthlyStats.month_key == current_month_key())
    assert (stats.groq_audio_seconds if stats else 0) == 0


async def test_the_user_is_told_and_it_is_recorded_when_wit_cannot_take_over_either(
    mock_whatsapp_client, mock_whatsapp_message, whatsapp_voice_external_mocks, link_whatsapp, caplog
):
    await _a_tester_who_chose_groq(link_whatsapp, "5334567890", "70022")
    await WitUsageStats(month_key=current_month_key(), language="en", request_count=500).insert()
    mock_whatsapp_message.from_user.wa_id = "5334567890"
    whatsapp_voice_external_mocks["transcribe"].side_effect = GroqUnavailableError("HTTP 429")
    caplog.set_level(logging.INFO)

    with patch.object(settings, "groq_api_key", "gsk-test"):
        await handle_voice_message(mock_whatsapp_client, mock_whatsapp_message)

    mock_whatsapp_client.send_message.assert_called_once_with(
        to="5334567890", text="Transcription service is temporarily unavailable. Please try again later."
    )
    assert "Refused a WhatsApp voice note from Telegram user 70022: NO_PROVIDER" in caplog.text


async def test_a_refusal_at_admission_is_recorded_under_the_linked_user_not_the_number(
    mock_whatsapp_client, mock_whatsapp_message, whatsapp_voice_external_mocks, link_whatsapp, caplog
):
    await link_whatsapp("5434567890", "70023")
    await block_user("70023", admin_id="999")
    mock_whatsapp_message.from_user.wa_id = "5434567890"
    caplog.set_level(logging.INFO)

    await handle_voice_message(mock_whatsapp_client, mock_whatsapp_message)

    assert "Refused a WhatsApp voice note from Telegram user 70023: BLOCKED" in caplog.text
    assert "5434567890" not in caplog.text


async def test_the_user_is_told_and_it_is_recorded_when_wit_fails_after_groq(
    mock_whatsapp_client, mock_whatsapp_message, whatsapp_voice_external_mocks, voice_providers, link_whatsapp, caplog
):
    await _a_tester_who_chose_groq(link_whatsapp, "5534567890", "70024")
    mock_whatsapp_message.from_user.wa_id = "5534567890"
    wit, groq = voice_providers
    groq.failure, wit.failure = "a rate limit", "a server error"
    # The real transcription, down to the providers' edge.
    whatsapp_voice_external_mocks["transcribe"].side_effect = transcribe_audio
    caplog.set_level(logging.INFO)

    await handle_voice_message(mock_whatsapp_client, mock_whatsapp_message)

    mock_whatsapp_client.send_message.assert_called_once_with(
        to="5534567890", text="Transcription service is temporarily unavailable. Please try again later."
    )
    assert "Refused a WhatsApp voice note from Telegram user 70024: NO_PROVIDER" in caplog.text
