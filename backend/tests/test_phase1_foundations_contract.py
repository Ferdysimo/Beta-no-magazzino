import asyncio
import hashlib
import json
import sys
from urllib.parse import parse_qs, urlparse
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import jwt
import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from starlette.requests import Request


BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import server
from app.core import files as files_module
from app.core import security as security_module
from app.core.config import ALGORITHM, SECRET_KEY
from app.core.database import db
from app.core.security import can_impersonate, create_token, require_admin
from app.core.time import _rome_date_bounds_utc
from app.schemas import OrderCreate
from app.routers import websocket as websocket_router


EXPECTED_OPENAPI_SHA256 = "37e177dcd284895578a518b183ae4bb204d3846d6802a40cb05617cdb37823dc"


def _request(headers=None) -> Request:
    raw_headers = [
        (str(key).lower().encode("latin-1"), str(value).encode("latin-1"))
        for key, value in (headers or {}).items()
    ]
    return Request({"type": "http", "method": "GET", "path": "/", "headers": raw_headers})


def _credentials(token: str) -> HTTPAuthorizationCredentials:
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)


def _raw_token(**overrides) -> str:
    payload = {
        "restaurant_id": "restaurant-1",
        "restaurant_name": "Flaminio",
        "username": "Flaminio",
        "role": "restaurant",
        "token_version": 1,
        "exp": datetime.now(timezone.utc).timestamp() + 3600,
        **overrides,
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def verify_token(credentials, request) -> dict:
    return asyncio.run(security_module.verify_token(credentials, request))


class _Accounts:
    """Versioni salvate negli account; senza indicazioni valgono 1."""

    def __init__(self):
        self.versions = {}
        self.missing = set()

    async def find_one(self, query, _projection=None):
        account_id = query["id"]
        if account_id in self.missing:
            return None
        version = self.versions.get(account_id)
        return {} if version is None else {"token_version": version}


@pytest.fixture(autouse=True)
def accounts(monkeypatch):
    fake = _Accounts()
    monkeypatch.setattr(security_module, "db", SimpleNamespace(restaurants=fake))
    return fake


def test_openapi_contract_is_unchanged():
    spec = server.app.openapi()
    encoded = json.dumps(
        spec,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode()

    assert hashlib.sha256(encoded).hexdigest() == EXPECTED_OPENAPI_SHA256
    assert len(spec["paths"]) == 107
    assert len(spec.get("components", {}).get("schemas", {})) == 41


def test_server_keeps_legacy_reexports_and_one_canonical_order_schema():
    assert server.db is db
    assert server.verify_token is security_module.verify_token
    assert server.OrderCreate is OrderCreate
    assert set(OrderCreate.model_fields) == {"description", "order_number"}
    assert OrderCreate(description="CARB").order_number is None


def test_foundation_modules_do_not_import_server():
    app_dir = BACKEND_DIR / "app"
    for path in app_dir.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        assert "import server" not in source
        assert "from server import" not in source


def test_create_and_verify_restaurant_token():
    token = create_token("restaurant-1", "Flaminio", username="Flaminio")
    payload = verify_token(_credentials(token), _request())

    assert payload["restaurant_id"] == "restaurant-1"
    assert payload["restaurant_name"] == "Flaminio"
    assert payload["role"] == "restaurant"


def test_only_admin_or_federico_impersonation_header_changes_restaurant():
    restaurant_payload = verify_token(
        _credentials(_raw_token()),
        _request({"X-Admin-Restaurant-Id": "restaurant-2"}),
    )
    admin_payload = verify_token(
        _credentials(_raw_token(role="admin", username="Admin")),
        _request({"X-Admin-Restaurant-Id": "restaurant-2"}),
    )
    federico_payload = verify_token(
        _credentials(_raw_token(role="supervisor", username="Federico")),
        _request({"X-Admin-Restaurant-Id": "restaurant-2"}),
    )

    assert restaurant_payload["restaurant_id"] == "restaurant-1"
    assert admin_payload["restaurant_id"] == "restaurant-2"
    assert federico_payload["restaurant_id"] == "restaurant-2"


def test_federico_keeps_supervisor_role_and_explicit_impersonation_capability():
    payload = verify_token(
        _credentials(_raw_token(role="supervisor", username="Federico")),
        _request(),
    )

    assert payload["role"] == "supervisor"
    assert can_impersonate(payload) is True


def test_federico_is_not_an_admin_for_global_mutations():
    with pytest.raises(HTTPException) as exc_info:
        require_admin({"role": "supervisor", "username": "Federico"})
    assert exc_info.value.status_code == 403
    require_admin({"role": "admin", "username": "Simone"})


def test_old_simone_token_is_rejected():
    with pytest.raises(HTTPException) as exc_info:
        verify_token(
            _credentials(_raw_token(role="admin", username="Simone", token_version=1)),
            _request(),
        )

    assert exc_info.value.status_code == 401
    assert exc_info.value.detail == "Token revoked"


def test_admin_minimum_version_revokes_only_old_admin_tokens(monkeypatch, accounts):
    monkeypatch.setattr(security_module, "ADMIN_MIN_TOKEN_VERSION", 0)
    legacy_admin = verify_token(
        _credentials(_raw_token(role="admin", username="Admin", token_version=None)),
        _request(),
    )
    assert legacy_admin["username"] == "Admin"

    monkeypatch.setattr(security_module, "ADMIN_MIN_TOKEN_VERSION", 3)

    with pytest.raises(HTTPException) as exc_info:
        verify_token(
            _credentials(_raw_token(role="admin", username="Admin", token_version=2)),
            _request(),
        )

    assert exc_info.value.status_code == 401
    assert exc_info.value.detail == "Token revoked"

    accounts.versions["admin-1"] = 3
    current_admin = verify_token(
        _credentials(_raw_token(
            restaurant_id="admin-1", role="admin", username="Admin", token_version=3,
        )),
        _request(),
    )
    restaurant = verify_token(
        _credentials(_raw_token(username="Flaminio", token_version=None)),
        _request(),
    )
    assert current_admin["username"] == "Admin"
    assert restaurant["username"] == "Flaminio"


def test_password_change_disconnects_only_that_account(accounts):
    accounts.versions["restaurant-1"] = 4
    flaminio = _credentials(_raw_token(token_version=4))
    grazie = _credentials(_raw_token(restaurant_id="restaurant-2", username="Grazie"))
    assert verify_token(flaminio, _request())["restaurant_id"] == "restaurant-1"

    accounts.versions["restaurant-1"] = 5

    with pytest.raises(HTTPException) as exc_info:
        verify_token(flaminio, _request())
    assert exc_info.value.status_code == 401
    assert verify_token(grazie, _request())["restaurant_id"] == "restaurant-2"
    assert verify_token(
        _credentials(_raw_token(token_version=5)), _request()
    )["username"] == "Flaminio"


def test_deleted_account_is_disconnected(accounts):
    accounts.missing.add("restaurant-1")

    with pytest.raises(HTTPException) as exc_info:
        verify_token(_credentials(_raw_token()), _request())
    assert exc_info.value.status_code == 401


def test_impersonation_checks_the_account_that_logged_in(accounts):
    accounts.versions.update({"admin-1": 6, "restaurant-2": 9})

    payload = verify_token(
        _credentials(_raw_token(
            restaurant_id="admin-1", role="admin", username="Admin", token_version=6,
        )),
        _request({"X-Admin-Restaurant-Id": "restaurant-2"}),
    )

    assert payload["restaurant_id"] == "restaurant-2"


def test_database_failure_does_not_disconnect_the_tills(accounts, monkeypatch):
    async def unavailable(*_args):
        raise ConnectionError("database fermo")

    monkeypatch.setattr(accounts, "find_one", unavailable)

    with pytest.raises(ConnectionError):
        verify_token(_credentials(_raw_token()), _request())


def test_rome_day_bounds_keep_dst_semantics():
    spring_start, spring_end = map(datetime.fromisoformat, _rome_date_bounds_utc("2026-03-29"))
    autumn_start, autumn_end = map(datetime.fromisoformat, _rome_date_bounds_utc("2026-10-25"))

    assert (spring_end - spring_start).total_seconds() == 23 * 3600
    assert (autumn_end - autumn_start).total_seconds() == 25 * 3600


def test_image_storage_keeps_data_uri_extension_and_bytes(tmp_path, monkeypatch):
    monkeypatch.setattr(files_module, "UPLOADS_DIR", tmp_path)

    filename = files_module.save_image_to_disk("data:image/png;base64,aGVsbG8=", "test")

    assert filename.startswith("test_")
    assert filename.endswith(".png")
    assert (tmp_path / filename).read_bytes() == b"hello"


def test_upload_urls_are_signed_and_expire(tmp_path, monkeypatch):
    monkeypatch.setattr(files_module, "UPLOADS_DIR", tmp_path)
    (tmp_path / "document.jpg").write_bytes(b"content")

    url = files_module.build_upload_url("document.jpg", ttl_seconds=120)
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    expires = int(query["expires"][0])
    signature = query["signature"][0]

    assert files_module.verify_upload_signature("document.jpg", expires, signature).name == "document.jpg"
    with pytest.raises(HTTPException) as exc_info:
        files_module.verify_upload_signature("other.jpg", expires, signature)
    assert exc_info.value.status_code in (403, 404)
    monkeypatch.setattr(files_module.time, "time", lambda: expires + 1)
    with pytest.raises(HTTPException) as expired_info:
        files_module.verify_upload_signature("document.jpg", expires, signature)
    assert expired_info.value.status_code == 403


def test_removed_public_and_mock_routes_are_not_registered():
    paths = set(server.app.openapi()["paths"])
    assert "/api/seed" not in paths
    assert "/api/restaurants" not in paths
    assert "/api/admin/closures/generate-mock" not in paths
    assert "/api/admin/closures/mock" not in paths
    assert "/api/admin/closures/snapshot-today" not in paths
    assert "/api/admin/analisi-mensile/summary" not in paths


def test_websocket_ticket_is_short_lived_and_single_use():
    session = {"authenticated_restaurant_id": "restaurant-1", "token_version": 1}

    async def scenario():
        ticket = await websocket_router._issue_ticket("restaurant-1", session)
        assert await websocket_router._consume_ticket(ticket) == "restaurant-1"
        assert await websocket_router._consume_ticket(ticket) is None

    asyncio.run(scenario())


def test_websocket_ticket_expires_with_the_password(accounts):
    session = {"authenticated_restaurant_id": "admin-1", "token_version": 1}

    async def scenario():
        ticket = await websocket_router._issue_ticket("restaurant-2", session)
        accounts.versions["admin-1"] = 2
        assert await websocket_router._consume_ticket(ticket) is None

    asyncio.run(scenario())
