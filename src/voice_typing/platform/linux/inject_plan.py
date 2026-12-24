"""Which command-line tool injects text, keys and clipboard on Linux, and the exact commands.

Pure decision tables (tested on every OS); ``injector`` runs the commands.

- X11: ``xdotool`` types and presses keys; ``xclip`` (or ``xsel``) holds the clipboard.
  Non-ASCII text needs xdotool's keysym remapping, which dropped accents under XWayland
  (observed in WSLg), so ``auto`` pastes such text and only ``type`` lets xdotool try.
- Wayland: ``wtype`` (virtual-keyboard protocol: wlroots compositors such as Sway/Hyprland;
  not GNOME) types Unicode; ``ydotool`` (uinput: every compositor, needs ``ydotoold``) only
  types US-layout ASCII; ``wl-copy``/``wl-paste`` hold the clipboard. ``xdotool`` is never
  used on Wayland: it would only reach XWayland windows and fail silently elsewhere.
"""

from __future__ import annotations

from collections.abc import Collection

from voice_typing.core.keys import parse_combo
from voice_typing.platform.linux.keymap import KEY_TO_CODE

# Terminals paste with Ctrl+Shift+V (Ctrl+V is a control character there); most other
# apps only with Ctrl+V (Ctrl+Shift+V does nothing in Tk/GTK entries, opens Paste Special
# in LibreOffice). On X11 the focused window's WM_CLASS picks one; elsewhere the default.
DEFAULT_PASTE_SHORTCUT = "ctrl+shift+v"
TERMINAL_CLASS_HINTS = (
    "terminal", "term", "konsole", "kitty", "alacritty", "tilix", "terminator", "wezterm",
    "rxvt", "foot", "guake", "yakuake", "tilda", "contour", "ghostty", "rio", "st-256color",
)

# Command -> package that provides it (same name on Debian/Ubuntu, Fedora and Arch).
PACKAGES = {
    "xdotool": "xdotool", "ydotool": "ydotool", "wtype": "wtype",
    "wl-copy": "wl-clipboard", "wl-paste": "wl-clipboard", "xclip": "xclip", "xsel": "xsel",
}
TOOLS = tuple(PACKAGES)

_XDOTOOL_MODS = {"ctrl": "ctrl", "shift": "shift", "alt": "alt", "win": "super"}
_WTYPE_MODS = {"ctrl": "ctrl", "shift": "shift", "alt": "alt", "win": "logo"}
_YDOTOOL_MODS = {"ctrl": "left_ctrl", "shift": "left_shift", "alt": "left_alt", "win": "left_win"}
_MOD_ORDER = ("ctrl", "shift", "alt", "win")
_KEYSYMS = {"enter": "Return", "esc": "Escape", "tab": "Tab", "space": "space"}


def ascii_typable(text: str) -> bool:
    """Printable ASCII (+ newline/tab): what every typing tool handles."""
    return all(32 <= ord(ch) < 127 or ch in "\n\t" for ch in text)


def choose_typer(mode: str, session: str, tools: Collection[str], text: str) -> str | None:
    """Tool that types ``text`` as keystrokes, or ``None`` (paste via the clipboard)."""
    if mode == "clipboard":
        return None
    if session == "x11":
        if "xdotool" in tools and (mode == "type" or ascii_typable(text)):
            return "xdotool"
        return None
    if session == "wayland":
        if "wtype" in tools:
            return "wtype"
        # "auto" avoids ydotool: it types US-layout key codes (wrong characters elsewhere).
        if mode == "type" and "ydotool" in tools and ascii_typable(text):
            return "ydotool"
    return None


def choose_key_tool(session: str, tools: Collection[str]) -> str | None:
    """Tool that presses the paste shortcut and Enter."""
    if session == "x11":
        return "xdotool" if "xdotool" in tools else None
    if session == "wayland":
        for tool in ("wtype", "ydotool"):
            if tool in tools:
                return tool
    return None


def choose_clipboard_tool(session: str, tools: Collection[str]) -> str | None:
    if session == "wayland":
        return "wl-clipboard" if {"wl-copy", "wl-paste"} <= set(tools) else None
    if session == "x11":
        for tool in ("xclip", "xsel"):
            if tool in tools:
                return tool
    return None


def is_terminal_class(window_class: str) -> bool:
    cls = window_class.lower()
    return any(hint in cls for hint in TERMINAL_CLASS_HINTS)


def paste_shortcut_for(configured: str, session: str, window_class: str | None) -> str:
    """Shortcut that pastes into the focused window (``configured`` wins when set)."""
    if configured:
        return configured
    if session == "x11" and window_class:
        return "ctrl+shift+v" if is_terminal_class(window_class) else "ctrl+v"
    return DEFAULT_PASTE_SHORTCUT


