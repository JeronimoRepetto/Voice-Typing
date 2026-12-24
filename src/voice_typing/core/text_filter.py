"""Transcript cleanup: drop empty output and Whisper's classic silence hallucinations."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping

# Normalized (lowercase, no accents, no punctuation) whole-sentence hallucinations.
_HALLUCINATIONS = frozenset(
    {
        "gracias por ver",
        "gracias por ver el video",
        "gracias por mirar",
        "muchas gracias por ver",
        "suscribete",
        "suscribete al canal",
        "no olvides suscribirte",
        "thanks for watching",
        "thank you for watching",
        "subtitulos realizados por la comunidad de amaraorg",
        "subtitulos por la comunidad de amaraorg",
        "subtitulado por la comunidad de amaraorg",
    }
)
_HALLUCINATION_MARKERS = ("amaraorg",)

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?…])\s+")
_WS = re.compile(r"\s+")


def _normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.lower())
    kept = "".join(
        ch for ch in decomposed if ch.isalnum() or ch.isspace()
    )  # combining marks and punctuation are not alnum
    return _WS.sub(" ", kept).strip()


def _is_hallucination(sentence: str) -> bool:
    norm = _normalize(sentence)
    return norm in _HALLUCINATIONS or any(m in norm for m in _HALLUCINATION_MARKERS)


def apply_replacements(text: str, replacements: Mapping[str, str]) -> str:
    """Replace whole-word, case-sensitive keys by their values (literal, no regex)."""
    for src, dst in replacements.items():
        if not src:
            continue
        pattern = re.compile(rf"(?<!\w){re.escape(src)}(?!\w)")
        text = pattern.sub(lambda _m, d=dst: d, text)
    return text


def clean_transcript(raw: str, replacements: Mapping[str, str] | None = None) -> str | None:
    """Return the text to paste, or ``None`` if there is nothing worth sending."""
    if replacements:
        raw = apply_replacements(raw, replacements)
    text = _WS.sub(" ", raw).strip()  # also flattens newlines (would submit early)
    sentences = [s for s in _SENTENCE_SPLIT.split(text) if s and not _is_hallucination(s)]
    result = " ".join(sentences).strip()
    if not any(ch.isalnum() for ch in result):
        return None
    return result
