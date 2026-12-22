from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Optional

from .orders import parse_utc_datetime
from .warehouse import ROME_TZ, WarehouseStream, collect_warehouse_stream


DOCUMENT_NORMALIZER_VERSION = 1

# Fatture, versamenti e chiusure: solo i dati scritti, mai foto o nomi di file.
DOCUMENT_STREAMS = (
    WarehouseStream(
        "document_invoices",
        "invoices",
        "document_invoices",
        "invoice_state",
        ("created_at",),
        ("created_at", "id", "_id"),
        archive_collection="archived_invoices",
    ),
    WarehouseStream(
        "document_deposits",
        "versamenti",
        "document_deposits",
        "deposit_state",
        ("created_at",),
        ("created_at", "id", "_id"),
        archive_collection="archived_versamenti",
    ),
    WarehouseStream(
        "document_closings",
        "chiusure",
        "document_closings",
        "closing_state",
        ("created_at",),
        ("created_at", "id", "_id"),
        archive_collection="archived_chiusure",
    ),
)
_DATE_FIELDS = {
    "invoice_state": "invoice_date",
    "deposit_state": "versamento_date",
    "closing_state": "chiusura_date",
}


def _text(document: dict, field: str) -> str:
    return str(document.get(field) or "").strip()


def _amount_cents(value) -> Optional[int]:
    """L'app salva 0 quando l'importo non viene scritto: 0 vuol dire assente."""
    if value in (None, "") or isinstance(value, bool):
        return None
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not amount.is_finite() or amount == 0:
        return None
    return int((amount * 100).to_integral_value())


def _document_date(document: dict, field: str, created_at: datetime):
    raw = document.get(field)
    if raw not in (None, ""):
        text = str(raw).strip()
        if len(text) == 10:
            datetime.strptime(text, "%Y-%m-%d")
            return text, field
        parsed = parse_utc_datetime(text, field=field)
        return parsed.astimezone(ROME_TZ).date().isoformat(), field
    return created_at.astimezone(ROME_TZ).date().isoformat(), "created_at"


def normalize_document_record(
    document: dict,
    stream: WarehouseStream,
    *,
    captured_at: datetime,
    activation_epoch: datetime,
) -> tuple[str, datetime, dict]:
    date_field = _DATE_FIELDS.get(stream.event_kind)
    if date_field is None:
        raise ValueError(f"Tipo documento non supportato: {stream.event_kind}")
    source_id = _text(document, "id")
    if not source_id:
        raise ValueError("id documento mancante")
    restaurant_id = _text(document, "restaurant_id")
    if not restaurant_id:
        raise ValueError("restaurant_id mancante")
    created_at = parse_utc_datetime(
        document.get("created_at"),
        field="created_at",
    )
    business_date, date_source = _document_date(document, date_field, created_at)
    fact = {
        "normalizer_version": DOCUMENT_NORMALIZER_VERSION,
        "fact_kind": stream.event_kind,
        "entity_key": f"{stream.event_kind}:{source_id}",
        "document_id": source_id,
        "restaurant_id": restaurant_id,
        "business_date": business_date,
        "occurred_at": created_at,
        "created_at": created_at,
        "present": True,
        "uploaded_by": _text(document, "uploaded_by"),
        "control_code": _text(document, "control_code"),
        "quality": {
            "business_date_source": date_source,
            "images_excluded": True,
        },
    }
    if stream.event_kind == "invoice_state":
        amount_cents = _amount_cents(document.get("importo"))
        fact.update({
            "supplier_name": _text(document, "supplier"),
            "supplier_ddt_number": _text(document, "ddt_number"),
            "paid": bool(document.get("paid")),
            "amount_cents": amount_cents,
        })
        fact["quality"]["amount_recorded"] = amount_cents is not None
    else:
        fact["description"] = _text(document, "description")
    if stream.event_kind == "closing_state":
        fact["closing_type"] = _text(document, "tipologia")
    return source_id, created_at, fact


async def collect_document_stream(
    source,
    store,
    *,
    epoch: dict,
    stream: WarehouseStream,
    batch_size: int,
    captured_at: Optional[datetime] = None,
) -> dict:
    return await collect_warehouse_stream(
        source,
        store,
        epoch=epoch,
        stream=stream,
        batch_size=batch_size,
        captured_at=captured_at,
        normalize=normalize_document_record,
        save_version=store.save_document_version,
        fact_collection_name="memory_document_facts",
    )
