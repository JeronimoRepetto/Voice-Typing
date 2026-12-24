"""Key names (``core.keys``) <-> macOS virtual key codes (``kVK_*`` in Carbon's
``HIToolbox/Events.h``) and Quartz event flags. Pure data, no OS calls.

Key codes are positions on an ANSI keyboard, independent of the layout (QWERTY, QWERTZ,
AZERTY and Spanish keep V, the digits and the modifiers where this table says).
"""

from __future__ import annotations

from voice_typing.core.keys import MODIFIER_KEYS

KEY_TO_CODE: dict[str, int] = {
    "a": 0x00, "s": 0x01, "d": 0x02, "f": 0x03, "h": 0x04, "g": 0x05, "z": 0x06, "x": 0x07,
    "c": 0x08, "v": 0x09, "b": 0x0B, "q": 0x0C, "w": 0x0D, "e": 0x0E, "r": 0x0F, "y": 0x10,
    "t": 0x11, "1": 0x12, "2": 0x13, "3": 0x14, "4": 0x15, "6": 0x16, "5": 0x17, "9": 0x19,
    "7": 0x1A, "8": 0x1C, "0": 0x1D, "o": 0x1F, "u": 0x20, "i": 0x22, "p": 0x23, "l": 0x25,
    "j": 0x26, "k": 0x28, "n": 0x2D, "m": 0x2E,
    "enter": 0x24, "tab": 0x30, "space": 0x31, "esc": 0x35,
    "right_win": 0x36, "left_win": 0x37, "left_shift": 0x38, "caps_lock": 0x39,
    "left_alt": 0x3A, "left_ctrl": 0x3B, "right_shift": 0x3C, "right_alt": 0x3D,
    "right_ctrl": 0x3E,
    "f1": 0x7A, "f2": 0x78, "f3": 0x63, "f4": 0x76, "f5": 0x60, "f6": 0x61, "f7": 0x62,
    "f8": 0x64, "f9": 0x65, "f10": 0x6D, "f11": 0x67, "f12": 0x6F, "f13": 0x69, "f14": 0x6B,
    "f15": 0x71, "f16": 0x6A, "f17": 0x40, "f18": 0x4F, "f19": 0x50, "f20": 0x5A,
}
CODE_TO_KEY: dict[int, str] = {code: name for name, code in KEY_TO_CODE.items()}

# Device-dependent modifier bits (IOKit ``NX_DEVICE*KEYMASK``): they tell left from right.
DEVICE_FLAGS: dict[str, int] = {
    "left_ctrl": 0x00000001, "left_shift": 0x00000002, "right_shift": 0x00000004,
    "left_win": 0x00000008, "right_win": 0x00000010, "left_alt": 0x00000020,
    "right_alt": 0x00000040, "right_ctrl": 0x00002000,
}
ALPHA_SHIFT_MASK = 0x00010000  # kCGEventFlagMaskAlphaShift: Caps Lock is on
CMD_MASK = 0x00100000  # kCGEventFlagMaskCommand (device-independent)

_BUTTONS = {3: "x1", 4: "x2"}  # kCGMouseEventButtonNumber: 3 = back, 4 = forward


def code_to_key(code: int) -> str:
    """Key code -> key name; unknown codes get ``mac_<n>``, which no config key matches."""
    return CODE_TO_KEY.get(code) or f"mac_{code}"


def key_to_code(name: str) -> int:
    return KEY_TO_CODE[name]


def flags_to_mods(flags: int) -> frozenset[str]:
    """Modifier keys held according to the event flags (left/right device bits)."""
    return frozenset(name for name, bit in DEVICE_FLAGS.items() if flags & bit)


def flags_changed(code: int, flags: int) -> tuple[str, bool] | None:
    """A ``kCGEventFlagsChanged`` event -> ``(key, is_down)``; ``None`` for keys we ignore (fn).

    The flags are the state after the change: the key is down when its own bit is set.
    Caps Lock reports its lock state (down when it turns on, up when it turns off).
    """
    key = CODE_TO_KEY.get(code)
    if key in DEVICE_FLAGS:
        return key, bool(flags & DEVICE_FLAGS[key])
    if key == "caps_lock":
        return key, bool(flags & ALPHA_SHIFT_MASK)
    return None


def mods_before(flags_after: int, key: str, is_down: bool) -> frozenset[str]:
    """Modifier keys held *before* this event (what the Windows hook reports)."""
    mods = set(flags_to_mods(flags_after))
    if key in MODIFIER_KEYS:
        if is_down:
            mods.discard(key)
        else:
            mods.add(key)
    return frozenset(mods)


def button_name(number: int) -> str | None:
    return _BUTTONS.get(number)
