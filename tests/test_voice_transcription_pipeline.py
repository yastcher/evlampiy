"""TROPHY-style pipeline tests for Wit.ai usage tracking and monthly rollover."""

import asyncio
import typing
from unittest.mock import patch

from evlampiy.config import settings
from evlampiy.credits import current_month_key
from evlampiy.dto import WitUsageStats
from evlampiy.wit_tracking import (
    get_all_wit_usage_this_month,
    get_wit_usage_this_month,
    increment_wit_usage,
    is_wit_available,
    release_wit_requests,
    reserve_wit_requests,
)


class TestWitUsagePipeline:
    """Pipeline integration tests: real DB, no external mocks needed."""

    async def test_usage_accumulates_across_requests(self):
        """Wit usage count accumulates correctly across multiple transcription requests."""
        # 1. Start of month: no usage recorded
        assert await get_wit_usage_this_month("ru") == 0

        # 2. Short audio: 1 chunk → 1 Wit.ai request
        await increment_wit_usage(1, "ru")
        assert await get_wit_usage_this_month("ru") == 1

        # 3. Long audio: 3 chunks → 3 requests, total = 4
        await increment_wit_usage(3, "ru")
        assert await get_wit_usage_this_month("ru") == 4

        # 4. Another short audio: 1 request, total = 5
        await increment_wit_usage(1, "ru")
        assert await get_wit_usage_this_month("ru") == 5

    async def test_languages_tracked_independently(self):
        """Requests in different languages do not affect each other's counters."""
        await increment_wit_usage(5, "ru")
        await increment_wit_usage(2, "en")

        assert await get_wit_usage_this_month("ru") == 5
        assert await get_wit_usage_this_month("en") == 2
        assert await get_wit_usage_this_month("es") == 0

    async def test_get_all_wit_usage_returns_per_language(self):
        """get_all_wit_usage_this_month returns a dict with per-language counts."""
        await increment_wit_usage(10, "ru")
        await increment_wit_usage(3, "en")

        all_usage = await get_all_wit_usage_this_month()
        assert all_usage["ru"] == 10
        assert all_usage["en"] == 3
        assert "es" not in all_usage  # not tracked yet

    async def test_monthly_rollover_resets_usage(self):
        """Usage resets to zero at the start of each new month."""
        # 1. Record usage in the current month
        await increment_wit_usage(10, "ru")
        assert await get_wit_usage_this_month("ru") == 10

        # 2. In a future month: usage is zero (new month key, no record yet)
        with patch("evlampiy.wit_tracking.current_month_key", return_value="2099-12"):
            assert await get_wit_usage_this_month("ru") == 0

            # 3. New month accumulates independently from current month
            await increment_wit_usage(5, "ru")
            assert await get_wit_usage_this_month("ru") == 5

        # 4. Back to current month: original usage is preserved
        assert await get_wit_usage_this_month("ru") == 10

    async def test_is_wit_available_reflects_db_usage(self):
        """Wit.ai availability check correctly reflects accumulated usage against the limit."""
        with patch.object(settings, "wit_free_monthly_limit", 3):
            # 1. Initially below limit: available
            assert await is_wit_available("ru") is True

            # 2. Partially used: still available
            await increment_wit_usage(2, "ru")
            assert await is_wit_available("ru") is True  # 2 < 3

            # 3. Reached limit: unavailable
            await increment_wit_usage(1, "ru")
            assert await is_wit_available("ru") is False  # 3 >= 3

    async def test_is_wit_available_per_language_independent(self):
        """Exhausting one language does not affect availability of another."""
        with patch.object(settings, "wit_free_monthly_limit", 3):
            await increment_wit_usage(3, "ru")
            assert await is_wit_available("ru") is False
            assert await is_wit_available("en") is True

    async def test_increment_returns_running_total(self):
        """increment_wit_usage returns the updated running total each time."""
        # 1. First call creates a new record
        total = await increment_wit_usage(2, "ru")
        assert total == 2

        # 2. Subsequent calls add to existing record
        total = await increment_wit_usage(3, "ru")
        assert total == 5

        # 3. Single-unit increment (default language)
        total = await increment_wit_usage()
        assert total == 6


class TestWitReservation:
    """A voice note's requests come off the month's limit all at once, or not at all."""

    async def test_requests_that_fill_the_limit_exactly_are_taken(self):
        with patch.object(settings, "wit_free_monthly_limit", 5):
            await reserve_wit_requests(3, "ru")

            assert await reserve_wit_requests(2, "ru") == current_month_key()
            assert await get_wit_usage_this_month("ru") == 5

    async def test_requests_one_short_of_the_limit_are_taken(self):
        with patch.object(settings, "wit_free_monthly_limit", 5):
            await reserve_wit_requests(3, "ru")

            assert await reserve_wit_requests(1, "ru") == current_month_key()
            assert await get_wit_usage_this_month("ru") == 4

    async def test_requests_one_past_the_limit_take_nothing(self):
        with patch.object(settings, "wit_free_monthly_limit", 5):
            await reserve_wit_requests(4, "ru")

            assert await reserve_wit_requests(2, "ru") is None
            assert await get_wit_usage_this_month("ru") == 4

    async def test_a_voice_note_longer_than_the_whole_limit_takes_nothing(self):
        with patch.object(settings, "wit_free_monthly_limit", 5):
            assert await reserve_wit_requests(6, "ru") is None
            assert await get_wit_usage_this_month("ru") == 0

    async def test_of_two_notes_that_do_not_fit_together_the_month_takes_one(self):
        with patch.object(settings, "wit_free_monthly_limit", 5):
            taken = await asyncio.gather(reserve_wit_requests(3, "ru"), reserve_wit_requests(3, "ru"))

            assert set(taken) == {current_month_key(), None}
            assert await get_wit_usage_this_month("ru") == 3

    async def test_a_note_that_loses_the_race_to_open_the_month_still_gets_its_requests(self):
        """Another reservation writes the month's record between this one's update and its insert."""
        insert_one = WitUsageStats.insert_one

        async def another_reservation_inserts_first(
            document: WitUsageStats, **kwargs: typing.Any
        ) -> WitUsageStats | None:
            competitor = {"month_key": current_month_key(), "language": "ru", "request_count": 2}
            await WitUsageStats.get_pymongo_collection().insert_one(competitor)
            return await insert_one(document, **kwargs)

        with patch.object(WitUsageStats, "insert_one", another_reservation_inserts_first):
            assert await reserve_wit_requests(3, "ru") == current_month_key()

        assert await get_wit_usage_this_month("ru") == 5

    async def test_requests_that_never_reached_wit_go_back(self):
        await reserve_wit_requests(3, "ru")

        await release_wit_requests(2, "ru", current_month_key())

        assert await get_wit_usage_this_month("ru") == 1

    async def test_requests_go_back_to_the_month_they_came_off(self):
        """A voice note reserved before midnight on the month's last day gives back to that month."""
        with patch("evlampiy.wit_tracking.current_month_key", return_value="2026-01"):
            assert await reserve_wit_requests(3, "ru") == "2026-01"
        with patch("evlampiy.wit_tracking.current_month_key", return_value="2026-02"):
            await reserve_wit_requests(1, "ru")
            await release_wit_requests(2, "ru", "2026-01")

        records = {stats.month_key: stats.request_count for stats in await WitUsageStats.find_all().to_list()}
        assert records == {"2026-01": 1, "2026-02": 1}

    async def test_giving_back_in_a_month_without_a_record_creates_none(self):
        await release_wit_requests(2, "ru", "2026-01")

        assert await WitUsageStats.find_all().to_list() == []
