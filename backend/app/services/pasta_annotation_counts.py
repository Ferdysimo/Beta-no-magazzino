"""Daily counts behind the pasta annotations page.

Each closed day stores how many times every pasta was written with every note,
without its meaning. The vocabulary is applied while reading, so a word taught
today is also counted in the past and no day has to be prepared again.
"""

import json
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from typing import Iterable, Optional

from starlette.concurrency import run_in_threadpool

from annotation_semantics import (
    _description_tail,
    _number_observations,
    _semantic_signals,
    normalize_annotation_text,
    reconstruct_probable_pager_groups,
    semantic_signal_key,
)
from app.core.pacing import WorkerPace
from app.core.time import _rome_date_bounds_utc, _rome_date_from_iso
from app.services.analysis import (
    ANALYSIS_ORDER_SOURCES,
    _analysis_order_identity,
    _normalize_analysis_order_doc,
)
from app.services.pasta_annotations import recognize_lab_pasta
from app.services.report import _get_pasta_dict_for, _pasta_dict_from_snapshot

# Raise it when recognition changes: the scheduler prepares every day again.
PASTA_ANNOTATION_COUNTS_VERSION = 1
READ_CHUNK_DAYS = 14

# Enough for the examples of any period, without copying the orders.
MAX_GROUP_EXAMPLES = 8
_MAX_REMEMBERED_NOTES = 10000


def count_day_orders(orders: Iterable[dict], dictionaries: dict) -> list[dict]:
    """Group one day of orders by restaurant, pasta and written note."""
    by_restaurant = {}
    pace = WorkerPace(50)
    for order in orders:
        pace.step()
        restaurant_id = order["restaurant_id"]
        group = by_restaurant.setdefault(
            restaurant_id,
            {
                "unrecognized": 0,
                "rows": Counter(),
                "corrected": Counter(),
                "observations": [],
            },
        )
        recognized = recognize_lab_pasta(
            order.get("description") or "",
            dictionaries.get(restaurant_id) or {},
        )
        if recognized is None:
            group["unrecognized"] += 1
            continue
        sigla = recognized["pasta_sigla"]
        source = _description_tail(recognized["description"], sigla) or ""
        note = normalize_annotation_text(source)
        group["rows"][(sigla, recognized["xl"], note)] += 1
        if recognized["written_word"]:
            group["corrected"][(recognized["written_word"], sigla)] += 1
        pager, _ = _number_observations(source)
        if pager and pager["grouping_eligible"]:
            group["observations"].append(
                {
                    "restaurant_id": restaurant_id,
                    "business_date": order.get("date_rome"),
                    "occurred_at": order.get("created_at"),
                    "order_number": order.get("order_number"),
                    "pasta_sigla": sigla,
                    "annotation": {"pager": pager, "annotation_normalized": note},
                }
            )
    result = []
    for restaurant_id, group in sorted(by_restaurant.items()):
        grouping = reconstruct_probable_pager_groups(
            group["observations"],
            max_examples=MAX_GROUP_EXAMPLES,
            include_note_sets=True,
        )
        note_sets = grouping.pop("note_sets")
        result.append(
            {
                "restaurant_id": restaurant_id,
                "unrecognized": group["unrecognized"],
                "rows": [
                    [*key, count] for key, count in sorted(group["rows"].items())
                ],
                "corrected": [
                    [*key, count]
                    for key, count in sorted(group["corrected"].items())
                ],
                # Read only by Dettaglio.
                "groups": {
                    "summary": grouping,
                    "note_sets": [
                        [list(notes), count]
                        for notes, count in sorted(note_sets.items())
                        if notes
                    ],
                },
            }
        )
    return result


async def _restaurant_ids(database) -> list[str]:
    restaurants = await database.restaurants.find(
        {"role": "restaurant"},
        {"_id": 0, "id": 1},
    ).to_list(200)
    return [item["id"] for item in restaurants if item.get("id")]


async def first_order_day(database, restaurant_ids: list[str]) -> Optional[date]:
    days = []
    for restaurant_id in restaurant_ids:
        for collection_name, timestamp_field in ANALYSIS_ORDER_SOURCES:
            oldest = await database[collection_name].find_one(
                {"restaurant_id": restaurant_id, timestamp_field: {"$gt": ""}},
                {"_id": 0, timestamp_field: 1},
                sort=[(timestamp_field, 1)],
            )
            day = _rome_date_from_iso((oldest or {}).get(timestamp_field))
            if day:
                days.append(date.fromisoformat(day))
    return min(days) if days else None


async def prepare_day_counts(database, business_date: date) -> dict:
    """Prepare one closed day. Orders are only read."""
    date_rome = business_date.isoformat()
    restaurant_ids = await _restaurant_ids(database)
    start_utc, end_utc = _rome_date_bounds_utc(date_rome)

    dictionaries = {}
    async for cash_doc in database.cash_daily_counts.find(
        {"restaurant_id": {"$in": restaurant_ids}, "date_rome": date_rome},
        {"_id": 0, "restaurant_id": 1, "pasta_dict_snapshot": 1},
    ):
        snapshot = _pasta_dict_from_snapshot(cash_doc.get("pasta_dict_snapshot"))
        if snapshot:
            dictionaries[cash_doc["restaurant_id"]] = snapshot
    for restaurant_id in restaurant_ids:
        if restaurant_id not in dictionaries:
            dictionaries[restaurant_id] = await _get_pasta_dict_for(restaurant_id)

    # Active orders first: one archived meanwhile is seen twice, never lost.
    orders = {}
    for collection_name, timestamp_field in ANALYSIS_ORDER_SOURCES:
        async for raw_order in database[collection_name].find(
            {
                "restaurant_id": {"$in": restaurant_ids},
                timestamp_field: {"$gte": start_utc, "$lt": end_utc},
            },
            {
                "_id": 0,
                "id": 1,
                "restaurant_id": 1,
                timestamp_field: 1,
                "order_number": 1,
                "description": 1,
            },
        ):
            order = _normalize_analysis_order_doc(raw_order, timestamp_field)
            if order:
                orders.setdefault(_analysis_order_identity(order), order)

    counts = await run_in_threadpool(
        count_day_orders,
        list(orders.values()),
        dictionaries,
    )
    await database.lab_pasta_annotation_daily_counts.replace_one(
        {"date_rome": date_rome},
        {
            "date_rome": date_rome,
            "counts_version": PASTA_ANNOTATION_COUNTS_VERSION,
            "prepared_at": datetime.now(timezone.utc),
            "restaurants": counts,
        },
        upsert=True,
    )
    return {"date_rome": date_rome, "orders": len(orders)}


