import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException


BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.routers import beverage_entries as entries_router  # noqa: E402
from app.services import beverage_entries as entries_service  # noqa: E402
from app.services.beverage_entries import BeverageEntryError  # noqa: E402


SIGLAS = ["AL", "AG", "C", "CZ", "F", "S", "B", "VB", "VR"]
FLAMINIO = {"id": "flaminio", "username": "Flaminio", "location": "Flaminio", "role": "restaurant"}
GRAZIE = {"id": "grazie", "username": "Grazie", "location": "Grazie", "role": "restaurant"}


def _run(coro):
    return asyncio.run(coro)


@pytest.mark.parametrize("text,expected", [
    ("C", ("C", 1)),
    ("c", ("C", 1)),
    ("3 AL", ("AL", 3)),
    ("2cz", ("CZ", 2)),
    (" -C ", ("C", -1)),
    ("-2 F", ("F", -2)),
])
def test_parse_entry_text_accepts_quantity_sigla_and_storno(text, expected):
    assert entries_service.parse_entry_text(text, SIGLAS) == expected


@pytest.mark.parametrize("text", ["", "XX", "0 C", "100 C", "C 3", "3 CARB", "C,F"])
def test_parse_entry_text_rejects_invalid_input(text):
    with pytest.raises(BeverageEntryError):
        entries_service.parse_entry_text(text, SIGLAS)


def test_totals_ignore_deleted_rows_and_sum_storni():
    entries = [
        {"sigla": "C", "quantity": 2},
        {"sigla": "C", "quantity": -1},
        {"sigla": "AL", "quantity": 3, "deleted": True},
        {"sigla": "F", "quantity": 1},
    ]
    totals = entries_service.totals_by_sigla(entries)
    assert totals == {"C": 1, "F": 1}
    assert entries_service.negative_siglas({"C": -1, "F": 0}) == ["C"]


def test_only_the_flaminio_restaurant_account_is_enabled():
    assert entries_service.is_flaminio_restaurant(FLAMINIO)
    assert not entries_service.is_flaminio_restaurant(GRAZIE)
    assert not entries_service.is_flaminio_restaurant({**FLAMINIO, "role": "admin"})
    assert not entries_service.is_flaminio_restaurant(None)


class _Request:
    def __init__(self, headers=None):
        self.headers = headers or {}


def _patch_restaurants(monkeypatch, *restaurants):
    by_id = {r["id"]: r for r in restaurants}

    class Restaurants:
        async def find_one(self, query, _projection=None):
            return by_id.get(query.get("id"))

    monkeypatch.setattr(entries_router, "db", type("Db", (), {"restaurants": Restaurants()})())


def test_access_matrix_for_target_resolution(monkeypatch):
    _patch_restaurants(monkeypatch, FLAMINIO, GRAZIE)

    flaminio_token = {"role": "restaurant", "restaurant_id": "flaminio", "username": "Flaminio"}
    assert _run(entries_router._resolve_target(_Request(), flaminio_token, None)) == "flaminio"

    grazie_token = {"role": "restaurant", "restaurant_id": "grazie", "username": "Grazie"}
    with pytest.raises(HTTPException) as exc:
        _run(entries_router._resolve_target(_Request(), grazie_token, None))
    assert exc.value.status_code == 403

    with pytest.raises(HTTPException) as exc:
        _run(entries_router._resolve_target(_Request(), grazie_token, "flaminio"))
    assert exc.value.status_code == 403

    warehouse_token = {"role": "magazzino", "restaurant_id": "mag", "username": "Magazziniere"}
    with pytest.raises(HTTPException) as exc:
        _run(entries_router._resolve_target(_Request(), warehouse_token, "flaminio"))
    assert exc.value.status_code == 403

    federico = {"role": "supervisor", "restaurant_id": "fed", "username": "Federico"}
    assert _run(entries_router._resolve_target(_Request(), federico, "flaminio")) == "flaminio"
    header_request = _Request({"X-Restaurant-Id": "flaminio"})
    assert _run(entries_router._resolve_target(header_request, federico, None)) == "flaminio"
    with pytest.raises(HTTPException) as exc:
        _run(entries_router._resolve_target(_Request(), federico, "grazie"))
    assert exc.value.status_code == 403


