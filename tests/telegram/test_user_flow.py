from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiogram.enums import ChatMemberStatus

from evlampiy import const
from evlampiy.account_linking import confirm_link, generate_link_code
from evlampiy.config import ENGLISH, GERMAN, RUSSIAN, SPANISH
from evlampiy.credits import add_credits, current_month_key, deduct_credits
from evlampiy.dto import MonthlyStats, UserSettings
from evlampiy.mongo import (
    add_user_role,
    get_auto_categorize,
    get_auto_cleanup,
    get_chat_language,
    get_github_settings,
    get_gpt_command,
    get_preferred_provider,
    get_save_to_obsidian,
    set_auto_categorize,
    set_auto_cleanup,
    set_chat_language,
    set_github_settings,
    set_gpt_command,
    set_preferred_provider,
    set_save_to_obsidian,
)
from evlampiy.services.admin_service import block_user
from evlampiy.telegram.handlers.account import account_hub
from evlampiy.telegram.handlers.common import (
    WAITING_FOR_COMMAND,
    enter_your_command,
    handle_command_input,
    hub_callback_router,
    start,
)
from evlampiy.telegram.handlers.obsidian import (
    categorize_all,
    connect_github,
    disconnect_github,
    obsidian_hub,
    toggle_categorize,
    toggle_obsidian,
)
from evlampiy.telegram.handlers.settings import (
    choose_language,
    lang_buttons,
    provider_buttons,
    settings_hub,
    toggle_cleanup,
)
from evlampiy.telegram.handlers.voice import from_voice_to_text


class TestStartCommand:
    """Test /start command in different contexts."""

    async def test_private_chat_new_user(self, mock_private_update, mock_context):
        """New user sends /start in private chat."""
        chat_id = "u_12345"
        await set_chat_language(chat_id, "en")
        await set_gpt_command(chat_id, "евлампий")

        await start(mock_private_update, mock_context)

        mock_private_update.answer.assert_called_once()
        reply_text = mock_private_update.answer.call_args[0][0]
        assert "voice" in reply_text.lower()
        assert "en" in reply_text

    async def test_group_chat_admin_allowed(self, mock_group_update, mock_context):
        """Admin sends /start in group chat."""
        chat_id = "g_-100123456"
        await set_chat_language(chat_id, "ru")
        await set_gpt_command(chat_id, "евлампий")

        mock_context.get_chat_member.return_value = MagicMock(status=ChatMemberStatus.ADMINISTRATOR)

        await start(mock_group_update, mock_context)

        mock_group_update.answer.assert_called_once()

    async def test_group_chat_owner_allowed(self, mock_group_update, mock_context):
        """Owner sends /start in group chat."""
        chat_id = "g_-100123456"
        await set_chat_language(chat_id, "ru")
        await set_gpt_command(chat_id, "евлампий")

        mock_context.get_chat_member.return_value = MagicMock(status=ChatMemberStatus.CREATOR)

        await start(mock_group_update, mock_context)

        mock_group_update.answer.assert_called_once()

    async def test_group_chat_member_blocked(self, mock_group_update, mock_context):
        """Regular member sends /start in group chat - ignored."""
        mock_context.get_chat_member.return_value = MagicMock(status=ChatMemberStatus.MEMBER)

        await start(mock_group_update, mock_context)

        mock_group_update.answer.assert_not_called()


class TestChooseLanguage:
    """Test /choose_your_language command."""

    async def test_shows_language_buttons(self, mock_private_update, mock_context):
        """User requests language selection - shows inline keyboard."""
        await choose_language(mock_private_update, mock_context)

        mock_private_update.answer.assert_called_once()
        call_args = mock_private_update.answer.call_args
        assert "reply_markup" in call_args.kwargs

        keyboard = call_args.kwargs["reply_markup"].inline_keyboard
        assert len(keyboard) == 4

    async def test_a_language_the_bot_does_not_speak_falls_back_to_the_default(self):
        """A stored language outside LANGUAGES is never used: the chat reads the default."""
        await set_chat_language("u_80001", "fr")

        assert await get_chat_language("u_80001") == "ru"

    async def test_an_unknown_language_button_changes_nothing(self, mock_callback_query, mock_context):
        """A button for a language the bot does not speak is answered and stores nothing."""
        mock_callback_query.data = "set_lang_fr"

        await lang_buttons(mock_callback_query, mock_context)

        mock_callback_query.answer.assert_awaited_once()
        # The record itself: reading the language back would hide a stored code the bot does not speak.
        assert await UserSettings.find_one(UserSettings.chat_id == "u_12345") is None

    async def test_group_chat_non_admin_is_told_why(self, mock_group_update, mock_context):
        """Non-admin in group chat - told that only the group's admins change its settings."""
        mock_context.get_chat_member.return_value = MagicMock(status=ChatMemberStatus.MEMBER)

        await choose_language(mock_group_update, mock_context)

        mock_group_update.answer.assert_called_once_with("Настройки группы меняют только её админы.")


