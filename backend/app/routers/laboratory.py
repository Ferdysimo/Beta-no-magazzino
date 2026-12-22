import asyncio
import json
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from starlette.concurrency import run_in_threadpool

from app.core.database import db
from app.core.security import verify_token
from app.core.time import ROME_TZ
from app.schemas import (
    DocumentScanAnalyzeRequest,
    DocumentScanFeedback,
    PastaAnnotationDecision,
    PastaAnnotationMeaning,
)
from app.services.document_scanner import (
    DOCUMENT_SCANNER_VERSION,
    build_document_scan_draft,
    load_document_scanner_catalog,
    save_document_scan_feedback,
)
from app.services.pasta_annotation_counts import (
    first_order_day,
    load_period_counts,
    missing_count_days,
)
from app.services.pasta_annotation_details import build_pasta_annotation_details
from app.services.pasta_annotation_learning import (
    PASTA_ANNOTATION_LEARNING_VERSION,
    delete_pasta_annotation_decision,
    load_pasta_annotation_learning,
    save_pasta_annotation_decision,
)
from app.services.pasta_annotation_meanings import (
    delete_pasta_annotation_meaning,
    load_pasta_annotation_meanings,
    save_pasta_annotation_meaning,
)
from app.services.pasta_annotation_numbers import build_pasta_annotation_numbers


router = APIRouter()
MAX_LAB_RANGE_DAYS = 366
_PASTA_ANNOTATIONS_REQUEST_LOCK = asyncio.Lock()


def _require_simone_laboratory(token_data: dict) -> None:
    if (
        token_data.get("username") != "Simone"
        or token_data.get("role") != "admin"
    ):
        raise HTTPException(status_code=403, detail="Laboratorio riservato a Simone")


def _parse_lab_date(value: Optional[str], *, default: date, field: str) -> date:
    if not value:
        return default
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"{field} deve usare il formato YYYY-MM-DD",
        ) from exc


async def _reserve_pasta_annotations_request():
    if _PASTA_ANNOTATIONS_REQUEST_LOCK.locked():
        raise HTTPException(
            status_code=429,
            detail="Analisi annotazioni gia in corso. Attendi il completamento.",
        )
    await _PASTA_ANNOTATIONS_REQUEST_LOCK.acquire()
    try:
        yield
    finally:
        _PASTA_ANNOTATIONS_REQUEST_LOCK.release()


@router.get("/lab/document-scanner/context")
async def get_document_scanner_context(
    token_data: dict = Depends(verify_token),
):
    _require_simone_laboratory(token_data)
    catalog = await load_document_scanner_catalog(db)
    confirmed_scans = await db.lab_document_scan_feedback.count_documents({})
    learned_aliases = await db.lab_document_aliases.count_documents({})
    return {
        "scanner_version": DOCUMENT_SCANNER_VERSION,
        "suppliers": catalog["suppliers"],
        "products": catalog["products"],
        "learning": {
            "confirmed_scans": confirmed_scans,
            "learned_aliases": learned_aliases,
        },
        "privacy": {
            "image_stored": False,
            "full_ocr_text_stored": False,
        },
    }


@router.post("/lab/document-scanner/analyze")
async def analyze_document_scanner(
    data: DocumentScanAnalyzeRequest,
    token_data: dict = Depends(verify_token),
):
    _require_simone_laboratory(token_data)
    catalog = await load_document_scanner_catalog(db)
    return build_document_scan_draft(
        data.ocr_text,
        suppliers=catalog["suppliers"],
        products=catalog["products"],
        aliases=catalog["aliases"],
        ocr_confidence=data.ocr_confidence,
        file_name=data.file_name,
        file_fingerprint=data.file_fingerprint,
    )


