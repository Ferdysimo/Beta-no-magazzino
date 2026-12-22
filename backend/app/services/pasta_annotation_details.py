"""Written words, phrases and probable orders behind the numbers.

Built from the counts prepared at night: orders are never read here.
"""

from collections import Counter
from typing import Optional

from annotation_semantics import (
    PAGER_GROUP_MAX_GAP_SECONDS,
    PAGER_GROUP_MAX_ORDER_GAP,
    PAGER_GROUPING_RULE_VERSION,
)
from app.core.pacing import WorkerPace
from app.services.pasta_annotation_counts import NoteVocabulary, PeriodCounts
from app.services.pasta_annotation_learning import build_pasta_annotation_suggestions
from app.services.pasta_annotations import (
    PASTA_ANNOTATION_PARSER_VERSION,
    PASTA_ANNOTATION_RULESET_VERSION,
)

# The page stays quick to send and to scroll; the rest are one-off notes.
MAX_LISTED = 200
MAX_EXAMPLES = 5
MAX_GROUP_EXAMPLES = 30
_GROUP_TOTALS = (
    "pager_linked_rows",
    "invalid_timestamp_rows",
    "reconstructed_group_count",
    "multi_pasta_group_count",
    "pasta_rows_in_multi_groups",
)


def _percent(count: int, total: int) -> float:
    return round(count / total * 100, 2) if total else 0


def _new_group(**values) -> dict:
    return {
        **values,
        "count": 0,
        "pasta_counts": Counter(),
        "location_counts": Counter(),
        "pasta_location_counts": {},
        "examples": [],
    }


def _record(group: dict, count: int, example: dict) -> None:
    sigla, location = example["pasta_sigla"], example["location"]
    group["count"] += count
    # Newest rows come first: keep them, plus one for every other pasta.
    if len(group["examples"]) < MAX_EXAMPLES or sigla not in group["pasta_counts"]:
        group["examples"].append(example)
    group["pasta_counts"][sigla] += count
    group["location_counts"][location] += count
    group["pasta_location_counts"].setdefault(sigla, Counter())[location] += count


def _listed(groups: dict) -> list[dict]:
    return [
        {
            **group,
            "pasta_counts": dict(group["pasta_counts"].most_common()),
            "location_counts": dict(group["location_counts"].most_common()),
        }
        for _, group in sorted(
            groups.items(),
            key=lambda item: (-item[1]["count"], item[0]),
        )
    ]


def _grouping(
    counts: PeriodCounts,
    vocabulary: NoteVocabulary,
    locations_by_id: dict,
    restaurant_id: Optional[str],
) -> tuple[dict, Counter]:
    totals = Counter()
    confidence = Counter()
    examples = []
    for row_restaurant, summary in counts.group_summaries:
        if restaurant_id and row_restaurant != restaurant_id:
            continue
        totals.update({key: summary[key] for key in _GROUP_TOTALS})
        confidence.update(summary["confidence_counts"])
        examples += [
            {**item, "location": locations_by_id.get(row_restaurant, row_restaurant)}
            for item in summary["examples"]
        ]
    signal_groups = Counter()
    pace = WorkerPace(500)
    for (row_restaurant, notes), count in counts.note_sets.items():
        pace.step()
        if restaurant_id and row_restaurant != restaurant_id:
            continue
        for key in {key for note in notes for key in vocabulary.read(note)}:
            signal_groups[key] += count
    examples.sort(key=lambda item: item["first_at"], reverse=True)
    group_count = totals["reconstructed_group_count"]
    return {
        "rule_version": PAGER_GROUPING_RULE_VERSION,
        "max_adjacent_gap_seconds": PAGER_GROUP_MAX_GAP_SECONDS,
        "max_adjacent_order_gap": PAGER_GROUP_MAX_ORDER_GAP,
        "authoritative": False,
        **{key: totals[key] for key in _GROUP_TOTALS},
        "average_rows_per_group": (
            round(totals["pager_linked_rows"] / group_count, 2) if group_count else 0
        ),
        "confidence_counts": dict(sorted(confidence.items())),
        "examples": examples[:MAX_GROUP_EXAMPLES],
    }, signal_groups


