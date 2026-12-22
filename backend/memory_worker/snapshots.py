from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from typing import Iterable, Optional
from zoneinfo import ZoneInfo

from annotation_semantics import (
    ANNOTATION_PARSER_VERSION,
    ANNOTATION_RULESET_VERSION,
    PAGER_GROUPING_RULE_VERSION,
    extract_pasta_annotation,
    reconstruct_probable_pager_groups,
    semantic_signal_key,
)

from .config import MemorySettings
from .context import CONTEXT_VERSION, build_calendar_context
from .sources import (
    CONFIGURATION_STREAMS,
    DOCUMENT_STREAMS,
    ORDER_STREAMS,
    REPORT_STREAMS,
    WAREHOUSE_STREAMS,
    pasta_annotation_meanings_from_documents,
)
from .sources.cycles import first_scan_complete
from .stores import MemoryMongoStore
from .stores.mongo import classify_authenticated_roles

ROME_TZ = ZoneInfo("Europe/Rome")
SNAPSHOT_VERSION = 4
MAX_FACTS_PER_DOMAIN = 10000
# Ieri si ricalcola ogni ora; negli altri turni tocca, una alla volta, alle
# giornate passate: cosi entrano anche Report e fatture corretti dopo.
LAST_DAY_REFRESH = timedelta(hours=1)
ALL_STREAMS = (
    *ORDER_STREAMS,
    *REPORT_STREAMS,
    *WAREHOUSE_STREAMS,
    *DOCUMENT_STREAMS,
    *CONFIGURATION_STREAMS,
)


def _closed_business_date(value: Optional[str] = None) -> str:
    if value:
        parsed = date.fromisoformat(value)
    else:
        parsed = datetime.now(ROME_TZ).date() - timedelta(days=1)
    if parsed >= datetime.now(ROME_TZ).date():
        raise ValueError("Gli snapshot automatici accettano solo giornate chiuse")
    return parsed.isoformat()


async def _next_automatic_business_date(
    store: MemoryMongoStore,
    *,
    epoch: dict,
    today_rome: Optional[date] = None,
    now: Optional[datetime] = None,
    missing_only: bool = False,
) -> Optional[str]:
    current_time = now or datetime.now(timezone.utc)
    today = today_rome or datetime.now(ROME_TZ).date()
    first_date = epoch["activated_at"].astimezone(ROME_TZ).date()
    last_closed = today - timedelta(days=1)
    if first_date > last_closed:
        return None
    existing = await store.read_memory_documents(
        "memory_daily_snapshots",
        {
            "epoch_id": epoch["id"],
            "scope_type": "warehouse_global",
            "scope_id": "warehouse",
            "is_current": True,
        },
        {"_id": 0, "business_date": 1, "last_recomputed_at": 1},
        limit=10000,
    )
    never = datetime.min.replace(tzinfo=timezone.utc)
    built_dates = {
        item["business_date"]: item.get("last_recomputed_at") or never
        for item in existing
        if item.get("business_date")
    }
    candidate = first_date
    while candidate <= last_closed:
        if candidate.isoformat() not in built_dates:
            return candidate.isoformat()
        candidate += timedelta(days=1)
    if missing_only:
        return None
    last_day = last_closed.isoformat()
    if current_time - built_dates[last_day] >= LAST_DAY_REFRESH:
        return last_day
    return min(
        (
            business_date
            for business_date in built_dates
            if first_date.isoformat() <= business_date <= last_day
        ),
        key=lambda business_date: (built_dates[business_date], business_date),
    )


async def _streams_never_completed(
    store: MemoryMongoStore,
    *,
    epoch: dict,
) -> list[str]:
    rows = await store.read_memory_documents(
        "memory_watermarks",
        {"epoch_id": epoch["id"]},
        {"_id": 0},
    )
    watermarks = {row["source"]: row for row in rows if row.get("source")}
    return [
        stream.key
        for stream in ALL_STREAMS
        if not first_scan_complete(watermarks.get(stream.key) or {})
    ]


def _date_end_utc(business_date: str) -> datetime:
    parsed = date.fromisoformat(business_date)
    return datetime.combine(
        parsed + timedelta(days=1),
        time.min,
        tzinfo=ROME_TZ,
    ).astimezone(timezone.utc)


def _state_at_end_of_day(query: dict, business_date: str) -> dict:
    day_end = _date_end_utc(business_date)
    return {
        **query,
        "valid_from": {"$lt": day_end},
        "$or": [
            {"valid_to": None},
            {"valid_to": {"$gte": day_end}},
        ],
    }


def _fact_reference(collection: str, fact: dict) -> dict:
    return {
        "collection": collection,
        "fact_id": fact.get("id"),
        "fact_kind": fact.get("fact_kind"),
        "raw_version_id": fact.get("raw_version_id"),
        "source_id": fact.get("source_id"),
    }


def _fact_references(collection: str, facts: Iterable[dict]) -> list[dict]:
    return [_fact_reference(collection, fact) for fact in facts]


