from datetime import date

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.security import verify_token
from app.routers import federico_notifications as router_module
from app.services.deposit_checks import match_deposits


TODAY = date(2026, 12, 24)


def number(day, amount):
    return {"day": date(2026, 12, day), "amount": amount}


def photo(day, amount=None, read=True, description=""):
    return {
        "day": date(2026, 12, day), "amount": amount, "read": read, "description": description,
    }


def rows(numbers, photos):
    return sorted(
        (
            row["day"].day,
            row["status"],
            row["number"] and row["number"]["amount"],
            row["photo"] and row["photo"]["amount"],
        )
        for row in match_deposits(numbers, photos, TODAY)
    )


@pytest.mark.parametrize("numbers, photos, expected", [
    ([number(10, 1000)], [photo(10, 1000)], [(10, "ok", 1000, 1000)]),
    # The photo arrives up to three days later
    ([number(10, 1000)], [photo(13, 1000)], [(10, "ok", 1000, 1000)]),
    ([number(10, 1000)], [photo(14, 1000)], [
        (10, "missing_photo", 1000, None), (14, "missing_number", None, 1000),
    ]),
    ([number(10, 1000)], [photo(10, 1050)], [(10, "different", 1000, 1050)]),
    ([number(10, 1000)], [photo(10, read=False)], [(10, "to_read", 1000, None)]),
    ([number(10, 1000)], [photo(10)], [(10, "to_check", 1000, None)]),
    ([number(10, 1000)], [], [(10, "missing_photo", 1000, None)]),
    ([number(23, 1000)], [], [(23, "waiting_photo", 1000, None)]),
    ([], [photo(10, 1000)], [(10, "missing_number", None, 1000)]),
    ([], [photo(24, 1000)], [(24, "waiting_number", None, 1000)]),
    ([], [photo(10, read=False)], [(10, "to_read", None, None)]),
])
def test_status_of_a_single_deposit(numbers, photos, expected):
    assert rows(numbers, photos) == expected


def test_equal_amounts_win_over_a_closer_day():
    assert rows(
        [number(10, 1000), number(11, 2000)], [photo(11, 1000), photo(12, 2000)]
    ) == [(10, "ok", 1000, 1000), (11, "ok", 2000, 2000)]


def test_each_photo_covers_a_single_number():
    assert rows([number(10, 1000), number(11, 1000)], [photo(11, 1000)]) == [
        (10, "missing_photo", 1000, None), (11, "ok", 1000, 1000),
    ]


def test_a_far_photo_is_not_the_wrong_photo_of_another_deposit():
    assert rows([number(10, 1000)], [photo(12, 1250)]) == [
        (10, "missing_photo", 1000, None), (12, "missing_number", None, 1250),
    ]


def test_photos_with_a_description_are_shown_but_never_compared():
    assert rows([number(10, 1000)], [photo(10, description="A")]) == [
        (10, "described", 1000, None)
    ]
    # Not needed: the number already has its photo, or there is no number
    assert rows([number(10, 1000)], [photo(10, 1000), photo(10, description="A")]) == [
        (10, "ok", 1000, 1000)
    ]
    assert rows([], [photo(10, description="A")]) == []


@pytest.mark.parametrize("text", ["Mance", "mance totale 50", "MANCIA"])
def test_tips_do_not_count_as_a_deposit_photo(text):
    assert rows([number(10, 1000)], [photo(10, description=text)]) == [
        (10, "missing_photo", 1000, None)
    ]


@pytest.mark.parametrize("role, username, allowed", [
    ("supervisor", "Federico", True),
    ("supervisor", "Altro", False),
    ("admin", "Admin", False),
    ("admin", "Simone", False),
    ("restaurant", "Centro", False),
    ("magazzino", "Magazzino", False),
])
def test_checks_are_only_for_federico(monkeypatch, role, username, allowed):
    async def answer(*args, **kwargs):
        return {"items": []}

    for name in ("list_deposit_checks", "list_rounding_checks", "save_deposit_reading"):
        monkeypatch.setattr(router_module, name, answer)
    app = FastAPI()
    app.include_router(router_module.router)
    app.dependency_overrides[verify_token] = lambda: {"role": role, "username": username}
    client = TestClient(app)
    expected = 200 if allowed else 403
    assert client.get("/federico/deposit-checks").status_code == expected
    assert client.get("/federico/rounding-checks").status_code == expected
    assert client.put(
        "/federico/deposit-checks/x", json={"amount": 100, "certain": True}
    ).status_code == expected


def test_anonymous_is_refused():
    app = FastAPI()
    app.include_router(router_module.router)
    client = TestClient(app)
    for response in (
        client.get("/federico/deposit-checks"),
        client.get("/federico/rounding-checks"),
        client.put("/federico/deposit-checks/x", json={"amount": 100}),
    ):
        assert response.status_code in (401, 403)


@pytest.mark.parametrize("body, status", [
    ({"amount": None, "confirmed": True}, 400),
    ({"amount": -5}, 422),
    ({"amount": 0}, 422),
    ({"amount": 100001}, 422),
])
def test_a_wrong_amount_is_refused(body, status):
    app = FastAPI()
    app.include_router(router_module.router)
    app.dependency_overrides[verify_token] = lambda: {"role": "supervisor", "username": "Federico"}
    assert TestClient(app).put("/federico/deposit-checks/x", json=body).status_code == status
