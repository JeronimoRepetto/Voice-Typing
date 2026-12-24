"""Platform-neutral key model. Pure data, no OS calls.

A key is identified by its canonical name (``"right_ctrl"``, ``"esc"``, ``"f13"``, ``"a"``,
``"1"``). Config hotkey strings use these names; each platform adapter maps its native
key codes to them (see ``voice_typing.platform.windows.keymap``). A key the model does not
know is reported by the adapter under a platform-specific name that matches no config key.
"""

from __future__ import annotations

from dataclasses import dataclass


class KeyNameError(ValueError):
    pass


# Canonical key names a config may use.
KEY_NAMES: frozenset[str] = frozenset(
    {
        "left_shift", "right_shift", "left_ctrl", "right_ctrl",
        "left_alt", "right_alt", "left_win", "right_win",
        "caps_lock", "scroll_lock", "pause",
        "esc", "space", "enter", "tab",
        *(f"f{i}" for i in range(1, 25)),
        *(str(d) for d in range(10)),
        *(chr(c) for c in range(ord("a"), ord("z") + 1)),
    }
)
# Alternative spellings accepted in config -> canonical name. Command sits where the Windows
# key is and Option where Alt is, so the macOS names map to the same physical keys.
ALIASES: dict[str, str] = {
    "escape": "esc",
    "right_cmd": "right_win", "left_cmd": "left_win",
    "right_command": "right_win", "left_command": "left_win",
    "right_option": "right_alt", "left_option": "left_alt",
    "right_control": "right_ctrl", "left_control": "left_ctrl",
}

ESC = "esc"

# Generic modifier name -> the left/right keys a low-level hook reports.
MODIFIER_GROUPS: dict[str, frozenset[str]] = {
    "ctrl": frozenset({"left_ctrl", "right_ctrl"}),
    "alt": frozenset({"left_alt", "right_alt"}),
    "shift": frozenset({"left_shift", "right_shift"}),
    "win": frozenset({"left_win", "right_win"}),
}
MODIFIER_KEYS: frozenset[str] = frozenset().union(*MODIFIER_GROUPS.values())
# Alternative modifier spellings in hotkeys (macOS names) -> generic modifier name.
MODIFIER_ALIASES: dict[str, str] = {
    "cmd": "win", "command": "win", "option": "alt", "opt": "alt", "control": "ctrl",
}

# Default push-to-talk key per ``sys.platform``. Most Mac keyboards (every MacBook) have no
# Right Ctrl, and Right Option types characters such as @ on Spanish or German layouts, so
# macOS holds Right Command (``right_win``) instead.
_DEFAULT_PTT = {"darwin": "right_win"}


def default_ptt_key(sys_platform: str) -> str:
    return _DEFAULT_PTT.get(sys_platform, "right_ctrl")


def parse_key(name: str) -> str:
    """Config key name -> canonical key name."""
    key = name.strip().lower()
    key = ALIASES.get(key, key)
    if key not in KEY_NAMES:
        raise KeyNameError(f"unknown key name: {name!r}")
    return key


@dataclass(frozen=True)
class Combo:
    mods: frozenset[str]
    key: str


def parse_combo(spec: str) -> Combo:
    parts = [p.strip().lower() for p in spec.split("+") if p.strip()]
    parts = [MODIFIER_ALIASES.get(p, p) for p in parts]
    mods = frozenset(p for p in parts if p in MODIFIER_GROUPS)
    keys = [p for p in parts if p not in MODIFIER_GROUPS]
    if len(keys) != 1:
        raise KeyNameError(f"hotkey {spec!r} needs exactly one non-modifier key")
    return Combo(mods=mods, key=parse_key(keys[0]))


def generic_mods(keys: frozenset[str]) -> frozenset[str]:
    """Held modifier keys -> the generic modifier names (``"ctrl"``, ``"alt"``, ...)."""
    return frozenset(name for name, group in MODIFIER_GROUPS.items() if keys & group)
