"""macOS virtual key codes / event flags <-> core key names. Pure: every OS."""

from __future__ import annotations

import pytest

from voice_typing.core.keys import KEY_NAMES, MODIFIER_KEYS
from voice_typing.platform.darwin import keymap


@pytest.mark.parametrize(
    ("code", "name"),
    [
        (0x36, "right_win"), (0x37, "left_win"), (0x3D, "right_alt"), (0x3A, "left_alt"),
        (0x3E, "right_ctrl"), (0x3B, "left_ctrl"), (0x3C, "right_shift"), (0x38, "left_shift"),
        (0x39, "caps_lock"), (0x35, "esc"), (0x31, "space"), (0x24, "enter"), (0x30, "tab"),
        (0x7A, "f1"), (0x78, "f2"), (0x63, "f3"), (0x76, "f4"), (0x60, "f5"), (0x61, "f6"),
        (0x62, "f7"), (0x64, "f8"), (0x65, "f9"), (0x6D, "f10"), (0x67, "f11"), (0x6F, "f12"),
        (0x69, "f13"), (0x6B, "f14"), (0x71, "f15"), (0x6A, "f16"), (0x40, "f17"),
        (0x4F, "f18"), (0x50, "f19"), (0x5A, "f20"),
        (0x12, "1"), (0x13, "2"), (0x1D, "0"), (0x19, "9"),
        (0x00, "a"), (0x09, "v"), (0x0C, "q"), (0x06, "z"), (0x2E, "m"),
    ],
)
def test_keycodes_map_to_key_names(code: int, name: str) -> None:
    assert keymap.code_to_key(code) == name
    assert keymap.key_to_code(name) == code


def test_every_letter_and_digit_is_mapped() -> None:
    letters_digits = {k for k in KEY_NAMES if len(k) == 1}
    assert letters_digits <= set(keymap.KEY_TO_CODE)


def test_keys_macs_do_not_have() -> None:
    # No F21-F24, Scroll Lock or Pause key codes on macOS: config may name them, they just
    # never fire (PC keyboards send F14/F15 for Scroll Lock/Pause).
    assert set(keymap.KEY_TO_CODE) == KEY_NAMES - {"f21", "f22", "f23", "f24", "scroll_lock", "pause"}


def test_unknown_codes_get_a_name_no_config_matches() -> None:
    assert keymap.code_to_key(0x3F) == "mac_63"  # fn
    assert keymap.code_to_key(0x3F) not in KEY_NAMES


def test_every_modifier_key_has_a_device_flag() -> None:
    assert set(keymap.DEVICE_FLAGS) == MODIFIER_KEYS


def test_flags_to_mods_uses_the_left_right_device_bits() -> None:
    flags = keymap.DEVICE_FLAGS["right_win"] | keymap.DEVICE_FLAGS["left_shift"] | 0x00100000
    assert keymap.flags_to_mods(flags) == frozenset({"right_win", "left_shift"})
    assert keymap.flags_to_mods(0) == frozenset()


def test_flags_changed_direction() -> None:
    right_cmd = keymap.key_to_code("right_win")
    down = keymap.DEVICE_FLAGS["right_win"] | keymap.DEVICE_FLAGS["left_win"]
    assert keymap.flags_changed(right_cmd, down) == ("right_win", True)
    # Left Command still held, Right released.
    assert keymap.flags_changed(right_cmd, keymap.DEVICE_FLAGS["left_win"]) == ("right_win", False)


def test_flags_changed_caps_lock_follows_the_lock_state() -> None:
    caps = keymap.key_to_code("caps_lock")
    assert keymap.flags_changed(caps, keymap.ALPHA_SHIFT_MASK) == ("caps_lock", True)
    assert keymap.flags_changed(caps, 0) == ("caps_lock", False)


def test_flags_changed_ignores_other_keys() -> None:
    assert keymap.flags_changed(0x3F, 0) is None  # fn


def test_mods_before_the_event_like_windows() -> None:
    # A modifier's own down is not yet "held"; its up still is (Windows hook semantics).
    after_down = keymap.DEVICE_FLAGS["right_win"]
    assert keymap.mods_before(after_down, "right_win", True) == frozenset()
    assert keymap.mods_before(0, "right_win", False) == frozenset({"right_win"})
    held = keymap.DEVICE_FLAGS["left_ctrl"]
    assert keymap.mods_before(held, "a", True) == frozenset({"left_ctrl"})


@pytest.mark.parametrize(("number", "name"), [(3, "x1"), (4, "x2"), (2, None), (0, None), (5, None)])
def test_other_mouse_buttons(number: int, name: str | None) -> None:
    assert keymap.button_name(number) == name
