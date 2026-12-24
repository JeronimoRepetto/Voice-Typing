"""Key names (``core.keys``) <-> Linux evdev key codes (``<linux/input-event-codes.h>``).

X11 key codes are evdev codes + 8 (the evdev/libinput X drivers every current distro uses).
Pure data, no OS calls.
"""

from __future__ import annotations

from voice_typing.core.keys import KEY_NAMES

EV_SYN, EV_KEY = 0x00, 0x01
BTN_SIDE, BTN_EXTRA = 0x113, 0x114  # back / forward: Windows XBUTTON1 / XBUTTON2
X_KEYCODE_OFFSET = 8

KEY_TO_CODE: dict[str, int] = {
    "left_ctrl": 29, "right_ctrl": 97, "left_shift": 42, "right_shift": 54,
    "left_alt": 56, "right_alt": 100, "left_win": 125, "right_win": 126,
    "caps_lock": 58, "scroll_lock": 70, "pause": 119,
    "esc": 1, "space": 57, "enter": 28, "tab": 15,
    "1": 2, "2": 3, "3": 4, "4": 5, "5": 6, "6": 7, "7": 8, "8": 9, "9": 10, "0": 11,
    "f11": 87, "f12": 88,
}
KEY_TO_CODE.update({f"f{i}": 58 + i for i in range(1, 11)})  # F1=59 .. F10=68
KEY_TO_CODE.update({f"f{i}": 170 + i for i in range(13, 25)})  # F13=183 .. F24=194
for _row, _start in (("qwertyuiop", 16), ("asdfghjkl", 30), ("zxcvbnm", 44)):
    KEY_TO_CODE.update({ch: _start + i for i, ch in enumerate(_row)})
assert set(KEY_TO_CODE) == KEY_NAMES, "keymap out of sync with core.keys"

CODE_TO_KEY: dict[int, str] = {code: name for name, code in KEY_TO_CODE.items()}
MODIFIER_CODES: tuple[int, ...] = (29, 97, 42, 54, 56, 100, 125, 126)

_BUTTONS = {BTN_SIDE: "x1", BTN_EXTRA: "x2"}
_X_BUTTONS = {8: "x1", 9: "x2"}  # X11 core pointer buttons 8 (back) and 9 (forward)


def code_to_key(code: int) -> str:
    """evdev code -> key name; unknown codes get ``evdev_<n>``, which no config key matches."""
    return CODE_TO_KEY.get(code) or f"evdev_{code}"


def key_to_code(name: str) -> int:
    return KEY_TO_CODE[name]


def x_keycode_to_key(keycode: int) -> str:
    return code_to_key(keycode - X_KEYCODE_OFFSET)


def button_name(code: int) -> str | None:
    return _BUTTONS.get(code)


def x_button_name(button: int) -> str | None:
    return _X_BUTTONS.get(button)
