import asyncio
from copy import deepcopy
from datetime import datetime, timezone

from app.routers import warehouse
from app.schemas import RichiestaErrorReport
from app.services import email_notifications


class FakeCollection:
    def __init__(self, documents=None):
        self.documents = [deepcopy(doc) for doc in (documents or [])]

    async def insert_one(self, document):
        self.documents.append(deepcopy(document))

    async def find_one(self, query, projection=None):
        for document in self.documents:
            if document.get("id") == query.get("id"):
                return deepcopy(document)
        return None

    async def find_one_and_update(self, query, update, **kwargs):
        for document in self.documents:
            if query.get("id") and document.get("id") != query["id"]:
                continue
            expected_status = query.get("status")
            if isinstance(expected_status, str) and document.get("status") != expected_status:
                continue
            if not query.get("id") and document.get("status") not in {"pending", "retry"}:
                continue
            document.update(update.get("$set", {}))
            return deepcopy(document)
        return None

    async def update_one(self, query, update):
        for document in self.documents:
            if document.get("id") != query.get("id"):
                continue
            expected_status = query.get("status")
            if expected_status and document.get("status") != expected_status:
                continue
            document.update(update.get("$set", {}))
            for key, amount in update.get("$inc", {}).items():
                document[key] = int(document.get(key) or 0) + amount
            for key in update.get("$unset", {}):
                document.pop(key, None)
            break


class FakeDatabase:
    def __init__(self, *, outbox=None, requests=None, restaurants=None):
        self.outbox = FakeCollection(outbox)
        self.richieste = FakeCollection(requests)
        self.restaurants = FakeCollection(restaurants)

    def __getitem__(self, name):
        assert name == email_notifications.OUTBOX_COLLECTION
        return self.outbox


def _notification(reported_at):
    return {
        "id": "email-1",
        "type": email_notifications.NOTIFICATION_TYPE,
        "status": "pending",
        "to": "info@pastasciuttaroma.it",
        "request_id": "request-1",
        "attempts": 0,
        "created_at": reported_at,
        "next_attempt_at": reported_at,
        "payload": {
            "ddt_number": 1462,
            "restaurant_location": "Flaminio",
            "reason": "Mancano 2 colli & una confezione è rotta",
            "checker_name": "Mario Rossi",
            "reported_by_account": "Flaminio",
            "reported_at": reported_at,
        },
    }


def test_message_contains_operational_details_and_safe_html():
    reported_at = "2026-12-03T10:15:00+00:00"
    message = email_notifications.build_goods_receipt_error_message(
        _notification(reported_at)
    )

    assert message["To"] == "info@pastasciuttaroma.it"
    assert "Flaminio" in message["Subject"]
    assert "1462" in message["Subject"]
    plain = message.get_body(preferencelist=("plain",)).get_content()
    rendered_html = message.get_body(preferencelist=("html",)).get_content()
    assert "Mario Rossi" in plain
    assert "Mancano 2 colli &amp; una confezione è rotta" in rendered_html
    assert "Merce indicata nel DDT" not in plain
    assert "Merce indicata nel DDT" not in rendered_html


def test_queue_is_marked_sent_after_success(monkeypatch):
    reported_at = datetime.now(timezone.utc).isoformat()
    database = FakeDatabase(
        outbox=[_notification(reported_at)],
        requests=[{
            "id": "request-1",
            "status": "errore",
            "error_reported_at": reported_at,
        }],
    )
    sent = []
    monkeypatch.setattr(
        email_notifications,
        "_send_message_sync",
        lambda message: sent.append(message),
    )

    assert asyncio.run(
        email_notifications.process_next_email_notification(database=database)
    ) is True
    assert len(sent) == 1
    assert database.outbox.documents[0]["status"] == "sent"
    assert database.outbox.documents[0].get("sent_at")


def test_delivery_failure_stays_queued_for_retry(monkeypatch):
    reported_at = datetime.now(timezone.utc).isoformat()
    database = FakeDatabase(
        outbox=[_notification(reported_at)],
        requests=[{
            "id": "request-1",
            "status": "errore",
            "error_reported_at": reported_at,
        }],
    )

    def fail(_message):
        raise RuntimeError("SMTP non disponibile")

    monkeypatch.setattr(email_notifications, "_send_message_sync", fail)

    assert asyncio.run(
        email_notifications.process_next_email_notification(database=database)
    ) is True
    queued = database.outbox.documents[0]
    assert queued["status"] == "retry"
    assert queued["attempts"] == 1
    assert queued["last_error"] == "SMTP non disponibile"
    assert queued.get("next_attempt_at")


def test_reporting_error_queues_email_before_returning(monkeypatch):
    database = FakeDatabase(
        requests=[{
            "id": "request-1",
            "ddt_number": 1462,
            "restaurant_id": "restaurant-1",
            "restaurant_location": "Flaminio",
            "status": "evasa",
            "items": [{
                "product_id": "product-1",
                "product_name": "Pecorino",
                "quantity": 7,
                "unit": "buste",
            }],
        }],
        restaurants=[{
            "id": "restaurant-1",
            "name": "Pastasciutta Roma",
            "location": "Flaminio",
        }],
    )
    monkeypatch.setattr(warehouse, "db", database)
    monkeypatch.setattr(email_notifications, "db", database)

    result = asyncio.run(warehouse.segnala_errore_richiesta(
        "request-1",
        RichiestaErrorReport(
            checker_name="Anna Controllo",
            reason="Collo mancante",
        ),
        token_data={
            "role": "restaurant",
            "restaurant_id": "restaurant-1",
            "username": "Flaminio",
        },
    ))

    assert result["status"] == "errore"
    assert result["error_reason"] == "Collo mancante"
    assert len(database.outbox.documents) == 1
    queued = database.outbox.documents[0]
    assert queued["to"] == "info@pastasciuttaroma.it"
    assert queued["payload"]["checker_name"] == "Anna Controllo"
    assert queued["payload"]["reported_by_account"] == "Flaminio"
    assert "items" not in queued["payload"]
