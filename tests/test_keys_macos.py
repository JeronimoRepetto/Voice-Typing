"""macOS spellings of the key model, platform default push-to-talk key and macOS labels. Pure."""

from __future__ import annotations

import pytest

from voice_typing.core.bindings import (
    DEFAULT_BINDINGS,
    Bindings,
    combo_label,
    config_values,
    key_label,
    validate_hotkey,
    validate_ptt_key,
)
from voice_typing.core.config import Config
from voice_typing.core.keys import Combo, default_ptt_key, parse_combo, parse_key

NONE: frozenset[str] = frozenset()


@pytest.mark.parametrize(
    ("spelling", "canonical"),
    [
        ("right_cmd", "right_win"), ("left_cmd", "left_win"),
        ("right_command", "right_win"), ("left_command", "left_win"),
        ("right_option", "right_alt"), ("left_option", "left_alt"),
        ("right_control", "right_ctrl"), ("left_control", "left_ctrl"),
        ("Right_Cmd", "right_win"),
    ],
)
def test_mac_key_spellings_map_to_the_physical_keys(spelling: str, canonical: str) -> None:
    # Command sits where the Windows key is and Option where Alt is: same key, same name.
    assert parse_key(spelling) == canonical


@pytest.mark.parametrize(
    ("spec", "mods"),
    [
        ("ctrl+option+shift+1", {"ctrl", "alt", "shift"}),
        ("cmd+shift+1", {"win", "shift"}),
        ("command+opt+f5", {"win", "alt"}),
        ("control+alt+2", {"ctrl", "alt"}),
    ],
)
def test_mac_modifier_spellings_in_hotkeys(spec: str, mods: set[str]) -> None:
    assert parse_combo(spec).mods == frozenset(mods)


@pytest.mark.parametrize(
    ("sys_platform", "key"),
    [("darwin", "right_win"), ("win32", "right_ctrl"), ("linux", "right_ctrl")],
)
def test_default_ptt_key_per_os(sys_platform: str, key: str) -> None:
    # Most Mac keyboards (every MacBook) have no Right Ctrl; Right Option types characters
    # such as @ on Spanish/German layouts, so the Mac default is Right Command.
    assert default_ptt_key(sys_platform) == key


def test_config_default_follows_the_running_os() -> None:
    import sys

    assert Config().ptt_key == default_ptt_key(sys.platform)
    assert DEFAULT_BINDINGS.ptt_key == default_ptt_key(sys.platform)


@pytest.mark.parametrize(
    ("key", "label"),
    [
        ("right_win", "Right ⌘Cmd"), ("left_win", "Left ⌘Cmd"),
        ("right_alt", "Right ⌥Option"), ("left_alt", "Left ⌥Option"),
        ("right_ctrl", "Right ⌃Ctrl"), ("right_shift", "Right ⇧Shift"),
        ("f13", "F13"), ("caps_lock", "Caps Lock"), ("none", "Disabled"),
        ("mac_63", "Key mac_63"),
    ],
)
def test_mac_key_labels(key: str, label: str) -> None:
    assert key_label(key, style="macos") == label


def test_pc_labels_unchanged() -> None:
    assert key_label("right_win", style="pc") == "Right Win"
    assert combo_label("ctrl+alt+shift+1", style="pc") == "Ctrl+Alt+Shift+1"


def test_mac_combo_labels() -> None:
    assert combo_label("ctrl+alt+shift+1", style="macos") == "⌃Ctrl+⌥Option+⇧Shift+1"
    assert combo_label("win+shift+f5", style="macos") == "⇧Shift+⌘Cmd+F5"
    assert combo_label("", style="macos") == "Disabled"


def test_mac_config_spelling_written_by_settings() -> None:
    bindings = Bindings("right_win", "x1", "ctrl+alt+shift+1", "")
    assert config_values(bindings, style="macos") == {
        "ptt_key": "right_cmd",
        "ptt_mouse_button": "x1",
        "toggle_hotkey": "ctrl+option+shift+1",
        "voice_toggle_hotkey": "",
    }
    # ... and it reads back to the same bindings.
    assert parse_key("right_cmd") == "right_win"
    assert parse_combo("ctrl+option+shift+1") == parse_combo("ctrl+alt+shift+1")


def test_pc_config_spelling_unchanged() -> None:
    bindings = Bindings("right_ctrl", "none", "ctrl+alt+shift+1", "ctrl+alt+shift+2")
    values = config_values(bindings, style="pc")
    assert values == {
        "ptt_key": "right_ctrl", "ptt_mouse_button": "none",
        "toggle_hotkey": "ctrl+alt+shift+1", "voice_toggle_hotkey": "ctrl+alt+shift+2",
    }


def test_mac_config_spelling_keeps_disabled_ptt() -> None:
    bindings = Bindings("none", "x2", "cmd+shift+1", "")
    assert config_values(bindings, style="macos")["ptt_key"] == "none"


def test_mac_messages_use_mac_names() -> None:
    error = validate_ptt_key("mac_63", NONE, style="macos")
    assert error is not None and "Right ⌘Cmd" in error and "Right Ctrl" not in error
    error = validate_hotkey(Combo(NONE, "1"), style="macos")
    assert error is not None and "⌘Cmd" in error and "Win" not in error
