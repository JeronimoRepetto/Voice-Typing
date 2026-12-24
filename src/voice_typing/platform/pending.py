"""Placeholder adapters for operating systems without adapters (anything but Windows,
Linux and macOS): the package imports and the pure core runs, but starting the app stops
with a friendly message. ``PlatformNotSupportedError`` is shared by every platform.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from voice_typing.core.gpu_lock import default_lock_path

class PlatformNotSupportedError(RuntimeError):
    """The app cannot run on this OS (yet). The message is user-facing."""


class PendingPlatform:
    def __init__(self, name: str, sys_platform: str) -> None:
        self.name = name
        self._sys_platform = sys_platform

    def _message(self) -> str:
        return (
            f"voice-typing does not support this operating system ({self._sys_platform}). "
            "Supported: Windows, Linux and macOS."
        )

    def _fail(self, *_args, **_kwargs):
        raise PlatformNotSupportedError(self._message())

    ensure_supported = _fail
    acquire_single_instance = _fail
    pid_alive = _fail
    keyboard_hook = _fail
    mouse_hook = _fail
    clipboard = _fail
    keys = _fail
    tray = _fail
    overlay = _fail
    typer = _fail

    def control_path(self) -> Path | None:
        return None

    def prepare_gpu_runtime(self) -> list[Path]:
        return []  # nothing to prepare: CUDA libraries are found by the system loader

    def gpu_lock_path(self, env: Mapping[str, str]) -> Path:
        return default_lock_path(env, platform=self._sys_platform)
