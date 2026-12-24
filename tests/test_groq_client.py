"""Integration tests for Groq Whisper client."""

from unittest.mock import MagicMock, patch

import httpx
import pytest

from evlampiy.transcription.groq_client import GroqUnavailableError, transcribe_with_groq


class TestGroqClient:
    async def test_transcribes_audio_successfully(self):
        """Successful transcription returns text."""
        mock_response = MagicMock()
        mock_response.text = "Hello world"
        mock_response.raise_for_status = MagicMock()

        with (
            patch("evlampiy.transcription.groq_client.settings") as mock_settings,
            patch("evlampiy.transcription.groq_client.httpx.AsyncClient") as mock_client_class,
        ):
            mock_settings.groq_api_key = "test-key"
            mock_settings.groq_model = "whisper-large-v3-turbo"
            mock_client_class.return_value.__aenter__.return_value.post.return_value = mock_response

            result = await transcribe_with_groq(b"audio")

            assert result == "Hello world"

    async def test_api_error_raises_with_the_status(self):
        """An HTTP error is a failure the caller can hand to Wit, not an empty transcription."""
        mock_request = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 401
        mock_response.text = "Unauthorized"

        with (
            patch("evlampiy.transcription.groq_client.settings") as mock_settings,
            patch("evlampiy.transcription.groq_client.httpx.AsyncClient") as mock_client_class,
        ):
            mock_settings.groq_api_key = "test-key"
            mock_settings.groq_model = "whisper-large-v3-turbo"
            mock_client_class.return_value.__aenter__.return_value.post.side_effect = httpx.HTTPStatusError(
                "Error", request=mock_request, response=mock_response
            )

            with pytest.raises(GroqUnavailableError, match="HTTP 401: Unauthorized"):
                await transcribe_with_groq(b"audio")

    async def test_request_error_raises(self):
        """A network error is a failure, not an empty transcription."""
        with (
            patch("evlampiy.transcription.groq_client.settings") as mock_settings,
            patch("evlampiy.transcription.groq_client.httpx.AsyncClient") as mock_client_class,
        ):
            mock_settings.groq_api_key = "test-key"
            mock_settings.groq_model = "whisper-large-v3-turbo"
            mock_client_class.return_value.__aenter__.return_value.post.side_effect = httpx.RequestError(
                "Connection failed", request=MagicMock()
            )

            with pytest.raises(GroqUnavailableError, match="RequestError: Connection failed"):
                await transcribe_with_groq(b"audio")

    async def test_missing_key_raises(self):
        """Without GROQ_API_KEY there is no Groq to ask."""
        with patch("evlampiy.transcription.groq_client.settings") as mock_settings:
            mock_settings.groq_api_key = ""

            with pytest.raises(GroqUnavailableError, match="GROQ_API_KEY not configured"):
                await transcribe_with_groq(b"audio")

    async def test_transcription_goes_through_proxy_when_set(self):
        """With LLM_API_BASE set, the transcription request is routed through the proxy."""
        mock_response = MagicMock()
        mock_response.text = "ok"
        mock_response.raise_for_status = MagicMock()

        with (
            patch("evlampiy.transcription.groq_client.settings") as mock_settings,
            patch("evlampiy.llm_proxy.settings.llm_api_base", "https://proxy.example"),
            patch("evlampiy.transcription.groq_client.httpx.AsyncClient") as mock_client_class,
        ):
            mock_settings.groq_api_key = "test-key"
            mock_settings.groq_model = "whisper-large-v3-turbo"
            mock_post = mock_client_class.return_value.__aenter__.return_value.post
            mock_post.return_value = mock_response

            await transcribe_with_groq(b"audio")

            posted_url = mock_post.call_args.args[0]
            assert posted_url == "https://proxy.example/groq/openai/v1/audio/transcriptions"

    async def test_transcription_uses_direct_url_without_proxy(self):
        """With LLM_API_BASE empty, the transcription request goes straight to Groq."""
        mock_response = MagicMock()
        mock_response.text = "ok"
        mock_response.raise_for_status = MagicMock()

        with (
            patch("evlampiy.transcription.groq_client.settings") as mock_settings,
            patch("evlampiy.llm_proxy.settings.llm_api_base", ""),
            patch("evlampiy.transcription.groq_client.httpx.AsyncClient") as mock_client_class,
        ):
            mock_settings.groq_api_key = "test-key"
            mock_settings.groq_model = "whisper-large-v3-turbo"
            mock_post = mock_client_class.return_value.__aenter__.return_value.post
            mock_post.return_value = mock_response

            await transcribe_with_groq(b"audio")

            posted_url = mock_post.call_args.args[0]
            assert posted_url == "https://api.groq.com/openai/v1/audio/transcriptions"

    async def test_passes_audio_format_in_filename(self):
        """Audio format is used in the filename hint."""
        mock_response = MagicMock()
        mock_response.text = "result"
        mock_response.raise_for_status = MagicMock()

        with (
            patch("evlampiy.transcription.groq_client.settings") as mock_settings,
            patch("evlampiy.transcription.groq_client.httpx.AsyncClient") as mock_client_class,
        ):
            mock_settings.groq_api_key = "test-key"
            mock_settings.groq_model = "whisper-large-v3-turbo"
            mock_post = mock_client_class.return_value.__aenter__.return_value.post
            mock_post.return_value = mock_response

            await transcribe_with_groq(b"audio", audio_format="mp4")

            call_kwargs = mock_post.call_args
            files = call_kwargs.kwargs["files"]
            filename = files["file"][0]
            assert filename == "audio.mp4"
