"""Federico's checks: deposit photos against the VERS cell, and roundings."""
import re
from datetime import date, datetime, timedelta, timezone

from app.core.database import db
from app.core.files import build_upload_url
from app.core.time import ROME_TZ, _rome_date_bounds_utc, _rome_date_from_iso
from app.services.closure_notifications import restaurant_locations
from app.services.safe_arithmetic import safe_arithmetic_value
from app.services.vers_html import black_vers_numbers


CHECK_DAYS = 30
# The photo and the number of the same deposit can be written on nearby days.
MATCH_DAYS = 3
# Same limit that colours the cell in "Storico chiusure" (arrCellBackground).
ROUNDING_LIMIT = 5

_TIPS_RE = re.compile(r"\bmanc(?:e|ia)\b", re.IGNORECASE)


def _take_pairs(numbers: list, photos: list, max_days: int, accept) -> list:
    """Pair the closest days first and remove what was paired from the lists."""
    candidates = sorted(
        (
            (abs((photo["day"] - number["day"]).days), n, p)
            for n, number in enumerate(numbers)
            for p, photo in enumerate(photos)
            if accept(number, photo)
        ),
    )
    used_numbers, used_photos, pairs = set(), set(), []
    for distance, n, p in candidates:
        if distance <= max_days and n not in used_numbers and p not in used_photos:
            used_numbers.add(n)
            used_photos.add(p)
            pairs.append((numbers[n], photos[p]))
    numbers[:] = [row for n, row in enumerate(numbers) if n not in used_numbers]
    photos[:] = [row for p, row in enumerate(photos) if p not in used_photos]
    return pairs


def _status(number, photo, today: date) -> str:
    if photo is None:
        recent = number["day"] >= today - timedelta(days=1)
        return "waiting_photo" if recent else "missing_photo"
    if photo["description"]:
        return "described"
    if not photo["read"]:
        return "to_read"
    if photo["amount"] is None:
        return "to_check"
    if number is None:
        return "waiting_number" if photo["day"] >= today else "missing_number"
    return "ok" if photo["amount"] == number["amount"] else "different"


def match_deposits(numbers: list, photos: list, today: date) -> list:
    """One row for every black number and for every photo without a number.

    ``numbers``: ``{"day", "amount"}``. ``photos``: ``{"day", "description",
    "read", "amount"}``, where ``amount`` is ``None`` unless it is certain.
    Photos with a description are never compared: they are only shown when a
    number would otherwise look like it has no photo. Tips are ignored.
    """
    numbers = list(numbers)
    plain = [photo for photo in photos if not photo["description"]]
    described = [
        photo for photo in photos
        if photo["description"] and not _TIPS_RE.search(photo["description"])
    ]
    pairs = _take_pairs(
        numbers, plain, MATCH_DAYS, lambda number, photo: number["amount"] == photo["amount"]
    )
    # A different amount is compared only with a number written at most one day away.
    pairs += _take_pairs(numbers, plain, 1, lambda number, photo: True)
    pairs += _take_pairs(numbers, described, MATCH_DAYS, lambda number, photo: True)
    pairs += [(number, None) for number in numbers]
    pairs += [(None, photo) for photo in plain]
    return [
        {
            "day": (number or photo)["day"],
            "status": _status(number, photo, today),
            "number": number,
            "photo": photo,
        }
        for number, photo in pairs
    ]


