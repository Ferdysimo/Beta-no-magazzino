import uuid
from datetime import datetime, timezone
from typing import Optional

from pymongo.errors import DuplicateKeyError

from annotation_semantics import (
    ANNOTATION_MEANING_DIMENSIONS,
    MAX_TAUGHT_PHRASE_WORDS,
    annotation_meaning_catalog,
    annotation_phrase_is_known,
    annotation_phrase_key,
    normalize_annotation_target,
    resolve_annotation_phrase,
)

MAX_TAUGHT_MEANINGS = 1000
_MEANING_FIELDS = ("dimension", "code", "label")


def _meaning(item: dict) -> dict:
    return {key: item[key] for key in _MEANING_FIELDS}


async def load_pasta_annotation_meanings(database) -> dict:
    documents = await database.lab_pasta_annotation_meanings.find(
        {},
        {"_id": 0},
    ).to_list(MAX_TAUGHT_MEANINGS)
    documents.sort(key=lambda item: (item["label"].upper(), item["phrase_normalized"]))
    catalog = {}
    for item in annotation_meaning_catalog() + documents:
        catalog.setdefault((item["dimension"], item["code"]), _meaning(item))
    return {
        "phrase_meanings": {
            item["phrase_normalized"]: _meaning(item) for item in documents
        },
        "taught_meanings": documents,
        "meaning_catalog": sorted(
            catalog.values(),
            key=lambda item: item["label"].upper(),
        ),
    }


def _new_meaning(label: str, dimension: Optional[str], catalog: list[dict]) -> dict:
    clean_label = " ".join(str(label or "").split())
    key = normalize_annotation_target(clean_label)
    if not key:
        raise ValueError("Scrivi il significato della sigla")
    for item in catalog:
        if normalize_annotation_target(item["label"]) == key:
            return _meaning(item)
    known = resolve_annotation_phrase(clean_label)
    if known:
        return known
    if dimension not in ANNOTATION_MEANING_DIMENSIONS:
        raise ValueError("Scegli la famiglia del nuovo significato")
    return {
        "dimension": dimension,
        "code": f"custom_{key.lower().replace(' ', '_')}",
        "label": clean_label,
    }


async def save_pasta_annotation_meaning(database, data, token_data: dict) -> dict:
    phrase = annotation_phrase_key(data.phrase)
    if not phrase:
        raise ValueError("La sigla deve contenere almeno una lettera")
    if len(phrase.split()) > MAX_TAUGHT_PHRASE_WORDS:
        raise ValueError(f"Massimo {MAX_TAUGHT_PHRASE_WORDS} parole per volta")
    if annotation_phrase_is_known(phrase):
        raise ValueError(f"{phrase} ha gia un significato fisso")
    state = await load_pasta_annotation_meanings(database)
    if phrase in state["phrase_meanings"]:
        raise ValueError(
            f"{phrase} vuol dire gia {state['phrase_meanings'][phrase]['label']}: "
            "annullalo prima di cambiarlo"
        )
    if len(state["taught_meanings"]) >= MAX_TAUGHT_MEANINGS:
        raise ValueError("Raggiunto il numero massimo di sigle insegnate")

    if data.meaning_key:
        meaning = next(
            (
                item
                for item in state["meaning_catalog"]
                if f"{item['dimension']}:{item['code']}" == data.meaning_key
            ),
            None,
        )
        if meaning is None:
            raise ValueError("Significato non trovato")
    else:
        meaning = _new_meaning(data.label, data.dimension, state["meaning_catalog"])

    document = {
        "id": str(uuid.uuid4()),
        "phrase_normalized": phrase,
        **meaning,
        "created_at": datetime.now(timezone.utc),
        "created_by_id": token_data.get("restaurant_id"),
        "created_by_username": token_data.get("username"),
    }
    try:
        await database.lab_pasta_annotation_meanings.insert_one({**document})
    except DuplicateKeyError as exc:
        raise ValueError(f"{phrase} e gia stata insegnata") from exc
    return {"saved": True, "meaning": document}


async def delete_pasta_annotation_meaning(database, meaning_id: str) -> dict:
    result = await database.lab_pasta_annotation_meanings.delete_one(
        {"id": str(meaning_id or "").strip()}
    )
    if not result.deleted_count:
        raise ValueError("Sigla insegnata non trovata")
    return {"deleted": True}