class TestLanguageButtons:
    """Test language selection button callbacks."""

    @pytest.mark.parametrize(
        "lang_code,expected_text",
        [
            (RUSSIAN, "Русский"),
            (ENGLISH, "English"),
            (SPANISH, "Español"),
            (GERMAN, "Deutsch"),
        ],
    )
    async def test_language_button_sets_language(
        self,
        mock_private_update,
        mock_context,
        mock_callback_query,
        lang_code,
        expected_text,
    ):
        """User clicks language button - language is saved to DB."""
        chat_id = "u_12345"
        mock_callback_query.data = f"set_lang_{lang_code}"
        mock_callback_query.from_user.id = 12345
        mock_callback_query.message.chat.id = 12345
        mock_private_update.callback_query = mock_callback_query

        await lang_buttons(mock_callback_query, mock_context)

        # Verify language was saved to real DB
        saved_language = await get_chat_language(chat_id)
        assert saved_language == lang_code
        mock_callback_query.answer.assert_called_once()
        mock_callback_query.message.edit_text.assert_called_once()

    async def test_group_chat_language_button(self, mock_group_update, mock_context, mock_callback_query):
        """Admin clicks language button in group chat."""
        chat_id = "g_-100123456"
        mock_callback_query.data = "set_lang_en"
        mock_callback_query.from_user.id = 12345
        mock_callback_query.message.chat.id = -100123456
        mock_callback_query.message.chat.type = "group"
        mock_group_update.callback_query = mock_callback_query
        mock_context.get_chat_member.return_value = MagicMock(status=ChatMemberStatus.ADMINISTRATOR)

        await lang_buttons(mock_callback_query, mock_context)

        # Verify language was saved to real DB
        saved_language = await get_chat_language(chat_id)
        assert saved_language == "en"


class TestVoiceMessageFlow:
    """Test voice message processing flow with real DB operations."""

    async def test_no_voice_or_audio_returns_early(self, mock_private_update, mock_context):
        """Handler returns early when no voice/audio message attached."""
        mock_private_update.voice = None
        mock_private_update.audio = None

        await from_voice_to_text(mock_private_update, mock_context)

        # No errors, no responses
        mock_private_update.answer.assert_not_called()

    async def test_no_effective_user_returns_early(self, mock_private_update, mock_context, mock_telegram_voice):
        """Handler returns early when message.from_user is None (channel forward)."""
        mock_private_update.voice = mock_telegram_voice
        mock_private_update.from_user = None

        await from_voice_to_text(mock_private_update, mock_context)
        mock_private_update.answer.assert_not_called()

    async def test_blocked_user_rejected(self, mock_private_update, mock_context, mock_telegram_voice):
        """Blocked user gets rejected with blocked message."""
        user_id = "12360"
        chat_id = "u_12360"
        mock_private_update.from_user.id = 12360
        mock_private_update.chat.id = 12360

        await set_chat_language(chat_id, "en")
        await add_user_role(user_id, "blocked", "admin")
        mock_private_update.voice = mock_telegram_voice

        with patch("evlampiy.telegram.handlers.voice.send_response", AsyncMock()) as mock_send:
            await from_voice_to_text(mock_private_update, mock_context)

            mock_send.assert_called_once()
            call_kwargs = mock_send.call_args.kwargs
            assert "blocked" in call_kwargs["response"].lower()

    async def test_audio_message_processed(
        self, mock_private_update, mock_context, mock_telegram_audio, voice_external_mocks
    ):
        """Audio messages (not just voice) are processed."""
        user_id = "12361"
        chat_id = "u_12361"
        mock_private_update.from_user.id = 12361
        mock_private_update.chat.id = 12361

        await set_chat_language(chat_id, "en")
        await add_credits(user_id, 100)
        mock_private_update.voice = None
        mock_private_update.audio = mock_telegram_audio
        voice_external_mocks["transcribe"].return_value = ("Audio text", 30, 1)

        await from_voice_to_text(mock_private_update, mock_context)

        call_kwargs = voice_external_mocks["send"].call_args.kwargs
        assert call_kwargs["response"] == "Audio text"

    async def test_service_unavailable_when_no_provider(
        self, mock_private_update, mock_context, mock_telegram_voice, voice_external_mocks
    ):
        """Shows service unavailable when no transcription provider available."""
        chat_id = "u_12350"
        mock_private_update.from_user.id = 12350
        mock_private_update.chat.id = 12350

        await set_chat_language(chat_id, "en")
        mock_private_update.voice = mock_telegram_voice

        with (
            patch("evlampiy.services.voice_access.is_wit_available", AsyncMock(return_value=False)),
            patch("evlampiy.services.voice_access.settings.groq_api_key", ""),
        ):
            await from_voice_to_text(mock_private_update, mock_context)

        call_kwargs = voice_external_mocks["send"].call_args.kwargs
        assert "unavailable" in call_kwargs["response"].lower()

    async def test_insufficient_credits_message(
        self, mock_private_update, mock_context, mock_telegram_voice, voice_external_mocks
    ):
        """Shows insufficient tokens when user has no tokens."""
        user_id = "12351"
        chat_id = "u_12351"
        mock_private_update.from_user.id = 12351
        mock_private_update.chat.id = 12351

        await set_chat_language(chat_id, "en")
        await deduct_credits(user_id, 100)
        mock_private_update.voice = mock_telegram_voice

        with patch("evlampiy.services.voice_access.is_wit_available", AsyncMock(return_value=True)):
            await from_voice_to_text(mock_private_update, mock_context)

        call_kwargs = voice_external_mocks["send"].call_args.kwargs
        assert "token" in call_kwargs["response"].lower()

    async def test_groq_provider_records_usage(
        self, mock_private_update, mock_context, mock_telegram_voice, voice_external_mocks
    ):
        """Groq provider usage is recorded in stats."""
        user_id = "12352"
        chat_id = "u_12352"
        mock_private_update.from_user.id = 12352
        mock_private_update.chat.id = 12352

        await set_chat_language(chat_id, "en")
        await add_credits(user_id, 100)
        mock_private_update.voice = mock_telegram_voice
        voice_external_mocks["transcribe"].return_value = ("Hello", 10, 1)

        with (
            patch("evlampiy.services.voice_access.is_wit_available", AsyncMock(return_value=False)),
            patch("evlampiy.services.voice_access.settings.groq_api_key", "test-key"),
        ):
            await from_voice_to_text(mock_private_update, mock_context)

        month_key = current_month_key()
        stats = await MonthlyStats.find_one(MonthlyStats.month_key == month_key)
        assert stats is not None
        assert stats.groq_audio_seconds >= 10

    async def test_voice_message_with_auto_categorize(
        self, mock_private_update, mock_context, mock_telegram_voice, voice_external_mocks
    ):
        """Voice message triggers auto-categorization when enabled."""
        user_id = "12353"
        chat_id = "u_12353"
        mock_private_update.from_user.id = 12353
        mock_private_update.chat.id = 12353

        await set_chat_language(chat_id, "en")
        await set_gpt_command(chat_id, "евлампий")
        await add_credits(user_id, 100)
        await set_github_settings(chat_id, "owner", "repo", "token")
        await set_auto_categorize(chat_id, True)

        mock_private_update.voice = mock_telegram_voice
        voice_external_mocks["transcribe"].return_value = ("Note content", 5, 1)
        voice_external_mocks["obsidian"].return_value = (True, "note.md")

        await from_voice_to_text(mock_private_update, mock_context)

        voice_external_mocks["categorize"].assert_called_once()

    async def test_voice_message_flow(
        self, mock_private_update, mock_context, mock_telegram_voice, voice_external_mocks
    ):
        """Complete voice message flow: setup user -> transcribe -> response."""
        user_id = "12345"
        chat_id = "u_12345"

        await set_chat_language(chat_id, "en")
        await set_gpt_command(chat_id, "евлампий")
        await add_credits(user_id, 100)

        mock_private_update.voice = mock_telegram_voice

        await from_voice_to_text(mock_private_update, mock_context)

        call_kwargs = voice_external_mocks["send"].call_args.kwargs
        assert call_kwargs["response"] == "Hello world"

    async def test_voice_message_with_command_prefix(
        self, mock_private_update, mock_context, mock_telegram_voice, voice_external_mocks
    ):
        """Voice message starting with command triggers GPT response indicator."""
        user_id = "12346"
        chat_id = "u_12346"
        mock_private_update.from_user.id = 12346
        mock_private_update.chat.id = 12346

        await set_chat_language(chat_id, "ru")
        await set_gpt_command(chat_id, "евлампий")
        await add_credits(user_id, 100)

        mock_private_update.voice = mock_telegram_voice
        voice_external_mocks["transcribe"].return_value = ("евлампий расскажи анекдот", 10, 1)

        await from_voice_to_text(mock_private_update, mock_context)

        call_kwargs = voice_external_mocks["send"].call_args.kwargs
        assert "Command" in call_kwargs["response"]

    async def test_empty_voice_message_ignored(
        self, mock_private_update, mock_context, mock_telegram_voice, voice_external_mocks
    ):
        """Empty voice transcription produces no response."""
        user_id = "12347"
        chat_id = "u_12347"
        mock_private_update.from_user.id = 12347
        mock_private_update.chat.id = 12347

        await set_chat_language(chat_id, "en")
        await add_credits(user_id, 100)

        mock_private_update.voice = mock_telegram_voice
        voice_external_mocks["transcribe"].return_value = ("", 0, 0)

        await from_voice_to_text(mock_private_update, mock_context)

        voice_external_mocks["send"].assert_not_called()


