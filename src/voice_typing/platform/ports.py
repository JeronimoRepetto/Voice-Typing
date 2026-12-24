"""Ports: what the app needs from the operating system.

The pure core and the wiring (``app.py``) only talk to these protocols. Each OS provides
one ``Platform`` implementation (``platform.get()`` picks it by ``sys.platform``).
"""

from __future__ import annotations

import queue
import threading
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Protocol

from voice_typing.core.paste import ClipboardPort, KeysPort, TyperPort
from voice_typing.core.ptt import Decision

__all__ = [
    "CaptureSink",
    "ClipboardPort",
    "InputHook",
    "InstanceLock",
    "KeyDecider",
    "KeysPort",
    "MouseDecider",
    "OverlayPort",
    "Platform",
    "TrayPort",
    "TyperPort",
]

# ``decide(key, is_down, modifier_keys_down)``: key names from ``core.keys``.
KeyDecider = Callable[[str, bool, frozenset[str]], Decision]
# ``decide(button, is_down)``: ``"x1"`` or ``"x2"``.
MouseDecider = Callable[[str, bool], Decision]


class CaptureSink(Protocol):
    """Receives raw input while the Settings window captures a binding (``core.capture``).

    Each handler returns ``True`` (swallow the event), ``False`` (let it reach other apps,
    skip ``decide``) or ``None`` (not handled: ``decide`` runs as usual).
    """

    def on_key(self, key: str, is_down: bool, mods_down: frozenset[str]) -> bool | None: ...
    def on_mouse(self, button: str, is_down: bool) -> bool | None: ...


class InputHook(Protocol):
    """A global (system-wide) input hook running on its own thread.

    Every physical event goes through ``decide``; a non-``None`` ``Decision.action`` is put
    on the actions queue and ``Decision.suppress`` keeps the event from reaching other
    apps. Events the app injected itself are never reported. The decide call must return
    within milliseconds and never blocks.
    """

    installed: threading.Event  # set once installing finished (successfully or not)
    error: str | None  # why installing failed, else ``None``

    def start(self) -> None: ...
    def stop(self) -> None: ...

    def set_capture(self, sink: CaptureSink | None) -> None:
        """Route every physical event to ``sink`` first (binding capture); ``None`` stops.

        Thread-safe (a single reference swap); events the app injected stay unreported.
        """


class InstanceLock(Protocol):
    """Held while the app runs; the OS frees it when the process exits."""

    def release(self) -> None: ...


class TrayPort(Protocol):
    def start(self) -> None: ...
    def set_state(self, state: str, tooltip: str) -> None: ...
    def stop(self) -> None: ...


class OverlayPort(Protocol):
    """Always-on-top status window that never takes focus and lets clicks through.

    ``build`` and ``mainloop`` run on the main thread; ``post_*`` are thread-safe.
    """

    def build(self) -> None: ...
    def mainloop(self) -> None: ...
    def post_status(self, text: str, tone: str = "muted", *, sticky: bool = True) -> None: ...
    def post_partial(self, text: str) -> None: ...
    def post_script(self, text: str) -> None: ...
    def post_hide(self) -> None: ...
    def post_quit(self) -> None: ...

    def post_call(self, fn: Callable[[object], None]) -> None:
        """Run ``fn(tk_root)`` on the Tk thread (e.g. to open the Settings window)."""


class Platform(Protocol):
    name: str  # "windows", "linux", "macos" or "unsupported"

    def ensure_supported(self) -> None:
        """Raise ``PlatformNotSupportedError`` with a user-facing message if the app cannot run."""

    def prepare_gpu_runtime(self) -> list[Path]:
        """Make GPU runtime libraries loadable before ctranslate2 is imported (no-op if n/a)."""

    def acquire_single_instance(self) -> InstanceLock | None:
        """Hold the new and the legacy instance names, or ``None`` if another instance runs."""

    def pid_alive(self, pid: int) -> bool: ...

    def gpu_lock_path(self, env: Mapping[str, str]) -> Path:
        """Default path of the shared GPU lock file on this OS."""

    def keyboard_hook(self, decide: KeyDecider, actions: queue.SimpleQueue) -> InputHook: ...
    def mouse_hook(self, decide: MouseDecider, actions: queue.SimpleQueue) -> InputHook: ...

    def clipboard(self) -> ClipboardPort:
        """Snapshot/restore everything on the clipboard; set transient text."""

    def keys(self, paste_shortcut: str = "") -> KeysPort:
        """Synthetic paste (``paste_shortcut``, "" = the OS default), Enter, and releasing
        held modifiers. Windows always uses Ctrl+V."""

    def typer(self, inject_mode: str) -> TyperPort | None:
        """Types text as keystrokes (``inject_mode`` from the config), or ``None``: paste only."""

    def control_path(self) -> Path | None:
        """Local control socket (``--settings`` / ``--quit``), or ``None`` where the tray suffices."""

    def tray(self, **callbacks: Callable) -> TrayPort:
        """Tray icon; keyword arguments as ``adapters.tray.Tray``."""

    def overlay(self, hide_after: float) -> OverlayPort: ...
