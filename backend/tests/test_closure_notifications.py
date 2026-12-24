from datetime import date, datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.security import verify_token
from app.core.time import ROME_TZ
from app.routers import federico_notifications as router_module
from app.services.closure_notifications import missing_closure, working_day


DAY = date(2026, 12, 18)
LAST_ORDER = datetime(2026, 12, 18, 21, 50, tzinfo=ROME_TZ)


def closure(sent, written=None, kind="Report", second=True):
    return {
        "tipologia": kind,
        "image_file": "a.jpg",
        "piatti_file": "b.jpg" if second else "",
        "created_at": f"{sent}:00+01:00",
        "chiusura_date": f"{written or sent}:00+01:00",
    }


@pytest.mark.parametrize("closures", [
    [closure("2026-12-18T22:01")],
    [closure("2026-12-18T22:01", kind="Piatti")],
    # Two separate closures, one for each photo
    [closure("2026-12-18T22:10", second=False), closure("2026-12-18T22:12", kind="Piatti", second=False)],
    [closure("2026-12-18T23:59")],
    # The one on time counts even if another one follows
    [closure("2026-12-18T22:01"), closure("2026-12-19T01:24")],
])
def test_last_closure_with_both_photos_by_midnight_is_complete(closures):
    assert missing_closure(DAY, LAST_ORDER, closures) is None


def problem(missing=(), late=(), late_at=None, earlier_upload=None):
    return {
        "missing": list(missing), "late": list(late), "late_at": late_at,
        "earlier_upload": earlier_upload,
    }


@pytest.mark.parametrize("sent", [
    # After midnight, with either date
    closure("2026-12-19T00:00"),
    closure("2026-12-19T01:24"),
    closure("2026-12-19T03:02", "2026-12-18T03:02"),
    # The morning after, with the right date
    closure("2026-12-19T10:14", "2026-12-18T22:00"),
])
def test_closure_after_midnight_is_late(sent):
    result = missing_closure(DAY, LAST_ORDER, [closure("2026-12-18T17:13"), sent])

    assert result == problem(late=["report", "piatti"], late_at=sent["created_at"])


def test_one_photo_on_time_and_the_other_late():
    result = missing_closure(DAY, LAST_ORDER, [
        closure("2026-12-18T22:10", second=False),
        closure("2026-12-19T00:40", kind="Piatti", second=False),
    ])

    assert result == problem(late=["piatti"], late_at="2026-12-19T00:40:00+01:00")


def test_no_closure_at_all():
    assert missing_closure(DAY, LAST_ORDER, []) == problem(["report", "piatti"])


def test_afternoon_closure_is_not_enough():
    result = missing_closure(DAY, LAST_ORDER, [closure("2026-12-18T17:13")])

    assert result["missing"] == ["report", "piatti"]
    assert result["earlier_upload"].startswith("2026-12-18T17:13")


def test_afternoon_closure_is_enough_when_the_evening_is_closed():
    last_order = datetime(2026, 12, 18, 16, 20, tzinfo=ROME_TZ)

    assert missing_closure(DAY, last_order, [closure("2026-12-18T16:40")]) is None


def test_closure_sent_after_midnight_belongs_only_to_the_day_before():
    result = missing_closure(DAY, LAST_ORDER, [closure("2026-12-18T01:20")])

    assert result == problem(["report", "piatti"])


@pytest.mark.parametrize(("kind", "missing"), [("Report", ["piatti"]), ("Piatti", ["report"])])
def test_one_photo_missing(kind, missing):
    result = missing_closure(
        DAY, LAST_ORDER, [closure("2026-12-18T17:13"), closure("2026-12-18T22:30", kind=kind, second=False)]
    )

    assert result == problem(missing)


def test_closure_of_another_day_does_not_count():
    result = missing_closure(
        DAY, LAST_ORDER, [closure("2026-12-17T22:30"), closure("2026-12-19T10:00"), closure("2026-12-19T22:30")]
    )

    assert result["missing"] == ["report", "piatti"]


def test_working_day_ends_at_six():
    assert working_day(datetime(2026, 12, 19, 5, 59, tzinfo=ROME_TZ)) == DAY
    assert working_day(datetime(2026, 12, 19, 6, 0, tzinfo=ROME_TZ)) == date(2026, 12, 19)


ACCOUNTS = [
    ("locale", "restaurant", "Flaminio", 403),
    ("magazzino", "magazzino", "Magazziniere", 403),
    ("Federico", "supervisor", "Federico", 200),
    ("altro supervisore", "supervisor", "Altro", 403),
    ("Admin", "admin", "Admin", 403),
    ("Simone", "admin", "Simone", 403),
]


def _client(token=None):
    app = FastAPI()
    app.include_router(router_module.router)
    if token:
        app.dependency_overrides[verify_token] = lambda: token
    return TestClient(app)


@pytest.mark.parametrize(("_name", "role", "username", "status"), ACCOUNTS)
def test_only_federico_reads_the_notifications(monkeypatch, _name, role, username, status):
    calls = []

    async def listed():
        calls.append("list")
        return {"items": [], "unread": 0, "days": 14}

    async def read():
        calls.append("read")

    monkeypatch.setattr(router_module, "list_closure_notifications", listed)
    monkeypatch.setattr(router_module, "mark_closure_notifications_read", read)
    client = _client({"role": role, "username": username})

    assert client.get("/federico/notifications").status_code == status
    assert client.post("/federico/notifications/read").status_code == status
    assert calls == (["list", "read"] if status == 200 else [])


def test_notifications_refuse_anonymous():
    client = _client()
    assert client.get("/federico/notifications").status_code in (401, 403)
    assert client.post("/federico/notifications/read").status_code in (401, 403)