class TestVoiceMessageWithCleanup:
    """Test voice message flow with transcript cleanup."""

    async def test_voice_message_with_cleanup_enabled(
        self, mock_private_update, mock_context, mock_telegram_voice, voice_external_mocks
    ):
        """Voice message triggers cleanup when enabled for paid user."""
        user_id = "12360"
        chat_id = "u_12360"
        mock_private_update.from_user.id = 12360
        mock_private_update.chat.id = 12360

        await set_chat_language(chat_id, "en")
        await set_gpt_command(chat_id, "евлампий")
        await add_credits(user_id, 100)
        await set_auto_cleanup(chat_id, True)

        mock_private_update.voice = mock_telegram_voice
        voice_external_mocks["transcribe"].return_value = (
            "ну вот значит я хотел сказать что проект классный",
            5,
            1,
        )
        voice_external_mocks["cleanup"].side_effect = None
        voice_external_mocks["cleanup"].return_value = "Я хотел сказать, что проект классный."

        await from_voice_to_text(mock_private_update, mock_context)

        voice_external_mocks["cleanup"].assert_called_once()

    async def test_free_user_skips_cleanup_entirely(
        self, mock_private_update, mock_context, mock_telegram_voice, voice_external_mocks
    ):
        """Free user: cleanup is never called, raw text sent as-is."""
        chat_id = "u_12370"
        mock_private_update.from_user.id = 12370
        mock_private_update.chat.id = 12370

        await set_chat_language(chat_id, "en")
        await set_gpt_command(chat_id, "евлампий")
        await set_auto_cleanup(chat_id, True)  # enabled, but should be ignored for FREE
        # No add_credits → FREE tier

        mock_private_update.voice = mock_telegram_voice
        raw_text = "ну короче значит всё хорошо"
        voice_external_mocks["transcribe"].return_value = (raw_text, 5, 1)

        await from_voice_to_text(mock_private_update, mock_context)

        # Cleanup never called for free users
        voice_external_mocks["cleanup"].assert_not_called()
        # Raw text sent back unchanged
        call_kwargs = voice_external_mocks["send"].call_args.kwargs
        assert call_kwargs["response"] == raw_text

    async def test_paid_cleanup_off_cleans_obsidian_but_sends_raw(
        self, mock_private_update, mock_context, mock_telegram_voice, voice_external_mocks
    ):
        """Paid user with cleanup OFF: Obsidian gets cleaned text, reply gets raw text."""
        user_id = "12371"
        chat_id = "u_12371"
        mock_private_update.from_user.id = 12371
        mock_private_update.chat.id = 12371

        await set_chat_language(chat_id, "en")
        await set_gpt_command(chat_id, "евлампий")
        await add_credits(user_id, 100)
        await set_auto_cleanup(chat_id, False)  # cleanup OFF

        mock_private_update.voice = mock_telegram_voice
        raw_text = "ну вот значит проект классный"
        cleaned_text = "Проект классный."
        voice_external_mocks["transcribe"].return_value = (raw_text, 5, 1)
        voice_external_mocks["cleanup"].side_effect = None
        voice_external_mocks["cleanup"].return_value = cleaned_text

        await from_voice_to_text(mock_private_update, mock_context)

        # Cleanup called (for Obsidian) but reply gets raw text
        voice_external_mocks["cleanup"].assert_called_once()
        call_kwargs = voice_external_mocks["send"].call_args.kwargs
        assert call_kwargs["response"] == raw_text

        # Obsidian receives cleaned text
        obsidian_call = voice_external_mocks["obsidian"].call_args
        assert obsidian_call.args[1] == cleaned_text  # text argument

    async def test_overdraft_sends_warning(
        self, mock_private_update, mock_context, mock_telegram_voice, voice_external_mocks
    ):
        """User with barely enough credits: transcription succeeds + overdraft warning."""
        user_id = "12372"
        chat_id = "u_12372"
        mock_private_update.from_user.id = 12372
        mock_private_update.chat.id = 12372

        await set_chat_language(chat_id, "en")
        await set_gpt_command(chat_id, "евлампий")
        # Free credits = 10, no purchased. 60s voice = 3 tokens (ceil(60/20)).
        # Deduct 3 from 10 → no overdraft. Need to exhaust first.
        await deduct_credits(user_id, 9)  # leaves 1 free token

        mock_private_update.voice = mock_telegram_voice
        voice_external_mocks["transcribe"].return_value = ("Hello world", 60, 1)
        # Cost = ceil(60/20) = 3 tokens, but only 1 available → overdraft

        await from_voice_to_text(mock_private_update, mock_context)

        # Transcription still sent
        send_calls = voice_external_mocks["send"].call_args_list
        responses = [c.kwargs.get("response", "") for c in send_calls]
        # Should have the overdraft warning (credits_exhausted_warning)
        assert any("credits" in r.lower() or "exhausted" in r.lower() for r in responses)


