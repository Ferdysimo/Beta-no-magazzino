"""Registro delle bevande inviate dalla chat della Cassa (pilota Flaminio).

Ogni invio e una riga autonoma della collection ``beverage_sale_entries``,
separata da ordini, numerazione, bollitori e tablet. Le vendite del giorno
sono sempre ricalcolate dalle righe valide: correggere un errore significa
cancellare o modificare la riga, oppure inviare uno storno (quantita negativa).
Righe cancellate e modifiche restano nel documento come audit.
"""

import re
import uuid
from datetime import datetime, timezone
from typing import Dict, Iterable, List, Optional, Tuple

from app.core.database import db


COLLECTION = "beverage_sale_entries"
MAX_QUANTITY = 99
_ENTRY_RE = re.compile(r"^\s*(-)?\s*(\d{1,2})?\s*([A-Za-z]{1,4})\s*$")


class BeverageEntryError(ValueError):
    """Errore operativo da mostrare al cassiere."""


def is_flaminio_restaurant(restaurant: Optional[dict]) -> bool:
    source = restaurant or {}
    if source.get("role") != "restaurant":
        return False
    return any(
        str(source.get(field) or "").strip().casefold() == "flaminio"
        for field in ("username", "location")
    )


def parse_entry_text(text: str, valid_siglas: Iterable[str]) -> Tuple[str, int]:
    """Interpreta ``C``, ``3 AL``, ``2C``, ``-C`` o ``-2 F``.

    Ritorna ``(sigla, quantita_con_segno)``; il segno meno indica uno storno.
    """
    match = _ENTRY_RE.match(str(text or ""))
    if not match:
        raise BeverageEntryError("Scrivi quantita e sigla, per esempio: C, 3 AL o -C")
    sign, qty_raw, sigla_raw = match.groups()
    sigla = sigla_raw.upper()
    siglas = {str(s).upper() for s in valid_siglas}
    if sigla not in siglas:
        raise BeverageEntryError(
            f"Sigla {sigla} sconosciuta. Valide: {', '.join(sorted(siglas))}"
        )
    quantity = int(qty_raw) if qty_raw else 1
    if quantity < 1 or quantity > MAX_QUANTITY:
        raise BeverageEntryError(f"Quantita non valida (da 1 a {MAX_QUANTITY})")
    return sigla, -quantity if sign else quantity


def _routable_match(text: str):
    """Match di un invio Cassa che puo essere una bevanda.

    Nella chat unica una bevanda deve avere la quantita davanti (``1 C``,
    ``2CZ``): una sigla da sola (``C``) resta una comanda per la cucina. Lo
    storno col meno (``-C``, ``-2 F``) e sempre una bevanda.
    """
    match = _ENTRY_RE.match(str(text or ""))
    if not match or not (match.group(1) or match.group(2)):
        return None
    return match


_MAYBE_BEVERAGE_RE = re.compile(r"(?:^|\s)-?\d{1,2}\s*[A-Za-z]{1,4}(?=\s|$)|^\s*-\s*[A-Za-z]{1,4}\s*$")


def looks_like_beverage_text(text: str) -> bool:
    """Controllo rapido senza database: c'e un "numero + sigla" o un "-sigla"."""
    return bool(_MAYBE_BEVERAGE_RE.search(str(text or "")))


def detect_beverage_text(
    text: str,
    beverage_siglas: Iterable[str],
    pasta_siglas: Iterable[str] = (),
) -> Optional[Tuple[str, int]]:
    """Riconosce un invio della Cassa composto da quantita (o meno) e sigla bevanda.

    Ritorna ``None`` se il testo e una pasta (o qualunque altra cosa): in caso di
    sigla presente sia tra le bevande sia nel dizionario paste prevale la pasta,
    cosi nessuna comanda viene sottratta alla cucina per errore.
    """
    pasta = {str(s).strip().upper() for s in pasta_siglas}
    match = _routable_match(text)
    if not match or match.group(3).upper() in pasta:
        return None
    try:
        return parse_entry_text(text, beverage_siglas)
    except BeverageEntryError:
        return None


