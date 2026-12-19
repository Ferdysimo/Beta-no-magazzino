import asyncio
import copy
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.routers import warehouse


class _Cursor:
    def __init__(self, rows):
        self.rows = rows

    async def to_list(self, length):
        return copy.deepcopy(self.rows[:length])


class _Products:
    def __init__(self, rows):
        self.rows = copy.deepcopy(rows)

    def find(self, query, projection=None):
        ids = set(query.get("id", {}).get("$in", []))
        return _Cursor([row for row in self.rows if row.get("id") in ids])


class _Requests:
    def __init__(self, rows):
        self.rows = copy.deepcopy(rows)
        self.last_pipeline = None

    def aggregate(self, pipeline):
        self.last_pipeline = copy.deepcopy(pipeline)
        request_match = pipeline[0]["$match"]
        product_ids = set(pipeline[2]["$match"]["items.product_id"]["$in"])
        totals = {}
        for request in self.rows:
            if request.get("status") != request_match.get("status"):
                continue
            excluded = request_match.get("id", {}).get("$ne")
            if excluded and request.get("id") == excluded:
                continue
            for item in request.get("items", []):
                product_id = item.get("product_id")
                if product_id in product_ids:
                    totals[product_id] = totals.get(product_id, 0) + int(
                        item.get("quantity") or 0
                    )
        return _Cursor([
            {"_id": product_id, "total": total}
            for product_id, total in totals.items()
        ])


def _item(quantity, product_id="cinghiale", name="Ragù di cinghiale"):
    return {
        "product_id": product_id,
        "product_name": name,
        "quantity": quantity,
        "unit": "barattoli",
    }


def _database(*, stock=10, pending=None, include_product=True):
    products = (
        [{"id": "cinghiale", "name": "Ragù di cinghiale", "quantity": stock}]
        if include_product
        else []
    )
    return SimpleNamespace(
        products=_Products(products),
        richieste=_Requests(pending or []),
    )


def test_gioia_exception_uses_catalog_and_only_applies_to_its_rows(monkeypatch):
    database = _database(stock=0)
    database.products.rows.append({"id": "cola", "supplier": "GIOIA", "quantity": -1})
    monkeypatch.setattr(warehouse, "db", database)
    drink = _item(3, "cola", "Cola")
    asyncio.run(warehouse._ensure_request_quantities_available([drink]))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(warehouse._ensure_request_quantities_available([
            drink, dict(_item(1), supplier="Gioia"),
        ]))
    assert exc.value.status_code == 409
    assert "cinghiale" in exc.value.detail


def test_zero_stock_product_cannot_be_requested(monkeypatch):
    monkeypatch.setattr(warehouse, "db", _database(stock=0))

    with pytest.raises(HTTPException) as exc:
        asyncio.run(warehouse._ensure_request_quantities_available([_item(1)]))

    assert exc.value.status_code == 409
    assert exc.value.detail == "Ragù di cinghiale non è disponibile in magazzino"


def test_pending_requests_reduce_requestable_quantity(monkeypatch):
    database = _database(
        stock=10,
        pending=[{"id": "other", "status": "pending", "items": [_item(8)]}],
    )
    monkeypatch.setattr(warehouse, "db", database)

    asyncio.run(warehouse._ensure_request_quantities_available([_item(2)]))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(warehouse._ensure_request_quantities_available([_item(3)]))

    assert exc.value.status_code == 409
    assert "disponibili 2, richiesti 3" in exc.value.detail


def test_duplicate_rows_are_summed_before_validation(monkeypatch):
    monkeypatch.setattr(warehouse, "db", _database(stock=3))

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            warehouse._ensure_request_quantities_available([_item(2), _item(2)])
        )

    assert "disponibili 3, richiesti 4" in exc.value.detail


def test_edit_keeps_its_existing_reservation_but_cannot_increase_it(monkeypatch):
    own_request = {
        "id": "own",
        "status": "pending",
        "items": [_item(7)],
    }
    other_request = {
        "id": "other",
        "status": "pending",
        "items": [_item(3)],
    }
    database = _database(stock=5, pending=[own_request, other_request])
    monkeypatch.setattr(warehouse, "db", database)

    asyncio.run(warehouse._ensure_request_quantities_available(
        [_item(7)],
        exclude_request_id="own",
        existing_items=own_request["items"],
    ))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(warehouse._ensure_request_quantities_available(
            [_item(8)],
            exclude_request_id="own",
            existing_items=own_request["items"],
        ))

    assert "disponibili 7, richiesti 8" in exc.value.detail
    assert database.richieste.last_pipeline[0]["$match"]["id"] == {"$ne": "own"}


def test_deleted_catalog_product_cannot_be_added_to_new_request(monkeypatch):
    monkeypatch.setattr(
        warehouse,
        "db",
        _database(include_product=False),
    )

    with pytest.raises(HTTPException) as exc:
        asyncio.run(warehouse._ensure_request_quantities_available([_item(1)]))

    assert exc.value.status_code == 409
    assert "non è più disponibile" in exc.value.detail