class TestToggleCleanup:
    """Test /toggle_cleanup command with real DB."""

    async def test_enables_cleanup(self, mock_private_update, mock_context):
        """Enables text cleanup when currently disabled."""
        chat_id = "u_12345"
        await set_chat_language(chat_id, "en")
        await set_auto_cleanup(chat_id, False)

        await toggle_cleanup(mock_private_update, mock_context)

        assert await get_auto_cleanup(chat_id) is True
        reply_text = mock_private_update.answer.call_args[0][0]
        assert "enabled" in reply_text.lower()

    async def test_disables_cleanup(self, mock_private_update, mock_context):
        """Disables text cleanup when currently enabled."""
        chat_id = "u_12345"
        await set_chat_language(chat_id, "en")
        await set_auto_cleanup(chat_id, True)

        await toggle_cleanup(mock_private_update, mock_context)

        assert await get_auto_cleanup(chat_id) is False
        reply_text = mock_private_update.answer.call_args[0][0]
        assert "disabled" in reply_text.lower()


class TestEnterYourCommand:
    """Test /enter_your_command handler."""

    async def test_prompts_for_command_input(self, mock_private_update, mock_context, mock_state):
        """User is prompted to enter custom command (FSM state set)."""
        await enter_your_command(mock_private_update, mock_context, mock_state)

        mock_private_update.answer.assert_called_once_with("Please enter your command for GPT:")
        mock_state.set_state.assert_called_once_with(WAITING_FOR_COMMAND)

    async def test_non_admin_in_group_is_told_why(self, mock_group_update, mock_context, mock_state):
        """Non-admin in group chat - state is not set, and the member is told why."""
        mock_context.get_chat_member.return_value = MagicMock(status=ChatMemberStatus.MEMBER)

        await enter_your_command(mock_group_update, mock_context, mock_state)

        mock_group_update.answer.assert_called_once_with("Настройки группы меняют только её админы.")
        mock_state.set_state.assert_not_called()


