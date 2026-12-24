"""Linux key codes (evdev / X11) <-> core key names. Pure: every OS."""

from __future__ import annotations

import pytest

from voice_typing.core.keys import KEY_NAMES, MODIFIER_KEYS
from voice_typing.platform.linux import keymap


def test_every_core_key_has_an_evdev_code() -> None:
    assert set(keymap.KEY_TO_CODE) == KEY_NAMES


@pytest.mark.parametrize(
    ("code", "name"),
    [
        (97, "right_ctrl"), (29, "left_ctrl"), (42, "left_shift"), (54, "right_shift"),
        (56, "left_alt"), (100, "right_alt"), (125, "left_win"), (126, "right_win"),
        (1, "esc"), (57, "space"), (28, "enter"), (15, "tab"), (58, "caps_lock"),
        (70, "scroll_lock"), (119, "pause"),
        (59, "f1"), (68, "f10"), (87, "f11"), (88, "f12"), (183, "f13"), (194, "f24"),
        (2, "1"), (10, "9"), (11, "0"), (30, "a"), (16, "q"), (44, "z"), (47, "v"), (50, "m"),
    ],
)
def test_evdev_codes_map_to_key_names(code: int, name: str) -> None:
    assert keymap.code_to_key(code) == name
    assert keymap.key_to_code(name) == code


def test_unknown_code_gets_a_name_no_config_can_match() -> None:
    assert keymap.code_to_key(240) == "evdev_240"
    assert "evdev_240" not in KEY_NAMES


def test_x11_keycodes_are_evdev_codes_plus_8() -> None:
    assert keymap.x_keycode_to_key(105) == "right_ctrl"
    assert keymap.x_keycode_to_key(9) == "esc"


def test_modifier_codes_are_the_core_modifier_keys() -> None:
    assert {keymap.code_to_key(c) for c in keymap.MODIFIER_CODES} == MODIFIER_KEYS


def test_side_buttons_map_to_x1_and_x2() -> None:
    assert keymap.button_name(0x113) == "x1"  # BTN_SIDE (back)
    assert keymap.button_name(0x114) == "x2"  # BTN_EXTRA (forward)
    assert keymap.button_name(0x110) is None  # BTN_LEFT
    assert keymap.x_button_name(8) == "x1"
    assert keymap.x_button_name(9) == "x2"
    assert keymap.x_button_name(1) is None
