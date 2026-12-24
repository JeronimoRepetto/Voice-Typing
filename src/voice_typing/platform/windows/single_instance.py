"""Single instance via named mutexes (one per name in ``core.single_instance``).

Win32 is only touched inside ``acquire``, so the mutex names stay importable anywhere.
"""

from __future__ import annotations

import ctypes

from voice_typing.core.single_instance import INSTANCE_NAMES, may_start

ERROR_ALREADY_EXISTS = 183
MUTEX_NAMES = tuple(f"Local\\{name}-single-instance" for name in INSTANCE_NAMES)


class MutexLock:
    """Holds the mutex handles until ``release`` (or process exit)."""

    def __init__(self, kernel32, handles: list[int]) -> None:
        self._kernel32 = kernel32
        self._handles = handles

    def release(self) -> None:
        for handle in self._handles:
            self._kernel32.CloseHandle(handle)
        self._handles = []


def acquire() -> MutexLock | None:
    """Hold every name in ``MUTEX_NAMES`` (new and legacy) or none; ``None`` = already running."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
    handles: list[int] = []
    already: list[bool] = []
    for name in MUTEX_NAMES:
        handle = kernel32.CreateMutexW(None, False, name)
        already.append(ctypes.get_last_error() == ERROR_ALREADY_EXISTS)
        if handle:
            handles.append(handle)
    if may_start(already):
        return MutexLock(kernel32, handles)
    for handle in handles:
        kernel32.CloseHandle(handle)
    return None