def _coverage_for_domain(
    watermarks: dict[str, dict],
    stream_keys: Iterable[str],
    *,
    day_end: datetime,
) -> dict:
    stream_keys = list(stream_keys)
    missing = []
    incomplete = []
    stale = []
    for key in stream_keys:
        watermark = watermarks.get(key)
        if not watermark:
            missing.append(key)
            continue
        if "cycle_complete" in watermark:
            # Conta l'ultimo giro finito, non quello in corso: deve essere
            # iniziato a giornata chiusa per averla letta tutta.
            cycle_start = watermark.get("last_complete_cycle_started_at")
            if not isinstance(cycle_start, datetime) or cycle_start < day_end:
                incomplete.append(key)
        success = watermark.get("last_success_at")
        if not isinstance(success, datetime) or success < day_end:
            stale.append(key)
    return {
        "status": (
            "covered" if not missing and not incomplete and not stale else "partial"
        ),
        "expected_streams": stream_keys,
        "missing_watermarks": missing,
        "incomplete_cycles": incomplete,
        "stale_watermarks": stale,
    }


def _paste_summary(cash: Optional[dict]) -> dict:
    if not cash:
        return {
            "status": "missing",
            "total_count": None,
            "recognized_count": None,
            "manual_count": None,
            "missing_price_count": None,
            "by_code": {},
            "total_value_cents": None,
        }
    paste = cash.get("paste") or {}
    lines = paste.get("lines") or []
    by_code = Counter(
        line["recognized_sigla"] for line in lines if line.get("recognized_sigla")
    )
    return {
        "status": "available",
        "total_count": paste.get("total_count"),
        "recognized_count": paste.get("recognized_count"),
        "manual_count": sum(
            1 for line in lines if line.get("price_source") == "manual"
        ),
        "missing_price_count": paste.get("missing_price_count"),
        "by_code": dict(sorted(by_code.items())),
        "total_value_cents": paste.get("operational_total_cents"),
        "dictionary": paste.get("dictionary") or {},
    }


def _beverage_summary(
    facts: list[dict],
    *,
    expected_codes: set[str],
) -> dict:
    rows = {}
    revenue = 0
    unknown_revenue = []
    for fact in facts:
        code = str(fact.get("beverage_code") or fact.get("sigla") or "").strip().upper()
        if not code:
            continue
        rows[code] = {
            "sold_quantity_decimal": fact.get("sold_quantity_decimal"),
            "revenue_cents": fact.get("revenue_cents"),
            "unit_price_cents": fact.get("unit_price_cents"),
            "price_source": (fact.get("quality") or {}).get("price_source"),
            "waste": ((fact.get("inventory_fields") or {}).get("scarti")),
        }
        if fact.get("revenue_cents") is None:
            unknown_revenue.append(code)
        else:
            revenue += int(fact["revenue_cents"])
    observed_codes = set(rows)
    if not rows:
        status = "missing"
    elif unknown_revenue:
        status = "partial"
    else:
        status = "complete"
    return {
        "status": status,
        "expected_codes": sorted(expected_codes),
        "observed_codes": sorted(observed_codes),
        # Una sigla non scritta non blocca il totale: anche il Report la salta.
        "missing_codes": sorted(expected_codes - observed_codes),
        "unknown_revenue_codes": sorted(unknown_revenue),
        "rows": dict(sorted(rows.items())),
        "observed_revenue_cents": revenue,
    }


def _spicci_summary(cash: Optional[dict]) -> dict:
    """Spicci vuoti in un Report compilato: nessun rotolo aperto quel giorno."""
    if not cash or not cash.get("report_compiled"):
        return {
            "status": "report_not_compiled",
            "total_cents": None,
            "opened_by_denomination": {},
        }
    spicci = cash.get("spicci") or {}
    total = int(spicci.get("total_cents") or 0)
    return {
        "status": "opened" if total else "none_opened",
        "total_cents": total,
        "opened_by_denomination": {
            field: row.get("opened_decimal")
            for field, row in (spicci.get("rows") or {}).items()
        },
    }


def _documents_summary(documents: list[dict]) -> dict:
    invoices = [
        item for item in documents if item.get("fact_kind") == "invoice_state"
    ]
    deposits = [
        item for item in documents if item.get("fact_kind") == "deposit_state"
    ]
    closings = [
        item for item in documents if item.get("fact_kind") == "closing_state"
    ]
    amounts = [
        int(item["amount_cents"])
        for item in invoices
        if item.get("amount_cents") is not None
    ]
    return {
        "invoices": {
            "count": len(invoices),
            "by_supplier": dict(sorted(Counter(
                str(item.get("supplier_name") or "") for item in invoices
            ).items())),
            "amount_recorded_count": len(amounts),
            "recorded_amount_cents": sum(amounts) if amounts else None,
        },
        "deposits": {"count": len(deposits)},
        "closings": {
            "count": len(closings),
            "by_type": dict(sorted(Counter(
                str(item.get("closing_type") or "") for item in closings
            ).items())),
        },
    }


def _valid_order_states(
    states: list[dict],
    deletions: list[dict],
) -> list[dict]:
    deleted_entities = {
        item.get("entity_key") for item in deletions if item.get("entity_key")
    }
    return [item for item in states if item.get("entity_key") not in deleted_entities]


