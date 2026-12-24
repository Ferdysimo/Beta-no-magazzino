from fastapi import APIRouter, Depends, HTTPException

from app.core.security import is_federico, verify_token
from app.schemas import DepositReading
from app.services.closure_notifications import (
    list_closure_notifications,
    mark_closure_notifications_read,
)
from app.services.deposit_checks import (
    list_deposit_checks,
    list_rounding_checks,
    save_deposit_reading,
)


router = APIRouter()

__all__ = [
    "get_federico_notifications",
    "read_federico_notifications",
    "get_deposit_checks",
    "put_deposit_reading",
    "get_rounding_checks",
]


def _require_federico(token_data: dict) -> None:
    # Only Federico: locali, magazzino, Admin and Simone are refused.
    if not is_federico(token_data):
        raise HTTPException(status_code=403, detail="Pagina riservata a Federico")


@router.get("/federico/notifications")
async def get_federico_notifications(token_data: dict = Depends(verify_token)):
    _require_federico(token_data)
    return await list_closure_notifications()


@router.post("/federico/notifications/read")
async def read_federico_notifications(token_data: dict = Depends(verify_token)):
    _require_federico(token_data)
    await mark_closure_notifications_read()
    return {"ok": True}


@router.get("/federico/deposit-checks")
async def get_deposit_checks(restaurant_id: str = None, token_data: dict = Depends(verify_token)):
    _require_federico(token_data)
    return await list_deposit_checks(restaurant_id)


@router.put("/federico/deposit-checks/{versamento_id}")
async def put_deposit_reading(
    versamento_id: str, reading: DepositReading, token_data: dict = Depends(verify_token)
):
    _require_federico(token_data)
    if reading.confirmed and reading.amount is None:
        raise HTTPException(status_code=400, detail="Importo mancante")
    if not await save_deposit_reading(versamento_id, **reading.model_dump()):
        raise HTTPException(status_code=404, detail="Foto non trovata")
    return {"ok": True}


@router.get("/federico/rounding-checks")
async def get_rounding_checks(token_data: dict = Depends(verify_token)):
    _require_federico(token_data)
    return await list_rounding_checks()