async def list_deposit_checks(restaurant_id: str = None, now: datetime = None) -> dict:
    locations = await restaurant_locations()
    selected = restaurant_id if restaurant_id in locations else next(iter(locations), None)
    today = (now or datetime.now(timezone.utc)).astimezone(ROME_TZ).date()
    start = today - timedelta(days=CHECK_DAYS)

    numbers = []
    async for row in db.cash_daily_counts.find(
        {"restaurant_id": selected, "date_rome": {"$gte": start.isoformat()}},
        {"_id": 0, "date_rome": 1, "vers": 1, "vers_color": 1},
    ):
        for amount in black_vers_numbers(row.get("vers"), row.get("vers_color") or ""):
            numbers.append({"day": date.fromisoformat(row["date_rome"]), "amount": amount})

    first_photo, _ = _rome_date_bounds_utc((start - timedelta(days=MATCH_DAYS)).isoformat())
    deposits = await db.versamenti.find(
        {"restaurant_id": selected, "created_at": {"$gte": first_photo}},
        {"_id": 0, "id": 1, "description": 1, "image_file": 1, "created_at": 1},
    ).to_list(500)
    readings = {
        row["_id"]: row
        async for row in db.versamento_readings.find(
            {"_id": {"$in": [deposit["id"] for deposit in deposits]}}
        )
    }
    photos = []
    for deposit in deposits:
        day = _rome_date_from_iso(deposit.get("created_at"))
        if not day or not deposit.get("image_file"):
            continue
        reading = readings.get(deposit["id"])
        photos.append({
            "id": deposit["id"],
            "day": date.fromisoformat(day),
            "description": str(deposit.get("description") or "").strip(),
            "image_file": deposit["image_file"],
            "read": reading is not None,
            "amount": reading["amount"] if reading and reading["certain"] else None,
        })

    items = [
        {
            "date": row["day"].isoformat(),
            "status": row["status"],
            "report_amount": row["number"]["amount"] if row["number"] else None,
            "photo": {
                "id": row["photo"]["id"],
                "date": row["photo"]["day"].isoformat(),
                "url": build_upload_url(row["photo"]["image_file"]),
                "amount": row["photo"]["amount"],
                "description": row["photo"]["description"],
            } if row["photo"] else None,
        }
        for row in match_deposits(numbers, photos, today)
        if row["day"] >= start
    ]
    items.sort(key=lambda item: item["date"], reverse=True)
    return {
        "restaurants": [
            {"id": key, "location": location} for key, location in locations.items()
        ],
        "restaurant_id": selected,
        "days": CHECK_DAYS,
        "items": items,
    }


async def save_deposit_reading(
    versamento_id: str, amount: float = None, certain: bool = False, confirmed: bool = False
) -> bool:
    """Keep the amount read from a photo. Return ``False`` if it cannot be read.

    An amount confirmed by Federico is never replaced by an automatic reading.
    """
    deposit = await db.versamenti.find_one({"id": versamento_id}, {"_id": 0, "description": 1})
    if not deposit or str(deposit.get("description") or "").strip():
        return False
    query = {"_id": versamento_id}
    previous = await db.versamento_readings.find_one(query, {"confirmed": 1})
    if confirmed or not (previous or {}).get("confirmed"):
        await db.versamento_readings.update_one(
            query,
            {"$set": {
                "amount": None if amount is None else round(amount, 2),
                "certain": amount is not None and (certain or confirmed),
                "confirmed": confirmed,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }},
            upsert=True,
        )
    return True


async def list_rounding_checks(now: datetime = None) -> dict:
    locations = await restaurant_locations()
    today = (now or datetime.now(timezone.utc)).astimezone(ROME_TZ).date()
    items = []
    async for row in db.cash_daily_counts.find(
        {
            "restaurant_id": {"$in": list(locations)},
            "date_rome": {
                "$gte": (today - timedelta(days=CHECK_DAYS)).isoformat(),
                "$lt": today.isoformat(),
            },
        },
        {"_id": 0, "restaurant_id": 1, "date_rome": 1, "arr": 1, "comments": 1},
    ):
        value = round(safe_arithmetic_value(row.get("arr", ""), strip_html=True), 2)
        if abs(value) <= ROUNDING_LIMIT:
            continue
        comments = row.get("comments")
        items.append({
            "id": f"{row['restaurant_id']}:{row['date_rome']}",
            "location": locations[row["restaurant_id"]],
            "date": row["date_rome"],
            "value": value,
            "comment": str(
                (comments.get("arr") if isinstance(comments, dict) else "") or ""
            ).strip()[:500],
        })
    items.sort(key=lambda item: item["location"])
    items.sort(key=lambda item: item["date"], reverse=True)
    return {"items": items, "days": CHECK_DAYS, "limit": ROUNDING_LIMIT}