def _orders_summary(
    states: list[dict],
    deletions: list[dict],
    modifications: list[dict],
) -> dict:
    valid = _valid_order_states(states, deletions)
    deleted_entities = {
        item.get("entity_key") for item in deletions if item.get("entity_key")
    }
    status_counts = Counter(str(item.get("status") or "unknown") for item in valid)
    return {
        "valid_count": len(valid),
        "deleted_count": len(deleted_entities),
        "modification_event_count": len(modifications),
        "status_counts": dict(sorted(status_counts.items())),
        "quality": {
            "deletions_excluded_from_valid_count": True,
            "modification_business_date_may_use_event_time": True,
        },
    }


def _annotation_summary(
    states: list[dict],
    deletions: list[dict],
    *,
    pasta_codes: Optional[Iterable[str]] = None,
    target_aliases: Optional[dict[str, str]] = None,
    phrase_meanings: Optional[dict[str, dict]] = None,
    dictionary_source: str = "worker_default_codes",
) -> dict:
    valid = _valid_order_states(states, deletions)
    recognized = []
    for item in valid:
        annotation = (
            extract_pasta_annotation(
                item.get("description") or "",
                pasta_codes,
                target_aliases=target_aliases,
                phrase_meanings=phrase_meanings,
            )
            if pasta_codes is not None
            else item.get("pasta_annotation")
        )
        if isinstance(annotation, dict):
            recognized.append((item, annotation))
    text_rows = [
        item for item in recognized if (item[1].get("annotation_normalized") or "")
    ]
    signal_counts = Counter()
    signal_metadata = {}
    signal_pasta_counts = defaultdict(Counter)
    unknown_counts = Counter()
    semantic_status_counts = Counter()
    observations = []

    for state, annotation in recognized:
        semantic_status_counts[str(annotation.get("semantic_status") or "unknown")] += 1
        pasta_sigla = str(annotation.get("pasta_sigla") or "")
        for signal in annotation.get("signals") or []:
            key = semantic_signal_key(signal)
            signal_counts[key] += 1
            signal_pasta_counts[key][pasta_sigla] += 1
            signal_metadata.setdefault(
                key,
                {
                    "signal_key": key,
                    "dimension": signal.get("dimension"),
                    "code": signal.get("code"),
                    "label": signal.get("label"),
                    "certainty": signal.get("certainty"),
                    "target": signal.get("target"),
                },
            )
        unknown_counts.update(set(annotation.get("unknown_fragments") or []))
        observations.append(
            {
                "restaurant_id": state.get("restaurant_id"),
                "business_date": state.get("business_date"),
                "occurred_at": state.get("occurred_at"),
                "order_number": state.get("order_number"),
                "order_id": state.get("order_id"),
                "pasta_sigla": pasta_sigla,
                "annotation": annotation,
            }
        )

    grouping = reconstruct_probable_pager_groups(
        observations,
        max_examples=5,
    )
    signals = []
    for key, count in signal_counts.most_common():
        signals.append(
            {
                **signal_metadata[key],
                "pasta_row_count": count,
                "reconstructed_group_count": (
                    grouping["signal_group_counts"].get(key, 0)
                ),
                "by_pasta": dict(signal_pasta_counts[key].most_common()),
            }
        )

    return {
        "parser_version": ANNOTATION_PARSER_VERSION,
        "ruleset_version": ANNOTATION_RULESET_VERSION,
        "valid_order_count": len(valid),
        "recognized_pasta_row_count": len(recognized),
        "text_annotation_row_count": len(text_rows),
        "signalized_row_count": sum(
            1 for _, annotation in recognized if (annotation.get("signals") or [])
        ),
        "unknown_text_row_count": sum(
            1
            for _, annotation in recognized
            if (annotation.get("unknown_fragments") or [])
        ),
        "semantic_status_counts": dict(sorted(semantic_status_counts.items())),
        "signals": signals,
        "unknown_fragments": [
            {"fragment": fragment, "pasta_row_count": count}
            for fragment, count in unknown_counts.most_common()
        ],
        "pager_groups": grouping,
        "quality": {
            "final_valid_state_only": True,
            "deleted_orders_excluded": True,
            "pasta_dictionary_source": dictionary_source,
            "restaurant_dictionary_overrides_applied": (
                dictionary_source == "restaurant_override"
            ),
            "human_confirmed_alias_count": len(target_aliases or {}),
            "taught_meaning_count": len(phrase_meanings or {}),
            "raw_descriptions_replayable": True,
            "pager_groups_authoritative": False,
        },
    }


