"""Enrollment reading texts per language and the rule that picks the language."""

from pathlib import Path

import pytest

from voice_typing.core.config import Config, ConfigError, load_config
from voice_typing.core.enrollment_texts import (
    LANGUAGES,
    extra_round_for,
    get_ready_line,
    read_aloud_line,
    resolve_enrollment_language,
    round_tag,
    rounds_for,
)
from voice_typing.core.ui_language import detect_os_ui_language, langid_to_code, locale_to_code

LABELS = ["normal", "close-loud", "far-soft"]


# --- texts ----------------------------------------------------------------------------------
@pytest.mark.parametrize("lang", LANGUAGES)
def test_every_round_has_text_and_instruction_in_each_language(lang: str) -> None:
    rounds = rounds_for(lang)
    assert [r.label for r in rounds] == LABELS  # labels are language-independent (voiceprint)
    for r in (*rounds, extra_round_for(lang)):
        assert r.instruction.strip()
        assert 40 <= len(r.text.split()) <= 80  # about 20 s of natural reading
    assert len({r.text for r in rounds}) == 3
    assert extra_round_for(lang).label == "extra"


def test_languages_differ_and_are_exactly_en_es() -> None:
    assert set(LANGUAGES) == {"en", "es"}
    for a, b in zip(rounds_for("en"), rounds_for("es"), strict=True):
        assert a.text != b.text and a.instruction != b.instruction
    assert extra_round_for("en").text != extra_round_for("es").text


@pytest.mark.parametrize("lang", LANGUAGES)
def test_texts_contain_numbers_and_tech_words(lang: str) -> None:
    everything = " ".join(r.text for r in (*rounds_for(lang), extra_round_for(lang)))
    for word in ("GitHub", "commit", "Python", "pull request"):
        assert word in everything


def test_unknown_language_falls_back_to_english() -> None:
    assert rounds_for("de") == rounds_for("en")
    assert extra_round_for("xx") == extra_round_for("en")


def test_round_tags_and_lines_are_localised() -> None:
    assert round_tag("en", 2, 3) == "Round 2/3"
    assert round_tag("es", 2, 3) == "Ronda 2/3"
    assert "get ready" in get_ready_line("en", 3) and "3" in get_ready_line("en", 3)
    assert "prepárate" in get_ready_line("es", 3)
    assert "read aloud" in read_aloud_line("en", 12.4) and "12" in read_aloud_line("en", 12.4)
    assert "lee en voz alta" in read_aloud_line("es", 12.4)


# --- selection rule -------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("setting", "language", "os_ui", "expected"),
    [
        ("en", "es", "es", "en"),  # explicit choice always wins
        ("es", "en", "en", "es"),
        ("ES", "en", None, "es"),
        ("auto", "es", "en", "es"),  # `language` first
        ("auto", "en", "es", "en"),
        ("auto", "es-AR", None, "es"),  # region codes reduce to the base
        ("auto", "EN_us", None, "en"),
        ("auto", "auto", "es", "es"),  # then the OS UI language
        ("auto", "", "en", "en"),
        ("auto", "de", "es", "es"),  # unsupported spoken language -> OS UI
        ("auto", "auto", "de", "en"),  # unsupported OS UI -> English
        ("auto", "auto", None, "en"),  # nothing known -> English
        ("", "es", None, "es"),  # empty = auto
        ("bogus", "es", None, "es"),  # invalid values behave as auto
    ],
)
def test_resolve_enrollment_language(setting, language, os_ui, expected) -> None:
    assert resolve_enrollment_language(setting, language, os_ui) == expected


# --- OS UI language detection (passive, injectable) -----------------------------------------
def test_langid_to_code() -> None:
    assert langid_to_code(0x0C0A) == "es"  # es-ES
    assert langid_to_code(0x2C0A) == "es"  # es-AR
    assert langid_to_code(0x0409) == "en"  # en-US
    assert langid_to_code(0x0809) == "en"  # en-GB
    assert langid_to_code(0x0407) is None  # de-DE
    assert langid_to_code(0) is None


@pytest.mark.parametrize(
    ("value", "expected"),
    [("es_AR.UTF-8", "es"), ("en_US", "en"), ("es", "es"), ("de_DE.UTF-8", None), ("C", None), ("", None), (None, None)],
)
def test_locale_to_code(value, expected) -> None:
    assert locale_to_code(value) == expected


def test_detect_uses_windows_langid_on_windows() -> None:
    assert detect_os_ui_language(platform="win32", windows_langid=lambda: 0x0C0A, env={}) == "es"
    assert detect_os_ui_language(platform="win32", windows_langid=lambda: 0x0409, env={}) == "en"
    assert detect_os_ui_language(platform="win32", windows_langid=lambda: 0x0407, env={}) is None


def test_detect_reads_environment_elsewhere() -> None:
    env = {"LANG": "es_ES.UTF-8"}
    assert detect_os_ui_language(platform="linux", windows_langid=lambda: 0x0409, env=env) == "es"
    assert detect_os_ui_language(platform="linux", env={"LC_ALL": "en_GB.UTF-8", "LANG": "es_ES"}) == "en"
    assert detect_os_ui_language(platform="linux", env={}, default_locale=lambda: "es_AR") == "es"
    assert detect_os_ui_language(platform="darwin", env={}, default_locale=lambda: None) is None


def test_detect_never_raises() -> None:
    def boom() -> int:
        raise OSError("no api")

    assert detect_os_ui_language(platform="win32", windows_langid=boom, env={}) is None


# --- config ---------------------------------------------------------------------------------
def test_config_default_is_auto() -> None:
    assert Config().enrollment_language == "auto"


@pytest.mark.parametrize(("raw", "expected"), [("en", "en"), ("es", "es"), ("auto", "auto"), (" ES ", "es"), ("", "auto")])
def test_config_parses_enrollment_language(tmp_path: Path, raw: str, expected: str) -> None:
    p = tmp_path / "config.toml"
    p.write_text(f'enrollment_language = "{raw}"\n', encoding="utf-8")
    assert load_config(p).enrollment_language == expected


def test_config_rejects_bad_enrollment_language(tmp_path: Path) -> None:
    p = tmp_path / "config.toml"
    p.write_text('enrollment_language = "fr"\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="enrollment_language"):
        load_config(p)
    p.write_text("enrollment_language = 3\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="enrollment_language"):
        load_config(p)
