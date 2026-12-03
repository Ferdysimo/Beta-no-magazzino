import asyncio
import html
import logging
import smtplib
import ssl
import uuid
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr

from pymongo import ReturnDocument

from app.core.config import (
    GOODS_RECEIPT_ERROR_EMAIL_TO,
    SMTP_FROM_EMAIL,
    SMTP_FROM_NAME,
    SMTP_HOST,
    SMTP_PASSWORD,
    SMTP_PORT,
    SMTP_STARTTLS,
    SMTP_USERNAME,
    SMTP_USE_SSL,
)
from app.core.database import db
from app.core.time import ROME_TZ


logger = logging.getLogger(__name__)

OUTBOX_COLLECTION = "email_notification_outbox"
NOTIFICATION_TYPE = "goods_receipt_error"
MAX_BACKOFF_SECONDS = 3600
CLAIM_TIMEOUT_SECONDS = 600


def build_goods_receipt_error_message(notification: dict) -> EmailMessage:
    payload = notification.get("payload") or {}
    location = str(payload.get("restaurant_location") or "Locale non indicato")
    ddt_number = str(payload.get("ddt_number") or "non indicato")
    reason = str(payload.get("reason") or "Motivo non indicato")
    checker = str(payload.get("checker_name") or "Non indicato")
    account = str(payload.get("reported_by_account") or "Non indicato")
    reported_at = _format_rome_datetime(payload.get("reported_at"))

    subject = f"Errore ricezione merce - {location} - DDT {ddt_number}"
    text_rows = [
        f"Locale: {location}",
        f"DDT: {ddt_number}",
        f"Segnalato il: {reported_at}",
        f"Controllato da: {checker}",
        f"Account utilizzato: {account}",
        "",
        f"Motivo: {reason}",
    ]
    html_body = f"""
    <h2>Errore di ricezione merce</h2>
    <p><strong>Locale:</strong> {html.escape(location)}<br>
    <strong>DDT:</strong> {html.escape(ddt_number)}<br>
    <strong>Segnalato il:</strong> {html.escape(reported_at)}<br>
    <strong>Controllato da:</strong> {html.escape(checker)}<br>
    <strong>Account utilizzato:</strong> {html.escape(account)}</p>
    <p><strong>Motivo:</strong> {html.escape(reason)}</p>
    """.strip()

    message = EmailMessage()
    message["Subject"] = subject
    message["To"] = notification.get("to") or GOODS_RECEIPT_ERROR_EMAIL_TO
    message["From"] = formataddr((SMTP_FROM_NAME, SMTP_FROM_EMAIL))
    message.set_content("\n".join(text_rows))
    message.add_alternative(html_body, subtype="html")
    return message


def _format_rome_datetime(value: object) -> str:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(ROME_TZ).strftime("%d/%m/%Y alle %H:%M")
    except (TypeError, ValueError):
        return "Data non disponibile"


def _validate_smtp_configuration() -> None:
    missing = []
    if not SMTP_HOST:
        missing.append("SMTP_HOST")
    if not SMTP_FROM_EMAIL:
        missing.append("SMTP_FROM_EMAIL")
    if not GOODS_RECEIPT_ERROR_EMAIL_TO:
        missing.append("GOODS_RECEIPT_ERROR_EMAIL_TO")
    if missing:
        raise RuntimeError(f"Configurazione email incompleta: {', '.join(missing)}")


def _send_message_sync(message: EmailMessage) -> None:
    _validate_smtp_configuration()
    smtp_class = smtplib.SMTP_SSL if SMTP_USE_SSL else smtplib.SMTP
    kwargs = {"host": SMTP_HOST, "port": SMTP_PORT, "timeout": 20}
    if SMTP_USE_SSL:
        kwargs["context"] = ssl.create_default_context()
    with smtp_class(**kwargs) as smtp:
        smtp.ehlo()
        if SMTP_STARTTLS and not SMTP_USE_SSL:
            smtp.starttls(context=ssl.create_default_context())
            smtp.ehlo()
        if SMTP_USERNAME:
            smtp.login(SMTP_USERNAME, SMTP_PASSWORD)
        smtp.send_message(message)