def _request_summary(
    states: list[dict],
    disappearances: list[dict],
    movements: list[dict],
) -> dict:
    statuses = Counter(str(item.get("status") or "unknown") for item in states)
    requested = defaultdict(int)
    fulfilled = defaultdict(int)
    durations = []
    for state in states:
        fulfilled_state = (state.get("logistics") or {}).get(
            "fulfilled_to_location",
            False,
        )
        for item in state.get("items") or []:
            product_id = str(item.get("product_id") or "")
            quantity = int(item.get("requested_quantity") or 0)
            requested[product_id] += quantity
            if fulfilled_state:
                fulfilled[product_id] += quantity
        created_at = state.get("created_at")
        evasa_at = state.get("evasa_at")
        if isinstance(created_at, datetime) and isinstance(evasa_at, datetime):
            durations.append(max(0, int((evasa_at - created_at).total_seconds())))
    movement_delta = defaultdict(int)
    for movement in movements:
        movement_delta[str(movement.get("product_id") or "")] += int(
            movement.get("quantity_delta") or 0
        )
    return {
        "current_request_count": len(states),
        "physically_deleted_count": len(disappearances),
        "status_counts": dict(sorted(statuses.items())),
        "requested_by_product": dict(sorted(requested.items())),
        "fulfilled_by_product": dict(sorted(fulfilled.items())),
        "stock_delta_by_product": dict(sorted(movement_delta.items())),
        "average_fulfillment_seconds": (
            round(sum(durations) / len(durations)) if durations else None
        ),
        "quality": {
            "fulfilled_is_logistics_not_real_consumption": True,
            "deleted_reason_available": False,
        },
    }


async def _read(
    store: MemoryMongoStore,
    collection: str,
    query: dict,
    *,
    sort: Optional[list[tuple[str, int]]] = None,
    limit: int = MAX_FACTS_PER_DOMAIN,
) -> list[dict]:
    return await store.read_memory_documents(
        collection,
        query,
        {"_id": 0},
        sort=sort,
        limit=limit,
    )


