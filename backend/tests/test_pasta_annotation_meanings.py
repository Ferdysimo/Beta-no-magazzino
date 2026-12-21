import asyncio
from copy import deepcopy

import pytest
from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

from app.routers import laboratory
from app.schemas import PastaAnnotationMeaning
from app.services.pasta_annotation_meanings import (
    delete_pasta_annotation_meaning,
    load_pasta_annotation_meanings,
    save_pasta_annotation_meaning,
)
from app.services.pasta_annotations import extract_pasta_annotation

SIMONE = {"restaurant_id": "s1", "username": "Simone", "role": "admin"}


class _Cursor:
    def __init__(self, documents):
        self.documents = documents

    async def to_list(self, length):
        return deepcopy(self.documents[:length])


class _Collection:
    def __init__(self):
        self.documents = []

    def find(self, query, projection):
        return _Cursor(self.documents)

    async def insert_one(self, document):
        if any(
            item["phrase_normalized"] == document["phrase_normalized"]
            for item in self.documents
        ):
            raise DuplicateKeyError("duplicate")
        self.documents.append(document)

    async def delete_one(self, query):
        before = len(self.documents)
        self.documents = [i for i in self.documents if i["id"] != query["id"]]
        return type("R", (), {"deleted_count": before - len(self.documents)})()


class _Database:
    def __init__(self):
        self.lab_pasta_annotation_meanings = _Collection()


def _teach(database, **values):
    return asyncio.run(
        save_pasta_annotation_meaning(
            database, PastaAnnotationMeaning(**values), SIMONE
        )
    )


def _state(database):
    return asyncio.run(load_pasta_annotation_meanings(database))


def _read(database, description):
    return extract_pasta_annotation(
        description,
        {"CARB": 1.0},
        phrase_meanings=_state(database)["phrase_meanings"],
    )


def test_taught_word_is_retroactive_and_can_be_undone():
    database = _Database()
    assert _read(database, "CARB TEL 4")["unknown_fragments"] == ["TEL"]

    saved = _teach(database, phrase="tel", label="Ordine telefonico", dimension="other")
    parsed = _read(database, "CARB TEL 4")
    assert parsed["unknown_fragments"] == []
    assert parsed["signals"][0]["label"] == "Ordine telefonico"

    asyncio.run(delete_pasta_annotation_meaning(database, saved["meaning"]["id"]))
    assert _read(database, "CARB TEL 4")["unknown_fragments"] == ["TEL"]
    with pytest.raises(ValueError):
        asyncio.run(delete_pasta_annotation_meaning(database, "manca"))


def test_new_spelling_joins_an_existing_meaning():
    database = _Database()
    _teach(database, phrase="GLVO", meaning_key="delivery_platform:glovo")
    _teach(database, phrase="GL", label="glovo")
    _teach(database, phrase="GV", label="GLV")

    for sigla in ("GLVO", "GL", "GV"):
        assert _read(database, f"CARB {sigla}")["signals"][0]["code"] == "glovo"


def test_taught_meaning_can_be_reused_for_another_word():
    database = _Database()
    first = _teach(database, phrase="TEL", label="Telefono", dimension="other")
    second = _teach(database, phrase="TELEF", label="telefono")

    assert second["meaning"]["code"] == first["meaning"]["code"]


@pytest.mark.parametrize(
    "values",
    [
        {"phrase": "123", "label": "Numero", "dimension": "other"},
        {"phrase": "GLV", "label": "Altro", "dimension": "other"},
        {"phrase": "NO PEPE", "label": "Altro", "dimension": "other"},
        {"phrase": "TEL", "label": "Telefono"},
        {"phrase": "TEL", "label": "Telefono", "dimension": "inventata"},
        {"phrase": "TEL", "label": "", "dimension": "other"},
        {"phrase": "TEL", "meaning_key": "other:manca"},
        {"phrase": "A B C D E F G", "label": "Lunga", "dimension": "other"},
    ],
)
def test_invalid_or_already_known_words_are_refused(values):
    database = _Database()
    with pytest.raises(ValueError):
        _teach(database, **values)
    assert database.lab_pasta_annotation_meanings.documents == []


def test_same_word_cannot_get_a_second_meaning():
    database = _Database()
    _teach(database, phrase="TEL", label="Telefono", dimension="other")
    with pytest.raises(ValueError, match="Telefono"):
        _teach(database, phrase="TEL", label="Televisione", dimension="other")


@pytest.mark.parametrize(
    "token_data",
    [
        {"username": "Admin", "role": "admin"},
        {"username": "Federico", "role": "supervisor"},
        {"username": "Flaminio", "role": "restaurant"},
        {},
    ],
)
def test_only_simone_can_teach_or_forget(token_data, monkeypatch):
    database = _Database()
    monkeypatch.setattr(laboratory, "db", database)
    data = PastaAnnotationMeaning(phrase="TEL", label="Telefono", dimension="other")
    for call in (
        laboratory.teach_pasta_annotation_meaning(data, token_data),
        laboratory.undo_pasta_annotation_meaning("x", token_data),
    ):
        with pytest.raises(HTTPException) as exc:
            asyncio.run(call)
        assert exc.value.status_code == 403
    assert database.lab_pasta_annotation_meanings.documents == []
