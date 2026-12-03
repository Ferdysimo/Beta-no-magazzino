import asyncio
import logging

from app.services.email_notifications import process_next_email_notification


logger = logging.getLogger(__name__)

IDLE_SECONDS = 15
ERROR_SECONDS = 30
MAX_BATCH_SIZE = 25


async def email_notification_scheduler() -> None:
    """Deliver queued operational emails without blocking API requests."""
    while True:
        try:
            processed = 0
            while processed < MAX_BATCH_SIZE:
                if not await process_next_email_notification():
                    break
                processed += 1
            await asyncio.sleep(0 if processed == MAX_BATCH_SIZE else IDLE_SECONDS)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.error(
                "[EMAIL_OUTBOX] scheduler failure; retry in %ss: %s",
                ERROR_SECONDS,
                exc,
                exc_info=True,
            )
            await asyncio.sleep(ERROR_SECONDS)