async def _restaurant_snapshot(
    store: MemoryMongoStore,
    *,
    epoch: dict,
    business_date: str,
    restaurant_id: str,
    configuration: Optional[dict],
    pasta_dictionary: Optional[dict],
    default_pasta_rule: Optional[dict],
    annotation_rule: Optional[dict],
    annotation_aliases: Optional[dict[str, str]],
    annotation_meanings: Optional[dict[str, dict]],
    context_id: str,
    watermarks: dict[str, dict],
    expected_beverage_codes: set[str],
    captured_at: datetime,
) -> tuple[dict, list[dict]]:
    common = {
        "epoch_id": epoch["id"],
        "restaurant_id": restaurant_id,
        "business_date": business_date,
    }
    cash_rows = await _read(
        store,
        "memory_report_facts",
        {
            **common,
            "fact_kind": "cash_daily_state",
            "valid_to": None,
        },
        sort=[("valid_from", -1)],
        limit=2,
    )
    cash = cash_rows[0] if cash_rows else None
    beverages = await _read(
        store,
        "memory_report_facts",
        {
            **common,
            "fact_kind": "beverage_daily_state",
            "valid_to": None,
        },
    )
    audit = await _read(
        store,
        "memory_report_facts",
        {
            **common,
            "fact_kind": "report_audit_event",
        },
    )
    order_states = await _read(
        store,
        "memory_order_facts",
        {
            **common,
            "fact_kind": "order_state",
            "valid_to": None,
        },
    )
    order_deletions = await _read(
        store,
        "memory_order_facts",
        {
            **common,
            "fact_kind": "order_deleted",
        },
    )
    order_modifications = await _read(
        store,
        "memory_order_facts",
        {
            **common,
            "fact_kind": "order_modified",
        },
    )
    requests = await _read(
        store,
        "memory_warehouse_facts",
        {
            **common,
            "fact_kind": "request_state",
            "valid_to": None,
        },
    )
    request_disappearances = await _read(
        store,
        "memory_warehouse_facts",
        {
            **common,
            "fact_kind": "source_state_disappeared",
            "state_fact_kind": "request_state",
        },
    )
    request_ids = {
        item.get("request_id")
        for item in [*requests, *request_disappearances]
        if item.get("request_id")
    }
    request_movements = (
        await _read(
            store,
            "memory_warehouse_facts",
            {
                "epoch_id": epoch["id"],
                "business_date": business_date,
                "fact_kind": "stock_movement_event",
                "reference.type": "richiesta",
                "reference.id": {"$in": sorted(request_ids)},
            },
        )
        if request_ids
        else []
    )
    beverage_loads = await _read(
        store,
        "memory_warehouse_facts",
        {
            **common,
            "fact_kind": "beverage_load_state",
            "valid_to": None,
        },
    )
    documents = await _read(
        store,
        "memory_document_facts",
        {
            **common,
            "fact_kind": {"$ne": "source_state_disappeared"},
            "valid_to": None,
        },
        sort=[("fact_kind", 1), ("source_id", 1)],
    )

    if pasta_dictionary is not None:
        annotation_pasta_codes = {
            str(item.get("code") or "").strip().upper()
            for item in pasta_dictionary.get("entries") or []
            if item.get("code")
        }
        annotation_dictionary_source = "restaurant_override"
    elif default_pasta_rule is not None:
        annotation_pasta_codes = {
            str(item.get("code") or "").strip().upper()
            for item in default_pasta_rule.get("entries") or []
            if item.get("code")
        }
        annotation_dictionary_source = "worker_default_rule"
    else:
        annotation_pasta_codes = None
        annotation_dictionary_source = "worker_default_codes"

    beverage_summary = _beverage_summary(
        beverages,
        expected_codes=expected_beverage_codes,
    )
    cash_before_beverages = cash.get("cash_before_beverages_cents") if cash else None
    # Stessa somma del Report: senza righe bevande la cassa sera resta valida.
    cash_sera = None
    if (
        cash_before_beverages is not None
        and beverage_summary["status"] != "partial"
    ):
        cash_sera = int(cash_before_beverages) + int(
            beverage_summary["observed_revenue_cents"]
        )
    report_compiled = bool((cash or {}).get("report_compiled"))
    orders_summary = _orders_summary(
        order_states,
        order_deletions,
        order_modifications,
    )
    had_activity = bool(orders_summary["valid_count"] or report_compiled)

    day_end = _date_end_utc(business_date)
    domain_coverage = {
        "orders": _coverage_for_domain(
            watermarks,
            (stream.key for stream in ORDER_STREAMS),
            day_end=day_end,
        ),
        "report": _coverage_for_domain(
            watermarks,
            (stream.key for stream in REPORT_STREAMS),
            day_end=day_end,
        ),
        "warehouse": _coverage_for_domain(
            watermarks,
            (stream.key for stream in WAREHOUSE_STREAMS),
            day_end=day_end,
        ),
        "documents": _coverage_for_domain(
            watermarks,
            (stream.key for stream in DOCUMENT_STREAMS),
            day_end=day_end,
        ),
        "configuration": _coverage_for_domain(
            watermarks,
            (stream.key for stream in CONFIGURATION_STREAMS),
            day_end=day_end,
        ),
    }
    gaps = []
    if configuration is None:
        gaps.append(
            {
                "code": "restaurant_configuration_missing",
                "severity": "error",
                "details": {},
            }
        )
    # Locale chiuso (niente comande e niente Report): non manca nulla.
    if had_activity and not report_compiled:
        gaps.append(
            {
                "code": "cash_daily_missing",
                "severity": "error",
                "details": {"row_present": cash is not None},
            }
        )
    if report_compiled and beverage_summary["status"] == "missing":
        gaps.append(
            {
                "code": "beverage_daily_missing",
                "severity": "warning",
                "details": {},
            }
        )
    if beverage_summary["status"] == "partial":
        gaps.append(
            {
                "code": "beverage_daily_partial",
                "severity": "warning",
                "details": {
                    "unknown_revenue_codes": beverage_summary["unknown_revenue_codes"],
                },
            }
        )
    for domain, coverage in domain_coverage.items():
        if coverage["status"] != "covered":
            gaps.append(
                {
                    "code": f"{domain}_coverage_partial",
                    "severity": "warning",
                    "details": coverage,
                }
            )
    activation = epoch["activated_at"].astimezone(ROME_TZ)
    if activation.date().isoformat() == business_date and activation.time() > time.min:
        gaps.append(
            {
                "code": "epoch_started_during_business_day",
                "severity": "warning",
                "details": {"activated_at": activation.isoformat()},
            }
        )
    coverage_status = "complete" if not gaps else "partial"

    source_facts = [
        *_fact_references(
            "memory_configuration_versions", [configuration] if configuration else []
        ),
        *_fact_references(
            "memory_configuration_versions",
            [pasta_dictionary] if pasta_dictionary else [],
        ),
        *_fact_references(
            "memory_configuration_versions",
            [default_pasta_rule] if default_pasta_rule else [],
        ),
        *_fact_references(
            "memory_configuration_versions",
            [annotation_rule] if annotation_rule else [],
        ),
        *_fact_references("memory_report_facts", cash_rows),
        *_fact_references("memory_report_facts", beverages),
        *_fact_references("memory_report_facts", audit),
        *_fact_references("memory_order_facts", order_states),
        *_fact_references("memory_order_facts", order_deletions),
        *_fact_references("memory_order_facts", order_modifications),
        *_fact_references("memory_warehouse_facts", requests),
        *_fact_references("memory_warehouse_facts", request_disappearances),
        *_fact_references("memory_warehouse_facts", request_movements),
        *_fact_references("memory_warehouse_facts", beverage_loads),
        *_fact_references("memory_document_facts", documents),
    ]
    snapshot = {
        "snapshot_version": SNAPSHOT_VERSION,
        "scope": {
            "type": "restaurant",
            "id": restaurant_id,
            "name": (
                (configuration or {}).get("location")
                or (configuration or {}).get("username")
                or restaurant_id
            ),
        },
        "business_date": business_date,
        "context_id": context_id,
        "day_status": "activity" if had_activity else "no_activity",
        "configuration": {
            "available": configuration is not None,
            "fact_id": (configuration or {}).get("id"),
            "location": (configuration or {}).get("location"),
            "boiler_count": (configuration or {}).get("boiler_count"),
            "report_code": (configuration or {}).get("report_code"),
            "pasta_dictionary_fact_id": (pasta_dictionary or {}).get("id"),
            "pasta_annotation_alias_count": len(annotation_aliases or {}),
            "pasta_annotation_meaning_count": len(annotation_meanings or {}),
        },
        "orders": orders_summary,
        "pasta_annotations": _annotation_summary(
            order_states,
            order_deletions,
            pasta_codes=annotation_pasta_codes,
            target_aliases=annotation_aliases,
            phrase_meanings=annotation_meanings,
            dictionary_source=annotation_dictionary_source,
        ),
        "paste": _paste_summary(cash),
        "cash": {
            "status": "available" if cash else "missing",
            "report_compiled": report_compiled,
            "fields_cents": {
                field: value.get("value_cents")
                for field, value in ((cash or {}).get("cash_fields") or {}).items()
                if value.get("status") == "valid"
            },
            "cash_base_cents": (cash or {}).get("cash_base_cents"),
            "spicci": _spicci_summary(cash),
            "cassetto_total_cents": (
                ((cash or {}).get("cassetto") or {}).get("stock_total_cents")
            ),
            "cash_before_beverages_cents": cash_before_beverages,
            "cash_sera_cents": cash_sera,
            "cash_sera_status": (
                "complete" if cash_sera is not None else "unavailable"
            ),
        },
        "beverages": beverage_summary,
        "documents": _documents_summary(documents),
        "report_audit": {
            "event_count": len(audit),
            "manual_change_count": sum(
                int(item.get("changes_count") or 1) for item in audit
            ),
        },
        "warehouse": {
            "requests": _request_summary(
                requests,
                request_disappearances,
                request_movements,
            ),
            "beverage_load_count": len(beverage_loads),
        },
        "coverage": {
            "status": coverage_status,
            "domains": domain_coverage,
            "gap_codes": [item["code"] for item in gaps],
        },
        "provenance": {
            "context_id": context_id,
            "source_fact_count": len(source_facts),
            "source_facts": source_facts,
            "rules": [
                {"name": "snapshot", "version": SNAPSHOT_VERSION},
                {"name": "calendar_context", "version": CONTEXT_VERSION},
                {"name": "cash_sera", "version": 2},
                {"name": "spicci_empty_means_zero", "version": 1},
                {
                    "name": "pasta_annotation_parser",
                    "version": ANNOTATION_PARSER_VERSION,
                },
                {
                    "name": "pasta_annotation_ruleset",
                    "version": ANNOTATION_RULESET_VERSION,
                },
                {
                    "name": "pager_grouping",
                    "version": PAGER_GROUPING_RULE_VERSION,
                },
            ],
        },
    }
    return snapshot, gaps


