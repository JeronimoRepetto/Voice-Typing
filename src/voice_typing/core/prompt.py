"""Build the Whisper ``initial_prompt`` from a vocabulary list. Pure."""

from __future__ import annotations

from collections.abc import Iterable

# Whisper keeps ~224 prompt tokens; proper nouns tokenize poorly, so cap the term
# list by characters (about 3 chars/token worst case) to stay well under the limit.
MAX_TERMS_CHARS = 400


# Per-language sentence templates: (greeting, "I work with", "I use", final "and").
_SENTENCES: dict[str, tuple[str, str, str, str]] = {
    "es": ("Hola.", "Trabajo con", "Uso", "y"),
    "en": ("Hello.", "I work with", "I use", "and"),
}


def _join(terms: list[str], conjunction: str) -> str:
    if len(terms) == 1:
        return terms[0]
    return ", ".join(terms[:-1]) + f" {conjunction} " + terms[-1]


def normalize_language(language: str) -> str:
    """``" EN-us "`` -> ``"en"``; ``""`` and ``"auto"`` -> ``""`` (auto-detect)."""
    code = language.strip().lower().replace("_", "-").split("-", 1)[0]
    return "" if code == "auto" else code


def _clean_terms(vocabulary: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    kept: list[str] = []
    total = 0
    for raw in vocabulary:
        term = raw.strip()
        if not term or term in seen:
            continue
        if total + len(term) + 2 > MAX_TERMS_CHARS:
            break
        seen.add(term)
        kept.append(term)
        total += len(term) + 2
    return kept


def build_initial_prompt(vocabulary: Iterable[str], override: str = "", language: str = "es") -> str:
    """Return a short punctuated prompt mentioning the terms ("" if there is none).

    A non-blank ``override`` is returned as-is. Spanish and English get two natural
    sentences ("Hola. Trabajo con ... Uso ..."), which bias the spelling of the terms and
    show Whisper that the transcript carries punctuation. Auto-detect and every other
    language get a neutral comma list, so the prompt never pushes Whisper toward a
    language the speaker is not using.
    """
    if override.strip():
        return override.strip()
    terms = _clean_terms(vocabulary)
    if not terms:
        return ""
    sentences = _SENTENCES.get(normalize_language(language))
    if sentences is None:
        return ", ".join(terms) + "."
    greeting, work_with, use, conjunction = sentences
    half = (len(terms) + 1) // 2
    first, second = terms[:half], terms[half:]
    parts = [greeting, f"{work_with} {_join(first, conjunction)}."]
    if second:
        parts.append(f"{use} {_join(second, conjunction)}.")
    return " ".join(parts)
