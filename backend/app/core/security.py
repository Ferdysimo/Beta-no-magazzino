from datetime import datetime, timezone

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from passlib.context import CryptContext

from .config import (
    ADMIN_MIN_TOKEN_VERSION,
    ALGORITHM,
    SECRET_KEY,
    SIMONE_MIN_TOKEN_VERSION,
)
from .database import db


security = HTTPBearer()
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def is_federico(token_data: dict) -> bool:
    return (
        token_data.get("role") == "supervisor"
        and token_data.get("username") == "Federico"
    )


def can_impersonate(token_data: dict) -> bool:
    return token_data.get("role") == "admin" or is_federico(token_data)


def require_admin(token_data: dict) -> None:
    if token_data.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin only")


def require_admin_or_federico(token_data: dict) -> None:
    if not can_impersonate(token_data):
        raise HTTPException(status_code=403, detail="Admin or Federico only")


def create_token(
    restaurant_id: str,
    restaurant_name: str,
    role: str = "restaurant",
    username: str = "",
    token_version: int = 1,
) -> str:
    payload = {
        "restaurant_id": restaurant_id,
        "restaurant_name": restaurant_name,
        "username": username or restaurant_name,
        "role": role,
        "token_version": token_version,
        "exp": datetime.now(timezone.utc).timestamp() + 86400 * 7,
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


async def session_is_current(account_id: str, token_version) -> bool:
    """Una sessione vale finche l'account conserva la versione con cui e nata.

    Cambiare password alza la versione. Se il database non risponde l'errore
    prosegue: rispondere 401 scollegherebbe tutte le casse.
    """
    account = await db.restaurants.find_one(
        {"id": account_id}, {"_id": 0, "token_version": 1}
    )
    if account is None:
        return False
    try:
        return int(token_version or 1) == int(account.get("token_version") or 1)
    except (TypeError, ValueError):
        return False


async def verify_token(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    request: Request = None,
) -> dict:
    try:
        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=[ALGORITHM])
        payload["authenticated_restaurant_id"] = payload.get("restaurant_id", "")
        username = payload.get("username")
        minimum_version = {
            "Admin": ADMIN_MIN_TOKEN_VERSION,
            "Simone": SIMONE_MIN_TOKEN_VERSION,
        }.get(username)
        if minimum_version is not None:
            try:
                token_version = int(payload.get("token_version") or 0)
            except (TypeError, ValueError):
                token_version = 0
            if token_version < minimum_version:
                raise HTTPException(status_code=401, detail="Token revoked")
        if not await session_is_current(
            payload["authenticated_restaurant_id"], payload.get("token_version")
        ):
            raise HTTPException(status_code=401, detail="Token revoked")
        if can_impersonate(payload) and request:
            admin_restaurant_id = request.headers.get("X-Admin-Restaurant-Id")
            if admin_restaurant_id:
                payload["restaurant_id"] = admin_restaurant_id
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")
