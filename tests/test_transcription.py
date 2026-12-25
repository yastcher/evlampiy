import asyncio
import time
from collections.abc import Awaitable, Callable
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydub.exceptions import CouldntEncodeError

from evlampiy import const
from evlampiy.transcription.service import CHUNK_LENGTH_MS, transcribe_audio
from evlampiy.wit_tracking import get_wit_usage_this_month

BLOCK_SECONDS = 0.2
TICK_SECONDS = 0.01


class TestTranscribeAudio:
    """Test transcription service."""

    async def test_transcribes_short_audio(self, mock_audio_segment_factory):
        """Audio shorter than chunk length is transcribed in one call."""
        seg = mock_audio_segment_factory(5000)

        mock_wit = MagicMock()
        mock_wit.speech = MagicMock(return_value={"text": "Hello world"})

        with (
            patch("evlampiy.transcription.service.AudioSegment.from_file", return_value=seg),
            patch("evlampiy.transcription.service.voice_translators", {"en": mock_wit}),
        ):
            text, duration = await transcribe_audio(b"audio_data", "ogg", "en")

            assert text == "Hello world"
            assert duration == 5
            mock_wit.speech.assert_called_once()

    async def test_transcribes_long_audio_in_chunks(self, mock_audio_segment_factory):
        """Audio longer than chunk length is split and transcribed."""
        # Audio of 40 seconds = 2 chunks
        audio_length = CHUNK_LENGTH_MS * 2 + 1000
        seg = mock_audio_segment_factory(audio_length)

        mock_wit = MagicMock()
        mock_wit.speech = MagicMock(
            side_effect=[
                {"text": "Part one. "},
                {"text": "Part two. "},
                {"text": "Part three."},
            ]
        )

        with (
            patch("evlampiy.transcription.service.AudioSegment.from_file", return_value=seg),
            patch("evlampiy.transcription.service.voice_translators", {"en": mock_wit}),
        ):
            text, duration = await transcribe_audio(b"audio_data", "ogg", "en")

            assert text == "Part one. Part two. Part three."
            assert duration == 40
            assert mock_wit.speech.call_count == 3

    async def test_handles_missing_text_in_response(self, mock_audio_segment_factory):
        """Response without 'text' key returns empty string."""
        seg = mock_audio_segment_factory(5000)

        mock_wit = MagicMock()
        mock_wit.speech = MagicMock(return_value={})  # No 'text' key

        with (
            patch("evlampiy.transcription.service.AudioSegment.from_file", return_value=seg),
            patch("evlampiy.transcription.service.voice_translators", {"en": mock_wit}),
        ):
            text, _duration = await transcribe_audio(b"audio_data", "ogg", "en")

            assert text == ""

    async def test_a_piece_that_never_reached_wit_gives_its_request_back_whatever_stopped_it(
        self, mock_audio_segment_factory
    ):
        """The second of three pieces fails to encode: Wit got one request, and two go back to the month."""
        seg = mock_audio_segment_factory(CHUNK_LENGTH_MS * 2 + 1000)
        seg.export.side_effect = [None, CouldntEncodeError("no mp3 encoder")]

        mock_wit = MagicMock()
        mock_wit.speech = MagicMock(return_value={"text": "Part one. "})

        with (
            patch("evlampiy.transcription.service.AudioSegment.from_file", return_value=seg),
            patch("evlampiy.transcription.service.voice_translators", {"en": mock_wit}),
            pytest.raises(CouldntEncodeError),
        ):
            await transcribe_audio(b"audio_data", "ogg", "en")

        assert mock_wit.speech.call_count == 1
        assert await get_wit_usage_this_month("en") == 1

    async def test_uses_correct_language_translator(self, mock_audio_segment_factory):
        """Correct language translator is used."""
        seg = mock_audio_segment_factory(5000)

        mock_wit_ru = MagicMock()
        mock_wit_ru.speech = MagicMock(return_value={"text": "Привет мир"})

        mock_wit_en = MagicMock()
        mock_wit_en.speech = MagicMock(return_value={"text": "Hello world"})

        with (
            patch("evlampiy.transcription.service.AudioSegment.from_file", return_value=seg),
            patch(
                "evlampiy.transcription.service.voice_translators",
                {"ru": mock_wit_ru, "en": mock_wit_en},
            ),
        ):
            text, _duration = await transcribe_audio(b"audio_data", "ogg", "ru")

            assert text == "Привет мир"
            mock_wit_ru.speech.assert_called_once()
            mock_wit_en.speech.assert_not_called()

    async def test_exports_to_mp3_format(self, mock_audio_segment_factory):
        """Audio chunks are exported as MP3."""
        seg = mock_audio_segment_factory(5000)

        mock_wit = MagicMock()
        mock_wit.speech = MagicMock(return_value={"text": "Test"})

        with (
            patch("evlampiy.transcription.service.AudioSegment.from_file", return_value=seg),
            patch("evlampiy.transcription.service.voice_translators", {"en": mock_wit}),
        ):
            await transcribe_audio(b"audio_data", "ogg", "en")

            seg.export.assert_called_once()
            call_kwargs = seg.export.call_args
            assert call_kwargs[1]["format"] == "mp3"

    async def test_groq_transcription(self, mock_audio_segment_factory):
        """Groq path: raw audio bytes sent to Groq API with format hint."""
        seg = mock_audio_segment_factory(10000)

        mock_groq = AsyncMock(return_value="Groq result")

        with (
            patch("evlampiy.transcription.service.AudioSegment.from_file", return_value=seg),
            patch("evlampiy.transcription.service.transcribe_with_groq", mock_groq),
        ):
            text, duration = await transcribe_audio(b"audio_data", "ogg", "en", provider=const.PROVIDER_GROQ)

            assert text == "Groq result"
            assert duration == 10
            mock_groq.assert_called_once_with(b"audio_data", "ogg")

    async def test_returns_duration_in_seconds(self, mock_audio_segment_factory):
        """Duration is returned in seconds."""
        seg = mock_audio_segment_factory(15500)  # 15.5s -> 15s

        mock_wit = MagicMock()
        mock_wit.speech = MagicMock(return_value={"text": "Test"})

        with (
            patch("evlampiy.transcription.service.AudioSegment.from_file", return_value=seg),
            patch("evlampiy.transcription.service.voice_translators", {"en": mock_wit}),
        ):
            _, duration = await transcribe_audio(b"audio_data", "ogg", "en")

            assert duration == 15


