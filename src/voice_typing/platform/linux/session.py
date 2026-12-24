"""Which Linux desktop session runs, and which global input backend can work there. Pure."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

INPUT_GROUP_FIX = (
    "add your user to the 'input' group: sudo usermod -aG input $USER, "
    "then log out and back in (or reboot)"
)


def detect_session(env: Mapping[str, str]) -> str:
    """``"wayland"``, ``"x11"`` or ``"none"`` (no graphical session)."""
    kind = env.get("XDG_SESSION_TYPE", "").strip().lower()
    if kind in ("wayland", "x11"):
        return kind
    if env.get("WAYLAND_DISPLAY"):
        return "wayland"
    if env.get("DISPLAY"):
        return "x11"
    return "none"


@dataclass(frozen=True)
class InputPlan:
    backend: str | None  # "evdev", "x11" or None (no backend: ``error`` says why)
    warning: str | None = None
    error: str | None = None


def plan_input_backend(*, evdev: str, session: str, has_display: bool, xrecord: bool) -> InputPlan:
    """Pick the global hotkey backend.

    ``evdev``: ``"ok"`` (some ``/dev/input/event*`` is readable), ``"permission"`` (devices
    exist, none readable) or ``"no_devices"``. evdev works on X11 and Wayland alike; the
    X11 RECORD extension is the fallback when the user is not in the ``input`` group.
    """
    if evdev == "ok":
        return InputPlan("evdev")
    why = (
        f"cannot read /dev/input/event* ({INPUT_GROUP_FIX})"
        if evdev == "permission"
        else "no input devices under /dev/input"
    )
    if has_display and xrecord:
        warning = f"global hotkeys use the X11 RECORD extension: {why}"
        if session == "wayland":
            warning += (
                ". On Wayland it only sees keys typed into X11 (XWayland) apps; "
                "the input group makes hotkeys work everywhere"
            )
        return InputPlan("x11", warning=warning)
    if has_display:
        return InputPlan(None, error=(
            f"voice-typing cannot read global hotkeys: {why}, and the X server has no "
            "RECORD extension to fall back on."
        ))
    if evdev == "permission":
        return InputPlan(None, error=(
            "voice-typing cannot read global hotkeys: no access to /dev/input/event*. "
            f"To fix it, {INPUT_GROUP_FIX}."
        ))
    return InputPlan(None, error=(
        f"voice-typing cannot read global hotkeys: {why} and no X11 display. "
        "Run it inside a graphical desktop session."
    ))