def type_command(tool: str, text: str) -> list[str]:
    if tool == "xdotool":
        return ["xdotool", "type", "--clearmodifiers", "--delay", "4", "--", text]
    if tool == "wtype":
        return ["wtype", "--", text]
    if tool == "ydotool":
        return ["ydotool", "type", "--", text]
    raise ValueError(f"unknown typing tool {tool!r}")


def _keysym(key: str) -> str:
    if key in _KEYSYMS:
        return _KEYSYMS[key]
    return key.upper() if key.startswith("f") and key[1:].isdigit() else key


def combo_command(tool: str, spec: str) -> list[str]:
    """Command pressing the shortcut ``spec`` (``core.keys`` syntax, e.g. ``ctrl+shift+v``)."""
    combo = parse_combo(spec)
    mods = [m for m in _MOD_ORDER if m in combo.mods]
    if tool == "xdotool":
        return ["xdotool", "key", "--clearmodifiers", "+".join(
            [*(_XDOTOOL_MODS[m] for m in mods), _keysym(combo.key)]
        )]
    if tool == "wtype":
        cmd = ["wtype"]
        for m in mods:
            cmd += ["-M", _WTYPE_MODS[m]]
        cmd += ["-k", _keysym(combo.key)]
        for m in reversed(mods):
            cmd += ["-m", _WTYPE_MODS[m]]
        return cmd
    if tool == "ydotool":  # ydotool >= 1.0 syntax: <evdev code>:<1 down|0 up>
        codes = [KEY_TO_CODE[_YDOTOOL_MODS[m]] for m in mods] + [KEY_TO_CODE[combo.key]]
        return ["ydotool", "key", *(f"{c}:1" for c in codes), *(f"{c}:0" for c in reversed(codes))]
    raise ValueError(f"unknown key tool {tool!r}")


def enter_command(tool: str) -> list[str]:
    if tool == "xdotool":
        return ["xdotool", "key", "--clearmodifiers", "Return"]
    if tool == "wtype":
        return ["wtype", "-k", "Return"]
    if tool == "ydotool":
        return ["ydotool", "key", "28:1", "28:0"]
    raise ValueError(f"unknown key tool {tool!r}")


def clipboard_read_command(tool: str) -> list[str]:
    return {
        "wl-clipboard": ["wl-paste", "--no-newline", "--type", "text"],
        "xclip": ["xclip", "-selection", "clipboard", "-o", "-t", "UTF8_STRING"],
        "xsel": ["xsel", "--clipboard", "--output"],
    }[tool]


def clipboard_write_command(tool: str) -> list[str]:
    """Reads the text on stdin; the tool keeps serving it from a background process."""
    return {
        "wl-clipboard": ["wl-copy", "--type", "text/plain;charset=utf-8"],
        "xclip": ["xclip", "-selection", "clipboard", "-i"],
        "xsel": ["xsel", "--clipboard", "--input"],
    }[tool]


def clipboard_clear_command(tool: str) -> list[str] | None:
    """``None``: clear by writing an empty text."""
    return {"wl-clipboard": ["wl-copy", "--clear"], "xsel": ["xsel", "--clipboard", "--clear"]}.get(tool)


def _install_hint(packages: list[str]) -> str:
    pkgs = " ".join(packages)
    return f"sudo apt install {pkgs} / sudo dnf install {pkgs} / sudo pacman -S {pkgs}"


def missing_tool_message(session: str, need: str, unsupported: Collection[str] = ()) -> str:
    """User-facing error for ``need`` = ``"keys"`` or ``"clipboard"``; ``unsupported``:
    tools that are installed but failed (wtype on a compositor without its protocol)."""
    if session == "wayland" and need == "keys" and "wtype" in unsupported:
        return (
            "This Wayland compositor does not support wtype (GNOME, KDE and Weston lack the "
            "virtual-keyboard protocol). Install ydotool and keep its daemon ydotoold running: "
            f"{_install_hint(['ydotool'])}"
        )
    if session == "none":
        return "voice-typing cannot inject text: no graphical session (DISPLAY / WAYLAND_DISPLAY unset)."
    if need == "clipboard":
        packages = ["wl-clipboard"] if session == "wayland" else ["xclip"]
        what = "clipboard tool"
    else:
        packages = ["wtype"] if session == "wayland" else ["xdotool"]
        what = "key injection tool"
    extra = (
        " (on GNOME, which lacks wtype support, install ydotool and run ydotoold instead)"
        if session == "wayland" and need == "keys"
        else ""
    )
    return (
        f"voice-typing found no {what} for this {session} session. "
        f"Install {' '.join(packages)}{extra}: {_install_hint(packages)}"
    )