async def _warehouse_global_snapshot(
    store: MemoryMongoStore,
    *,
    epoch: dict,
    business_date: str,
    context_id: str,
    watermarks: dict[str, dict],
) -> tuple[dict, list[dict]]:
    movements = await _read(
        store,
        "memory_warehouse_facts",
        {
            "epoch_id": epoch["id"],
            "business_date": business_date,
            "fact_kind": "stock_movement_event",
        },
    )
    loads = await _read(
        store,
        "memory_warehouse_facts",
        {
            "epoch_id": epoch["id"],
            "business_date": business_date,
            "fact_kind": "warehouse_load_state",
            "valid_to": None,
        },
    )
    load_disappearances = await _read(
        store,
        "memory_warehouse_facts",
        {
            "epoch_id": epoch["id"],
            "business_date": business_date,
            "fact_kind": "source_state_disappeared",
            "state_fact_kind": "warehouse_load_state",
        },
    )
    meaning_counts = Counter(
        str(item.get("movement_meaning") or "unknown") for item in movements
    )
    delta_by_product = defaultdict(int)
    for item in movements:
        delta_by_product[str(item.get("product_id") or "")] += int(
            item.get("quantity_delta") or 0
        )
    coverage = _coverage_for_domain(
        watermarks,
        (stream.key for stream in WAREHOUSE_STREAMS),
        day_end=_date_end_utc(business_date),
    )
    gaps = []
    if coverage["status"] != "covered":
        gaps.append(
            {
                "code": "warehouse_coverage_partial",
                "severity": "warning",
                "details": coverage,
            }
        )
    facts = [
        *_fact_references("memory_warehouse_facts", movements),
        *_fact_references("memory_warehouse_facts", loads),
        *_fact_references(
            "memory_warehouse_facts",
            load_disappearances,
        ),
    ]
    return {
        "snapshot_version": SNAPSHOT_VERSION,
        "scope": {
            "type": "warehouse_global",
            "id": "warehouse",
            "name": "Magazzino centrale",
        },
        "business_date": business_date,
        "context_id": context_id,
        "movements": {
            "count": len(movements),
            "by_meaning": dict(sorted(meaning_counts.items())),
            "net_delta_by_product": dict(sorted(delta_by_product.items())),
            "is_real_consumption": False,
        },
        "loads": {
            "current_count": len(loads),
            "physically_deleted_count": len(load_disappearances),
        },
        "coverage": {
            "status": "complete" if not gaps else "partial",
            "domains": {"warehouse": coverage},
            "gap_codes": [item["code"] for item in gaps],
        },
        "provenance": {
            "context_id": context_id,
            "source_fact_count": len(facts),
            "source_facts": facts,
            "rules": [
                {"name": "snapshot", "version": SNAPSHOT_VERSION},
                {"name": "calendar_context", "version": CONTEXT_VERSION},
            ],
        },
    }, gaps