class TestHandleCommandInput:
    """Test command input handler with real DB."""

    async def test_saves_custom_command(self, mock_private_update, mock_context, mock_state):
        """Custom command is saved to real DB and state is cleared."""
        chat_id = "u_12345"
        mock_private_update.text = "my_custom_command"

        await handle_command_input(mock_private_update, mock_context, mock_state)

        saved_command = await get_gpt_command(chat_id)
        assert saved_command == "my_custom_command"
        mock_state.clear.assert_called_once()
        mock_private_update.answer.assert_called_once()
        assert "my_custom_command" in mock_private_update.answer.call_args[0][0]


class TestConnectGithub:
    """Test /connect_github command."""

    async def test_sends_device_code_message(self, mock_private_update, mock_context):
        """User receives device code and verification URL."""
        device_info = {
            "device_code": "abc123",
            "user_code": "ABCD-1234",
            "verification_uri": "https://github.com/login/device",
            "expires_in": 900,
            "interval": 5,
        }

        with (
            patch(
                "evlampiy.telegram.handlers.obsidian.get_github_device_code",
                AsyncMock(return_value=device_info),
            ),
            # The background poll is another test's subject: here it times out at once. Not
            # `asyncio.create_task` — that is the event loop's, and the database driver runs on it.
            patch("evlampiy.telegram.handlers.obsidian.poll_github_for_token", AsyncMock(return_value=None)),
        ):
            await connect_github(mock_private_update, mock_context)

        mock_private_update.answer.assert_called_once()
        reply_text = mock_private_update.answer.call_args[0][0]
        assert "ABCD-1234" in reply_text
        assert "github.com/login/device" in reply_text

    async def test_handles_device_code_error(self, mock_private_update, mock_context):
        """Error response from device code request."""
        await set_chat_language("u_12345", "en")

        with patch(
            "evlampiy.telegram.handlers.obsidian.get_github_device_code",
            AsyncMock(return_value={"error": "unauthorized_client"}),
        ):
            await connect_github(mock_private_update, mock_context)

        reply_text = mock_private_update.answer.call_args[0][0]
        assert "Failed" in reply_text


class TestToggleObsidian:
    """Test /toggle_obsidian command with real DB."""

    async def test_toggles_on(self, mock_private_update, mock_context):
        """Enables Obsidian sync when currently disabled."""
        chat_id = "u_12345"
        await set_chat_language(chat_id, "en")
        # Ensure initially disabled
        await set_save_to_obsidian(chat_id, False)

        await toggle_obsidian(mock_private_update, mock_context)

        # Verify state changed in real DB
        assert await get_save_to_obsidian(chat_id) is True
        reply_text = mock_private_update.answer.call_args[0][0]
        assert "enabled" in reply_text

    async def test_toggles_off(self, mock_private_update, mock_context):
        """Disables Obsidian sync when currently enabled."""
        chat_id = "u_12345"
        await set_chat_language(chat_id, "en")
        # Ensure initially enabled
        await set_save_to_obsidian(chat_id, True)

        await toggle_obsidian(mock_private_update, mock_context)

        # Verify state changed in real DB
        assert await get_save_to_obsidian(chat_id) is False
        reply_text = mock_private_update.answer.call_args[0][0]
        assert "disabled" in reply_text


class TestDisconnectGithub:
    """Test /disconnect_github command with real DB."""

    async def test_clears_settings(self, mock_private_update, mock_context):
        """GitHub settings are cleared in real DB."""
        chat_id = "u_12345"
        await set_chat_language(chat_id, "en")
        # Setup GitHub settings first
        await set_github_settings(chat_id, "testowner", "testrepo", "ghp_test")
        await set_save_to_obsidian(chat_id, True)

        await disconnect_github(mock_private_update, mock_context)

        # Verify settings cleared in real DB
        assert await get_github_settings(chat_id) is None
        assert await get_save_to_obsidian(chat_id) is False
        reply_text = mock_private_update.answer.call_args[0][0]
        assert "disconnected" in reply_text.lower()


class TestToggleCategorize:
    """Test /toggle_categorize command with real DB."""

    async def test_enables_categorization(self, mock_private_update, mock_context):
        """Enables auto-categorization when currently disabled."""
        chat_id = "u_12345"
        await set_chat_language(chat_id, "en")
        await set_auto_categorize(chat_id, False)

        await toggle_categorize(mock_private_update, mock_context)

        # Verify state changed in real DB
        assert await get_auto_categorize(chat_id) is True
        reply_text = mock_private_update.answer.call_args[0][0]
        assert "enabled" in reply_text.lower()

    async def test_disables_categorization(self, mock_private_update, mock_context):
        """Disables auto-categorization when currently enabled."""
        chat_id = "u_12345"
        await set_chat_language(chat_id, "en")
        await set_auto_categorize(chat_id, True)

        await toggle_categorize(mock_private_update, mock_context)

        # Verify state changed in real DB
        assert await get_auto_categorize(chat_id) is False
        reply_text = mock_private_update.answer.call_args[0][0]
        assert "disabled" in reply_text.lower()


