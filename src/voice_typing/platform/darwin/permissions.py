"""macOS privacy permissions the hotkeys and the text injection need.

- Accessibility: an active (filtering) event tap, which can swallow keys, and posting the
  synthetic Cmd+V / Enter (``CGEventPost``).
- Input Monitoring: reading keyboard events; some macOS versions ask for it in addition.
- Microphone: asked by macOS itself the first time the recorder opens.

macOS grants these to the *host* app (Terminal, iTerm2, ...), not to Python, and an event
tap only sees a new grant after a restart. ``assess`` is pure; the ``check``/``request``
helpers import PyObjC lazily.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass

log = logging.getLogger(__name__)

ACCESSIBILITY = "Accessibility"
INPUT_MONITORING = "Input Monitoring"

_HOSTS = {"Apple_Terminal": "Terminal", "iTerm.app": "iTerm2", "vscode": "Visual Studio Code",
          "WarpTerminal": "Warp", "ghostty": "Ghostty", "WezTerm": "WezTerm"}
GENERIC_HOST = "the app that starts voice-typing (Terminal, iTerm2, ...)"


@dataclass(frozen=True)
class PermissionReport:
    ready: bool  # the hotkeys can start
    missing: tuple[str, ...]  # permissions not granted, most important first
    message: str | None  # user-facing explanation, ``None`` when nothing is missing


def settings_path(permission: str, macos_major: int) -> str:
    """Where the permission is switched on (System Settings since macOS 13 Ventura)."""
    if macos_major >= 13:
        return f"System Settings → Privacy & Security → {permission}"
    return f"System Preferences → Security & Privacy → Privacy → {permission}"


def host_from_env(env: Mapping[str, str]) -> str:
    return _HOSTS.get(env.get("TERM_PROGRAM", ""), GENERIC_HOST)


def assess(*, ax_trusted: bool, listen_ok: bool | None, macos_major: int, host: str) -> PermissionReport:
    """``listen_ok``: Input Monitoring granted (``None`` = cannot tell, macOS < 10.15)."""
    missing = [] if ax_trusted else [ACCESSIBILITY]
    if listen_ok is False:
        missing.append(INPUT_MONITORING)
    if not missing:
        return PermissionReport(True, (), None)
    steps = "; ".join(f"{settings_path(p, macos_major)}" for p in missing)
    if not ax_trusted:
        message = (
            f"voice-typing needs the {' and '.join(missing)} permission"
            f"{'s' if len(missing) > 1 else ''} for its global hotkeys and to paste text. "
            f"Open {steps}, switch on {host} (use + to add it if it is not listed), "
            "then quit and restart voice-typing."
        )
        return PermissionReport(False, tuple(missing), message)
    message = (
        f"Input Monitoring is not granted to {host}. If the hotkeys do not react, open "
        f"{steps}, switch it on, then restart voice-typing."
    )
    return PermissionReport(True, tuple(missing), message)


# --- OS calls (macOS only) ---------------------------------------------------------------------


def macos_major() -> int:
    import platform

    try:
        return int(platform.mac_ver()[0].split(".")[0])
    except (ValueError, IndexError):
        return 0


def check() -> tuple[bool, bool | None]:
    """``(accessibility trusted, input monitoring granted or None)`` without prompting."""
    from ApplicationServices import AXIsProcessTrusted

    ax = bool(AXIsProcessTrusted())
    try:
        from Quartz import CGPreflightListenEventAccess
    except ImportError:
        return ax, None
    return ax, bool(CGPreflightListenEventAccess())


def request(missing: tuple[str, ...]) -> None:
    """Show the system prompts (each opens the right System Settings pane). Never raises."""
    try:
        if ACCESSIBILITY in missing:
            from ApplicationServices import AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt

            AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True})
        if INPUT_MONITORING in missing:
            from Quartz import CGRequestListenEventAccess

            CGRequestListenEventAccess()
    except Exception:  # noqa: BLE001 - the message still explains the manual steps
        log.debug("permission prompt failed", exc_info=True)