async def build_daily_snapshots(
    settings: MemorySettings,
    *,
    business_date: Optional[str] = None,
    missing_only: bool = False,
) -> dict:
    settings.require_collection_activation()
    selected_date = _closed_business_date(business_date) if business_date else None
    store = MemoryMongoStore(
        settings.memory_mongo_url,
        settings.memory_db_name,
        timeout_ms=settings.mongo_timeout_ms,
    )
    started_at = datetime.now(timezone.utc)
    try:
        await store.ping()
        target_roles = classify_authenticated_roles(
            await store.connection_status(),
            settings.memory_db_name,
        )
        if target_roles["authentication_visible"] and not target_roles["write_capable"]:
            raise RuntimeError("La credenziale Mongo Memoria non puo scrivere snapshot")
        if (
            not target_roles["authentication_visible"]
            and not settings.allow_unverified_mongo_roles
        ):
            raise RuntimeError("Ruoli Mongo Memoria non verificabili")
        await store.initialize_schema()
        activation = datetime.fromisoformat(
            settings.activation_epoch_utc.replace("Z", "+00:00")
        ).astimezone(timezone.utc)
        epoch = await store.ensure_epoch(
            source_database=settings.source_db_name,
            activated_at=activation,
        )
        if selected_date is None:
            # Finche lo storico entra, una giornata sembrerebbe vuota o a meta.
            loading = await _streams_never_completed(store, epoch=epoch)
            if not loading:
                selected_date = await _next_automatic_business_date(
                    store,
                    epoch=epoch,
                    missing_only=missing_only,
                )
            if selected_date is None:
                return {
                    "mode": "build_daily_snapshots",
                    "status": "skipped",
                    "reason": (
                        "history_still_loading"
                        if loading
                        else "no_missing_day"
                        if missing_only
                        else "no_closed_day_since_activation"
                    ),
                    "loading_streams": loading,
                    "started_at_utc": started_at.isoformat(),
                    "finished_at_utc": datetime.now(timezone.utc).isoformat(),
                    "epoch_id": epoch["id"],
                    "snapshots": [],
                    "collections": await store.collection_counts(),
                }
        if date.fromisoformat(selected_date) < activation.astimezone(ROME_TZ).date():
            raise ValueError("La giornata precede il momento zero")
        owner = await store.acquire_collector_lease(
            epoch_id=epoch["id"],
            collector=f"snapshots:{selected_date}",
        )
        try:
            context = build_calendar_context(selected_date)
            context_result = await store.save_daily_context(
                epoch_id=epoch["id"],
                business_date=selected_date,
                context_version=CONTEXT_VERSION,
                context=context,
                captured_at=started_at,
            )
            watermark_docs = await _read(
                store,
                "memory_watermarks",
                {"epoch_id": epoch["id"]},
            )
            watermarks = {
                item["source"]: item for item in watermark_docs if item.get("source")
            }
            configurations = await _read(
                store,
                "memory_configuration_versions",
                _state_at_end_of_day(
                    {
                        "epoch_id": epoch["id"],
                        "fact_kind": "restaurant_configuration_state",
                    },
                    selected_date,
                ),
            )
            config_by_id = {
                item["restaurant_id"]: item
                for item in configurations
                if item.get("restaurant_id")
            }
            pasta_dictionaries = await _read(
                store,
                "memory_configuration_versions",
                _state_at_end_of_day(
                    {
                        "epoch_id": epoch["id"],
                        "fact_kind": "pasta_dictionary_state",
                    },
                    selected_date,
                ),
            )
            pasta_dictionary_by_id = {
                item["restaurant_id"]: item
                for item in pasta_dictionaries
                if item.get("restaurant_id")
            }
            memory_rules = await _read(
                store,
                "memory_configuration_versions",
                _state_at_end_of_day(
                    {
                        "epoch_id": epoch["id"],
                        "fact_kind": "memory_rule_state",
                    },
                    selected_date,
                ),
            )
            memory_rules_by_kind = {
                item["rule_kind"]: item
                for item in memory_rules
                if item.get("rule_kind")
            }
            annotation_alias_states = await _read(
                store,
                "memory_configuration_versions",
                _state_at_end_of_day(
                    {
                        "epoch_id": epoch["id"],
                        "fact_kind": "pasta_annotation_alias_state",
                    },
                    selected_date,
                ),
            )
            annotation_aliases = {
                str(item.get("alias_normalized") or ""): str(
                    item.get("canonical_normalized") or ""
                )
                for item in annotation_alias_states
                if (
                    item.get("present")
                    and item.get("alias_normalized")
                    and item.get("canonical_normalized")
                )
            }
            annotation_meanings = pasta_annotation_meanings_from_documents(
                await _read(
                    store,
                    "memory_configuration_versions",
                    _state_at_end_of_day(
                        {
                            "epoch_id": epoch["id"],
                            "fact_kind": "pasta_annotation_meaning_state",
                        },
                        selected_date,
                    ),
                )
            )
            candidate_ids = {
                item["restaurant_id"]
                for item in configurations
                if item.get("role") == "restaurant" and item.get("restaurant_id")
            }
            for collection in (
                "memory_order_facts",
                "memory_report_facts",
                "memory_warehouse_facts",
                "memory_document_facts",
            ):
                rows = await store.read_memory_documents(
                    collection,
                    {
                        "epoch_id": epoch["id"],
                        "business_date": selected_date,
                        "restaurant_id": {"$nin": [None, ""]},
                    },
                    {"_id": 0, "restaurant_id": 1},
                    limit=MAX_FACTS_PER_DOMAIN,
                )
                candidate_ids.update(
                    item["restaurant_id"] for item in rows if item.get("restaurant_id")
                )
            # Amministrazione e Supervisione possono aprire un Report di prova:
            # non sono locali.
            candidate_ids -= {
                restaurant_id
                for restaurant_id, item in config_by_id.items()
                if item.get("role") and item["role"] != "restaurant"
            }
            beverage_catalog = await _read(
                store,
                "memory_configuration_versions",
                _state_at_end_of_day(
                    {
                        "epoch_id": epoch["id"],
                        "fact_kind": "beverage_catalog_state",
                    },
                    selected_date,
                ),
            )
            expected_beverage_codes = {
                str(item.get("beverage_code") or "").strip().upper()
                for item in beverage_catalog
                if item.get("beverage_code")
            }

            results = []
            complete = 0
            partial = 0
            opened_gaps = 0
            resolved_gaps = 0
            for restaurant_id in sorted(candidate_ids):
                snapshot, gaps = await _restaurant_snapshot(
                    store,
                    epoch=epoch,
                    business_date=selected_date,
                    restaurant_id=restaurant_id,
                    configuration=config_by_id.get(restaurant_id),
                    pasta_dictionary=pasta_dictionary_by_id.get(restaurant_id),
                    default_pasta_rule=memory_rules_by_kind.get("default_pasta_prices"),
                    annotation_rule=memory_rules_by_kind.get("annotation_semantics"),
                    annotation_aliases=annotation_aliases,
                    annotation_meanings=annotation_meanings,
                    context_id=context_result["id"],
                    watermarks=watermarks,
                    expected_beverage_codes=expected_beverage_codes,
                    captured_at=started_at,
                )
                saved = await store.save_daily_snapshot(
                    epoch_id=epoch["id"],
                    scope_type="restaurant",
                    scope_id=restaurant_id,
                    business_date=selected_date,
                    snapshot=snapshot,
                    captured_at=started_at,
                )
                gap_result = await store.sync_snapshot_gaps(
                    epoch_id=epoch["id"],
                    scope_type="restaurant",
                    scope_id=restaurant_id,
                    business_date=selected_date,
                    snapshot_id=saved["id"],
                    gaps=gaps,
                    observed_at=started_at,
                )
                opened_gaps += gap_result["opened"]
                resolved_gaps += gap_result["resolved"]
                status = snapshot["coverage"]["status"]
                complete += int(status == "complete")
                partial += int(status != "complete")
                results.append(
                    {
                        "scope_type": "restaurant",
                        "scope_id": restaurant_id,
                        "status": status,
                        **saved,
                        "gaps": gap_result,
                    }
                )

            global_snapshot, global_gaps = await _warehouse_global_snapshot(
                store,
                epoch=epoch,
                business_date=selected_date,
                context_id=context_result["id"],
                watermarks=watermarks,
            )
            global_saved = await store.save_daily_snapshot(
                epoch_id=epoch["id"],
                scope_type="warehouse_global",
                scope_id="warehouse",
                business_date=selected_date,
                snapshot=global_snapshot,
                captured_at=started_at,
            )
            global_gap_result = await store.sync_snapshot_gaps(
                epoch_id=epoch["id"],
                scope_type="warehouse_global",
                scope_id="warehouse",
                business_date=selected_date,
                snapshot_id=global_saved["id"],
                gaps=global_gaps,
                observed_at=started_at,
            )
            opened_gaps += global_gap_result["opened"]
            resolved_gaps += global_gap_result["resolved"]
            global_status = global_snapshot["coverage"]["status"]
            complete += int(global_status == "complete")
            partial += int(global_status != "complete")
            results.append(
                {
                    "scope_type": "warehouse_global",
                    "scope_id": "warehouse",
                    "status": global_status,
                    **global_saved,
                    "gaps": global_gap_result,
                }
            )
        finally:
            await store.release_collector_lease(
                epoch_id=epoch["id"],
                collector=f"snapshots:{selected_date}",
                owner_id=owner,
            )
        finished_at = datetime.now(timezone.utc)
        integrity = {
            "kind": "daily_snapshot_build",
            "business_date": selected_date,
            "status": "complete" if partial == 0 else "partial",
            "snapshot_count": len(results),
            "complete_count": complete,
            "partial_count": partial,
            "gaps_opened": opened_gaps,
            "gaps_resolved": resolved_gaps,
        }
        integrity_run_id = await store.save_integrity_run(
            epoch_id=epoch["id"],
            started_at=started_at,
            finished_at=finished_at,
            result=integrity,
        )
        return {
            "mode": "build_daily_snapshots",
            "business_date": selected_date,
            "started_at_utc": started_at.isoformat(),
            "finished_at_utc": finished_at.isoformat(),
            "epoch_id": epoch["id"],
            "context": context_result,
            "integrity_run_id": integrity_run_id,
            "summary": integrity,
            "snapshots": results,
            "collections": await store.collection_counts(),
        }
    finally:
        store.close()