_TOKEN_RE = re.compile(r"^(-)?(\d{1,2})([A-Za-z]{1,4})$")
_QTY_RE = re.compile(r"^(-)?(\d{1,2})$")
_SIGLA_RE = re.compile(r"^[A-Za-z]{1,4}$")


def split_order_text(
    text: str,
    beverage_siglas: Iterable[str],
    pasta_siglas: Iterable[str] = (),
) -> Tuple[str, List[Tuple[str, int]]]:
    """Separa le bevande da un messaggio della chat unica della Cassa.

    Una bevanda e quantita + sigla del catalogo (``1C``, ``2 AL``, ``-1C``):
    senza numero la sigla resta testo della comanda (``carb c``). Le sigle che
    sono anche paste restano alla cucina. Un messaggio composto solo da uno
    storno senza numero (``-C``) e ancora uno storno.
    Ritorna ``(testo_comanda, [(sigla, quantita_con_segno), ...])``.
    """
    bev = {str(s).strip().upper() for s in beverage_siglas}
    pasta = {str(s).strip().upper() for s in pasta_siglas}

    def is_bev(sigla: str) -> bool:
        sigla = sigla.upper()
        return sigla in bev and sigla not in pasta

    raw = str(text or "").strip()
    whole = _ENTRY_RE.match(raw)
    if whole and whole.group(1) and not whole.group(2) and is_bev(whole.group(3)):
        return "", [(whole.group(3).upper(), -1)]

    tokens = raw.split()
    kept: List[str] = []
    found: List[Tuple[str, int]] = []
    i = 0
    while i < len(tokens):
        token = tokens[i]
        match = _TOKEN_RE.match(token)
        if match and is_bev(match.group(3)) and 1 <= int(match.group(2)) <= 99:
            qty = int(match.group(2))
            found.append((match.group(3).upper(), -qty if match.group(1) else qty))
            i += 1
            continue
        qty_match = _QTY_RE.match(token)
        if (
            qty_match
            and i + 1 < len(tokens)
            and _SIGLA_RE.match(tokens[i + 1])
            and is_bev(tokens[i + 1])
            and 1 <= int(qty_match.group(2)) <= 99
        ):
            qty = int(qty_match.group(2))
            found.append((tokens[i + 1].upper(), -qty if qty_match.group(1) else qty))
            i += 2
            continue
        kept.append(token)
        i += 1
    return " ".join(kept), found


def totals_by_sigla(entries: Iterable[dict]) -> Dict[str, int]:
    """Somma con segno delle sole righe non cancellate."""
    totals: Dict[str, int] = {}
    for entry in entries:
        if entry.get("deleted"):
            continue
        sigla = entry.get("sigla")
        if not sigla:
            continue
        totals[sigla] = totals.get(sigla, 0) + int(entry.get("quantity") or 0)
    return totals


def negative_siglas(totals: Dict[str, int]) -> List[str]:
    return sorted(sigla for sigla, qty in totals.items() if qty < 0)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _collection():
    return db[COLLECTION]


async def list_entries(restaurant_id: str, date_rome: str) -> List[dict]:
    return await _collection().find(
        {"restaurant_id": restaurant_id, "date_rome": date_rome}, {"_id": 0}
    ).sort("created_at", 1).to_list(5000)


async def _ensure_not_negative(restaurant_id: str, date_rome: str) -> None:
    totals = totals_by_sigla(await list_entries(restaurant_id, date_rome))
    wrong = negative_siglas(totals)
    if wrong:
        raise BeverageEntryError(
            "Storno non possibile: oggi non risultano abbastanza vendite di "
            + ", ".join(wrong)
        )


async def create_entry(
    restaurant_id: str,
    date_rome: str,
    sigla: str,
    name: str,
    quantity: int,
    source_text: str,
    author_id: str,
    author_label: str,
) -> dict:
    now = _now_iso()
    doc = {
        "id": str(uuid.uuid4()),
        "restaurant_id": restaurant_id,
        "date_rome": date_rome,
        "sigla": sigla,
        "name": name,
        "quantity": quantity,
        "source_text": str(source_text or "")[:20],
        "created_at": now,
        "created_by_id": author_id,
        "created_by_label": author_label,
        "deleted": False,
        "history": [],
    }
    await _collection().insert_one(doc)
    if quantity < 0:
        # Controllo ottimistico: se lo storno porta il totale sotto zero lo
        # annullo subito, cosi anche due casse concorrenti non creano negativi.
        try:
            await _ensure_not_negative(restaurant_id, date_rome)
        except BeverageEntryError:
            await _collection().delete_one({"id": doc["id"]})
            raise
    doc.pop("_id", None)
    return doc


