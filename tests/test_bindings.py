from __future__ import annotations

import sys

import pytest

from voice_typing.core.bindings import (
    DEFAULT_BINDINGS,
    Bindings,
    binding_label,
    bindings_from_config,
    combo_label,
    combo_to_spec,
    find_conflict,
    key_label,
    mouse_label,
    propose,
    validate_hotkey,
    validate_mouse,
    validate_ptt_key,
)
from voice_typing.core.config import Config
from voice_typing.core.keys import Combo, default_ptt_key

PLATFORM_PTT = default_ptt_key(sys.platform)


@pytest.fixture(autouse=True)
def _pc_label_style(monkeypatch: pytest.MonkeyPatch) -> None:
    """Label assertions here use PC names; macOS-style labels are tested with style=\"macos\"."""
    monkeypatch.setattr("voice_typing.core.bindings.STYLE", "pc")

NONE: frozenset[str] = frozenset()


# --- friendly names -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("key", "label"),
    [
        ("right_ctrl", "Right Ctrl"),
        ("left_alt", "Left Alt"),
        ("right_shift", "Right Shift"),
        ("left_win", "Left Win"),
        ("caps_lock", "Caps Lock"),
        ("scroll_lock", "Scroll Lock"),
        ("pause", "Pause"),
        ("esc", "Esc"),
        ("enter", "Enter"),
        ("space", "Space"),
        ("f13", "F13"),
        ("a", "A"),
        ("1", "1"),
        ("none", "Disabled"),
    ],
)
def test_key_label(key: str, label: str) -> None:
    assert key_label(key) == label


def test_key_label_unknown_platform_key_is_readable() -> None:
    assert key_label("vk_ad") == "Key vk_ad"


def test_combo_label_orders_modifiers() -> None:
    assert combo_label("shift+ctrl+alt+1") == "Ctrl+Alt+Shift+1"
    assert combo_label("ctrl+alt+shift+1") == "Ctrl+Alt+Shift+1"
    assert combo_label("win+f5") == "Win+F5"
    assert combo_label("") == "Disabled"


def test_combo_to_spec_is_canonical() -> None:
    assert combo_to_spec(Combo(frozenset({"shift", "alt", "ctrl"}), "1")) == "ctrl+alt+shift+1"
    assert combo_to_spec(Combo(frozenset({"win"}), "f5")) == "win+f5"


def test_mouse_label() -> None:
    assert mouse_label("x1") == "Mouse back button"
    assert mouse_label("x2") == "Mouse forward button"
    assert mouse_label("none") == "Disabled"


def test_binding_label_dispatches_by_binding() -> None:
    b = Bindings("right_ctrl", "x1", "ctrl+alt+shift+1", "ctrl+alt+shift+2")
    assert binding_label("ptt_key", b) == "Right Ctrl"
    assert binding_label("ptt_mouse_button", b) == "Mouse back button"
    assert binding_label("toggle_hotkey", b) == "Ctrl+Alt+Shift+1"
    assert binding_label("voice_toggle_hotkey", b) == "Ctrl+Alt+Shift+2"


# --- defaults and config ------------------------------------------------------------------


def test_defaults_match_config_defaults() -> None:
    assert DEFAULT_BINDINGS == Bindings(PLATFORM_PTT, "x1", "ctrl+alt+shift+1", "ctrl+alt+shift+2")
    assert bindings_from_config(Config()) == DEFAULT_BINDINGS


def test_bindings_from_config_reads_the_four_keys() -> None:
    cfg = Config(
        ptt_key="f13", ptt_mouse_button="none", toggle_hotkey="ctrl+f9", voice_toggle_hotkey=""
    )
    assert bindings_from_config(cfg) == Bindings("f13", "none", "ctrl+f9", "")


# --- push-to-talk key rules ---------------------------------------------------------------


@pytest.mark.parametrize("key", ["right_ctrl", "right_alt", "left_shift", "f13", "f24", "caps_lock", "pause"])
def test_ptt_accepts_single_keys_including_modifiers(key: str) -> None:
    assert validate_ptt_key(key, NONE) is None


def test_ptt_accepts_none() -> None:
    assert validate_ptt_key("none", NONE) is None


@pytest.mark.parametrize("key", ["a", "z", "0", "9", "space", "enter", "esc", "tab"])
def test_ptt_blocks_typing_keys(key: str) -> None:
    error = validate_ptt_key(key, NONE)
    assert error is not None and "typing" in error


def test_ptt_refuses_modifiers_held_with_the_key() -> None:
    error = validate_ptt_key("f13", frozenset({"ctrl"}))
    assert error is not None and "without modifiers" in error


def test_ptt_refuses_unknown_platform_keys() -> None:
    error = validate_ptt_key("vk_ad", NONE)
    assert error is not None and "not supported" in error


# --- toggle hotkey rules ------------------------------------------------------------------


def test_hotkey_accepts_modifier_plus_key() -> None:
    assert validate_hotkey(Combo(frozenset({"ctrl", "alt", "shift"}), "1")) is None
    assert validate_hotkey(Combo(frozenset({"win"}), "f5")) is None


