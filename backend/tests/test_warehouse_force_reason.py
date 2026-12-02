import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from pydantic import ValidationError


BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.routers import warehouse
from app.schemas import ProductQuantityUpdate, ProductUpdate


class _Products:
    def __init__(self, quantity=10):
        self.doc = {
            "id": "product-1",
            "name": "Pecorino",
            "unit": "buste",
            "supplier": "Test",
            "quantity": quantity,
        }

    async def find_one(self, query, projection=None):
        if query.get("id") != self.doc["id"]:
            return None
        return dict(self.doc)

    async def find_one_and_update(self, query, update, **kwargs):
        if query.get("id") != self.doc["id"]:
            return None
        self.doc.update(update.get("$set") or {})
        return dict(self.doc)


class _Movements:
    def __init__(self):
        self.docs = []

    async def insert_one(self, doc):
        self.docs.append(dict(doc))


def _database(quantity=10):
    return SimpleNamespace(
        products=_Products(quantity),
        stock_movements=_Movements(),
    )


ADMIN_TOKEN = {
    "role": "admin",
    "username": "Admin",
    "restaurant_id": "admin-id",
    "restaurant_name": "Amministratore",
}


def test_full_product_edit_requires_reason_only_when_quantity_changes(monkeypatch):
    fake_db = _database(10)
    monkeypatch.setattr(warehouse, "db", fake_db)

    with pytest.raises(HTTPException) as missing_reason:
        asyncio.run(warehouse.update_product(
            "product-1",
            ProductUpdate(name="Pecorino", quantity=15),
            ADMIN_TOKEN,
        ))

    assert missing_reason.value.status_code == 400
    assert fake_db.products.doc["quantity"] == 10
    assert fake_db.stock_movements.docs == []

    result = asyncio.run(warehouse.update_product(
        "product-1",
        ProductUpdate(name="Pecorino romano", quantity=10),
        ADMIN_TOKEN,
    ))
    assert result["name"] == "Pecorino romano"
    assert fake_db.stock_movements.docs == []


def test_full_product_edit_records_normalized_reason(monkeypatch):
    fake_db = _database(10)
    monkeypatch.setattr(warehouse, "db", fake_db)

    result = asyncio.run(warehouse.update_product(
        "product-1",
        ProductUpdate(quantity=15, reason="  rettifica   conteggio  "),
        ADMIN_TOKEN,
    ))

    assert result["quantity"] == 15
    movement = fake_db.stock_movements.docs[0]
    assert movement["delta"] == 5
    assert movement["balance_after"] == 15
    assert movement["reason"] == "rettifica conteggio"
    assert movement["note"] == "rettifica conteggio"
    assert movement["source"] == "PUT /products"


def test_dedicated_force_requires_and_records_reason(monkeypatch):
    with pytest.raises(ValidationError):
        ProductQuantityUpdate(quantity=12)

    fake_db = _database(10)
    monkeypatch.setattr(warehouse, "db", fake_db)
    result = asyncio.run(warehouse.update_product_quantity(
        "product-1",
        ProductQuantityUpdate(quantity=12, reason="  inventario   fisico  "),
        ADMIN_TOKEN,
    ))

    assert result["quantity"] == 12
    movement = fake_db.stock_movements.docs[0]
    assert movement["delta"] == 2
    assert movement["reason"] == "inventario fisico"
    assert movement["note"] == "inventario fisico"
