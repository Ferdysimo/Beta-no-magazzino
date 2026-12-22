import asyncio
import os
import uuid
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from motor.motor_asyncio import AsyncIOMotorClient

from memory_worker import history
from memory_worker.collector import collect_documents_once, collect_warehouse_once
from memory_worker.config import MemorySettings
from memory_worker.history import load_history
from memory_worker.snapshots import build_daily_snapshots
from memory_worker.sources.documents import (
    DOCUMENT_STREAMS,
    normalize_document_record,
)
from memory_worker.sources.orders import ORDER_STREAMS, collect_order_stream


EPOCH = datetime(2026, 3, 25, 23, tzinfo=timezone.utc)
ARCHIVED = next(item for item in ORDER_STREAMS if item.key == "orders_archived")


def _document_stream(key):
    return next(item for item in DOCUMENT_STREAMS if item.key == key)


def _normalize(key, **fields):
    return normalize_document_record(
        {
            "id": "document-1",
            "restaurant_id": "restaurant-1",
            "created_at": "2026-12-21T22:30:00+00:00",
            **fields,
        },
        _document_stream(key),
        captured_at=datetime(2026, 12, 22, tzinfo=timezone.utc),
        activation_epoch=EPOCH,
    )[2]


def test_documents_keep_the_day_written_on_the_paper_and_no_photo():
    invoice = _normalize(
        "document_invoices",
        supplier="Derrate",
        ddt_number="1234",
        importo=0.0,
        paid=False,
        invoice_date="2026-12-19T23:00:00.000Z",
        image_file="segreta.jpg",
    )
    assert invoice["business_date"] == "2026-12-20"
    assert invoice["supplier_name"] == "Derrate"
    assert invoice["amount_cents"] is None
    assert invoice["quality"]["amount_recorded"] is False
    assert "segreta.jpg" not in str(invoice)
    assert _normalize("document_invoices", importo=12.5)["amount_cents"] == 1250

    closing = _normalize(
        "document_closings",
        tipologia="Piatti",
        description="nota",
        chiusura_date="2026-12-21T23:00:00.000Z",
        piatti_file="segreta.jpg",
    )
    assert closing["closing_type"] == "Piatti"
    assert closing["business_date"] == "2026-12-22"
    assert "segreta.jpg" not in str(closing)
    # Senza data sul documento vale il giorno di Roma del caricamento.
    assert _normalize("document_deposits")["business_date"] == "2026-12-21"


def test_first_archive_scan_reads_one_day_at_a_time_and_survives_a_stop():
    class Source:
        def __init__(self):
            self.windows = []
            self.documents = [
                {
                    "id": uuid.uuid5(uuid.NAMESPACE_OID, f"{day}-{index}").hex,
                    "restaurant_id": "restaurant-1",
                    "order_number": index + 1,
                    "description": "CARB",
                    "created_at": (
                        EPOCH + timedelta(days=day, hours=12, minutes=index)
                    ).isoformat(),
                }
                for day in range(40)
                if day != 17  # giorno di chiusura
                for index in range(7)
            ]

        async def find_batch(self, _collection, query, _projection, *, sort, limit):
            window = query["created_at"]
            self.windows.append(window)
            after = (query.get("id") or {}).get("$gt", "")
            rows = [
                item
                for item in self.documents
                if window["$gte"] <= item["created_at"]
                and ("$lt" not in window or item["created_at"] < window["$lt"])
                and item["id"] > after
            ]
            return sorted(rows, key=lambda item: item["id"])[:limit]

    class Store:
        def __init__(self):
            self.watermark = {}
            self.saved = []

        async def get_watermark(self, _epoch_id, _source):
            return dict(self.watermark)

        async def save_watermark(self, *, epoch_id, source, fields):
            self.watermark.update(fields)

        async def save_order_version(self, *, source_id, **_):
            self.saved.append(source_id)
            return {"inserted": True}

    async def scenario():
        source, store = Source(), Store()
        now = EPOCH + timedelta(days=40, hours=9)
        for _ in range(500):
            result = await collect_order_stream(
                source,
                store,
                epoch={"id": "epoch", "activated_at": EPOCH},
                stream=ARCHIVED,
                batch_size=5,
                captured_at=now,
            )
            if result["cycle_complete"]:
                break
        assert result["cycle_complete"] is True
        assert sorted(store.saved) == sorted(item["id"] for item in source.documents)
        assert store.watermark["history_window_start"] is None
        bounded = [window for window in source.windows if "$lt" in window]
        assert len(bounded) == len(source.windows) - 1
        for window in bounded:
            assert datetime.fromisoformat(window["$lt"]) - datetime.fromisoformat(
                window["$gte"]
            ) == timedelta(days=1)

        # Il giro dopo rilegge soltanto gli ultimi giorni.
        await collect_order_stream(
            source,
            store,
            epoch={"id": "epoch", "activated_at": EPOCH},
            stream=ARCHIVED,
            batch_size=5,
            captured_at=now + timedelta(minutes=1),
        )
        assert source.windows[-1] == {
            "$gte": (now - timedelta(days=7)).isoformat()
        }

    asyncio.run(scenario())


