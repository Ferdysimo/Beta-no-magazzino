import asyncio
import logging
from datetime import date, datetime, time, timedelta, timezone

from app.core.database import db
from app.core.time import ROME_TZ
from app.services.pasta_annotation_counts import (
    _restaurant_ids,
    first_order_day,
    missing_count_days,
    prepare_day_counts,
)


logger = logging.getLogger(__name__)

PREPARE_AT_ROME = time(hour=3, minute=30)
STARTUP_DELAY_SECONDS = 30
RETRY_SECONDS = 300
# One year on screen plus the year before it, used by the comparison.
MAX_HISTORY_DAYS = 732
# The latest closed days are prepared again in case an order arrived late.
REFRESH_DAYS = 3
# The old history is prepared slowly: the Cassa has priority.
PAUSE_BETWEEN_DAYS_SECONDS = 1


async def prepare_pasta_annotation_numbers(today: date) -> dict:
    first_day = await first_order_day(db, await _restaurant_ids(db))
    yesterday = today - timedelta(days=1)
    if first_day is None or first_day > yesterday:
        return {"prepared_days": 0}
    start = max(first_day, today - timedelta(days=MAX_HISTORY_DAYS))
    days = set(await missing_count_days(db, start, yesterday))
    days.update(
        day
        for day in (today - timedelta(days=n) for n in range(1, REFRESH_DAYS + 1))
        if day >= start
    )
    for index, day in enumerate(sorted(days, reverse=True)):
        if index:
            await asyncio.sleep(PAUSE_BETWEEN_DAYS_SECONDS)
        await prepare_day_counts(db, day)
    return {"prepared_days": len(days)}


def seconds_until_next_run(now_rome: datetime) -> float:
    target = datetime.combine(now_rome.date(), PREPARE_AT_ROME, tzinfo=ROME_TZ)
    if now_rome >= target:
        target = datetime.combine(
            now_rome.date() + timedelta(days=1),
            PREPARE_AT_ROME,
            tzinfo=ROME_TZ,
        )
    return (
        target.astimezone(timezone.utc) - now_rome.astimezone(timezone.utc)
    ).total_seconds()


async def pasta_annotation_numbers_scheduler() -> None:
    """Prepare closed days every night and catch up after a restart."""
    await asyncio.sleep(STARTUP_DELAY_SECONDS)
    while True:
        try:
            result = await prepare_pasta_annotation_numbers(
                datetime.now(ROME_TZ).date()
            )
            logger.info("[PASTA_NUMBERS] %s", result)
        except Exception as exc:
            logger.error(
                "[PASTA_NUMBERS] failed; retry in %s seconds: %s",
                RETRY_SECONDS,
                exc,
                exc_info=True,
            )
            await asyncio.sleep(RETRY_SECONDS)
            continue
        await asyncio.sleep(max(1, seconds_until_next_run(datetime.now(ROME_TZ))))
