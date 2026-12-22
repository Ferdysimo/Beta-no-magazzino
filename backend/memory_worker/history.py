import asyncio
import logging
import time
from dataclasses import replace
from typing import Awaitable, Callable, Optional

from .collector import (
    collect_configuration_once,
    collect_documents_once,
    collect_orders_once,
    collect_report_once,
    collect_warehouse_once,
)
from .config import MemorySettings
from .runner import check_runtime_resources
from .snapshots import ROME_TZ, build_daily_snapshots
from .sources import (
    CONFIGURATION_STREAMS,
    DOCUMENT_STREAMS,
    ORDER_STREAMS,
    REPORT_STREAMS,
    WAREHOUSE_STREAMS,
)
from .sources.cycles import first_scan_complete
from .stores import MemoryMongoStore


logger = logging.getLogger("pastasciutta-memory")
HISTORY_BATCH_SIZE = 500
HISTORY_PAUSE_SECONDS = 0.5
PROGRESS_EVERY_SECONDS = 30

# Configurazione per prima: le giornate passate si leggono con i suoi dati.
_DOMAINS = (
    ("configuration", CONFIGURATION_STREAMS, collect_configuration_once),
    ("report", REPORT_STREAMS, collect_report_once),
    ("warehouse", WAREHOUSE_STREAMS, collect_warehouse_once),
    ("documents", DOCUMENT_STREAMS, collect_documents_once),
    ("orders", ORDER_STREAMS, collect_orders_once),
)


async def _history_state(settings: MemorySettings) -> tuple[set[str], dict]:
    """Fonti non ancora lette tutte e watermark di ogni fonte."""
    store = MemoryMongoStore(
        settings.memory_mongo_url,
        settings.memory_db_name,
        timeout_ms=settings.mongo_timeout_ms,
    )
    try:
        epochs = await store.read_memory_documents(
            "memory_epochs",
            {"status": "active"},
            {"_id": 0, "id": 1},
            limit=1,
        )
        rows = (
            await store.read_memory_documents(
                "memory_watermarks",
                {"epoch_id": epochs[0]["id"]},
                {"_id": 0},
            )
            if epochs
            else []
        )
    finally:
        store.close()
    watermarks = {row["source"]: row for row in rows if row.get("source")}
    pending = {
        stream.key
        for _, streams, _ in _DOMAINS
        for stream in streams
        if not first_scan_complete(watermarks.get(stream.key) or {})
    }
    return pending, watermarks


async def load_history(
    settings: MemorySettings,
    *,
    stop_event: Optional[asyncio.Event] = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    pause_seconds: float = HISTORY_PAUSE_SECONDS,
) -> dict:
    """Porta dentro i mesi passati, dal momento zero a oggi.

    Si puo interrompere e rilanciare: ogni fonte riparte da dove era arrivata.
    Si ferma da sola se la sorgente rallenta o manca spazio.
    """
    settings.require_collection_activation()
    batch_size = max(settings.batch_size, HISTORY_BATCH_SIZE)
    fast = replace(settings, batch_size=batch_size)
    started = time.monotonic()
    last_progress = started
    batches = 0
    seen = 0
    inserted = 0
    quarantined = 0
    days = 0

    def stopped() -> bool:
        return stop_event is not None and stop_event.is_set()

    pending, _ = await _history_state(fast)
    while pending and not stopped():
        await check_runtime_resources(fast)
        for _, streams, collect in _DOMAINS:
            if not any(stream.key in pending for stream in streams):
                continue
            totals = (await collect(fast, only_streams=pending))["totals"]
            seen += totals["seen"]
            inserted += totals["inserted"]
            quarantined += totals["quarantined"]
        batches += 1
        pending, watermarks = await _history_state(fast)
        now = time.monotonic()
        if pending and now - last_progress >= PROGRESS_EVERY_SECONDS:
            last_progress = now
            reached = (watermarks.get("orders_archived") or {}).get(
                "history_window_start"
            )
            logger.info(
                "memory_history_progress orders_until=%s inserted=%s "
                "minutes=%s",
                (
                    reached.astimezone(ROME_TZ).date().isoformat()
                    if reached
                    else None
                ),
                inserted,
                round((now - started) / 60, 1),
            )
        await sleep(pause_seconds)

    while not pending and not stopped():
        await check_runtime_resources(fast)
        result = await build_daily_snapshots(fast, missing_only=True)
        if result.get("status") == "skipped":
            break
        days += 1
        if days % 30 == 0:
            logger.info(
                "memory_history_snapshots days=%s last=%s",
                days,
                result["business_date"],
            )
        await sleep(min(pause_seconds, 0.1))

    return {
        "mode": "load_history",
        "status": "interrupted" if stopped() else "complete",
        "pending_streams": sorted(pending),
        "batches": batches,
        "seen": seen,
        "inserted": inserted,
        "quarantined": quarantined,
        "snapshot_days": days,
        "minutes": round((time.monotonic() - started) / 60, 1),
    }
