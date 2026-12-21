"""API della chat bevande della Cassa (pilota Flaminio).

Matrice di accesso:
- anonimo: rifiutato da ``verify_token``;
- locale: solo Flaminio, sul proprio locale; legge qualunque giornata passata
  ma scrive (invio, modifica, cancellazione) soltanto sulla giornata di oggi;
- magazzino: rifiutato;
- Federico, Admin e Simone: lettura e correzione su Flaminio, anche per
  giornate gia chiuse, con il locale selezionato o ``restaurant_id`` esplicito.

Le bevande non creano ordini, non toccano la numerazione delle paste e non
compaiono su bollitori, Tablet Generale o Monitor Clienti.
"""

import re
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request

from app.core.database import db
from app.core.deps import _effective_restaurant_id
from app.core.security import can_impersonate, verify_token
from app.core.time import _today_rome_str
from app.core.ws_manager import manager
from app.schemas import BeverageEntryCreate, BeverageEntryUpdate
from app.services import beverage_entries as entries_service
from app.services.beverage_entries import BeverageEntryError
from app.services.beverage_prices import _get_beverage_catalog_for
from app.services.report import _get_pasta_dict_for


router = APIRouter()

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ALLOWED_ROLES = {"restaurant", "admin", "supervisor"}


def _author_label(token_data: dict) -> str:
    return str(token_data.get("username") or token_data.get("restaurant_name") or "Cassa")[:60]


def _require_role(token_data: dict) -> None:
    if token_data.get("role") not in _ALLOWED_ROLES:
        raise HTTPException(status_code=403, detail="Chat bevande non autorizzata")


def _resolve_date(date_param: Optional[str]) -> str:
    today = _today_rome_str()
    if not date_param:
        return today
    if not _DATE_RE.match(date_param):
        raise HTTPException(status_code=400, detail="Data non valida (formato YYYY-MM-DD)")
    if date_param > today:
        raise HTTPException(status_code=400, detail="Data non puo essere nel futuro")
    return date_param


async def _load_flaminio(restaurant_id: str) -> dict:
    restaurant = await db.restaurants.find_one(
        {"id": restaurant_id}, {"_id": 0, "id": 1, "username": 1, "location": 1, "role": 1}
    )
    if not entries_service.is_flaminio_restaurant(restaurant):
        raise HTTPException(status_code=403, detail="Chat bevande attiva solo per Flaminio")
    return restaurant


async def _resolve_target(request: Request, token_data: dict, explicit_rid: Optional[str]) -> str:
    _require_role(token_data)
    if can_impersonate(token_data):
        rid = str(explicit_rid or "").strip() or await _effective_restaurant_id(request, token_data)
    else:
        own = token_data.get("authenticated_restaurant_id") or token_data.get("restaurant_id")
        if explicit_rid and explicit_rid != own:
            raise HTTPException(status_code=403, detail="Non puoi usare la chat di un altro locale")
        rid = own
    await _load_flaminio(rid)
    return rid


def _require_write_date(token_data: dict, date_rome: str) -> None:
    if can_impersonate(token_data):
        return
    if date_rome != _today_rome_str():
        raise HTTPException(
            status_code=403,
            detail="Le giornate chiuse si correggono solo da Federico o Admin",
        )


async def _catalog_names(restaurant_id: str) -> dict:
    catalog = await _get_beverage_catalog_for(restaurant_id)
    return {str(item["sigla"]).upper(): item.get("name") or item["sigla"] for item in catalog}


async def _payload(restaurant_id: str, date_rome: str) -> dict:
    entries = await entries_service.list_entries(restaurant_id, date_rome)
    return {
        "restaurant_id": restaurant_id,
        "date": date_rome,
        "entries": entries,
        "totals": entries_service.totals_by_sigla(entries),
    }