def test_closed_days_are_writable_only_by_federico_and_admin(monkeypatch):
    monkeypatch.setattr(entries_router, "_today_rome_str", lambda: "2026-12-09")
    cashier = {"role": "restaurant", "restaurant_id": "flaminio"}
    entries_router._require_write_date(cashier, "2026-12-09")
    with pytest.raises(HTTPException) as exc:
        entries_router._require_write_date(cashier, "2026-12-08")
    assert exc.value.status_code == 403

    entries_router._require_write_date({"role": "supervisor", "username": "Federico"}, "2026-12-08")
    entries_router._require_write_date({"role": "admin", "username": "Admin"}, "2026-12-08")


def test_dates_cannot_be_malformed_or_in_the_future(monkeypatch):
    monkeypatch.setattr(entries_router, "_today_rome_str", lambda: "2026-12-09")
    assert entries_router._resolve_date(None) == "2026-12-09"
    assert entries_router._resolve_date("2026-12-01") == "2026-12-01"
    for bad in ("09/12/2026", "2026-12-10"):
        with pytest.raises(HTTPException) as exc:
            entries_router._resolve_date(bad)
        assert exc.value.status_code == 400


class _FakeCollection:
    """Collection in memoria sufficiente per create/delete/update del servizio."""

    def __init__(self):
        self.docs = []

    def find(self, query, _projection=None):
        rows = [
            dict(d) for d in self.docs
            if all(d.get(k) == v for k, v in query.items())
        ]

        class Cursor:
            def sort(self_inner, *_args):
                return self_inner

            async def to_list(self_inner, _n):
                return rows

        return Cursor()

    async def insert_one(self, doc):
        self.docs.append(dict(doc))

    async def delete_one(self, query):
        self.docs = [d for d in self.docs if d.get("id") != query.get("id")]

    async def find_one(self, query, _projection=None):
        for d in self.docs:
            if d.get("id") == query.get("id"):
                return dict(d)
        return None

    async def update_one(self, query, update):
        for d in self.docs:
            if d.get("id") != query.get("id"):
                continue
            if "deleted" in query and d.get("deleted") != query["deleted"]:
                continue
            for key, value in update.get("$set", {}).items():
                d[key] = value
            for key in update.get("$unset", {}):
                d.pop(key, None)
            for key, value in update.get("$push", {}).items():
                d.setdefault(key, []).append(value)
            for key, cond in update.get("$pull", {}).items():
                d[key] = [
                    item for item in d.get(key, [])
                    if not all(item.get(k) == v for k, v in cond.items())
                ]


@pytest.fixture
def fake_collection(monkeypatch):
    collection = _FakeCollection()
    monkeypatch.setattr(entries_service, "_collection", lambda: collection)
    return collection


def _create(sigla, qty):
    return _run(entries_service.create_entry(
        "flaminio", "2026-12-09", sigla, sigla, qty, f"{qty} {sigla}", "flaminio", "Flaminio",
    ))


def test_storno_cannot_push_a_sigla_below_zero(fake_collection):
    _create("C", 1)
    _create("C", -1)
    with pytest.raises(BeverageEntryError):
        _create("C", -1)
    totals = entries_service.totals_by_sigla(fake_collection.docs)
    assert totals == {"C": 0}
    assert len(fake_collection.docs) == 2


def test_delete_keeps_audit_and_is_rolled_back_if_it_would_go_negative(fake_collection):
    sale = _create("C", 1)
    _create("C", -1)
    with pytest.raises(BeverageEntryError):
        _run(entries_service.delete_entry(sale, "Flaminio"))
    restored = _run(entries_service.get_entry(sale["id"]))
    assert restored["deleted"] is False
    assert restored["history"] == []

    other = _create("F", 2)
    deleted = _run(entries_service.delete_entry(other, "Flaminio"))
    assert deleted["deleted"] is True
    assert deleted["deleted_by_label"] == "Flaminio"
    assert deleted["history"][-1]["action"] == "cancellazione"
    assert entries_service.totals_by_sigla(fake_collection.docs) == {"C": 0}