async def create_entries(
    restaurant_id: str,
    date_rome: str,
    items: List[Tuple[str, int]],
    names: Dict[str, str],
    source_text: str,
    author_id: str,
    author_label: str,
    order_id: str = "",
    order_number: Optional[int] = None,
) -> List[dict]:
    """Registra tutte le bevande di un invio, o nessuna se uno storno non passa."""
    if not items:
        raise BeverageEntryError("Nessuna bevanda nel testo")
    now = _now_iso()
    batch_id = str(uuid.uuid4())
    docs = []
    for sigla, quantity in items:
        doc = {
            "id": str(uuid.uuid4()),
            "batch_id": batch_id,
            "restaurant_id": restaurant_id,
            "date_rome": date_rome,
            "sigla": sigla,
            "name": names.get(sigla, sigla),
            "quantity": quantity,
            "source_text": str(source_text or "")[:60],
            "created_at": now,
            "created_by_id": author_id,
            "created_by_label": author_label,
            "deleted": False,
            "history": [],
        }
        if order_id:
            doc["order_id"] = order_id
            doc["order_number"] = order_number
        docs.append(doc)
    for doc in docs:
        await _collection().insert_one(doc)
    if any(quantity < 0 for _sigla, quantity in items):
        try:
            await _ensure_not_negative(restaurant_id, date_rome)
        except BeverageEntryError:
            for doc in docs:
                await _collection().delete_one({"id": doc["id"]})
            raise
    return [{k: v for k, v in doc.items() if k != "_id"} for doc in docs]


async def get_entry(entry_id: str) -> Optional[dict]:
    return await _collection().find_one({"id": entry_id}, {"_id": 0})


async def update_entry(
    entry: dict,
    sigla: str,
    name: str,
    quantity: int,
    author_label: str,
) -> dict:
    if entry.get("deleted"):
        raise BeverageEntryError("Riga gia cancellata")
    before = {"sigla": entry.get("sigla"), "quantity": entry.get("quantity")}
    after = {"sigla": sigla, "quantity": quantity}
    if before == after:
        return entry
    event = {
        "event_id": str(uuid.uuid4()),
        "at": _now_iso(),
        "by": author_label,
        "action": "modifica",
        "before": before,
        "after": after,
    }
    await _collection().update_one(
        {"id": entry["id"], "deleted": False},
        {"$set": {"sigla": sigla, "name": name, "quantity": quantity}, "$push": {"history": event}},
    )
    try:
        await _ensure_not_negative(entry["restaurant_id"], entry["date_rome"])
    except BeverageEntryError:
        await _collection().update_one(
            {"id": entry["id"]},
            {
                "$set": {"sigla": before["sigla"], "name": entry.get("name"), "quantity": before["quantity"]},
                "$pull": {"history": {"event_id": event["event_id"]}},
            },
        )
        raise
    return await get_entry(entry["id"])


async def delete_entry(entry: dict, author_label: str) -> dict:
    if entry.get("deleted"):
        return entry
    now = _now_iso()
    event = {"event_id": str(uuid.uuid4()), "at": now, "by": author_label, "action": "cancellazione"}
    await _collection().update_one(
        {"id": entry["id"], "deleted": False},
        {
            "$set": {"deleted": True, "deleted_at": now, "deleted_by_label": author_label},
            "$push": {"history": event},
        },
    )
    try:
        await _ensure_not_negative(entry["restaurant_id"], entry["date_rome"])
    except BeverageEntryError:
        await _collection().update_one(
            {"id": entry["id"]},
            {
                "$set": {"deleted": False},
                "$unset": {"deleted_at": "", "deleted_by_label": ""},
                "$pull": {"history": {"event_id": event["event_id"]}},
            },
        )
        raise BeverageEntryError(
            "Prima cancella lo storno collegato: senza questa vendita il totale andrebbe sotto zero"
        )
    return await get_entry(entry["id"])


