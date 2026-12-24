import asyncio
import base64
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from conftest import run_isolated


if os.environ.get("PASTA_RUN_ISOLATED_INTEGRATION") != "1":
    pytest.skip(
        "Set PASTA_RUN_ISOLATED_INTEGRATION=1 with an isolated DB_NAME",
        allow_module_level=True,
    )

TEST_PASSWORD = os.environ.get("PASTA_TEST_PASSWORD", "")
if not TEST_PASSWORD:
    pytest.skip("PASTA_TEST_PASSWORD not set", allow_module_level=True)

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import server
from app import bootstrap
from app.core.config import UPLOADS_DIR
from app.core.security import pwd_context
from app.core.time import ROME_TZ
from app.services.closure_notifications import list_closure_notifications


PNG_1X1 = "data:image/png;base64," + base64.b64encode(
    base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Wl2nGQAAAAASUVORK5CYII="
    )
).decode()


def test_phase3_domains_in_isolated_database():
    run_isolated(_exercise_phase3_domains())


async def _exercise_phase3_domains():
    db_name = os.environ["DB_NAME"]
    assert db_name.startswith("pastasciutta_refactor_test_")
    created_files = set()

    await server.client.drop_database(db_name)
    try:
        now = datetime.now(timezone.utc).isoformat()
        await server.db.restaurants.insert_many([
            {
                "id": str(uuid.uuid4()),
                "name": name,
                "username": username,
                "password": pwd_context.hash(TEST_PASSWORD),
                "location": location,
                "role": role,
                "token_version": 2 if username == "Simone" else 1,
                "boiler_count": 1,
                "created_at": now,
                "order_counter": 0,
            }
            for username, name, location, role in (
                ("Admin", "Amministratore", "Amministrazione", "admin"),
                ("Simone", "Simone", "Amministrazione", "admin"),
                ("Flaminio", "Pastasciutta Roma", "Flaminio", "restaurant"),
                ("Magazziniere", "Magazziniere", "Magazzino", "magazzino"),
                ("Federico", "Supervisore", "Supervisione", "supervisor"),
            )
        ])
        transport = httpx.ASGITransport(app=server.app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
            timeout=30,
        ) as client:
            assert (await client.post("/api/seed")).status_code in (404, 405)
            await bootstrap.initialize_application()

            async def login(username, password):
                response = await client.post(
                    "/api/auth/login",
                    json={"username": username, "password": password},
                )
                assert response.status_code == 200, response.text
                return {"Authorization": f"Bearer {response.json()['token']}"}

            admin_headers = await login("Admin", TEST_PASSWORD)
            simone_headers = await login("Simone", TEST_PASSWORD)
            flaminio_headers = await login("Flaminio", TEST_PASSWORD)
            warehouse_headers = await login("Magazziniere", TEST_PASSWORD)
            federico_headers = await login("Federico", TEST_PASSWORD)

            wrong_password = await client.post(
                "/api/auth/login",
                json={"username": "Federico", "password": "definitely-wrong-password"},
            )
            assert wrong_password.status_code == 401

            for headers in (
                admin_headers,
                simone_headers,
                flaminio_headers,
                warehouse_headers,
                federico_headers,
            ):
                me = await client.get("/api/auth/me", headers=headers)
                assert me.status_code == 200

            diagnostics = await client.get("/api/admin/diagnostics", headers=admin_headers)
            assert diagnostics.status_code == 200
            forbidden_diagnostics = await client.get(
                "/api/admin/diagnostics", headers=flaminio_headers
            )
            assert forbidden_diagnostics.status_code == 403

            order = await client.post(
                "/api/orders",
                headers=flaminio_headers,
                json={"description": "CARB gate fase 3"},
            )
            assert order.status_code == 200, order.text
            order_id = order.json()["id"]
            assert (await client.post(
                f"/api/orders/{order_id}/timer/start", headers=flaminio_headers
            )).status_code == 200
            assert (await client.post(
                f"/api/orders/{order_id}/kitchen-complete", headers=flaminio_headers
            )).status_code == 200
            assert (await client.post(
                f"/api/orders/{order_id}/hide-generale", headers=flaminio_headers
            )).status_code == 200
            daily_report = await client.get("/api/report/daily", headers=flaminio_headers)
            assert daily_report.status_code == 200
            assert daily_report.json()["total_orders"] == 1
            assert any(
                row["description"] == "CARB gate fase 3"
                for row in daily_report.json()["items"]
            )

            cash_saved = await client.put(
                "/api/cash/daily",
                headers=flaminio_headers,
                json={"mattina": "100", "altro": "10"},
            )
            assert cash_saved.status_code == 200, cash_saved.text
            audit = await client.get("/api/admin/audit-log", headers=admin_headers)
            assert audit.status_code == 200
            assert any(
                row.get("restaurant_id") == order.json()["restaurant_id"]
                for row in audit.json()["items"]
            )

            product_payload = {
                "name": "Prodotto fase 3",
                "unit": "pz",
                "supplier": "Test supplier",
                "quantity": 10,
                "image_data": "",
            }
            forbidden_product = await client.post(
                "/api/products",
                headers=warehouse_headers,
                json=product_payload,
            )
            assert forbidden_product.status_code == 403
            product = await client.post(
                "/api/products",
                headers=admin_headers,
                json=product_payload,
            )
            assert product.status_code == 200, product.text
            product_id = product.json()["id"]

            unavailable_request = await client.post(
                "/api/richieste",
                headers=flaminio_headers,
                json={
                    "items": [{
                        "product_id": product_id,
                        "product_name": "Prodotto fase 3",
                        "unit": "pz",
                        "supplier": "Test supplier",
                        "quantity": 11,
                    }],
                    "extra_note": "",
                },
            )
            assert unavailable_request.status_code == 409
            assert "disponibili 10, richiesti 11" in unavailable_request.json()["detail"]

            race_product = await client.post(
                "/api/products",
                headers=admin_headers,
                json={
                    "name": "Prodotto concorrenza",
                    "unit": "pz",
                    "supplier": "Test supplier",
                    "quantity": 10,
                    "image_data": "",
                },
            )
            assert race_product.status_code == 200, race_product.text
            race_product_id = race_product.json()["id"]
            race_payload = {
                "items": [{
                    "product_id": race_product_id,
                    "product_name": "Prodotto concorrenza",
                    "unit": "pz",
                    "supplier": "Test supplier",
                    "quantity": 6,
                }],
                "extra_note": "",
            }
            concurrent_results = await asyncio.gather(
                client.post(
                    "/api/richieste",
                    headers=flaminio_headers,
                    json=race_payload,
                ),
                client.post(
                    "/api/richieste",
                    headers=admin_headers,
                    json=race_payload,
                ),
            )
            assert sorted(result.status_code for result in concurrent_results) == [200, 409]

            request = await client.post(
                "/api/richieste",
                headers=flaminio_headers,
                json={
                    "items": [{
                        "product_id": product_id,
                        "product_name": "Prodotto fase 3",
                        "unit": "pz",
                        "supplier": "Test supplier",
                        "quantity": 3,
                    }],
                    "extra_note": "gate fase 3",
                },
            )
            assert request.status_code == 200, request.text
            request_id = request.json()["id"]

            reserved_request = await client.post(
                "/api/richieste",
                headers=flaminio_headers,
                json={
                    "items": [{
                        "product_id": product_id,
                        "product_name": "Prodotto fase 3",
                        "unit": "pz",
                        "supplier": "Test supplier",
                        "quantity": 8,
                    }],
                    "extra_note": "",
                },
            )
            assert reserved_request.status_code == 409
            assert "disponibili 7, richiesti 8" in reserved_request.json()["detail"]

            extra_note_params = {
                "date_from": "2020-01-01",
                "date_to": "2030-12-31",
            }
            for allowed_headers in (
                admin_headers,
                simone_headers,
                warehouse_headers,
            ):
                extra_notes = await client.get(
                    "/api/richieste/extra-notes",
                    headers=allowed_headers,
                    params=extra_note_params,
                )
                assert extra_notes.status_code == 200, extra_notes.text
                assert any(
                    row["id"] == request_id
                    and row["extra_note"] == "gate fase 3"
                    for row in extra_notes.json()
                )
            for forbidden_headers in (flaminio_headers, federico_headers):
                forbidden_extra_notes = await client.get(
                    "/api/richieste/extra-notes",
                    headers=forbidden_headers,
                    params=extra_note_params,
                )
                assert forbidden_extra_notes.status_code == 403
            anonymous_extra_notes = await client.get(
                "/api/richieste/extra-notes",
                params=extra_note_params,
            )
            assert anonymous_extra_notes.status_code in (401, 403)

            evaded = await client.patch(
                f"/api/richieste/{request_id}/evade", headers=warehouse_headers
            )
            assert evaded.status_code == 200, evaded.text
            assert evaded.json()["status"] == "evasa"
            missing_checker = await client.patch(
                f"/api/richieste/{request_id}/conferma",
                headers=flaminio_headers,
                json={"checker_name": " "},
            )
            assert missing_checker.status_code == 400
            confirmed = await client.patch(
                f"/api/richieste/{request_id}/conferma",
                headers=flaminio_headers,
                json={"checker_name": "Mario Controllo"},
            )
            assert confirmed.status_code == 200
            assert confirmed.json()["status"] == "confermata"
            assert confirmed.json()["transport_checked_by"] == "Mario Controllo"
            assert confirmed.json()["transport_check_outcome"] == "confermata"

            dispatch_day = request.json()["dispatch_date"][:10]
            for allowed_headers in (
                admin_headers,
                simone_headers,
                warehouse_headers,
            ):
                transport_restaurants = await client.get(
                    "/api/transport-checks/restaurants",
                    headers=allowed_headers,
                )
                assert transport_restaurants.status_code == 200
                assert any(
                    row["id"] == request.json()["restaurant_id"]
                    and set(row).issubset({"id", "location"})
                    for row in transport_restaurants.json()
                )
            for forbidden_headers in (flaminio_headers, federico_headers):
                forbidden_transport_restaurants = await client.get(
                    "/api/transport-checks/restaurants",
                    headers=forbidden_headers,
                )
                assert forbidden_transport_restaurants.status_code == 403
            anonymous_transport_restaurants = await client.get(
                "/api/transport-checks/restaurants",
            )
            assert anonymous_transport_restaurants.status_code in (401, 403)

            transport_checks = await client.get(
                "/api/admin/transport-checks",
                headers=admin_headers,
                params={
                    "restaurant_id": request.json()["restaurant_id"],
                    "date_from": dispatch_day,
                    "date_to": dispatch_day,
                },
            )
            assert transport_checks.status_code == 200, transport_checks.text
            assert any(
                row["id"] == request_id
                and row["transport_checked_by"] == "Mario Controllo"
                for row in transport_checks.json()
            )
            simone_transport_checks = await client.get(
                "/api/admin/transport-checks",
                headers=simone_headers,
                params={
                    "restaurant_id": request.json()["restaurant_id"],
                    "date_from": dispatch_day,
                    "date_to": dispatch_day,
                },
            )
            assert simone_transport_checks.status_code == 200
            warehouse_transport_checks = await client.get(
                "/api/admin/transport-checks",
                headers=warehouse_headers,
                params={
                    "restaurant_id": request.json()["restaurant_id"],
                    "date_from": dispatch_day,
                    "date_to": dispatch_day,
                },
            )
            assert warehouse_transport_checks.status_code == 200
            assert any(
                row["id"] == request_id
                for row in warehouse_transport_checks.json()
            )
            for forbidden_headers in (
                flaminio_headers,
                federico_headers,
            ):
                forbidden_transport_checks = await client.get(
                    "/api/admin/transport-checks",
                    headers=forbidden_headers,
                    params={
                        "restaurant_id": request.json()["restaurant_id"],
                        "date_from": dispatch_day,
                        "date_to": dispatch_day,
                    },
                )
                assert forbidden_transport_checks.status_code == 403
            anonymous_transport_checks = await client.get(
                "/api/admin/transport-checks",
                params={
                    "restaurant_id": request.json()["restaurant_id"],
                    "date_from": dispatch_day,
                    "date_to": dispatch_day,
                },
            )
            assert anonymous_transport_checks.status_code in (401, 403)

            product_doc = await server.db.products.find_one({"id": product_id})
            assert product_doc["quantity"] == 7
            assert await server.db.stock_movements.count_documents({
                "product_id": product_id,
                "cause": "evasione",
                "delta": -3,
            }) == 1

            error_request = await client.post(
                "/api/richieste",
                headers=flaminio_headers,
                json={
                    "items": [{
                        "product_id": product_id,
                        "product_name": "Prodotto fase 3",
                        "unit": "pz",
                        "supplier": "Test supplier",
                        "quantity": 1,
                    }],
                    "extra_note": "gate controllo errore",
                },
            )
            assert error_request.status_code == 200, error_request.text
            error_request_id = error_request.json()["id"]
            error_evaded = await client.patch(
                f"/api/richieste/{error_request_id}/evade",
                headers=warehouse_headers,
            )
            assert error_evaded.status_code == 200, error_evaded.text
            missing_error_checker = await client.patch(
                f"/api/richieste/{error_request_id}/errore",
                headers=flaminio_headers,
                json={"checker_name": " ", "reason": "Collo mancante"},
            )
            assert missing_error_checker.status_code == 400
            reported_error = await client.patch(
                f"/api/richieste/{error_request_id}/errore",
                headers=flaminio_headers,
                json={
                    "checker_name": "Anna Controllo",
                    "reason": "Collo mancante",
                },
            )
            assert reported_error.status_code == 200, reported_error.text
            assert reported_error.json()["status"] == "errore"
            assert reported_error.json()["transport_checked_by"] == "Anna Controllo"
            assert reported_error.json()["transport_check_outcome"] == "errore"
            queued_email = await server.db.email_notification_outbox.find_one(
                {
                    "request_id": error_request_id,
                    "type": "goods_receipt_error",
                },
                {"_id": 0},
            )
            assert queued_email is not None
            assert queued_email["status"] == "pending"
            assert queued_email["to"] == "info@pastasciuttaroma.it"
            assert queued_email["payload"]["reason"] == "Collo mancante"
            assert queued_email["payload"]["checker_name"] == "Anna Controllo"

            invoice = await client.post(
                "/api/invoices",
                headers=flaminio_headers,
                json={
                    "supplier": "Test supplier",
                    "image_data": PNG_1X1,
                    "importo": 12.5,
                    "ddt_number": "P3-1",
                },
            )
            assert invoice.status_code == 200, invoice.text
            invoice_id = invoice.json()["id"]
            invoice_doc = await server.db.invoices.find_one({"id": invoice_id})
            created_files.add(invoice_doc["image_file"])
            fetched_invoice = await client.get(
                f"/api/invoices/{invoice_id}", headers=flaminio_headers
            )
            assert fetched_invoice.status_code == 200
            assert fetched_invoice.json()["ddt_number"] == "P3-1"

            versamento = await client.post(
                "/api/versamenti",
                headers=flaminio_headers,
                json={"description": "Gate fase 3", "image_data": PNG_1X1},
            )
            assert versamento.status_code == 200, versamento.text
            versamento_id = versamento.json()["id"]
            versamento_doc = await server.db.versamenti.find_one({"id": versamento_id})
            created_files.add(versamento_doc["image_file"])

            chiusura = await client.post(
                "/api/chiusure",
                headers=flaminio_headers,
                json={"description": "Gate fase 3", "image_data": PNG_1X1},
            )
            assert chiusura.status_code == 200, chiusura.text
            chiusura_id = chiusura.json()["id"]
            chiusura_doc = await server.db.chiusure.find_one({"id": chiusura_id})
            created_files.add(chiusura_doc["image_file"])

            # Two days ago the locale worked but only sent the afternoon closure
            flaminio_id = chiusura_doc["restaurant_id"]
            past_day = datetime.now(ROME_TZ).replace(
                hour=0, minute=0, second=0, microsecond=0
            ) - timedelta(days=2)

            def at(hour, minute):
                return (past_day + timedelta(hours=hour, minutes=minute)).astimezone(
                    timezone.utc
                ).isoformat()

            await server.db.archived_orders.insert_many([
                {"id": f"old-{index}", "restaurant_id": flaminio_id, "created_at": at(*moment)}
                for index, moment in enumerate(((12, 30), (21, 40)))
            ])
            await server.db.chiusure.insert_one({
                "id": "afternoon", "restaurant_id": flaminio_id, "tipologia": "Report",
                "image_file": "x.jpg", "piatti_file": "y.jpg",
                "chiusura_date": at(17, 10), "created_at": at(17, 10),
            })

            async def notifications():
                response = await client.get(
                    "/api/federico/notifications", headers=federico_headers
                )
                assert response.status_code == 200, response.text
                return response.json()

            found = await notifications()
            assert found["unread"] == 1
            assert [
                (item["location"], item["date"], item["missing"]) for item in found["items"]
            ] == [("Flaminio", past_day.date().isoformat(), ["report", "piatti"])]
            # The day is checked only once it is over, at midnight
            midnight = past_day + timedelta(days=1)
            before = await list_closure_notifications(midnight - timedelta(minutes=1))
            assert before["items"] == []
            assert len((await list_closure_notifications(midnight))["items"]) == 1
            for headers in (admin_headers, simone_headers, flaminio_headers, warehouse_headers):
                assert (await client.get(
                    "/api/federico/notifications", headers=headers
                )).status_code == 403
            assert (await client.post(
                "/api/federico/notifications/read", headers=federico_headers
            )).status_code == 200
            found = await notifications()
            assert (found["unread"], len(found["items"])) == (0, 1)
            # Uploaded after midnight: the notice stays and says it was late
            await server.db.chiusure.insert_one({
                "id": "late", "restaurant_id": flaminio_id, "tipologia": "Piatti",
                "image_file": "x.jpg", "piatti_file": "",
                "chiusura_date": at(22, 0), "created_at": at(33, 0),
            })
            [late] = (await notifications())["items"]
            assert (late["missing"], late["late"]) == (["report"], ["piatti"])
            await server.db.chiusure.update_one(
                {"id": "late"}, {"$set": {"piatti_file": "y.jpg"}}
            )
            [late] = (await notifications())["items"]
            assert (late["missing"], late["late"]) == ([], ["report", "piatti"])
            assert datetime.fromisoformat(late["late_at"]) == datetime.fromisoformat(at(33, 0))
            # Uploaded by midnight: nothing to notify
            await server.db.chiusure.update_one(
                {"id": "late"}, {"$set": {"chiusura_date": at(22, 0), "created_at": at(22, 0)}}
            )
            assert (await notifications())["items"] == []

            # Deposit photos against the black number of the VERS cell
            day = past_day.date().isoformat()
            await server.db.versamenti.insert_many([
                {
                    "id": f"deposit-{index}", "restaurant_id": flaminio_id,
                    "description": text, "image_file": "x.jpg", "created_at": at(18, index),
                }
                for index, text in enumerate(("", "Mance"))
            ])
            await server.db.cash_daily_counts.update_one(
                {"restaurant_id": flaminio_id, "date_rome": day},
                {"$set": {
                    "vers": '1000<span style="color: #dc2626">+50</span>', "vers_color": "",
                    "arr": "=10-2,5", "comments": {"arr": "resto"},
                }},
                upsert=True,
            )

            async def deposit():
                response = await client.get(
                    "/api/federico/deposit-checks",
                    params={"restaurant_id": flaminio_id}, headers=federico_headers,
                )
                assert response.status_code == 200, response.text
                [item] = [row for row in response.json()["items"] if row["date"] == day]
                return item["status"], item["report_amount"], item["photo"]["amount"]

            async def read(**body):
                return (await client.put(
                    "/api/federico/deposit-checks/deposit-0", json=body, headers=federico_headers
                )).status_code

            assert await deposit() == ("to_read", 1000, None)
            assert await read(amount=1900, certain=False) == 200
            assert await deposit() == ("to_check", 1000, None)
            assert await read(amount=1900, certain=True) == 200
            assert await deposit() == ("different", 1000, 1900)
            assert await read(amount=1000, confirmed=True) == 200
            # An automatic reading never replaces what Federico confirmed
            assert await read(amount=1900, certain=True) == 200
            assert await deposit() == ("ok", 1000, 1000)
            assert (await client.put(
                "/api/federico/deposit-checks/deposit-1", json={"amount": 5},
                headers=federico_headers,
            )).status_code == 404
            # The page of the locale does not show what was read
            assert not {"amount", "certain", "confirmed"} & set((await client.get(
                "/api/versamenti", headers=flaminio_headers
            )).json()[0])

            roundings = (await client.get(
                "/api/federico/rounding-checks", headers=federico_headers
            )).json()
            assert [
                (row["location"], row["date"], row["value"], row["comment"])
                for row in roundings["items"]
            ] == [("Flaminio", day, 7.5, "resto")]
            for headers in (admin_headers, simone_headers, flaminio_headers, warehouse_headers):
                for path in ("deposit-checks", "rounding-checks"):
                    assert (await client.get(
                        f"/api/federico/{path}", headers=headers
                    )).status_code == 403

            beverages = await client.get("/api/beverages", headers=flaminio_headers)
            assert beverages.status_code == 200
            assert len(beverages.json()) == 9

            assert (await client.delete(
                f"/api/invoices/{invoice_id}", headers=admin_headers
            )).status_code == 200
            assert (await client.delete(
                f"/api/versamenti/{versamento_id}", headers=admin_headers
            )).status_code == 200
            assert (await client.delete(
                f"/api/chiusure/{chiusura_id}", headers=admin_headers
            )).status_code == 200

            index_info = await server.db.orders.index_information()
            assert "uniq_restaurant_order_number" in index_info
            assert index_info["uniq_restaurant_order_number"]["unique"] is True
    finally:
        await server.client.drop_database(db_name)
        for filename in created_files:
            path = UPLOADS_DIR / filename
            if path.exists():
                path.unlink()