def test_update_changes_the_row_and_records_before_after(fake_collection):
    sale = _create("F", 2)
    updated = _run(entries_service.update_entry(sale, "S", "Sprite", 1, "Flaminio"))
    assert (updated["sigla"], updated["quantity"]) == ("S", 1)
    assert updated["history"][-1]["before"] == {"sigla": "F", "quantity": 2}
    assert updated["history"][-1]["after"] == {"sigla": "S", "quantity": 1}

    _create("S", -1)
    with pytest.raises(BeverageEntryError):
        _run(entries_service.update_entry(updated, "F", "Fanta", 1, "Flaminio"))
    rolled_back = _run(entries_service.get_entry(sale["id"]))
    assert (rolled_back["sigla"], rolled_back["quantity"]) == ("S", 1)
    assert len(rolled_back["history"]) == 1


PASTE = ["CARB", "CACIO", "PESTO", "POM"]


def test_detect_beverage_text_routes_only_pure_beverages():
    assert entries_service.detect_beverage_text("3 al", SIGLAS, PASTE) == ("AL", 3)
    assert entries_service.detect_beverage_text("-C", SIGLAS, PASTE) == ("C", -1)
    assert entries_service.detect_beverage_text("1c", SIGLAS, PASTE) == ("C", 1)
    # Senza numero davanti una sigla bevanda resta una comanda per la cucina.
    for text in ("C", "c", "AL", "CARB", "12 CARB", "CARB TA", "CARB C", "C TAVOLO 4", "XX", "0 C", ""):
        assert entries_service.detect_beverage_text(text, SIGLAS, PASTE) is None
    # Sigla presente anche tra le paste: resta una comanda per la cucina.
    assert entries_service.detect_beverage_text("1 B", SIGLAS, PASTE + ["B"]) is None


def _patch_order_guard(monkeypatch, restaurant):
    from app.routers import orders as orders_router

    class Restaurants:
        async def find_one(self, _query, _projection=None):
            return restaurant

    async def catalog(_rid):
        return [{"sigla": s} for s in SIGLAS]

    async def pasta_dict(_rid):
        return {s: 8.0 for s in PASTE}

    monkeypatch.setattr(orders_router, "db", type("Db", (), {"restaurants": Restaurants()})())
    monkeypatch.setattr(orders_router, "_get_beverage_catalog_for", catalog)
    monkeypatch.setattr(orders_router, "_get_pasta_dict_for", pasta_dict)
    return orders_router


def test_flaminio_orders_never_accept_a_beverage(monkeypatch):
    orders_router = _patch_order_guard(monkeypatch, FLAMINIO)
    assert _run(orders_router._is_flaminio_beverage_text("flaminio", "2 C")) is True
    assert _run(orders_router._is_flaminio_beverage_text("flaminio", "CARB TA")) is False

    assert _run(orders_router._is_flaminio_beverage_text("flaminio", "C")) is False
    with pytest.raises(HTTPException) as exc:
        _run(orders_router.create_order(
            orders_router.OrderCreate(description="1 C"),
            {"role": "restaurant", "restaurant_id": "flaminio"},
        ))
    assert exc.value.status_code == 400


def test_other_restaurants_keep_every_text_as_an_order(monkeypatch):
    orders_router = _patch_order_guard(monkeypatch, GRAZIE)
    assert _run(orders_router._is_flaminio_beverage_text("grazie", "C")) is False


def test_sera_from_chat_is_morning_plus_load_minus_waste_minus_sales():
    row = {"mattina": "48", "inUsc": "24", "scarti": "2"}
    assert entries_service.compute_sera_from_chat(row, 10) == "60"
    # Senza conteggi la sera va sotto zero: le vendite restano comunque giuste
    # (mattina + carico - sera - scarti = vendite chat).
    assert entries_service.compute_sera_from_chat(None, 3) == "-3"


