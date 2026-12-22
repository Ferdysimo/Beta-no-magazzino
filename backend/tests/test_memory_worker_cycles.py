import asyncio
import os
import re
import uuid
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from motor.motor_asyncio import AsyncIOMotorClient

from annotation_semantics import (
    ANNOTATION_PARSER_VERSION,
    ANNOTATION_RULESET_VERSION,
)
from memory_worker.collector import collect_configuration_once, collect_orders_once
from memory_worker.config import MemorySettings
from memory_worker.runner import collect_all_once
from memory_worker.snapshots import build_daily_snapshots, _coverage_for_domain
from memory_worker.sources.cycles import EVENT_SCAN_OVERLAP
from memory_worker.sources.orders import ORDER_STREAMS, collect_order_stream

EPOCH = datetime(2026, 7, 1, tzinfo=timezone.utc)
ARCHIVED = next(item for item in ORDER_STREAMS if item.key == "orders_archived")
RUNBOOK = (
    Path(__file__).resolve().parents[2]
    / "memory/operational-memory/MEMORY_VPS_ROLLOUT_RUNBOOK.md"
)


class FakeSource:
    def __init__(self):
        self.documents = []

    async def find_batch(self, collection, query, projection, *, sort, limit):
        since = query["created_at"]["$gte"]
        after = (query.get("id") or {}).get("$gt", "")
        rows = [
            item
            for item in self.documents
            if item["created_at"] >= since and item["id"] > after
        ]
        return sorted(rows, key=lambda item: item["id"])[:limit]


class FakeStore:
    def __init__(self):
        self.watermark = {}
        self.saved = set()

    async def get_watermark(self, epoch_id, source):
        return dict(self.watermark)

    async def save_watermark(self, *, epoch_id, source, fields):
        self.watermark.update(fields, last_success_at=fields["last_batch_at"])

    async def save_order_version(self, *, source_id, **_):
        inserted = source_id not in self.saved
        self.saved.add(source_id)
        return {"inserted": inserted}


def _order(day, index):
    return {
        "id": uuid.uuid5(uuid.NAMESPACE_OID, f"{day}-{index}").hex,
        "restaurant_id": "restaurant-1",
        "order_number": index + 1,
        "description": "CARB",
        "created_at": (EPOCH + timedelta(days=day, hours=10, minutes=index)).isoformat(),
    }


def test_archive_cycle_stays_short_while_archive_keeps_growing():
    async def scenario():
        source, store = FakeSource(), FakeStore()
        batches_per_day = []
        for day in range(60):
            source.documents.extend(_order(day, index) for index in range(40))
            now = EPOCH + timedelta(days=day + 1, minutes=5)
            batches = 0
            while True:
                result = await collect_order_stream(
                    source,
                    store,
                    epoch={"id": "epoch", "activated_at": EPOCH},
                    stream=ARCHIVED,
                    batch_size=20,
                    captured_at=now + timedelta(minutes=batches),
                )
                batches += 1
                if result["cycle_complete"]:
                    break
            batches_per_day.append(batches)
        assert len(store.saved) == 60 * 40
        assert batches_per_day[-1] == batches_per_day[20] <= 18

        late = _order(56, 500)
        source.documents.append(late)
        while late["id"] not in store.saved:
            result = await collect_order_stream(
                source,
                store,
                epoch={"id": "epoch", "activated_at": EPOCH},
                stream=ARCHIVED,
                batch_size=20,
                captured_at=EPOCH + timedelta(days=60, hours=2),
            )
            assert late["id"] in store.saved or not result["cycle_complete"]

    asyncio.run(scenario())


def test_archive_restarts_from_last_complete_cycle_after_a_long_stop():
    async def scenario():
        source, store = FakeSource(), FakeStore()
        store.watermark = {
            "cycle_complete": True,
            "last_complete_cycle_started_at": EPOCH + timedelta(days=10),
        }
        source.documents = [_order(day, 0) for day in range(50)]
        await collect_order_stream(
            source,
            store,
            epoch={"id": "epoch", "activated_at": EPOCH},
            stream=ARCHIVED,
            batch_size=100,
            captured_at=EPOCH + timedelta(days=50),
        )
        first_day = 10 - EVENT_SCAN_OVERLAP.days
        assert store.saved == {_order(day, 0)["id"] for day in range(first_day, 50)}

    asyncio.run(scenario())


def test_day_stays_covered_while_the_next_cycle_is_running():
    day_end = EPOCH + timedelta(days=1)
    watermark = {
        "cycle_complete": False,
        "last_complete_cycle_started_at": day_end + timedelta(minutes=1),
        "last_success_at": day_end + timedelta(hours=3),
    }
    assert _coverage_for_domain(
        {"stream": watermark}, ["stream"], day_end=day_end
    )["status"] == "covered"

    watermark["cycle_complete"] = True
    watermark["last_complete_cycle_started_at"] = day_end - timedelta(minutes=1)
    coverage = _coverage_for_domain(
        {"stream": watermark}, ["stream"], day_end=day_end
    )
    assert coverage["status"] == "partial"
    assert coverage["incomplete_cycles"] == ["stream"]


