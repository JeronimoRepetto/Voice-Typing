"""Windows ``Platform``: the original Win32 adapters, unchanged in behavior.

Win32 modules are imported on first use, so selecting the platform stays cheap.
"""

from __future__ import annotations

import queue
from collections.abc import Callable, Mapping
from pathlib import Path

from voice_typing.core.gpu_lock import default_lock_path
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


class WindowsPlatform:
    name = "windows"

    def ensure_supported(self) -> None:
        return None

    def prepare_gpu_runtime(self) -> list[Path]:
        from voice_typing.platform.windows.cuda_dlls import register_nvidia_dll_dirs

        return register_nvidia_dll_dirs()

    def acquire_single_instance(self) -> InstanceLock | None:
        from voice_typing.platform.windows.single_instance import acquire

        return acquire()

    def pid_alive(self, pid: int) -> bool:
        from voice_typing.platform.windows.process import pid_alive

        return pid_alive(pid)

    def gpu_lock_path(self, env: Mapping[str, str]) -> Path:
        return default_lock_path(env, platform="win32")

    def keyboard_hook(self, decide: KeyDecider, actions: queue.SimpleQueue) -> InputHook:
        from voice_typing.platform.windows.hotkey_hook import KeyboardHook

        return KeyboardHook(decide, actions)

    def mouse_hook(self, decide: MouseDecider, actions: queue.SimpleQueue) -> InputHook:
        from voice_typing.platform.windows.mouse_hook import MouseHook

        return MouseHook(decide, actions)

    def clipboard(self) -> ClipboardPort:
        from voice_typing.platform.windows.injector import Win32Clipboard

        return Win32Clipboard()

    def keys(self, paste_shortcut: str = "") -> KeysPort:
        from voice_typing.platform.windows.injector import Win32Keys

        return Win32Keys()  # always Ctrl+V (paste_shortcut is Linux-only for now)

    def typer(self, inject_mode: str) -> TyperPort | None:
        return None  # Windows always pastes

    def control_path(self) -> Path | None:
        return None  # the tray menu is always there

    def tray(self, **callbacks: Callable) -> TrayPort:
        from voice_typing.adapters.tray import Tray

        return Tray(**callbacks)

    def overlay(self, hide_after: float) -> OverlayPort:
        from voice_typing.adapters.overlay import Overlay
        from voice_typing.platform.windows.overlay_style import show_overlay_window

        return Overlay(hide_after, show_overlay_window)
