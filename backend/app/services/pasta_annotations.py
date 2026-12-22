import re
from typing import Dict, Optional

from annotation_semantics import (
    ANNOTATION_PARSER_VERSION,
    ANNOTATION_RULESET_VERSION,
    clean_annotation_text,
    normalize_annotation_text,
    parse_recognized_pasta_annotation,
)
from app.services.report import _pasta_recognized_sigla

PASTA_ANNOTATION_PARSER_VERSION = ANNOTATION_PARSER_VERSION
PASTA_ANNOTATION_RULESET_VERSION = ANNOTATION_RULESET_VERSION


def clean_pasta_annotation_text(value: str) -> str:
    return clean_annotation_text(value)


def normalize_pasta_annotation(value: str) -> str:
    return normalize_annotation_text(value)


_XL = re.compile(r"\bXL\b", re.IGNORECASE)
_FIRST_WORD = re.compile(r"^\s*(?:\d+\s+)?([A-Z]+)(?![\w\u0300-\u036f])", re.IGNORECASE)
_REPEATED_LETTERS = re.compile(r"([A-Z])\1+")


def _misspelled_sigla(word: str, dict_map: Dict[str, float]) -> Optional[str]:
    """Only repeated letters (CAAARB) or two swapped neighbours (CABR)."""
    squeezed = _REPEATED_LETTERS.sub(r"\1", word)
    swapped = {
        word[:index] + word[index + 1] + word[index] + word[index + 2 :]
        for index in range(len(word) - 1)
    }
    matches = {
        sigla
        for sigla in dict_map
        if len(sigla) >= 3
        and (_REPEATED_LETTERS.sub(r"\1", sigla) == squeezed or sigla in swapped)
    }
    return matches.pop() if len(matches) == 1 else None


def recognize_lab_pasta(
    description: str,
    dict_map: Dict[str, float],
) -> Optional[dict]:
    """Laboratory only: Report and Analisi keep their strict recognizer.

    ``description`` in the result starts with the pasta code, ready to be parsed.
    """
    raw = str(description or "").strip()
    without_xl = _XL.sub(" ", raw)
    result = {"xl": without_xl != raw, "written_word": None}
    sigla = _pasta_recognized_sigla(without_xl, dict_map)
    if sigla is not None:
        return {**result, "pasta_sigla": sigla, "description": without_xl}
    first_word = _FIRST_WORD.match(without_xl)
    if first_word is None:
        return None
    word = first_word.group(1).upper()
    sigla = _misspelled_sigla(word, dict_map)
    if sigla is None:
        return None
    return {
        **result,
        "pasta_sigla": sigla,
        "description": f"{sigla}{without_xl[first_word.end():]}",
        "written_word": word,
    }


def extract_pasta_annotation(
    description: str,
    dict_map: Dict[str, float],
    *,
    target_aliases: Optional[Dict[str, str]] = None,
    phrase_meanings: Optional[Dict[str, dict]] = None,
) -> Optional[dict]:
    """Recognize the pasta for the Laboratory, then apply shared semantics."""
    raw_description = str(description or "").strip()
    recognized = recognize_lab_pasta(raw_description, dict_map)
    if recognized is None:
        return None
    return parse_recognized_pasta_annotation(
        recognized["description"],
        recognized["pasta_sigla"],
        target_aliases=target_aliases,
        phrase_meanings=phrase_meanings,
    )