class TestTranscribeAudioConcurrency:
    """Transcription must not block the shared event loop.

    ffmpeg's decode (`_decode`, `get_audio_duration_seconds`), a piece's export (`_to_mp3`) and Wit's
    synchronous HTTP (`_ask_wit`) block. They share the event loop with Telegram polling and the WhatsApp
    FastAPI webhook, so each runs in a worker thread. Each test slows one of them down: a ticker on the loop
    keeps ticking only while the slow step runs in a thread.
    """

    async def test_decoding_a_note_for_wit_leaves_the_loop_free(self, mock_audio_segment_factory):
        mock_wit = MagicMock(speech=MagicMock(return_value={"text": "hello"}))
        with (
            patch("evlampiy.transcription.service._decode", _slow(mock_audio_segment_factory(5000))),
            patch("evlampiy.transcription.service.voice_translators", {"en": mock_wit}),
        ):
            result, ticks = await _ticks_while(transcribe_audio(b"audio", "ogg", "en"))

        assert result == ("hello", 5)
        assert ticks >= 5

    async def test_exporting_a_piece_for_wit_leaves_the_loop_free(self, mock_audio_segment_factory):
        seg = mock_audio_segment_factory(5000)
        seg.export.side_effect = _slow(None)
        mock_wit = MagicMock(speech=MagicMock(return_value={"text": "hello"}))
        with (
            patch("evlampiy.transcription.service.AudioSegment.from_file", return_value=seg),
            patch("evlampiy.transcription.service.voice_translators", {"en": mock_wit}),
        ):
            result, ticks = await _ticks_while(transcribe_audio(b"audio", "ogg", "en"))

        assert result == ("hello", 5)
        assert ticks >= 5

    async def test_a_request_to_wit_leaves_the_loop_free(self, mock_audio_segment_factory):
        seg = mock_audio_segment_factory(5000)
        with (
            patch("evlampiy.transcription.service.AudioSegment.from_file", return_value=seg),
            patch("evlampiy.transcription.service._ask_wit", _slow("hello")),
        ):
            result, ticks = await _ticks_while(transcribe_audio(b"audio", "ogg", "en"))

        assert result == ("hello", 5)
        assert ticks >= 5

    async def test_measuring_a_note_for_groq_leaves_the_loop_free(self):
        with (
            patch("evlampiy.transcription.service.get_audio_duration_seconds", _slow(5)),
            patch("evlampiy.transcription.service.transcribe_with_groq", AsyncMock(return_value="hello")),
        ):
            result, ticks = await _ticks_while(transcribe_audio(b"audio", "ogg", "en", provider=const.PROVIDER_GROQ))

        assert result == ("hello", 5)
        assert ticks >= 5


def _slow[T](result: T) -> Callable[..., T]:
    def blocking(*_args: object, **_kwargs: object) -> T:
        time.sleep(BLOCK_SECONDS)
        return result

    return blocking


async def _ticks_while[T](work: Awaitable[T]) -> tuple[T, int]:
    """Await `work` beside a ticker on the event loop; return its result and how often the ticker ran."""
    ticks = 0

    async def ticker() -> None:
        nonlocal ticks
        while True:
            ticks += 1
            await asyncio.sleep(TICK_SECONDS)

    ticker_task = asyncio.create_task(ticker())
    try:
        await asyncio.sleep(0)  # let the ticker reach its first await
        result = await work
    finally:
        ticker_task.cancel()
    return result, ticks