def build_pasta_annotation_details(
    counts: PeriodCounts,
    *,
    locations_by_id: dict,
    restaurant_id: Optional[str] = None,
    target_aliases: Optional[dict] = None,
    phrase_meanings: Optional[dict] = None,
    dismissed_pair_keys: Optional[set] = None,
) -> dict:
    vocabulary = NoteVocabulary(target_aliases or {}, phrase_meanings or {})
    totals = Counter()
    pasta_counts = Counter()
    signals = {}
    unknowns = {}
    annotations = {}
    pace = WorkerPace(200)
    rows = sorted(
        (
            (key, count)
            for key, count in counts.rows.items()
            if not restaurant_id or key[0] == restaurant_id
        ),
        key=lambda item: (counts.last_day[item[0]], item[0]),
        reverse=True,
    )
    for key, count in rows:
        pace.step()
        row_restaurant, sigla, xl, note = key
        totals["recognized_orders"] += count
        pasta_counts[sigla] += count
        if not note:
            continue
        example = {
            "location": locations_by_id.get(row_restaurant, row_restaurant),
            "business_date": counts.last_day[key],
            "pasta_sigla": sigla,
            "annotation_raw": note,
            **({"xl": True} if xl else {}),
        }
        found = vocabulary.read(note)
        unknown = vocabulary.unknown(note)
        totals["annotated_orders"] += count
        if found:
            totals["orders_with_signals"] += count
            totals[
                "partially_classified_orders" if unknown else "fully_classified_orders"
            ] += count
        if unknown:
            totals["orders_with_unknown_text"] += count
        for signal_key, signal in found.items():
            group = signals.get(signal_key)
            if group is None:
                group = signals[signal_key] = _new_group(
                    signal_key=signal_key,
                    **{
                        name: signal.get(name)
                        for name in ("dimension", "code", "label", "certainty", "target")
                    },
                    source_terms=Counter(),
                )
            for term in signal["source_terms"]:
                group["source_terms"][term] += count
            _record(group, count, example)
        for fragment in set(unknown):
            if fragment not in unknowns:
                unknowns[fragment] = _new_group(fragment=fragment)
            _record(unknowns[fragment], count, example)
        if note not in annotations:
            annotations[note] = _new_group(annotation=note)
        _record(annotations[note], count, example)

    grouping, signal_groups = _grouping(
        counts, vocabulary, locations_by_id, restaurant_id
    )
    listed_signals = [
        {
            **item,
            "reconstructed_group_count": signal_groups[item["signal_key"]],
            "source_terms": [
                {"value": value, "count": count}
                for value, count in item["source_terms"].most_common()
            ],
        }
        for item in _listed(signals)
    ]
    unrecognized = sum(
        count
        for item_id, count in counts.unrecognized.items()
        if not restaurant_id or item_id == restaurant_id
    )
    recognized = totals["recognized_orders"]
    annotated = totals["annotated_orders"]
    return {
        "parser_version": PASTA_ANNOTATION_PARSER_VERSION,
        "ruleset_version": PASTA_ANNOTATION_RULESET_VERSION,
        "summary": {
            "valid_orders": recognized + unrecognized,
            "unrecognized_orders": unrecognized,
            **{
                key: totals[key]
                for key in (
                    "recognized_orders",
                    "annotated_orders",
                    "orders_with_signals",
                    "orders_with_unknown_text",
                    "fully_classified_orders",
                    "partially_classified_orders",
                )
            },
            "pager_linked_orders": grouping["pager_linked_rows"],
            "annotation_rate_percent": _percent(annotated, recognized),
            "semantic_coverage_percent": _percent(
                totals["orders_with_signals"], annotated
            ),
        },
        "pasta_counts": dict(pasta_counts.most_common()),
        "signals": listed_signals[:MAX_LISTED],
        "unknown_fragments": _listed(unknowns)[:MAX_LISTED],
        "annotations": _listed(annotations)[:MAX_LISTED],
        "listed_totals": {
            "signals": len(signals),
            "unknown_fragments": len(unknowns),
            "annotations": len(annotations),
        },
        "grouping": grouping,
        "suggestions": build_pasta_annotation_suggestions(
            listed_signals,
            dismissed_pair_keys=dismissed_pair_keys or (),
        ),
    }