def test_hotkey_needs_a_modifier() -> None:
    error = validate_hotkey(Combo(NONE, "f5"))
    assert error is not None and "modifier" in error


def test_hotkey_key_must_not_be_a_modifier() -> None:
    error = validate_hotkey(Combo(frozenset({"ctrl"}), "right_alt"))
    assert error is not None and "non-modifier" in error


def test_hotkey_refuses_unknown_keys_and_esc() -> None:
    assert validate_hotkey(Combo(frozenset({"ctrl"}), "vk_ad")) is not None
    assert validate_hotkey(Combo(frozenset({"ctrl"}), "esc")) is not None


# --- mouse rules --------------------------------------------------------------------------


@pytest.mark.parametrize("button", ["x1", "x2", "none"])
def test_mouse_accepts_side_buttons_and_none(button: str) -> None:
    assert validate_mouse(button) is None


def test_mouse_refuses_other_buttons() -> None:
    assert validate_mouse("left") is not None


# --- conflicts ----------------------------------------------------------------------------


def test_defaults_have_no_conflict() -> None:
    assert find_conflict(DEFAULT_BINDINGS) is None


def test_same_combo_twice_conflicts() -> None:
    b = Bindings("right_ctrl", "x1", "ctrl+alt+shift+1", "shift+alt+ctrl+1")
    assert find_conflict(b) == ("toggle_hotkey", "voice_toggle_hotkey")


def test_ptt_key_used_as_hotkey_key_conflicts() -> None:
    b = Bindings("f13", "x1", "ctrl+f13", "ctrl+alt+shift+2")
    assert find_conflict(b) == ("ptt_key", "toggle_hotkey")


def test_ptt_modifier_inside_hotkey_mods_is_fine() -> None:
    # Right Ctrl push-to-talk + Ctrl+Alt+Shift+1 is the default and must stay valid.
    assert find_conflict(Bindings("right_ctrl", "none", "ctrl+alt+shift+1", "")) is None


def test_disabled_bindings_never_conflict() -> None:
    assert find_conflict(Bindings("none", "x1", "ctrl+alt+shift+1", "")) is None


# --- propose: validation + conflicts + labels in messages -----------------------------------


def test_propose_ptt_key_ok() -> None:
    result = propose(DEFAULT_BINDINGS, "ptt_key", "f13")
    assert result.error is None
    assert result.bindings == Bindings("f13", "x1", "ctrl+alt+shift+1", "ctrl+alt+shift+2")


def test_propose_ptt_with_mods_refused() -> None:
    result = propose(DEFAULT_BINDINGS, "ptt_key", "f13", mods=frozenset({"alt"}))
    assert result.bindings is None and "without modifiers" in result.error


def test_propose_hotkey_from_combo_stores_canonical_spec() -> None:
    result = propose(DEFAULT_BINDINGS, "toggle_hotkey", "f9", mods=frozenset({"shift", "ctrl"}))
    assert result.error is None
    assert result.bindings.toggle_hotkey == "ctrl+shift+f9"


def test_propose_conflict_names_the_other_binding() -> None:
    result = propose(DEFAULT_BINDINGS, "voice_toggle_hotkey", "1", mods=frozenset({"ctrl", "alt", "shift"}))
    assert result.bindings is None
    assert "Ctrl+Alt+Shift+1" in result.error and "Arm / disarm" in result.error


def test_propose_mouse_none_and_x2() -> None:
    assert propose(DEFAULT_BINDINGS, "ptt_mouse_button", "none").bindings.ptt_mouse_button == "none"
    assert propose(DEFAULT_BINDINGS, "ptt_mouse_button", "x2").bindings.ptt_mouse_button == "x2"


def test_propose_disable_voice_toggle() -> None:
    result = propose(DEFAULT_BINDINGS, "voice_toggle_hotkey", "")
    assert result.error is None and result.bindings.voice_toggle_hotkey == ""


def test_propose_arm_hotkey_cannot_be_disabled() -> None:
    result = propose(DEFAULT_BINDINGS, "toggle_hotkey", "")
    assert result.bindings is None and result.error


def test_propose_refuses_disabling_both_push_to_talk_triggers() -> None:
    no_mouse = propose(DEFAULT_BINDINGS, "ptt_mouse_button", "none").bindings
    result = propose(no_mouse, "ptt_key", "none")
    assert result.bindings is None and "at least one" in result.error


def test_propose_unchanged_value_is_ok() -> None:
    result = propose(DEFAULT_BINDINGS, "ptt_key", PLATFORM_PTT)
    assert result.error is None and result.bindings == DEFAULT_BINDINGS


def test_bindings_from_config_normalizes_hand_written_names() -> None:
    cfg = Config(ptt_key="Right_Ctrl", toggle_hotkey="Shift+Ctrl+F9")
    b = bindings_from_config(cfg)
    assert b.ptt_key == "right_ctrl"
    assert b.toggle_hotkey == "ctrl+shift+f9"


def test_bindings_from_config_keeps_unparsable_values_as_written() -> None:
    assert bindings_from_config(Config(ptt_key="bogus")).ptt_key == "bogus"
