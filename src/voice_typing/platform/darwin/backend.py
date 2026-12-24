"""macOS ``Platform``.

- Hotkeys and side buttons: Quartz event taps that can swallow events, like Windows
  (Accessibility permission; checked at startup with the system prompt and exact steps).
- Text: NSPasteboard snapshot/restore + Cmd+V and Enter posted with CGEventPost.
- Single instance: flock in the per-user temp dir; liveness: signal 0 (shared with Linux).
- Main thread: Tk's event loop (overlay + Settings) is the only loop; the menu-bar icon is
  an ``NSStatusItem`` driven from it (see ``darwin.tray``). Control socket for
  ``--settings`` / ``--quit``.
- GPU: nothing to prepare (no CUDA; mlx-whisper uses Metal by itself).

PyObjC is imported on first use, so the module imports on every OS (tests run it anywhere).
"""

from __future__ import annotations

import logging
import os
import queue
from collections.abc import Callable, Mapping
from pathlib import Path

from voice_typing.core.gpu_lock import default_lock_path
from voice_typing.platform.darwin import permissions
from voice_typing.platform.pending import PlatformNotSupportedError
from voice_typing.platform.ports import (
    ClipboardPort,
    InputHook,
    InstanceLock,
    KeyDecider,
    KeysPort,
    MouseDecider,
    OverlayPort,
    TrayPort,
    TyperPort,
)

log = logging.getLogger(__name__)

_PYOBJC_FIX = "voice-typing needs PyObjC on macOS (pyobjc-framework-Quartz/-Cocoa): run `uv sync`."
_TK_FIX = (
    "voice-typing needs Tk for its overlay. Use a Python with Tk: uv's own Python "
    "(`uv python install 3.13`) or Homebrew's `brew install python-tk@3.13`."
)


def _default_probe() -> tuple[bool, bool | None]:
    try:
        return permissions.check()
    except ImportError:
        raise PlatformNotSupportedError(_PYOBJC_FIX) from None


class MacPlatform:
    name = "macos"

    def __init__(
        self,
        env: Mapping[str, str] | None = None,
        *,
        probe: Callable[[], tuple[bool, bool | None]] | None = None,
        request: Callable[[tuple[str, ...]], None] | None = None,
        macos_major: Callable[[], int] | None = None,
    ) -> None:
        self._env = os.environ if env is None else env
        self._probe = probe or _default_probe
        self._request = request or permissions.request
        self._macos_major = macos_major or permissions.macos_major
        self._report: permissions.PermissionReport | None = None
        self._overlay = None

    # --- checks -------------------------------------------------------------------------------
    def ensure_supported(self) -> None:
        try:
            import tkinter  # noqa: F401
        except ImportError:
            raise PlatformNotSupportedError(_TK_FIX) from None
        if self._report is None:  # main() and run_app() both call this: prompt once
            ax, listen = self._probe()
            self._report = permissions.assess(
                ax_trusted=ax, listen_ok=listen, macos_major=self._macos_major(),
                host=permissions.host_from_env(self._env),
            )
            if self._report.missing:
                self._request(self._report.missing)
            if self._report.ready and self._report.message:
                log.warning("%s", self._report.message)
        if not self._report.ready:
            raise PlatformNotSupportedError(self._report.message)

    # --- ports --------------------------------------------------------------------------------
    def prepare_gpu_runtime(self) -> list[Path]:
        return []

    def acquire_single_instance(self) -> InstanceLock | None:
        from voice_typing.platform.linux.single_instance import acquire, lock_dir

        return acquire(lock_dir(self._env))

    def control_path(self) -> Path | None:
        from voice_typing.platform.linux.single_instance import control_socket_path

        return control_socket_path(self._env)

    def pid_alive(self, pid: int) -> bool:
        from voice_typing.platform.linux.process import pid_alive

        return pid_alive(pid)

    def gpu_lock_path(self, env: Mapping[str, str]) -> Path:
        return default_lock_path(env, platform="darwin")

    def keyboard_hook(self, decide: KeyDecider, actions: queue.SimpleQueue) -> InputHook:
        from voice_typing.platform.darwin.quartz_input import QuartzHook

        return QuartzHook("keyboard", decide, actions)

    def mouse_hook(self, decide: MouseDecider, actions: queue.SimpleQueue) -> InputHook:
        from voice_typing.platform.darwin.quartz_input import QuartzHook

        return QuartzHook("mouse", decide, actions)

    def clipboard(self) -> ClipboardPort:
        from voice_typing.platform.darwin.injector import MacClipboard

        return MacClipboard()

    def keys(self, paste_shortcut: str = "") -> KeysPort:
        from voice_typing.platform.darwin.injector import MacKeys

        return MacKeys()  # always Cmd+V

    def typer(self, inject_mode: str) -> TyperPort | None:
        return None  # macOS always pastes

    def _call_on_main(self, fn: Callable[[], None]) -> None:
        if self._overlay is None:
            fn()
        else:
            self._overlay.post_call(lambda _root: fn())

    def tray(self, **callbacks: Callable) -> TrayPort:
        from voice_typing.platform.darwin.tray import MacTray

        return MacTray(self._call_on_main, **callbacks)

    def overlay(self, hide_after: float) -> OverlayPort:
        from voice_typing.adapters.overlay import Overlay
        from voice_typing.platform.darwin.overlay_style import show_overlay_window

        self._overlay = Overlay(hide_after, show_overlay_window)
        return self._overlay
