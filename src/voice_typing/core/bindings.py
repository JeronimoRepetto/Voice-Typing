"""Key bindings the Settings window edits: rules, conflicts and friendly names. Pure.

The four bindings map one-to-one to ``config.toml`` keys (``BINDING_IDS``). Values use the
config spelling: key names from ``core.keys``, ``"none"`` for a disabled push-to-talk key or
mouse button, ``""`` for a disabled "Only my voice" hotkey.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, fields, replace

from voice_typing.core.config import Config
from voice_typing.core.keys import (
    ESC,
    KEY_NAMES,
    MODIFIER_GROUPS,
    MODIFIER_KEYS,
    Combo,
    KeyNameError,
    parse_combo,
    parse_key,
)

BINDING_IDS: tuple[str, ...] = ("ptt_key", "ptt_mouse_button", "toggle_hotkey", "voice_toggle_hotkey")

BINDING_TITLES: dict[str, str] = {
    "ptt_key": "Push-to-talk key (hold)",
    "ptt_mouse_button": "Push-to-talk mouse button",
    "toggle_hotkey": "Arm / disarm",
    "voice_toggle_hotkey": "Only my voice",
}
# Bindings the Settings window may switch off ("Disable").
DISABLE_VALUES: dict[str, str] = {"ptt_key": "none", "ptt_mouse_button": "none", "voice_toggle_hotkey": ""}

DISABLED = "Disabled"
MOD_ORDER: tuple[str, ...] = ("ctrl", "alt", "shift", "win")  # also macOS order: ⌃⌥⇧⌘

# Label style: "pc" (Windows/Linux names) or "macos" (⌘ Cmd, ⌥ Option, ...).
STYLE: str = "macos" if sys.platform == "darwin" else "pc"
_MOD_LABELS = {
    "pc": {"ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "win": "Win"},
    "macos": {"ctrl": "⌃Ctrl", "alt": "⌥Option", "shift": "⇧Shift", "win": "⌘Cmd"},
}
# Generic modifier -> config spelling, and modifier key -> config spelling, per style.
_MAC_MOD_SPELLING = {"alt": "option", "win": "cmd"}
_MAC_KEY_SPELLING = {
    "right_win": "right_cmd", "left_win": "left_cmd",
    "right_alt": "right_option", "left_alt": "left_option",
}
_PTT_HINT = {
    "pc": "Try F13–F24, Right Ctrl, Right Alt or Pause.",
    "macos": "Try Right ⌘Cmd, Right ⇧Shift or F13–F20.",
}
_SPECIAL_LABELS = {"esc": "Esc", "caps_lock": "Caps Lock", "scroll_lock": "Scroll Lock"}
_MOUSE_LABELS = {"x1": "Mouse back button", "x2": "Mouse forward button", "none": DISABLED}

# Keys that would break normal typing if held for push-to-talk.
TYPING_KEYS: frozenset[str] = frozenset(
    {"space", "enter", "tab", ESC}
    | {str(d) for d in range(10)}
    | {chr(c) for c in range(ord("a"), ord("z") + 1)}
)


@dataclass(frozen=True)
class Bindings:
    ptt_key: str
    ptt_mouse_button: str
    toggle_hotkey: str
    voice_toggle_hotkey: str


def _canonical(binding_id: str, value: str) -> str:
    """Hand-written config spellings -> canonical ones; unparsable values stay as written."""
    try:
        if binding_id == "ptt_key":
            return value if value == "none" else parse_key(value)
        if binding_id in ("toggle_hotkey", "voice_toggle_hotkey"):
            return combo_to_spec(parse_combo(value)) if value else ""
    except KeyNameError:
        pass
    return value


def bindings_from_config(cfg: Config) -> Bindings:
    return Bindings(**{f.name: _canonical(f.name, getattr(cfg, f.name)) for f in fields(Bindings)})


# --- friendly names -----------------------------------------------------------------------


def key_label(key: str, style: str | None = None) -> str:
    style = style or STYLE
    if key == "none":
        return DISABLED
    if key in _SPECIAL_LABELS:
        return _SPECIAL_LABELS[key]
    if key not in KEY_NAMES:
        return f"Key {key}"
    side, _, base = key.partition("_")
    if key in MODIFIER_KEYS:
        group = next(name for name, keys in MODIFIER_GROUPS.items() if key in keys)
        return f"{side.capitalize()} {_MOD_LABELS[style][group]}"
    return " ".join(part.capitalize() for part in key.split("_"))


def _mods_label(mods: frozenset[str], style: str) -> list[str]:
    return [_MOD_LABELS[style][m] for m in MOD_ORDER if m in mods]


def combo_label(spec: str, style: str | None = None) -> str:
    style = style or STYLE
    if not spec:
        return DISABLED
    combo = parse_combo(spec)
    return "+".join([*_mods_label(combo.mods, style), key_label(combo.key, style)])


def combo_to_spec(combo: Combo) -> str:
    return "+".join([*(m for m in MOD_ORDER if m in combo.mods), combo.key])


def mouse_label(button: str) -> str:
    return _MOUSE_LABELS.get(button, button)


DEFAULT_BINDINGS = bindings_from_config(Config())


def config_values(bindings: Bindings, style: str | None = None) -> dict[str, str]:
    """Bindings -> the values the Settings window writes to ``config.toml``.

    macOS writes its own names (``right_cmd``, ``ctrl+option+shift+1``); they parse back to
    the same keys (``core.keys`` aliases).
    """
    style = style or STYLE
    values = {f.name: getattr(bindings, f.name) for f in fields(Bindings)}
    if style != "macos":
        return values
    values["ptt_key"] = _MAC_KEY_SPELLING.get(values["ptt_key"], values["ptt_key"])
    for name in ("toggle_hotkey", "voice_toggle_hotkey"):
        spec = values[name]
        if spec:
            try:
                combo = parse_combo(spec)
            except KeyNameError:
                continue
            mods = [_MAC_MOD_SPELLING.get(m, m) for m in MOD_ORDER if m in combo.mods]
            values[name] = "+".join([*mods, combo.key])
    return values


def binding_label(binding_id: str, bindings: Bindings) -> str:
    value = getattr(bindings, binding_id)
    if binding_id == "ptt_key":
        return key_label(value)
    if binding_id == "ptt_mouse_button":
        return mouse_label(value)
    return combo_label(value)


# --- rules --------------------------------------------------------------------------------


def validate_ptt_key(key: str, mods: frozenset[str], style: str | None = None) -> str | None:
    """``mods``: generic modifier names held together with ``key``. ``None`` = valid."""
    style = style or STYLE
    if key == "none":
        return None
    if key not in KEY_NAMES:
        return f"{key_label(key, style)} is not supported. {_PTT_HINT[style]}"
    if key in TYPING_KEYS:
        return f"{key_label(key, style)} is a typing key: holding it for push-to-talk would break typing."
    if mods:
        return "Push-to-talk must be a single key, pressed without modifiers."
    return None


def validate_hotkey(combo: Combo, style: str | None = None) -> str | None:
    style = style or STYLE
    example = combo_label("ctrl+alt+shift+1", style)
    if combo.key in MODIFIER_KEYS or combo.key in MODIFIER_GROUPS:
        return f"A hotkey needs a non-modifier key (for example {example})."
    if combo.key not in KEY_NAMES or combo.key == ESC:
        return f"{key_label(combo.key, style)} cannot be used in a hotkey."
    if not combo.mods:
        names = [_MOD_LABELS[style][m] for m in MOD_ORDER]
        return f"A hotkey needs at least one modifier ({', '.join(names[:-1])} or {names[-1]}) plus a key."
    return None


def validate_mouse(button: str) -> str | None:
    if button in _MOUSE_LABELS:
        return None
    return "Only the mouse side buttons (back / forward) can be used."


def _hotkey_combo(spec: str) -> Combo | None:
    return parse_combo(spec) if spec else None


def find_conflict(bindings: Bindings) -> tuple[str, str] | None:
    """The first pair of bindings that would fire on the same key, else ``None``.

    The push-to-talk key may be a modifier of a hotkey (Right Ctrl + Ctrl+Alt+Shift+1 is
    the default); it conflicts only when it is a hotkey's main key.
    """
    toggle = _hotkey_combo(bindings.toggle_hotkey)
    voice = _hotkey_combo(bindings.voice_toggle_hotkey)
    ptt = bindings.ptt_key
    if ptt != "none":
        if toggle is not None and toggle.key == ptt:
            return ("ptt_key", "toggle_hotkey")
        if voice is not None and voice.key == ptt:
            return ("ptt_key", "voice_toggle_hotkey")
    if toggle is not None and voice is not None and toggle == voice:
        return ("toggle_hotkey", "voice_toggle_hotkey")
    return None


@dataclass(frozen=True)
class Proposal:
    bindings: Bindings | None  # the accepted bindings, or ``None`` when refused
    error: str | None = None  # user-facing reason when refused


def _value_error(binding_id: str, value: str, mods: frozenset[str]) -> tuple[str, str | None]:
    """-> (config value, error)."""
    if binding_id == "ptt_key":
        return value, validate_ptt_key(value, mods)
    if binding_id == "ptt_mouse_button":
        return value, validate_mouse(value)
    if value == "":
        if binding_id == "toggle_hotkey":
            return value, "The arm / disarm hotkey cannot be disabled."
        return value, None
    combo = Combo(mods=mods, key=value)
    error = validate_hotkey(combo)
    return (value if error else combo_to_spec(combo)), error


def propose(current: Bindings, binding_id: str, value: str, mods: frozenset[str] = frozenset()) -> Proposal:
    """Validate a captured (or "Disable"/default) value for one binding against the others.

    ``value``: a key name (hotkeys: the main key, ``mods`` the generic modifiers held), a
    mouse button, or the binding's disabled value.
    """
    if binding_id not in BINDING_IDS:
        raise ValueError(f"unknown binding {binding_id!r}")
    try:
        stored, error = _value_error(binding_id, value, mods)
    except KeyNameError as exc:
        return Proposal(None, str(exc))
    if error:
        return Proposal(None, error)
    candidate = replace(current, **{binding_id: stored})
    if candidate.ptt_key == "none" and candidate.ptt_mouse_button == "none":
        return Proposal(None, "Keep at least one push-to-talk trigger (a key or a mouse button).")
    conflict = find_conflict(candidate)
    if conflict is not None:
        other = conflict[1] if conflict[0] == binding_id else conflict[0]
        label = binding_label(binding_id, candidate)
        return Proposal(None, f"{label} is already used by {BINDING_TITLES[other]}.")
    return Proposal(candidate)
