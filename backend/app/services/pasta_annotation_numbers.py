"""Numbers shown on the first tab of the pasta annotations page."""

from collections import Counter
from typing import Optional

from app.core.pacing import WorkerPace
from app.services.pasta_annotation_counts import NoteVocabulary, PeriodCounts

_TAKE_AWAY = "service_mode:take_away"
_GROUPS = {
    "delivery": ("delivery_platform",),
    "formats": ("pasta_format",),
    "extras": ("extra",),
    "requests": ("preparation_request", "cooking_request", "safety_note"),
}
_TOTAL_KEYS = ("pastas", "take_away", "delivery", "extras", "xl")


def _totals(counts: Counter) -> dict:
    return {key: counts[key] for key in _TOTAL_KEYS}


def _tally(
    counts: PeriodCounts,
    vocabulary: NoteVocabulary,
    restaurant_id: Optional[str],
) -> dict:
    totals = Counter()
    signals = Counter()
    by_restaurant = {}
    by_pasta = {}
    pasta_signals = {}
    pace = WorkerPace(500)
    for (row_restaurant, sigla, xl, note), count in counts.rows.items():
        pace.step()
        keys = vocabulary.read(note)
        dimensions = {signal["dimension"] for signal in keys.values()}
        delivery = "delivery_platform" in dimensions
        row = {"pastas": count}
        if delivery:
            row["delivery"] = count
        elif _TAKE_AWAY in keys:
            # "TA GLOVO" is one delivery, not also a take away.
            row["take_away"] = count
        if "extra" in dimensions:
            row["extras"] = count
        if xl:
            row["xl"] = count
        by_restaurant.setdefault(row_restaurant, Counter()).update(row)
        if restaurant_id and row_restaurant != restaurant_id:
            continue
        totals.update(row)
        by_pasta.setdefault(sigla, Counter()).update(row)
        pasta_counter = pasta_signals.setdefault(sigla, Counter())
        for key in keys:
            signals[key] += count
            pasta_counter[key] += count
    return {
        "totals": totals,
        "signals": signals,
        "by_restaurant": by_restaurant,
        "by_pasta": by_pasta,
        "pasta_signals": pasta_signals,
    }


def build_pasta_annotation_numbers(
    current: PeriodCounts,
    previous: Optional[PeriodCounts],
    *,
    locations_by_id: dict,
    restaurant_id: Optional[str] = None,
    target_aliases: Optional[dict] = None,
    phrase_meanings: Optional[dict] = None,
) -> dict:
    vocabulary = NoteVocabulary(target_aliases or {}, phrase_meanings or {})
    tally = _tally(current, vocabulary, restaurant_id)
    previous_totals = None
    if previous is not None:
        previous_totals = _totals(
            _tally(previous, vocabulary, restaurant_id)["totals"]
        )

    ranked = sorted(
        tally["signals"].items(),
        key=lambda item: (-item[1], vocabulary.signals[item[0]]["label"]),
    )
    groups = {
        name: [
            {"key": key, "label": vocabulary.signals[key]["label"], "count": count}
            for key, count in ranked
            if vocabulary.signals[key]["dimension"] in dimensions
        ]
        for name, dimensions in _GROUPS.items()
    }
    columns = groups["requests"][:2] + groups["extras"][:1]
    corrected = Counter()
    for (row_restaurant, word, sigla), count in current.corrected.items():
        if not restaurant_id or row_restaurant == restaurant_id:
            corrected[(word, sigla)] += count
    unrecognized = (
        current.unrecognized[restaurant_id]
        if restaurant_id
        else sum(current.unrecognized.values())
    )
    return {
        "totals": _totals(tally["totals"]),
        "previous_totals": previous_totals,
        "by_restaurant": sorted(
            (
                {
                    "restaurant_id": item_id,
                    "location": location,
                    **_totals(tally["by_restaurant"].get(item_id) or Counter()),
                }
                for item_id, location in locations_by_id.items()
            ),
            key=lambda item: (-item["pastas"], item["location"]),
        ),
        "groups": groups,
        "pasta_columns": [
            {"key": item["key"], "label": item["label"]} for item in columns
        ],
        "by_pasta": [
            {
                "pasta_sigla": sigla,
                **_totals(counts),
                "signals": {
                    item["key"]: tally["pasta_signals"][sigla][item["key"]]
                    for item in columns
                },
            }
            for sigla, counts in sorted(
                tally["by_pasta"].items(),
                key=lambda item: (-item[1]["pastas"], item[0]),
            )
        ],
        "recognition": {
            "corrected_orders": sum(corrected.values()),
            "corrected_words": [
                {"written": word, "pasta_sigla": sigla, "count": count}
                for (word, sigla), count in corrected.most_common(30)
            ],
            "unrecognized_orders": unrecognized,
        },
    }