class TestCategorizeAll:
    """Test /categorize command with real DB for settings."""

    async def test_categorizes_files(self, mock_private_update, mock_context):
        """Categorizes all files in inbox folder."""
        chat_id = "u_12345"
        await set_chat_language(chat_id, "en")
        await set_github_settings(chat_id, "testowner", "testrepo", "ghp_test")

        with patch("evlampiy.services.notes_service.categorize_all_inbox", AsyncMock(return_value=5)):
            await categorize_all(mock_private_update, mock_context)

        reply_text = mock_private_update.answer.call_args[0][0]
        assert "5" in reply_text

    async def test_a_blocked_user_cannot_sort_the_inbox(self, mock_private_update, mock_context):
        """Sorting asks the LLM about every note: a blocked user is refused before it starts."""
        chat_id = "u_12345"
        await set_chat_language(chat_id, "en")
        await set_github_settings(chat_id, "testowner", "testrepo", "ghp_test")
        await block_user("12345", admin_id="999")

        with patch("evlampiy.services.notes_service.categorize_all_inbox", AsyncMock(return_value=5)) as sort:
            await categorize_all(mock_private_update, mock_context)

        sort.assert_not_called()
        assert mock_private_update.answer.call_args[0][0] == "You are blocked from using this bot."

    async def test_shows_no_files_message(self, mock_private_update, mock_context):
        """Shows message when no files to categorize."""
        chat_id = "u_12345"
        await set_chat_language(chat_id, "en")
        await set_github_settings(chat_id, "testowner", "testrepo", "ghp_test")

        with patch("evlampiy.services.notes_service.categorize_all_inbox", AsyncMock(return_value=0)):
            await categorize_all(mock_private_update, mock_context)

        reply_text = mock_private_update.answer.call_args[0][0]
        assert "no files" in reply_text.lower()

    async def test_requires_github_connection(self, mock_private_update, mock_context):
        """Shows error when GitHub not connected."""
        chat_id = "u_categorize_no_gh"
        mock_private_update.chat.id = 999999
        mock_private_update.from_user.id = 999999
        await set_chat_language(chat_id, "en")
        # No GitHub settings configured

        await categorize_all(mock_private_update, mock_context)

        reply_text = mock_private_update.answer.call_args[0][0]
        assert "GitHub" in reply_text


class TestHubCommands:
    """Test hub commands (/settings, /obsidian, /account)."""

    async def test_settings_hub_shows_keyboard(self, mock_private_update, mock_context):
        """Settings hub shows inline keyboard with 2 buttons."""

        chat_id = "u_12345"
        await set_chat_language(chat_id, "en")

        await settings_hub(mock_private_update, mock_context)

        mock_private_update.answer.assert_called_once()
        call_args = mock_private_update.answer.call_args
        assert "reply_markup" in call_args.kwargs

        keyboard = call_args.kwargs["reply_markup"].inline_keyboard
        # Should have 2 buttons: Language and GPT command
        assert len(keyboard) == 2
        assert "hub_language" in keyboard[0][0].callback_data
        assert "hub_gpt_command" in keyboard[1][0].callback_data

    async def test_settings_hub_refused_for_non_admin_in_group(self, mock_group_update, mock_context):
        """Non-admin in group chat cannot use settings hub, and is told why."""

        mock_context.get_chat_member.return_value = MagicMock(status=ChatMemberStatus.MEMBER)

        await settings_hub(mock_group_update, mock_context)

        mock_group_update.answer.assert_called_once_with("Настройки группы меняют только её админы.")

    async def test_obsidian_hub_without_github(self, mock_private_update, mock_context):
        """Obsidian hub shows only 'Connect GitHub' when not connected."""

        chat_id = "u_obsidian_no_gh"
        mock_private_update.chat.id = 888888
        mock_private_update.from_user.id = 888888
        await set_chat_language(chat_id, "en")
        # No GitHub settings

        await obsidian_hub(mock_private_update, mock_context)

        mock_private_update.answer.assert_called_once()
        call_args = mock_private_update.answer.call_args
        keyboard = call_args.kwargs["reply_markup"].inline_keyboard

        # Only one button: Connect GitHub
        assert len(keyboard) == 1
        assert "hub_connect_github" in keyboard[0][0].callback_data

    async def test_obsidian_hub_with_github(self, mock_private_update, mock_context):
        """Obsidian hub shows all buttons except 'Connect' when GitHub connected."""

        chat_id = "u_12345"
        await set_chat_language(chat_id, "en")
        await set_github_settings(chat_id, "owner", "repo", "token")
        await set_save_to_obsidian(chat_id, True)
        await set_auto_categorize(chat_id, False)

        await obsidian_hub(mock_private_update, mock_context)

        mock_private_update.answer.assert_called_once()
        call_args = mock_private_update.answer.call_args
        keyboard = call_args.kwargs["reply_markup"].inline_keyboard

        # Should have: toggle_sync, toggle_sort, categorize, disconnect
        callback_datas = [row[0].callback_data for row in keyboard]
        assert "hub_toggle_obsidian" in callback_datas
        assert "hub_toggle_categorize" in callback_datas
        assert "hub_categorize" in callback_datas
        assert "hub_disconnect_github" in callback_datas
        assert "hub_connect_github" not in callback_datas

    async def test_account_hub_shows_balance_buttons(self, mock_private_update, mock_context):
        """Account hub shows buy, balance, mystats buttons."""

        chat_id = "u_12345"
        await set_chat_language(chat_id, "en")

        await account_hub(mock_private_update, mock_context)

        mock_private_update.answer.assert_called_once()
        call_args = mock_private_update.answer.call_args
        keyboard = call_args.kwargs["reply_markup"].inline_keyboard

        callback_datas = [row[0].callback_data for row in keyboard]
        assert "hub_buy" in callback_datas
        assert "hub_balance" in callback_datas
        assert "hub_mystats" in callback_datas

    async def test_account_hub_shows_link_whatsapp(self, mock_private_update, mock_context):
        """Account hub shows 'Link WhatsApp' when not linked."""

        chat_id = "u_account_no_wa"
        mock_private_update.chat.id = 777777
        mock_private_update.from_user.id = 777777
        await set_chat_language(chat_id, "en")
        # No WhatsApp linked

        await account_hub(mock_private_update, mock_context)

        call_args = mock_private_update.answer.call_args
        keyboard = call_args.kwargs["reply_markup"].inline_keyboard

        callback_datas = [row[0].callback_data for row in keyboard]
        assert "hub_link_whatsapp" in callback_datas
        assert "hub_unlink_whatsapp" not in callback_datas

    async def test_account_hub_shows_unlink_whatsapp(self, mock_private_update, mock_context):
        """Account hub shows 'Unlink WhatsApp' when linked."""

        user_id = "12345"
        chat_id = "u_12345"
        await set_chat_language(chat_id, "en")

        # Link WhatsApp
        code = await generate_link_code(user_id)
        await confirm_link(code, "+1234567890")

        await account_hub(mock_private_update, mock_context)

        call_args = mock_private_update.answer.call_args
        keyboard = call_args.kwargs["reply_markup"].inline_keyboard

        callback_datas = [row[0].callback_data for row in keyboard]
        assert "hub_unlink_whatsapp" in callback_datas
        assert "hub_link_whatsapp" not in callback_datas

    async def test_account_hub_private_only(self, mock_group_update, mock_context):
        """Account hub only works in private chats, and a group is told so (ADR-004)."""
        await set_chat_language("g_-100123456", "en")

        await account_hub(mock_group_update, mock_context)

        mock_group_update.answer.assert_called_once_with("This command works only in a private chat with the bot.")

    async def test_hub_callback_triggers_language(self, mock_private_update, mock_context, mock_callback_query):
        """Clicking language button in hub opens language selection."""
        mock_callback_query.data = "hub_language"
        mock_callback_query.from_user.id = 12345
        mock_callback_query.message.chat.id = 12345
        mock_private_update.callback_query = mock_callback_query

        await hub_callback_router(mock_callback_query, mock_context)

        mock_callback_query.answer.assert_called_once()
        mock_callback_query.message.edit_text.assert_called_once()
        # Should show language keyboard
        call_args = mock_callback_query.message.edit_text.call_args
        assert "reply_markup" in call_args.kwargs