@pytest.mark.skipif(
    os.environ.get("RUN_MEMORY_LIVE_TESTS") != "1",
    reason="Test Mongo storico Memoria isolato: abilitarlo esplicitamente",
)
def test_history_load_resumes_and_archived_documents_never_disappear(monkeypatch):
    monkeypatch.setattr(history, "HISTORY_BATCH_SIZE", 5)

    async def scenario():
        mongo_url = os.environ.get("MEMORY_TEST_MONGO_URL", "mongodb://127.0.0.1:27017")
        suffix = uuid.uuid4().hex[:10]
        source_name = f"memory_history_source_test_{suffix}"
        target_name = f"memory_history_target_test_{suffix}"
        client = AsyncIOMotorClient(mongo_url, serverSelectionTimeoutMS=2500)
        source_db, target_db = client[source_name], client[target_name]
        rome = ZoneInfo("Europe/Rome")
        first_day = datetime.now(rome).date() - timedelta(days=12)
        activation = datetime.combine(first_day, time.min, tzinfo=rome).astimezone(
            timezone.utc
        )

        def moment(day, hours=12):
            return (activation + timedelta(days=day, hours=hours)).isoformat()

        try:
            await source_db.restaurants.insert_many([
                {"id": "restaurant-1", "location": "Grazie", "role": "restaurant"},
                {"id": "office", "location": "Ufficio", "role": "supervisor"},
            ])
            await source_db.archived_orders.insert_many([
                {
                    "id": f"order-{day:02}-{index}",
                    "restaurant_id": "restaurant-1",
                    "order_number": index + 1,
                    "description": "CARB",
                    "status": "completed",
                    "created_at": moment(day, 12 + index / 60),
                }
                for day in range(12)
                if day != 5
                for index in range(3)
            ])
            await source_db.cash_daily_counts.insert_many([
                {
                    "restaurant_id": restaurant,
                    "date_rome": (first_day + timedelta(days=day)).isoformat(),
                    "updated_at": moment(day),
                    "mattina": "100",
                    "pos": "10",
                    "sp5": "1" if day % 2 else "",
                }
                for restaurant in ("restaurant-1", "office")
                for day in range(12)
                if day != 5
            ])
            invoice = {
                "id": "invoice-1",
                "restaurant_id": "restaurant-1",
                "supplier": "Derrate",
                "importo": 0.0,
                "paid": False,
                "image_file": "foto.jpg",
                "invoice_date": moment(1),
                "created_at": moment(1),
            }
            load = {
                "id": "load-1",
                "supplier_name": "Derrate",
                "ddt_number_fornitore": "1",
                "photo_file": "foto.jpg",
                "items": [{"product_id": "p1", "quantity_added": 4}],
                "created_at": moment(1),
                "updated_at": moment(1),
            }
            await source_db.invoices.insert_one(dict(invoice))
            await source_db.carichi_magazzino.insert_one(dict(load))
            await source_db.archived_chiusure.insert_one({
                "id": "closing-1",
                "restaurant_id": "restaurant-1",
                "tipologia": "Report",
                "chiusura_date": moment(2),
                "created_at": moment(2),
                "removed_images": ["image_file"],
                "archived_at": moment(3),
            })
            settings = MemorySettings.from_env({
                "MEMORY_ENABLED": "true",
                "MEMORY_WRITE_ENABLED": "true",
                "MEMORY_ALLOW_UNVERIFIED_MONGO_ROLES": "true",
                "MEMORY_ACTIVATION_EPOCH_UTC": activation.isoformat(),
                "MEMORY_MIN_FREE_DISK_MB": "1024",
                "MEMORY_BATCH_SIZE": "5",
                "SOURCE_MONGO_URL": mongo_url,
                "SOURCE_DB_NAME": source_name,
                "MEMORY_MONGO_URL": mongo_url,
                "MEMORY_DB_NAME": target_name,
            })

            # Interrotto dopo tre passi: nessuna fotografia di giornate a meta.
            stop = asyncio.Event()
            pauses = []

            async def stop_after_three(_seconds):
                pauses.append(True)
                if len(pauses) == 3:
                    stop.set()

            first = await load_history(
                settings,
                stop_event=stop,
                sleep=stop_after_three,
            )
            assert first["status"] == "interrupted"
            assert "orders_archived" in first["pending_streams"]
            skipped = await build_daily_snapshots(settings)
            assert skipped["reason"] == "history_still_loading"
            assert await target_db.memory_daily_snapshots.count_documents({}) == 0

            done = await load_history(settings, pause_seconds=0)
            assert done["status"] == "complete"
            assert done["snapshot_days"] == 12
            assert done["quarantined"] == 0
            assert await target_db.memory_order_facts.count_documents({}) == 33
            assert (await load_history(settings, pause_seconds=0))[
                "snapshot_days"
            ] == 0

            days = {
                item["business_date"]: item["snapshot"]
                async for item in target_db.memory_daily_snapshots.find(
                    {"scope_type": "restaurant", "is_current": True}
                )
            }
            assert len(days) == 12
            assert await target_db.memory_daily_snapshots.count_documents(
                {"scope_id": "office"}
            ) == 0
            closed = days[(first_day + timedelta(days=5)).isoformat()]
            assert closed["day_status"] == "no_activity"
            assert closed["cash"]["spicci"]["total_cents"] is None
            opened = [
                item["cash"]["spicci"]["total_cents"]
                for item in days.values()
                if item["cash"]["report_compiled"]
            ]
            assert sorted(opened) == [0] * 6 + [5000] * 5
            assert days[(first_day + timedelta(days=2)).isoformat()][
                "documents"
            ]["closings"]["by_type"] == {"Report": 1}

            # L'app archivia fattura e carico togliendo le foto.
            for live, original in (("invoices", invoice), ("carichi_magazzino", load)):
                await source_db[live].delete_many({})
                await source_db[f"archived_{live}"].insert_one({
                    **{
                        key: value
                        for key, value in original.items()
                        if not key.endswith("_file")
                    },
                    "removed_images": ["foto"],
                    "archived_at": moment(11),
                })
            for collect in (collect_documents_once, collect_warehouse_once):
                totals = (await collect(settings))["totals"]
                assert totals["disappeared"] == 0
                assert totals["inserted"] == 0
            assert await target_db.memory_document_facts.count_documents(
                {"document_id": "invoice-1", "valid_to": None}
            ) == 1

            await source_db.archived_invoices.delete_many({})
            assert (await collect_documents_once(settings))["totals"][
                "disappeared"
            ] == 1

            for name in ("memory_order_facts", "memory_document_facts"):
                plan = await target_db.command(
                    "explain",
                    {
                        "find": name,
                        "filter": {
                            "epoch_id": "x",
                            "restaurant_id": "restaurant-1",
                            "business_date": first_day.isoformat(),
                        },
                    },
                    verbosity="queryPlanner",
                )
                assert "COLLSCAN" not in str(plan["queryPlanner"]["winningPlan"])
        finally:
            await client.drop_database(source_name)
            await client.drop_database(target_name)
            client.close()

    asyncio.run(scenario())
