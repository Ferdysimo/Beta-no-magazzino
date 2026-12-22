import asyncio
from datetime import date, datetime

import pytest
from fastapi import HTTPException

from app.core.time import ROME_TZ
from app.routers import laboratory
from app.services.pasta_annotation_counts import PeriodCounts, count_day_orders
from app.services.pasta_annotation_details import build_pasta_annotation_details
from app.services.pasta_annotation_numbers import build_pasta_annotation_numbers
from app.services.pasta_annotations import recognize_lab_pasta
from app.services.report import _pasta_recognized_sigla
from app.tasks import pasta_annotation_numbers as numbers_task

PRICES = {"CARB": 8, "AMAT": 8, "RAGU": 8, "POM": 7, "PESTO": 8, "CARZUC": 9}
LOCATIONS = {"a": "Grazie", "b": "Flaminio"}


def _period(*orders):
    counts = PeriodCounts()
    counts.add(
        [
            {
                "date_rome": "2026-12-21",
                "restaurants": count_day_orders(
                    [{"restaurant_id": rid, "description": text} for rid, text in orders],
                    {"a": PRICES, "b": PRICES},
                )
            }
        ]
    )
    return counts


@pytest.mark.parametrize(
    ("written", "sigla", "xl"),
    [
        ("CARB TA 12", "CARB", False),
        ("XL CARB TA", "CARB", True),
        ("2 xl carb", "CARB", True),
        ("CARB XL", "CARB", True),
        ("CAAAARB 4", "CARB", False),
        ("RAAGU", "RAGU", False),
        ("POOOM TA", "POM", False),
        ("CABR", "CARB", False),
        ("XL PEEESTO", "PESTO", True),
    ],
)
def test_xl_and_misspelled_pastas_are_recognized_only_here(written, sigla, xl):
    recognized = recognize_lab_pasta(written, PRICES)
    assert (recognized["pasta_sigla"], recognized["xl"]) == (sigla, xl)
    if written not in {"CARB TA 12"}:
        assert _pasta_recognized_sigla(written, PRICES) is None


@pytest.mark.parametrize(
    "written",
    ["", "XL", "TONNO TA", "SPAG CARB", "PIETRO CARB", "CARBONARA", "CARBà", "PO", "12"],
)
def test_other_words_are_never_guessed(written):
    assert recognize_lab_pasta(written, PRICES) is None


def test_ambiguous_misspelling_is_left_out():
    assert recognize_lab_pasta("ABCC", {"ABC": 1, "AABC": 1}) is None


def test_numbers_and_details_count_the_same_orders():
    period = _period(
        ("a", "CARB TA 4"), ("a", "XL CAARB TA 5"), ("b", "AMAT BIC 6"), ("b", "TONNO")
    )
    numbers = build_pasta_annotation_numbers(period, None, locations_by_id=LOCATIONS)
    details = build_pasta_annotation_details(period, locations_by_id=LOCATIONS)
    assert details["summary"]["recognized_orders"] == numbers["totals"]["pastas"] == 3
    assert details["signals"][0]["count"] == numbers["totals"]["take_away"] == 2
    assert [item["fragment"] for item in details["unknown_fragments"]] == ["BIC"]
    assert details["annotations"][0]["pasta_location_counts"] == {"CARB": {"Grazie": 2}}
    assert {item.get("xl") for item in details["annotations"][0]["examples"]} == {
        None, True,
    }