def _date_range(start: date, end: date) -> Iterable[date]:
    for offset in range((end - start).days + 1):
        yield start + timedelta(days=offset)


async def missing_count_days(database, start: date, end: date) -> list[date]:
    if start > end:
        return []
    prepared = {
        item["date_rome"]
        async for item in database.lab_pasta_annotation_daily_counts.find(
            {
                "date_rome": {"$gte": start.isoformat(), "$lte": end.isoformat()},
                "counts_version": PASTA_ANNOTATION_COUNTS_VERSION,
            },
            {"_id": 0, "date_rome": 1},
        )
    }
    return [day for day in _date_range(start, end) if day.isoformat() not in prepared]


class PeriodCounts:
    def __init__(self):
        self.rows = Counter()
        self.last_day = {}
        self.group_summaries = []
        self.note_sets = Counter()
        self.corrected = Counter()
        self.unrecognized = Counter()

    def add(self, days: Iterable[dict]) -> None:
        pace = WorkerPace(1000)
        for day in days:
            for item in day.get("restaurants") or []:
                restaurant_id = item["restaurant_id"]
                self.unrecognized[restaurant_id] += item.get("unrecognized") or 0
                for sigla, xl, note, count in item.get("rows") or []:
                    key = (restaurant_id, sigla, xl, note)
                    self.rows[key] += count
                    self.last_day[key] = day["date_rome"]
                    pace.step()
                for word, sigla, count in item.get("corrected") or []:
                    self.corrected[(restaurant_id, word, sigla)] += count
                groups = item.get("groups")
                if groups:
                    self.group_summaries.append((restaurant_id, groups["summary"]))
                    for notes, count in groups["note_sets"]:
                        self.note_sets[(restaurant_id, tuple(notes))] += count
                        pace.step()


async def load_period_counts(
    database,
    start: date,
    end: date,
    *,
    with_groups: bool = False,
) -> PeriodCounts:
    """Read in blocks, so a whole year never sits in memory at once."""
    counts = PeriodCounts()
    projection = {"_id": 0, "date_rome": 1, "restaurants": 1}
    if not with_groups:
        projection = {
            "_id": 0,
            "date_rome": 1,
            "restaurants.restaurant_id": 1,
            "restaurants.unrecognized": 1,
            "restaurants.rows": 1,
            "restaurants.corrected": 1,
        }
    block_start = start
    while block_start <= end:
        block_end = min(end, block_start + timedelta(days=READ_CHUNK_DAYS - 1))
        days = await database.lab_pasta_annotation_daily_counts.find(
            {
                "date_rome": {
                    "$gte": block_start.isoformat(),
                    "$lte": block_end.isoformat(),
                },
                "counts_version": PASTA_ANNOTATION_COUNTS_VERSION,
            },
            projection,
        ).sort("date_rome", 1).to_list(READ_CHUNK_DAYS)
        await run_in_threadpool(counts.add, days)
        block_start = block_end + timedelta(days=1)
    return counts


class NoteVocabulary:
    """Reads every distinct note once, whatever the number of orders.

    Notes already read stay in memory until the vocabulary changes, so opening
    the page again costs almost nothing.
    """

    _remembered_for = ""
    _remembered = {}

    def __init__(self, target_aliases: dict, phrase_meanings: dict):
        self._target_aliases = target_aliases
        self._phrase_meanings = phrase_meanings
        self._pace = WorkerPace(20)
        signature = json.dumps([target_aliases, phrase_meanings], sort_keys=True)
        if NoteVocabulary._remembered_for != signature:
            NoteVocabulary._remembered_for = signature
            NoteVocabulary._remembered = {}
        self._shared = NoteVocabulary._remembered
        self._notes = {}
        self.signals = {}

    def _parse(self, note: str) -> tuple:
        parsed = self._notes.get(note) or self._shared.get(note)
        if parsed is None:
            signals, unknown, _ = _semantic_signals(
                note,
                self._target_aliases,
                self._phrase_meanings,
            )
            parsed = (
                {semantic_signal_key(signal): signal for signal in signals},
                tuple(unknown),
            )
            if len(self._shared) < _MAX_REMEMBERED_NOTES:
                self._shared[note] = parsed
            self._pace.step()
        self._notes[note] = parsed
        return parsed

    def read(self, note: str) -> dict:
        """Signals of the note by key."""
        signals = self._parse(note)[0]
        for key, signal in signals.items():
            self.signals.setdefault(key, signal)
        return signals

    def unknown(self, note: str) -> tuple:
        return self._parse(note)[1]