def test_rollout_runbook_checks_the_current_annotation_versions():
    text = RUNBOOK.read_text(encoding="utf-8")
    assert re.findall(r"ruleset_version: (\d+)", text) == [
        str(ANNOTATION_RULESET_VERSION)
    ] * text.count("ruleset_version: ")
    assert re.findall(r"parser_version\\\": (\d+)", text) == [
        str(ANNOTATION_PARSER_VERSION)
    ]
    for block in re.findall(r"```bash\n(.*?)```", text, flags=re.S):
        if "-m memory_worker" in block:
            assert block.count("cd /opt/pastasciutta/backend") == block.count(
                "-m memory_worker"
            )


@pytest.mark.skipif(
    os.environ.get("RUN_MEMORY_LIVE_TESTS") != "1",
    reason="Test Mongo Memoria isolato: abilitarlo esplicitamente",
)
def test_taught_words_and_multi_batch_day_on_isolated_mongo():
    async def scenario():
        mongo_url = os.environ.get("MEMORY_TEST_MONGO_URL", "mongodb://127.0.0.1:27017")
        suffix = uuid.uuid4().hex[:10]
        source_name = f"memory_cycles_source_test_{suffix}"
        target_name = f"memory_cycles_target_test_{suffix}"
        client = AsyncIOMotorClient(mongo_url, serverSelectionTimeoutMS=2500)
        source_db, target_db = client[source_name], client[target_name]
        rome = ZoneInfo("Europe/Rome")
        yesterday = datetime.now(rome).date() - timedelta(days=1)
        activation = datetime.combine(yesterday, time.min, tzinfo=rome).astimezone(
            timezone.utc
        )
        try:
            await source_db.restaurants.insert_one({
                "id": "restaurant-1",
                "username": "Grazie",
                "location": "Grazie",
                "role": "restaurant",
            })
            await source_db.products.insert_many(
                [{"id": f"p{index}", "name": f"P{index}"} for index in range(12)]
            )
            await source_db.archived_orders.insert_many([
                {
                    "id": f"order-{index:02}",
                    "restaurant_id": "restaurant-1",
                    "order_number": index + 1,
                    "description": "CARB BIC",
                    "created_at": (
                        activation + timedelta(hours=11, minutes=index)
                    ).isoformat(),
                    "status": "completed",
                }
                for index in range(12)
            ])
            await source_db.lab_pasta_annotation_meanings.insert_one({
                "id": "meaning-1",
                "phrase_normalized": "BIC",
                "dimension": "extra",
                "code": "custom_bicchierino",
                "label": "Bicchierino",
                "created_at": activation + timedelta(hours=9),
                "created_by_id": "simone-id",
                "created_by_username": "Simone",
            })
            settings = MemorySettings.from_env({
                "MEMORY_ENABLED": "true",
                "MEMORY_WRITE_ENABLED": "true",
                "MEMORY_ALLOW_UNVERIFIED_MONGO_ROLES": "true",
                "MEMORY_ACTIVATION_EPOCH_UTC": activation.isoformat(),
                "SOURCE_MONGO_URL": mongo_url,
                "SOURCE_DB_NAME": source_name,
                "MEMORY_MONGO_URL": mongo_url,
                "MEMORY_DB_NAME": target_name,
                "MEMORY_BATCH_SIZE": "5",
            })
            orders = await collect_orders_once(settings)
            assert orders["annotation_meanings_loaded"] == 1
            fact = await target_db.memory_order_facts.find_one({"source_id": "order-00"})
            assert fact["pasta_annotation"]["signals"][0]["label"] == "Bicchierino"

            for _ in range(3):
                await collect_all_once(settings)
            built = [await build_daily_snapshots(settings)]
            await collect_all_once(settings)
            built.append(await build_daily_snapshots(settings))
            for result in built:
                warehouse = result["snapshots"][-1]
                assert warehouse["status"] == "complete"
                assert warehouse["version"] == 1
            snapshot = (await target_db.memory_daily_snapshots.find_one(
                {"scope_id": "restaurant-1", "is_current": True}
            ))["snapshot"]
            assert snapshot["coverage"]["domains"]["orders"]["status"] == "covered"
            assert snapshot["configuration"]["pasta_annotation_meaning_count"] == 1
            signal = snapshot["pasta_annotations"]["signals"][0]
            assert (signal["label"], signal["pasta_row_count"]) == ("Bicchierino", 12)

            await source_db.lab_pasta_annotation_meanings.delete_many({})
            await collect_configuration_once(settings)
            state = await target_db.memory_configuration_versions.find_one(
                {"fact_kind": "pasta_annotation_meaning_state"}
            )
            assert state["confirmed_by"]["username"] == "Simone"
            assert state["valid_to"] is not None
        finally:
            await client.drop_database(source_name)
            await client.drop_database(target_name)
            client.close()

    asyncio.run(scenario())