def test_numbers_by_restaurant_pasta_and_request():
    result = build_pasta_annotation_numbers(
        _period(
            ("a", "CARB TA 1"),
            ("a", "CARB TA GLOVO 2"),
            ("a", "CARB DEL PARM"),
            ("a", "CARB NO PARM"),
            ("a", "XL CARB NO PEPE"),
            ("b", "CAARB SPAG"),
            ("b", "AMAT"),
            ("b", "TONNO"),
        ),
        None,
        locations_by_id=LOCATIONS,
    )
    assert result["totals"] == {
        "pastas": 7, "take_away": 1, "delivery": 2, "extras": 1, "xl": 1,
    }
    assert result["previous_totals"] is None
    assert [(r["location"], r["pastas"], r["delivery"]) for r in result["by_restaurant"]] == [
        ("Grazie", 5, 2), ("Flaminio", 2, 0),
    ]
    groups = {
        name: {item["label"]: item["count"] for item in items}
        for name, items in result["groups"].items()
    }
    assert groups == {
        "delivery": {"Deliveroo": 1, "Glovo": 1},
        "formats": {"Spaghetti": 1},
        "extras": {"Parmigiano": 1},
        "requests": {"Senza PARMIGIANO": 1, "Senza PEPE": 1},
    }
    carb = result["by_pasta"][0]
    assert (carb["pasta_sigla"], carb["pastas"], carb["xl"]) == ("CARB", 6, 1)
    assert carb["signals"]["extra:parmigiano"] == 1
    assert result["recognition"] == {
        "corrected_orders": 1,
        "corrected_words": [{"written": "CAARB", "pasta_sigla": "CARB", "count": 1}],
        "unrecognized_orders": 1,
    }


def test_restaurant_filter_keeps_the_comparison_and_the_previous_period():
    result = build_pasta_annotation_numbers(
        _period(("a", "CARB TA"), ("b", "CARB"), ("b", "TONNO")),
        _period(("a", "CARB"), ("b", "CARB TA"), ("b", "CARB TA")),
        locations_by_id=LOCATIONS,
        restaurant_id="b",
    )
    assert result["totals"]["pastas"] == 1
    assert result["totals"]["take_away"] == 0
    assert result["previous_totals"]["take_away"] == 2
    assert len(result["by_restaurant"]) == 2
    assert result["recognition"]["unrecognized_orders"] == 1


def test_a_taught_word_counts_in_days_already_prepared():
    period = _period(("a", "CARB BIC"), ("a", "CARB BIC TA"))
    before = build_pasta_annotation_numbers(period, None, locations_by_id=LOCATIONS)
    after = build_pasta_annotation_numbers(
        period,
        None,
        locations_by_id=LOCATIONS,
        phrase_meanings={"BIC": {"dimension": "extra", "code": "bic", "label": "Bicchiere"}},
    )
    assert before["totals"]["extras"] == 0
    assert after["totals"]["extras"] == 2


@pytest.mark.parametrize(
    ("username", "role"),
    [
        ("Admin", "admin"),
        ("Federico", "supervisor"),
        ("Magazziniere", "warehouse"),
        ("Grazie", "restaurant"),
        ("Simone", "restaurant"),
        (None, None),
    ],
)
def test_numbers_are_reserved_to_simone(username, role):
    with pytest.raises(HTTPException) as error:
        asyncio.run(
            laboratory.get_pasta_annotation_numbers(
                None, None, None, {"username": username, "role": role}
            )
        )
    assert error.value.status_code == 403


def test_scheduler_prepares_missing_days_and_refreshes_the_latest(monkeypatch):
    prepared = []

    async def restaurants(_db):
        return ["a"]

    async def first_day(_db, _ids):
        return date(2026, 12, 10)

    async def missing(_db, start, end):
        assert (start, end) == (date(2026, 12, 10), date(2026, 12, 21))
        return [date(2026, 12, 12), date(2026, 12, 21)]

    async def prepare(_db, day):
        prepared.append(day.day)

    monkeypatch.setattr(numbers_task, "_restaurant_ids", restaurants)
    monkeypatch.setattr(numbers_task, "first_order_day", first_day)
    monkeypatch.setattr(numbers_task, "missing_count_days", missing)
    monkeypatch.setattr(numbers_task, "prepare_day_counts", prepare)
    monkeypatch.setattr(numbers_task, "PAUSE_BETWEEN_DAYS_SECONDS", 0)
    result = asyncio.run(
        numbers_task.prepare_pasta_annotation_numbers(date(2026, 12, 22))
    )
    assert prepared == [21, 20, 19, 12]
    assert result == {"prepared_days": 4}


def test_next_run_is_at_half_past_three_in_rome():
    assert numbers_task.seconds_until_next_run(
        datetime(2026, 12, 22, 3, 0, tzinfo=ROME_TZ)
    ) == 1800
    assert numbers_task.seconds_until_next_run(
        datetime(2026, 12, 22, 3, 30, tzinfo=ROME_TZ)
    ) == 86400