async def queue_goods_receipt_error_email(
    *,
    request_doc: dict,
    reason: str,
    checker_name: str,
    reported_by_account: str,
    reported_at: str,
    database=None,
) -> str:
    if database is None:
        database = db
    notification_id = str(uuid.uuid4())
    await database[OUTBOX_COLLECTION].insert_one({
        "id": notification_id,
        "type": NOTIFICATION_TYPE,
        "status": "pending",
        "to": GOODS_RECEIPT_ERROR_EMAIL_TO,
        "request_id": request_doc.get("id"),
        "attempts": 0,
        "created_at": reported_at,
        "next_attempt_at": reported_at,
        "payload": {
            "ddt_number": request_doc.get("ddt_number"),
            "restaurant_location": request_doc.get("restaurant_location"),
            "reason": reason,
            "checker_name": checker_name,
            "reported_by_account": reported_by_account,
            "reported_at": reported_at,
        },
    })
    return notification_id


async def cancel_queued_email(notification_id: str, *, database=None) -> None:
    if database is None:
        database = db
    await database[OUTBOX_COLLECTION].update_one(
        {"id": notification_id, "status": "pending"},
        {"$set": {"status": "cancelled", "cancelled_at": _now_iso()}},
    )


async def process_next_email_notification(*, database=None) -> bool:
    if database is None:
        database = db
    collection = database[OUTBOX_COLLECTION]
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    stale_iso = (now - timedelta(seconds=CLAIM_TIMEOUT_SECONDS)).isoformat()
    notification = await collection.find_one_and_update(
        {
            "$or": [
                {
                    "status": {"$in": ["pending", "retry"]},
                    "next_attempt_at": {"$lte": now_iso},
                },
                {"status": "sending", "claimed_at": {"$lte": stale_iso}},
            ]
        },
        {"$set": {"status": "sending", "claimed_at": now_iso}},
        sort=[("created_at", 1)],
        return_document=ReturnDocument.AFTER,
    )
    if not notification:
        return False

    # Never send an orphan notification if the request was not actually marked
    # as an error (for example after a crash between queue and status update).
    request_doc = await database.richieste.find_one(
        {"id": notification.get("request_id")},
        {"_id": 0, "status": 1, "error_reported_at": 1},
    )
    payload = notification.get("payload") or {}
    if (
        not request_doc
        or request_doc.get("status") != "errore"
        or request_doc.get("error_reported_at") != payload.get("reported_at")
    ):
        await collection.update_one(
            {"id": notification["id"], "status": "sending"},
            {"$set": {"status": "cancelled", "cancelled_at": _now_iso()}},
        )
        return True

    try:
        message = build_goods_receipt_error_message(notification)
        await asyncio.to_thread(_send_message_sync, message)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        attempts = int(notification.get("attempts") or 0) + 1
        delay = min(MAX_BACKOFF_SECONDS, 60 * (2 ** min(attempts - 1, 6)))
        await collection.update_one(
            {"id": notification["id"], "status": "sending"},
            {
                "$set": {
                    "status": "retry",
                    "last_error": str(exc)[:500],
                    "last_attempt_at": _now_iso(),
                    "next_attempt_at": (
                        datetime.now(timezone.utc) + timedelta(seconds=delay)
                    ).isoformat(),
                },
                "$inc": {"attempts": 1},
                "$unset": {"claimed_at": ""},
            },
        )
        logger.warning(
            "[EMAIL_OUTBOX] invio %s fallito; nuovo tentativo tra %ss: %s",
            notification.get("id"),
            delay,
            exc,
        )
        return True

    await collection.update_one(
        {"id": notification["id"], "status": "sending"},
        {
            "$set": {"status": "sent", "sent_at": _now_iso()},
            "$unset": {"claimed_at": "", "last_error": ""},
        },
    )
    logger.info("[EMAIL_OUTBOX] notifica %s inviata", notification.get("id"))
    return True


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