class TestHubCallbackRouting:
    """Test hub inline button callbacks route to actual handlers."""

    async def test_account_balance_callback(self, mock_private_update, mock_context, mock_callback_query):
        """Clicking Balance button in account hub shows balance."""
        user_id = "12345"
        await add_credits(user_id, 75)

        mock_callback_query.data = "hub_balance"
        mock_callback_query.from_user.id = 12345
        mock_callback_query.message.chat.id = 12345
        mock_private_update.callback_query = mock_callback_query
        mock_context.send_message = AsyncMock()

        await hub_callback_router(mock_callback_query, mock_context)

        mock_callback_query.answer.assert_called_once()
        mock_context.send_message.assert_called_once()
        message_text = mock_context.send_message.call_args[1]["text"]
        assert "75" in message_text

    async def test_account_buy_callback(self, mock_private_update, mock_context, mock_callback_query):
        """Clicking Buy button in account hub shows package keyboard."""
        mock_callback_query.data = "hub_buy"
        mock_callback_query.from_user.id = 12345
        mock_callback_query.message.chat.id = 12345
        mock_callback_query.answer = AsyncMock()
        mock_private_update.callback_query = mock_callback_query
        mock_private_update.message = None

        await hub_callback_router(mock_callback_query, mock_context)

        mock_callback_query.answer.assert_called_once()
        mock_callback_query.answer.assert_called_once()

    async def test_account_mystats_callback(self, mock_private_update, mock_context, mock_callback_query):
        """Clicking MyStats button in account hub shows stats."""
        mock_callback_query.data = "hub_mystats"
        mock_callback_query.from_user.id = 12345
        mock_callback_query.message.chat.id = 12345
        mock_callback_query.answer = AsyncMock()
        mock_private_update.callback_query = mock_callback_query

        await hub_callback_router(mock_callback_query, mock_context)

        mock_callback_query.answer.assert_called_once()
        mock_callback_query.answer.assert_called_once()

    async def test_obsidian_toggle_callback(self, mock_private_update, mock_context, mock_callback_query):
        """Clicking toggle sync in obsidian hub toggles obsidian sync."""
        chat_id = "u_12345"
        await set_save_to_obsidian(chat_id, False)

        mock_callback_query.data = "hub_toggle_obsidian"
        mock_callback_query.from_user.id = 12345
        mock_callback_query.message.chat.id = 12345
        mock_callback_query.answer = AsyncMock()
        mock_private_update.callback_query = mock_callback_query

        await hub_callback_router(mock_callback_query, mock_context)

        assert await get_save_to_obsidian(chat_id) is True

    async def test_unlink_whatsapp_callback(self, mock_private_update, mock_context, mock_callback_query):
        """Clicking unlink WhatsApp in account hub unlinks account."""
        mock_callback_query.data = "hub_unlink_whatsapp"
        mock_callback_query.from_user.id = 12345
        mock_callback_query.message.chat.id = 12345
        mock_callback_query.answer = AsyncMock()
        mock_private_update.callback_query = mock_callback_query

        await hub_callback_router(mock_callback_query, mock_context)

        mock_callback_query.answer.assert_called_once()
        mock_callback_query.answer.assert_called_once()


