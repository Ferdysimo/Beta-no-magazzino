"""Closure photos not uploaded by midnight, computed on read."""
from datetime import datetime, time, timedelta, timezone

from app.core.database import db
from app.core.time import ROME_TZ


CHECK_DAYS = 14
# Orders and closures of the night, before 06:00, belong to the day before.
DAY_START = time(6, 0)
# The locali also send an afternoon closure. The one that counts is the last:
# sent after the last order of the day, or shortly before it.
LAST_ORDER_TOLERANCE = timedelta(hours=2)


def _rome(value):
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(ROME_TZ)


def working_day(moment: datetime):
    day = moment.date()
    return day if moment.time() >= DAY_START else day - timedelta(days=1)


def _day_start_utc(day) -> str:
    return datetime.combine(day, DAY_START, ROME_TZ).astimezone(timezone.utc).isoformat()


def _photos(closure: dict) -> set:
    # `piatti_file` holds the second photo, i.e. the type not chosen for the first.
    first, second = (
        ("report", "piatti") if closure.get("tipologia") == "Report" else ("piatti", "report")
    )
    return {
        name
        for name, field in ((first, "image_file"), (second, "piatti_file"))
        if closure.get(field)
    }


def missing_closure(day, last_order: datetime, closures: list):
    """Return what was not uploaded by midnight for one locale and day, or ``None``.

    ``missing`` never arrived, ``late`` arrived after midnight.
    """
    midnight = datetime.combine(day + timedelta(days=1), time(), ROME_TZ)
    on_time = set()
    late = {}
    earlier = []
    for closure in closures:
        uploaded = _rome(closure.get("created_at"))
        if uploaded is None:
            continue
        days = {working_day(uploaded)}
        written = _rome(closure.get("chiusura_date"))
        # A date changed by hand, e.g. last night's closure sent this morning.
        if written and written.date() != uploaded.date():
            days.add(written.date())
        if day not in days:
            continue
        if uploaded >= midnight:
            for name in _photos(closure):
                late[name] = min(late.get(name, uploaded), uploaded)
        elif uploaded >= last_order - LAST_ORDER_TOLERANCE:
            on_time |= _photos(closure)
        else:
            earlier.append(uploaded)
    expected = [name for name in ("report", "piatti") if name not in on_time]
    if not expected:
        return None
    arrived = [name for name in expected if name in late]
    return {
        "missing": [name for name in expected if name not in late],
        "late": arrived,
        "late_at": max(late[name] for name in arrived).isoformat() if arrived else None,
        "earlier_upload": (
            max(earlier).isoformat() if earlier and not on_time and not arrived else None
        ),
    }


async def restaurant_locations() -> dict:
    """Name of every locale by id, in alphabetical order."""
    rows = await db.restaurants.find(
        {"role": "restaurant"}, {"_id": 0, "id": 1, "location": 1, "username": 1}
    ).to_list(200)
    names = {
        row["id"]: row.get("location") or row.get("username") or "Locale"
        for row in rows
        if row.get("id")
    }
    return dict(sorted(names.items(), key=lambda item: item[1]))


async def _last_orders(restaurant_ids: list, start: str, end: str) -> dict:
    """Last order of every locale and working day; no orders means closed."""
    pipeline = [
        {"$match": {
            "restaurant_id": {"$in": restaurant_ids},
            "created_at": {"$gte": start, "$lt": end},
        }},
        {"$group": {
            "_id": {"r": "$restaurant_id", "h": {"$substrCP": ["$created_at", 0, 13]}},
            "last": {"$max": "$created_at"},
        }},
    ]
    result = {}
    for collection in (db.orders, db.archived_orders):
        for row in await collection.aggregate(pipeline).to_list(None):
            moment = _rome(row["last"])
            if moment is None:
                continue
            key = (row["_id"]["r"], working_day(moment))
            result[key] = max(result.get(key, moment), moment)
    return result


async def list_closure_notifications(now: datetime = None) -> dict:
    # A day is checked as soon as it is over, at midnight.
    today = (now or datetime.now(timezone.utc)).astimezone(ROME_TZ).date()
    start = _day_start_utc(today - timedelta(days=CHECK_DAYS))
    locations = await restaurant_locations()
    ids = list(locations)
    last_orders = await _last_orders(ids, start, _day_start_utc(today))
    closures = {}
    async for row in db.chiusure.find(
        {"restaurant_id": {"$in": ids}, "created_at": {"$gte": start}},
        {
            "_id": 0,
            "restaurant_id": 1,
            "tipologia": 1,
            "image_file": 1,
            "piatti_file": 1,
            "chiusura_date": 1,
            "created_at": 1,
        },
    ):
        closures.setdefault(row["restaurant_id"], []).append(row)

    state = await db.federico_notification_state.find_one({"_id": "federico"}) or {}
    read_at = state.get("read_at") or ""
    items = []
    for (restaurant_id, day), last_order in last_orders.items():
        problem = missing_closure(day, last_order, closures.get(restaurant_id, []))
        if problem:
            since = datetime.combine(
                day + timedelta(days=1), time(), ROME_TZ
            ).astimezone(timezone.utc).isoformat()
            items.append({
                "id": f"{restaurant_id}:{day.isoformat()}",
                "location": locations[restaurant_id],
                "date": day.isoformat(),
                **problem,
                "unread": since > read_at,
            })
    items.sort(key=lambda item: item["location"])
    items.sort(key=lambda item: item["date"], reverse=True)
    return {
        "items": items,
        "unread": sum(1 for item in items if item["unread"]),
        "days": CHECK_DAYS,
    }


async def mark_closure_notifications_read() -> None:
    await db.federico_notification_state.update_one(
        {"_id": "federico"},
        {"$set": {"read_at": datetime.now(timezone.utc).isoformat()}},
        upsert=True,
    )
