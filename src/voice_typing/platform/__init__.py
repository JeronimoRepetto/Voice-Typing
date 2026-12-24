"""Platform ports and per-OS adapters.

``get()`` returns the ``Platform`` (see ``ports``) for the running OS. Only
``platform/windows`` may touch Win32 (``ctypes.WinDLL``); Linux-only (``fcntl``, python-xlib)
and macOS-only (PyObjC) modules are imported inside functions, so every module, and the
whole test suite, imports on any OS.
"""

from __future__ import annotations

import sys

from voice_typing.platform.pending import PendingPlatform, PlatformNotSupportedError
from voice_typing.platform.ports import Platform

__all__ = ["Platform", "PlatformNotSupportedError", "get", "select_backend"]

_BACKENDS = {"win32": "windows", "linux": "linux", "darwin": "macos"}


def select_backend(sys_platform: str) -> str | None:
    """``sys.platform`` -> backend name, or ``None`` when the OS is not supported."""
    return _BACKENDS.get(sys_platform)


def get(sys_platform: str = sys.platform) -> Platform:
    backend = select_backend(sys_platform)
    if backend == "windows":
        from voice_typing.platform.windows.backend import WindowsPlatform

        return WindowsPlatform()
    if backend == "linux":
        from voice_typing.platform.linux.backend import LinuxPlatform

        return LinuxPlatform()
    if backend == "macos":
        from voice_typing.platform.darwin.backend import MacPlatform

        return MacPlatform()
    return PendingPlatform(backend or "unsupported", sys_platform)