@router.post("/lab/document-scanner/feedback")
async def confirm_document_scanner_feedback(
    data: DocumentScanFeedback,
    token_data: dict = Depends(verify_token),
):
    _require_simone_laboratory(token_data)
    try:
        return await save_document_scan_feedback(db, data, token_data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _closed_period(
    start_date: Optional[str],
    end_date: Optional[str],
) -> tuple[date, date]:
    """Days are prepared at night: the latest one available is yesterday."""
    yesterday = datetime.now(ROME_TZ).date() - timedelta(days=1)
    selected_end = min(
        _parse_lab_date(end_date, default=yesterday, field="end_date"),
        yesterday,
    )
    selected_start = _parse_lab_date(
        start_date,
        default=selected_end - timedelta(days=29),
        field="start_date",
    )
    if selected_start > yesterday:
        raise HTTPException(status_code=400, detail="I numeri arrivano fino a ieri")
    if selected_start > selected_end:
        raise HTTPException(status_code=400, detail="Intervallo date non valido")
    if (selected_end - selected_start).days + 1 > MAX_LAB_RANGE_DAYS:
        raise HTTPException(
            status_code=400,
            detail=f"Intervallo massimo: {MAX_LAB_RANGE_DAYS} giorni",
        )
    return selected_start, selected_end


async def _restaurant_locations(restaurant_id: Optional[str]) -> dict[str, str]:
    restaurants = await db.restaurants.find(
        {"role": "restaurant"},
        {"_id": 0, "id": 1, "location": 1, "username": 1},
    ).to_list(200)
    locations_by_id = {
        item["id"]: item.get("location") or item.get("username") or item["id"]
        for item in restaurants
        if item.get("id")
    }
    if restaurant_id and restaurant_id not in locations_by_id:
        raise HTTPException(status_code=404, detail="Locale non trovato")
    return locations_by_id


async def _missing_days(
    first_day: Optional[date],
    start: date,
    end: date,
) -> int:
    if first_day is None:
        return 0
    return len(await missing_count_days(db, max(start, first_day), end))


def _period_payload(start: date, end: date, locations_by_id: dict) -> dict:
    return {
        "period": {"start_date": start.isoformat(), "end_date": end.isoformat()},
        "restaurants": sorted(
            (
                {"id": item_id, "location": location}
                for item_id, location in locations_by_id.items()
            ),
            key=lambda item: item["location"].lower(),
        ),
    }


def _encode_json(payload: dict) -> bytes:
    return json.dumps(
        payload,
        ensure_ascii=False,
        default=lambda value: value.isoformat(),
    ).encode("utf-8")


@router.get("/lab/pasta-annotations")
async def get_pasta_annotations_lab(
    start_date: Optional[str] = Query(default=None),
    end_date: Optional[str] = Query(default=None),
    restaurant_id: Optional[str] = Query(default=None),
    token_data: dict = Depends(verify_token),
    _request_slot: None = Depends(_reserve_pasta_annotations_request),
):
    """Simone only. Reads the counts prepared at night, never the orders."""
    _require_simone_laboratory(token_data)
    start, end = _closed_period(start_date, end_date)
    locations_by_id = await _restaurant_locations(restaurant_id)
    first_day = await first_order_day(db, list(locations_by_id))
    missing_days = await _missing_days(first_day, start, end)
    learning_state = await load_pasta_annotation_learning(db)
    meaning_state = await load_pasta_annotation_meanings(db)
    counts = await load_period_counts(db, start, end, with_groups=True)

    def build_response() -> bytes:
        details = build_pasta_annotation_details(
            counts,
            locations_by_id=locations_by_id,
            restaurant_id=restaurant_id,
            target_aliases=learning_state["alias_map"],
            phrase_meanings=meaning_state["phrase_meanings"],
            dismissed_pair_keys={
                item.get("pair_key")
                for item in learning_state["dismissed_pairs"]
                if item.get("pair_key")
            },
        )
        suggestions = details.pop("suggestions")
        return _encode_json(
            {
                **details,
                **_period_payload(start, end, locations_by_id),
                "missing_days": missing_days,
                "generated_at_utc": datetime.now(timezone.utc),
                "data_scope": "read_only_daily_counts",
                "learning": {
                    "version": PASTA_ANNOTATION_LEARNING_VERSION,
                    "suggestions": suggestions,
                    "confirmed_aliases": learning_state["confirmed_aliases"],
                    "dismissed_pairs": learning_state["dismissed_pairs"],
                    "taught_meanings": meaning_state["taught_meanings"],
                    "meaning_catalog": meaning_state["meaning_catalog"],
                },
            }
        )

    # Encoding a big answer on the event loop would stop every other request.
    return Response(
        content=await run_in_threadpool(build_response),
        media_type="application/json",
    )


@router.get("/lab/pasta-annotations/numbers")
async def get_pasta_annotation_numbers(
    start_date: Optional[str] = Query(default=None),
    end_date: Optional[str] = Query(default=None),
    restaurant_id: Optional[str] = Query(default=None),
    token_data: dict = Depends(verify_token),
):
    """Simone only. Reads the counts prepared at night, never the orders."""
    _require_simone_laboratory(token_data)
    start, end = _closed_period(start_date, end_date)
    locations_by_id = await _restaurant_locations(restaurant_id)
    previous_end = start - timedelta(days=1)
    previous_start = start - (end - start) - timedelta(days=1)
    first_day = await first_order_day(db, list(locations_by_id))
    missing_days = await _missing_days(first_day, start, end)
    current = await load_period_counts(db, start, end)
    previous = None
    # A half covered period would make every comparison look like growth.
    if (
        first_day
        and first_day <= previous_start
        and not await _missing_days(first_day, previous_start, previous_end)
    ):
        previous = await load_period_counts(db, previous_start, previous_end)
    learning_state = await load_pasta_annotation_learning(db)
    meaning_state = await load_pasta_annotation_meanings(db)
    numbers = await run_in_threadpool(
        build_pasta_annotation_numbers,
        current,
        previous,
        locations_by_id=locations_by_id,
        restaurant_id=restaurant_id,
        target_aliases=learning_state["alias_map"],
        phrase_meanings=meaning_state["phrase_meanings"],
    )
    return {
        **numbers,
        **_period_payload(start, end, locations_by_id),
        "missing_days": missing_days,
    }


@router.post("/lab/pasta-annotations/decisions")
async def confirm_pasta_annotation_decision(
    data: PastaAnnotationDecision,
    token_data: dict = Depends(verify_token),
):
    _require_simone_laboratory(token_data)
    try:
        return await save_pasta_annotation_decision(db, data, token_data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/lab/pasta-annotations/decisions/{decision_id}")
async def undo_pasta_annotation_decision(
    decision_id: str,
    token_data: dict = Depends(verify_token),
):
    _require_simone_laboratory(token_data)
    try:
        return await delete_pasta_annotation_decision(db, decision_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/lab/pasta-annotations/meanings")
async def teach_pasta_annotation_meaning(
    data: PastaAnnotationMeaning,
    token_data: dict = Depends(verify_token),
):
    _require_simone_laboratory(token_data)
    try:
        return await save_pasta_annotation_meaning(db, data, token_data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/lab/pasta-annotations/meanings/{meaning_id}")
async def undo_pasta_annotation_meaning(
    meaning_id: str,
    token_data: dict = Depends(verify_token),
):
    _require_simone_laboratory(token_data)
    try:
        return await delete_pasta_annotation_meaning(db, meaning_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
