import pytest

from voice_typing.core.text_filter import clean_transcript


@pytest.mark.parametrize("raw", ["", "   ", "\n\t", "...", " ¿? ", "-"])
def test_empty_or_punctuation_only_is_dropped(raw: str) -> None:
    assert clean_transcript(raw) is None


@pytest.mark.parametrize(
    "raw",
    [
        "Subtítulos realizados por la comunidad de Amara.org",
        " subtitulos realizados por la comunidad de amara.org. ",
        "Gracias por ver.",
        "¡Gracias por ver el video!",
        "Thanks for watching!",
        "¡Suscríbete!",
        "Subtítulos por la comunidad de Amara.org",
    ],
)
def test_known_silence_hallucinations_are_dropped(raw: str) -> None:
    assert clean_transcript(raw) is None


def test_real_text_is_stripped_and_kept() -> None:
    assert clean_transcript("  Hola, ¿cómo estás?  ") == "Hola, ¿cómo estás?"


def test_hallucination_sentence_appended_to_real_text_is_removed() -> None:
    raw = "Arreglá el test de login. Subtítulos realizados por la comunidad de Amara.org"
    assert clean_transcript(raw) == "Arreglá el test de login."


def test_phrase_containing_gracias_is_kept() -> None:
    assert clean_transcript("Gracias por ver el código, ahora corré los tests") == (
        "Gracias por ver el código, ahora corré los tests"
    )


def test_internal_newlines_are_collapsed_to_spaces() -> None:
    # A newline inside a terminal paste would submit early.
    assert clean_transcript("uno\ndos\r\ntres") == "uno dos tres"


def test_replacements_whole_word_case_sensitive() -> None:
    from voice_typing.core.text_filter import apply_replacements

    mapping = {"Antropic": "Anthropic", "antropic": "Anthropic"}
    assert apply_replacements("Uso Antropic y antropic.", mapping) == "Uso Anthropic y Anthropic."
    assert apply_replacements("Antropical ANTROPIC", mapping) == "Antropical ANTROPIC"
    assert apply_replacements("hola", {}) == "hola"


def test_replacements_value_is_literal() -> None:
    from voice_typing.core.text_filter import apply_replacements

    assert apply_replacements("foo", {"foo": r"\1 $x"}) == r"\1 $x"


def test_clean_transcript_applies_replacements() -> None:
    from voice_typing.core.text_filter import clean_transcript

    assert clean_transcript("Hola Antropic.", {"Antropic": "Anthropic"}) == "Hola Anthropic."
