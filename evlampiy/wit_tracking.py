"""Wit.ai monthly usage: the requests sent to each language's app, against the month's limit."""

import pymongo.errors
from beanie.odm.operators.update.general import Inc

from evlampiy.config import settings
from evlampiy.credits import current_month_key
from evlampiy.dto import WitUsageStats
from evlampiy.types import Language, MonthKey


async def increment_wit_usage(count: int = 1, language: Language = "ru") -> int:
    month_key = current_month_key()
    await WitUsageStats.find_one(
        WitUsageStats.month_key == month_key,
        WitUsageStats.language == language,
    ).upsert(
        Inc({WitUsageStats.request_count: count}),
        on_insert=WitUsageStats(month_key=month_key, language=language, request_count=count),
    )
    record = await WitUsageStats.find_one(
        WitUsageStats.month_key == month_key,
        WitUsageStats.language == language,
    )
    return record.request_count if record else count


async def reserve_wit_requests(count: int, language: Language) -> MonthKey | None:
    """Take `count` of this month's Wit requests in `language`: all of them, or none when they exceed the limit.

    Returns the month they came off, which `release_wit_requests` gives them back to, or None when none were taken.
    """
    room = settings.wit_free_monthly_limit - count
    if room < 0:
        return None
    month_key = current_month_key()
    with_room = WitUsageStats.find_one(
        WitUsageStats.month_key == month_key,
        WitUsageStats.language == language,
        WitUsageStats.request_count <= room,
    )
    try:
        await with_room.upsert(
            Inc({WitUsageStats.request_count: count}),
            on_insert=WitUsageStats(month_key=month_key, language=language, request_count=count),
        )
    except pymongo.errors.DuplicateKeyError:
        # The month's record is there: short of room, or written meanwhile by another reservation.
        result = await with_room.update(Inc({WitUsageStats.request_count: count}))
        return month_key if result.modified_count == 1 else None
    return month_key


async def release_wit_requests(count: int, language: Language, month_key: MonthKey) -> None:
    """Give `count` reserved requests that never reached Wit back to the month they came off."""
    await WitUsageStats.find_one(
        WitUsageStats.month_key == month_key,
        WitUsageStats.language == language,
    ).update(Inc({WitUsageStats.request_count: -count}))


async def get_wit_usage_this_month(language: Language) -> int:
    month_key = current_month_key()
    record = await WitUsageStats.find_one(
        WitUsageStats.month_key == month_key,
        WitUsageStats.language == language,
    )
    if not record:
        return 0
    return record.request_count


async def get_all_wit_usage_this_month() -> dict[str, int]:
    """Return per-language request counts for the current month."""
    month_key = current_month_key()
    records = await WitUsageStats.find(WitUsageStats.month_key == month_key).to_list()
    return {r.language: r.request_count for r in records if r.language}


async def is_wit_available(language: Language) -> bool:
    usage = await get_wit_usage_this_month(language)
    return usage < settings.wit_free_monthly_limit