async def _notify(restaurant_id: str, date_rome: str) -> None:
    # Magazzino Sera e Vendite bevande del Report seguono la chat.
    await entries_service.sync_sera_if_flaminio(restaurant_id, date_rome)
    await manager.broadcast_to_restaurant(restaurant_id, {
        "type": "beverage_entries_updated",
        "date": date_rome,
    })


@router.get("/beverages/entries")
async def read_beverage_entries(
    request: Request,
    date: Optional[str] = None,
    restaurant_id: Optional[str] = None,
    token_data: dict = Depends(verify_token),
):
    rid = await _resolve_target(request, token_data, restaurant_id)
    return await _payload(rid, _resolve_date(date))


@router.post("/beverages/entries")
async def create_beverage_entry(
    data: BeverageEntryCreate,
    request: Request,
    token_data: dict = Depends(verify_token),
):
    rid = await _resolve_target(request, token_data, data.restaurant_id)
    date_rome = _resolve_date(data.date)
    _require_write_date(token_data, date_rome)
    names = await _catalog_names(rid)
    pasta = await _get_pasta_dict_for(rid)
    rest, items = entries_service.split_order_text(data.text, names.keys(), pasta.keys())
    order_id = ""
    order_number = None
    if data.order_id:
        order = await db.orders.find_one(
            {"id": data.order_id, "restaurant_id": rid}, {"_id": 0, "id": 1, "order_number": 1}
        )
        if not order:
            raise HTTPException(status_code=404, detail="Comanda collegata non trovata")
        order_id, order_number = order["id"], order.get("order_number")
    try:
        if not items:
            # Correzioni dal riquadro bevande: ammessa anche la sigla senza numero.
            items = [entries_service.parse_entry_text(data.text, names.keys())]
        elif rest:
            raise BeverageEntryError(f"Testo non riconosciuto come bevanda: {rest}")
        created = await entries_service.create_entries(
            rid,
            date_rome,
            items,
            names,
            data.text.strip(),
            token_data.get("authenticated_restaurant_id") or token_data.get("restaurant_id") or "",
            _author_label(token_data),
            order_id=order_id,
            order_number=order_number,
        )
    except BeverageEntryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await _notify(rid, date_rome)
    return {"entry": created[0], "created": created, **(await _payload(rid, date_rome))}


async def _load_entry_for_write(entry_id: str, request: Request, token_data: dict) -> dict:
    _require_role(token_data)
    entry = await entries_service.get_entry(entry_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Riga non trovata")
    rid = await _resolve_target(request, token_data, entry["restaurant_id"])
    if rid != entry["restaurant_id"]:
        raise HTTPException(status_code=404, detail="Riga non trovata")
    _require_write_date(token_data, entry["date_rome"])
    return entry


@router.patch("/beverages/entries/{entry_id}")
async def update_beverage_entry(
    entry_id: str,
    data: BeverageEntryUpdate,
    request: Request,
    token_data: dict = Depends(verify_token),
):
    entry = await _load_entry_for_write(entry_id, request, token_data)
    names = await _catalog_names(entry["restaurant_id"])
    try:
        sigla, quantity = entries_service.parse_entry_text(data.text, names.keys())
        updated = await entries_service.update_entry(
            entry, sigla, names[sigla], quantity, _author_label(token_data)
        )
    except BeverageEntryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await _notify(entry["restaurant_id"], entry["date_rome"])
    return {"entry": updated, **(await _payload(entry["restaurant_id"], entry["date_rome"]))}


@router.delete("/beverages/entries/{entry_id}")
async def delete_beverage_entry(
    entry_id: str,
    request: Request,
    token_data: dict = Depends(verify_token),
):
    entry = await _load_entry_for_write(entry_id, request, token_data)
    try:
        deleted = await entries_service.delete_entry(entry, _author_label(token_data))
    except BeverageEntryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await _notify(entry["restaurant_id"], entry["date_rome"])
    return {"entry": deleted, **(await _payload(entry["restaurant_id"], entry["date_rome"]))}
