import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest


BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.tasks import maintenance


OLD = "2020-01-01T00:00:00+00:00"
RECENT = datetime.now(timezone.utc).isoformat()
EXPIRED_DOCUMENTS = {
    "invoices": {
        "supplier": "Fornitore",
        "ddt_number": "123",
        "paid": True,
        "restaurant_id": "r1",
        "image_file": "fattura.jpg",
    },
    "versamenti": {
        "description": "Versamento lunedi",
        "control_code": "V1",
        "restaurant_id": "r1",
        "image_file": "versamento.jpg",
    },
    "chiusure": {
        "description": "Sera",
        "tipologia": "Piatti",
        "restaurant_id": "r1",
        "image_file": "chiusura.jpg",
        "piatti_file": "chiusura_piatti.jpg",
    },
    "carichi_magazzino": {
        "supplier_name": "Fornitore",
        "ddt_number_fornitore": "456",
        "items": [{"product_id": "p1", "quantity_added": 12}],
        "photo_file": "carico.jpg",
        "fattura_file": "fattura_carico.jpg",
    },
}


class _Cursor:
    def __init__(self, docs):
        self._docs = [dict(doc) for doc in docs]

    async def to_list(self, _length):
        return self._docs

    async def __aiter__(self):
        for doc in self._docs:
            yield doc


class _Collection:
    def __init__(self, docs=()):
        self.docs = [dict(doc) for doc in docs]
        self.fail_replace = False
        self.fail_delete = False
        self.writes = 0

    def find(self, query, _projection=None):
        cutoff = query["created_at"]["$lt"]
        return _Cursor([d for d in self.docs if d.get("created_at", "") < cutoff])

    async def replace_one(self, query, record, upsert=False):
        assert upsert is True
        if self.fail_replace:
            raise RuntimeError("archive unavailable")
        self.writes += 1
        self.docs = [d for d in self.docs if d["_id"] != query["_id"]] + [dict(record)]

    async def delete_one(self, query):
        if self.fail_delete:
            raise RuntimeError("interrupted")
        self.writes += 1
        self.docs = [d for d in self.docs if d["_id"] != query["_id"]]

    async def delete_many(self, _query):
        self.writes += 1
        return type("DeleteResult", (), {"deleted_count": 0})()

    async def update_many(self, query, update):
        self.writes += 1
        for doc in self.docs:
            if doc.get("id") in query["id"]["$in"]:
                doc.update(update["$set"])


class _Database(dict):
    def __missing__(self, name):
        self[name] = _Collection()
        return self[name]

    def __getattr__(self, name):
        return self[name]


@pytest.fixture
def database(monkeypatch, tmp_path):
    db = _Database()
    monkeypatch.setattr(maintenance, "db", db)
    monkeypatch.setattr(maintenance, "UPLOADS_DIR", tmp_path)
    return db


def _clean():
    return asyncio.run(maintenance.cleanup_old_uploads(retention_days=90))


def _expired(coll_name, tmp_path):
    fields = EXPIRED_DOCUMENTS[coll_name]
    images = [tmp_path / v for k, v in fields.items() if k.endswith("_file")]
    for image in images:
        image.write_bytes(b"image")
    return {"_id": "mongo-old", "id": "old", "created_at": OLD, **fields}, images


def test_every_expired_collection_is_covered():
    assert set(EXPIRED_DOCUMENTS) == set(maintenance.EXPIRED_DOCUMENT_ARCHIVES)


@pytest.mark.parametrize("coll_name", EXPIRED_DOCUMENTS)
def test_expired_record_is_archived_and_only_images_are_deleted(
    coll_name, database, tmp_path
):
    old, images = _expired(coll_name, tmp_path)
    recent_image = tmp_path / "recent.jpg"
    recent_image.write_bytes(b"image")
    image_field = next(k for k in old if k.endswith("_file"))
    recent = {
        "_id": "mongo-new", "id": "new", "created_at": RECENT,
        image_field: recent_image.name,
    }
    database[coll_name] = _Collection([old, recent])
    movement = {"_id": "m1", "ref_type": "carico", "ref_id": "old", "delta": 12}
    database["stock_movements"] = _Collection([movement])

    summary = _clean()

    archive_name, file_fields = maintenance.EXPIRED_DOCUMENT_ARCHIVES[coll_name]
    [archived] = database[archive_name].docs
    datetime.fromisoformat(archived.pop("archived_at"))
    assert archived.pop("removed_images") == list(file_fields)
    assert archived == {k: v for k, v in old.items() if k not in file_fields}
    assert summary[coll_name] == 1
    assert not any(image.exists() for image in images)
    assert database[coll_name].docs == [recent]
    assert recent_image.exists()
    assert database["stock_movements"].docs == [movement]
    assert database["stock_movements"].writes == 0


def test_inline_images_never_reach_the_archive(database):
    database["invoices"] = _Collection([{
        "_id": "legacy", "created_at": OLD, "supplier": "Fornitore",
        "image_data": "data:image/jpeg;base64,AAAA",
    }])

    assert _clean()["invoices"] == 1

    [archived] = database["archived_invoices"].docs
    assert "image_data" not in archived
    assert archived["removed_images"] == ["image_data"]
    assert archived["supplier"] == "Fornitore"


def test_nothing_is_deleted_when_the_archive_is_not_available(database, tmp_path):
    old, images = _expired("invoices", tmp_path)
    load, load_images = _expired("carichi_magazzino", tmp_path)
    database["invoices"] = _Collection([old])
    database["carichi_magazzino"] = _Collection([load])
    database["archived_invoices"].fail_replace = True

    summary = _clean()

    assert summary["invoices"] == -1
    assert database["invoices"].docs == [old]
    assert all(image.exists() for image in images)
    assert summary["carichi_magazzino"] == 1
    assert not any(image.exists() for image in load_images)


def test_interrupted_cleanup_is_completed_without_duplicates(database, tmp_path):
    old, _images = _expired("chiusure", tmp_path)
    database["chiusure"] = _Collection([old])
    database["chiusure"].fail_delete = True
    assert _clean()["chiusure"] == -1
    assert database["chiusure"].docs == [old]

    database["chiusure"].fail_delete = False
    assert _clean()["chiusure"] == 1

    assert database["chiusure"].docs == []
    [archived] = database["archived_chiusure"].docs
    assert archived["removed_images"] == ["image_file", "piatti_file"]


def test_beverage_load_stays_in_place_without_its_image(database, tmp_path):
    image = tmp_path / "bevande.jpg"
    image.write_bytes(b"image")
    database["beverage_carichi"] = _Collection([{
        "_id": "b", "id": "b1", "created_at": OLD, "supplier": "Fornitore",
        "invoice_file": image.name, "invoice_url": "/signed",
    }])

    assert _clean()["beverage_carichi"] == 1

    [load] = database["beverage_carichi"].docs
    assert load["supplier"] == "Fornitore"
    assert load["invoice_file"] == "" and load["invoice_url"] == ""
    assert not image.exists()