async def ensure_indexes() -> None:
    await _collection().create_index([("restaurant_id", 1), ("date_rome", 1), ("created_at", 1)])
    await _collection().create_index("id", unique=True)


# ---------------------------------------------------------------------------
# Magazzino Sera calcolato dalla chat (pilota Flaminio)
# ---------------------------------------------------------------------------
# Nelle giornate con almeno un invio in chat il Magazzino Sera non si conta a
# mano: vale mattina + carico - scarti - vendite chat. Lo scriviamo in
# `beverage_daily_counts`, cosi Report, Cash sera, storico, Analisi ed Excel
# (che ricavano le vendite da mattina + carico - sera - scarti) danno tutti
# esattamente le vendite della chat, e la mattina del giorno dopo eredita il
# magazzino giusto.

SERA_FIELDS = ("sera", "sera_casse", "sera_sfuse")


def compute_sera_from_chat(count_row: Optional[dict], sold: int) -> str:
    from app.services.report import _eval_cash_value, _format_report_number

    row = count_row or {}
    stock = (
        _eval_cash_value(row.get("mattina", ""))
        + _eval_cash_value(row.get("inUsc", ""))
        - _eval_cash_value(row.get("scarti", ""))
        - int(sold or 0)
    )
    return _format_report_number(stock)


async def day_has_chat(restaurant_id: str, date_rome: str) -> bool:
    return await _collection().find_one(
        {"restaurant_id": restaurant_id, "date_rome": date_rome}, {"_id": 0, "id": 1}
    ) is not None


async def sync_sera_from_chat(
    restaurant_id: str, date_rome: str, catalog_siglas: Iterable[str]
) -> List[str]:
    """Riallinea il Magazzino Sera della giornata alle vendite della chat.

    Non fa nulla nelle giornate senza invii in chat (si resta al conteggio
    manuale). Ritorna le sigle aggiornate.
    """
    from app.services.report import _split_beverage_stock

    entries = await list_entries(restaurant_id, date_rome)
    if not entries:
        return []
    totals = totals_by_sigla(entries)
    docs = await db.beverage_daily_counts.find(
        {"restaurant_id": restaurant_id, "date_rome": date_rome}, {"_id": 0}
    ).to_list(200)
    by_sigla = {doc.get("sigla"): doc for doc in docs}
    changed: List[str] = []
    now = _now_iso()
    for sigla in catalog_siglas:
        doc = by_sigla.get(sigla)
        sold = int(totals.get(sigla, 0))
        if doc is None and sold == 0:
            continue
        sera = compute_sera_from_chat(doc, sold)
        casse, sfuse = _split_beverage_stock(sera)
        target = {"sera": sera, "sera_casse": casse, "sera_sfuse": sfuse}
        if doc is not None and doc.get("sera_from_chat") and all(
            str(doc.get(key, "") or "") == value for key, value in target.items()
        ):
            continue
        await db.beverage_daily_counts.update_one(
            {"restaurant_id": restaurant_id, "date_rome": date_rome, "sigla": sigla},
            {"$set": {
                **target,
                "sera_from_chat": True,
                "restaurant_id": restaurant_id,
                "date_rome": date_rome,
                "sigla": sigla,
                "updated_at": now,
            }},
            upsert=True,
        )
        changed.append(sigla)
    return changed


async def sync_sera_if_flaminio(restaurant_id: str, date_rome: str) -> List[str]:
    from app.services.beverage_prices import _get_beverage_catalog_for

    restaurant = await db.restaurants.find_one(
        {"id": restaurant_id}, {"_id": 0, "username": 1, "location": 1, "role": 1}
    )
    if not is_flaminio_restaurant(restaurant):
        return []
    catalog = await _get_beverage_catalog_for(restaurant_id)
    return await sync_sera_from_chat(restaurant_id, date_rome, [item["sigla"] for item in catalog])
