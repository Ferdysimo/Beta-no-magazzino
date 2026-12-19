import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException


BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.routers import warehouse


class _Products:
    def __init__(self, quantity):
        self.doc = {"id": "pecorino", "name": "Pecorino", "quantity": quantity}

    async def find_one(self, query, projection=None):
        if query.get("id") != self.doc["id"]:
            return None
        return dict(self.doc)

    async def find_one_and_update(self, query, update, return_document=None, projection=None):
        if query.get("id") != self.doc["id"]:
            return None
        alternatives = query.get("$or")
        if alternatives:
            quantity = self.doc["quantity"]
            matches = any(
                bool(condition["supplier"].fullmatch(self.doc.get("supplier", "")))
                if "supplier" in condition else
                ("$lt" in condition["quantity"] and quantity < condition["quantity"]["$lt"])
                or ("$gte" in condition["quantity"] and quantity >= condition["quantity"]["$gte"])
                for condition in alternatives
            )
            if not matches:
                return None
        self.doc["quantity"] += int(update["$inc"]["quantity"])
        return dict(self.doc)


class _Movements:
    def __init__(self):
        self.docs = []

    async def insert_one(self, doc):
        self.docs.append(dict(doc))


def _database(quantity):
    return SimpleNamespace(
        products=_Products(quantity),
        stock_movements=_Movements(),
    )


TOKEN = {
    "restaurant_id": "warehouse-id",
    "restaurant_name": "Magazzino",
    "role": "magazzino",
}


@pytest.mark.parametrize("stock", [1, 0, -2])
def test_gioia_can_cross_zero_and_logs_real_balance(monkeypatch, stock):
    database = _database(stock)
    database.products.doc.update(id="cola", name="Cola", supplier=" GioIA ")
    monkeypatch.setattr(warehouse, "db", database)
    asyncio.run(warehouse._ensure_stock_deltas_allowed({"cola": -3}))
    balance = asyncio.run(warehouse._apply_stock_delta(
        "cola", -3, "evasione", "richiesta", "ddt-1", TOKEN,
    ))
    assert balance == stock - 3
    assert database.stock_movements.docs[0]["balance_after"] == balance


def test_non_negative_stock_cannot_cross_below_zero(monkeypatch):
    fake_db = _database(3)
    monkeypatch.setattr(warehouse, "db", fake_db)

    with pytest.raises(HTTPException) as exc:
        asyncio.run(warehouse._apply_stock_delta(
            product_id="pecorino",
            delta=-4,
            cause="evasione",
            ref_type="richiesta",
            ref_id="request-1",
            token_data=TOKEN,
        ))

    assert exc.value.status_code == 409
    assert fake_db.products.doc["quantity"] == 3
    assert fake_db.stock_movements.docs == []


def test_exact_available_stock_can_reach_zero(monkeypatch):
    fake_db = _database(3)
    monkeypatch.setattr(warehouse, "db", fake_db)

    balance = asyncio.run(warehouse._apply_stock_delta(
        product_id="pecorino",
        delta=-3,
        cause="evasione",
        ref_type="richiesta",
        ref_id="request-1",
        token_data=TOKEN,
    ))

    assert balance == 0
    assert fake_db.products.doc["quantity"] == 0
    assert fake_db.stock_movements.docs[-1]["balance_after"] == 0


def test_existing_negative_stock_remains_operable_until_restored(monkeypatch):
    fake_db = _database(-2)
    monkeypatch.setattr(warehouse, "db", fake_db)

    balance = asyncio.run(warehouse._apply_stock_delta(
        product_id="pecorino",
        delta=-3,
        cause="evasione",
        ref_type="richiesta",
        ref_id="request-1",
        token_data=TOKEN,
    ))
    assert balance == -5

    balance = asyncio.run(warehouse._apply_stock_delta(
        product_id="pecorino",
        delta=5,
        cause="carico",
        ref_type="carico",
        ref_id="load-1",
        token_data=TOKEN,
    ))
    assert balance == 0

    with pytest.raises(HTTPException) as exc:
        asyncio.run(warehouse._apply_stock_delta(
            product_id="pecorino",
            delta=-1,
            cause="evasione",
            ref_type="richiesta",
            ref_id="request-2",
            token_data=TOKEN,
        ))

    assert exc.value.status_code == 409
    assert fake_db.products.doc["quantity"] == 0


def test_preflight_blocks_multi_product_operation_before_mutations(monkeypatch):
    fake_db = _database(2)
    monkeypatch.setattr(warehouse, "db", fake_db)

    with pytest.raises(HTTPException) as exc:
        asyncio.run(warehouse._ensure_stock_deltas_allowed({"pecorino": -3}))

    assert exc.value.status_code == 409
    assert fake_db.products.doc["quantity"] == 2
    assert fake_db.stock_movements.docs == []