class TestSettingsHubTierDependentUI:
    """Test settings hub shows different buttons based on user tier."""

    async def test_paid_user_sees_provider_and_cleanup_buttons(self, mock_private_update, mock_context):
        """Paid user sees provider + cleanup buttons in addition to base buttons."""
        user_id = "12345"
        chat_id = "u_12345"
        await set_chat_language(chat_id, "en")

        # Make user PAID by purchasing credits
        await add_credits(user_id, 5)

        with patch("evlampiy.telegram.handlers.settings.settings.groq_api_key", "test-key"):
            await settings_hub(mock_private_update, mock_context)

        call_args = mock_private_update.answer.call_args
        keyboard = call_args.kwargs["reply_markup"].inline_keyboard
        callback_datas = [row[0].callback_data for row in keyboard]

        # Base buttons always present
        assert "hub_language" in callback_datas
        assert "hub_gpt_command" in callback_datas
        # Tier-dependent buttons for paid users
        assert "hub_provider" in callback_datas
        assert "hub_toggle_cleanup" in callback_datas
        # Total: 4 buttons
        assert len(keyboard) == 4

    async def test_free_user_does_not_see_provider_or_cleanup(self, mock_private_update, mock_context):
        """Free user only sees base 2 buttons, no provider or cleanup."""
        chat_id = "u_55555"
        mock_private_update.from_user.id = 55555
        mock_private_update.chat.id = 55555
        await set_chat_language(chat_id, "en")
        # User has no credits added → FREE tier

        with patch("evlampiy.telegram.handlers.settings.settings.groq_api_key", "test-key"):
            await settings_hub(mock_private_update, mock_context)

        call_args = mock_private_update.answer.call_args
        keyboard = call_args.kwargs["reply_markup"].inline_keyboard
        callback_datas = [row[0].callback_data for row in keyboard]

        assert "hub_language" in callback_datas
        assert "hub_gpt_command" in callback_datas
        assert "hub_provider" not in callback_datas
        assert "hub_toggle_cleanup" not in callback_datas
        assert len(keyboard) == 2


class TestProviderSelectionFlow:
    """Test full provider selection: menu → select → persist → verify."""

    async def test_select_groq_provider_persists_to_db(self, mock_private_update, mock_context, mock_callback_query):
        """User selects Groq provider → choice persisted in DB."""

        user_id = 12345
        chat_id = f"{const.CHAT_PREFIX_USER}{user_id}"
        await set_chat_language(chat_id, "en")
        await add_credits(str(user_id), 5)  # PAID tier needed

        # Simulate clicking "Groq" button in provider menu
        mock_callback_query.data = "set_prov_groq"
        mock_callback_query.from_user.id = user_id
        mock_callback_query.message.chat.id = user_id
        mock_private_update.callback_query = mock_callback_query

        await provider_buttons(mock_callback_query, mock_context)

        # Verify provider persisted in DB
        saved = await get_preferred_provider(chat_id)
        assert saved == const.PROVIDER_GROQ

        # Verify confirmation message shown
        mock_callback_query.message.edit_text.assert_called_once()

    async def test_select_auto_provider_sets_none(self, mock_private_update, mock_context, mock_callback_query):
        """Selecting 'Auto' sets provider to None in DB."""

        user_id = 12345
        chat_id = f"{const.CHAT_PREFIX_USER}{user_id}"
        await set_chat_language(chat_id, "en")
        await add_credits(str(user_id), 5)

        # Pre-set to groq so we can verify it changes
        await set_preferred_provider(chat_id, const.PROVIDER_GROQ)
        assert await get_preferred_provider(chat_id) == const.PROVIDER_GROQ

        # Select Auto
        mock_callback_query.data = "set_prov_auto"
        mock_callback_query.from_user.id = user_id
        mock_callback_query.message.chat.id = user_id
        mock_private_update.callback_query = mock_callback_query

        await provider_buttons(mock_callback_query, mock_context)

        # Verify provider reset to None (auto)
        saved = await get_preferred_provider(chat_id)
        assert saved is None

    async def test_provider_selection_in_group_chat(self, mock_group_update, mock_context, mock_callback_query):
        """Provider selection in group uses group chat_id prefix."""

        group_chat_id = -100123456
        chat_id = f"{const.CHAT_PREFIX_GROUP}{group_chat_id}"
        await set_chat_language(chat_id, "en")

        mock_callback_query.data = "set_prov_wit"
        mock_callback_query.from_user.id = 12345
        mock_callback_query.message.chat.id = group_chat_id
        mock_callback_query.message.chat.type = "group"
        mock_group_update.callback_query = mock_callback_query

        mock_context.get_chat_member.return_value = MagicMock(status=ChatMemberStatus.CREATOR)

        await provider_buttons(mock_callback_query, mock_context)

        saved = await get_preferred_provider(chat_id)
        assert saved == const.PROVIDER_WIT