class _CountsCollection:
    def __init__(self, docs):
        self.docs = [dict(d) for d in docs]

    def find(self, query, _projection=None):
        rows = [dict(d) for d in self.docs if all(d.get(k) == v for k, v in query.items())]

        class Cursor:
            async def to_list(self_inner, _n):
                return rows

        return Cursor()

    async def update_one(self, query, update, upsert=False):
        for d in self.docs:
            if all(d.get(k) == v for k, v in query.items()):
                d.update(update["$set"])
                return
        self.docs.append({**query, **update["$set"]})


def test_sync_writes_sera_only_on_chat_days(monkeypatch):
    chat = _FakeCollection()
    counts = _CountsCollection([
        {"restaurant_id": "flaminio", "date_rome": "2026-12-09", "sigla": "C", "mattina": "48", "sera": "40"},
        {"restaurant_id": "flaminio", "date_rome": "2026-12-09", "sigla": "AL", "mattina": "30", "scarti": "1"},
    ])
    monkeypatch.setattr(entries_service, "_collection", lambda: chat)
    monkeypatch.setattr(entries_service, "db", type("Db", (), {"beverage_daily_counts": counts})())

    # Nessun invio: si resta al conteggio manuale.
    assert _run(entries_service.sync_sera_from_chat("flaminio", "2026-12-09", SIGLAS)) == []
    assert counts.docs[0]["sera"] == "40"

    chat.docs.append({"id": "1", "restaurant_id": "flaminio", "date_rome": "2026-12-09",
                      "sigla": "C", "quantity": 26, "deleted": False})
    changed = _run(entries_service.sync_sera_from_chat("flaminio", "2026-12-09", SIGLAS))
    by_sigla = {d["sigla"]: d for d in counts.docs}
    assert set(changed) == {"C", "AL"}
    assert (by_sigla["C"]["sera"], by_sigla["C"]["sera_casse"], by_sigla["C"]["sera_sfuse"]) == ("22", "", "22")
    assert by_sigla["AL"]["sera"] == "29"
    assert by_sigla["C"]["sera_from_chat"] is True
    # Le sigle senza conteggi ne vendite non creano righe.
    assert "F" not in by_sigla
    # Seconda passata identica: nessuna scrittura.
    assert _run(entries_service.sync_sera_from_chat("flaminio", "2026-12-09", SIGLAS)) == []


def test_split_order_text_separates_beverages_from_the_pasta_order():
    split = lambda text: entries_service.split_order_text(text, SIGLAS, PASTE)  # noqa: E731
    assert split("CARB 1C") == ("CARB", [("C", 1)])
    assert split("carb 1c c") == ("carb c", [("C", 1)])
    assert split("CARB 2 al tavolo 4") == ("CARB tavolo 4", [("AL", 2)])
    assert split("1b 2c 3al") == ("", [("B", 1), ("C", 2), ("AL", 3)])
    assert split("-C") == ("", [("C", -1)])
    for text in ("carb c", "c", "amat al", "CARB C 21", "0C carb", "tavolo 12"):
        assert split(text)[1] == []


def test_create_entries_is_all_or_nothing(fake_collection):
    names = {s: s for s in SIGLAS}
    created = _run(entries_service.create_entries(
        "flaminio", "2026-12-09", [("C", 2), ("AL", 1)], names, "2C 1AL", "r", "Cassa",
        order_id="o7", order_number=7,
    ))
    assert [(d["sigla"], d["quantity"], d["order_number"]) for d in created] == [("C", 2, 7), ("AL", 1, 7)]
    assert len({d["batch_id"] for d in created}) == 1

    # Uno storno scoperto annulla tutto l'invio, anche le righe valide.
    with pytest.raises(entries_service.BeverageEntryError):
        _run(entries_service.create_entries(
            "flaminio", "2026-12-09", [("F", 1), ("S", -1)], names, "1F -1S", "r", "Cassa",
        ))
    assert sorted(d["sigla"] for d in fake_collection.docs) == ["AL", "C"]


def test_flaminio_orders_reject_mixed_text_with_beverages(monkeypatch):
    orders_router = _patch_order_guard(monkeypatch, FLAMINIO)
    assert _run(orders_router._is_flaminio_beverage_text("flaminio", "CARB 1C")) is True
    assert _run(orders_router._is_flaminio_beverage_text("flaminio", "carb c")) is False
