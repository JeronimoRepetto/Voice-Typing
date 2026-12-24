"""Single instance via ``flock`` on one lock file per name in ``core.single_instance``.

The kernel drops the locks when the process exits (even on a crash). ``fcntl`` is only
imported inside ``acquire``, so the names stay importable on every OS.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Mapping
from pathlib import Path

from voice_typing.core.single_instance import INSTANCE_NAMES, may_start

LOCK_NAMES = tuple(f"{name}.lock" for name in INSTANCE_NAMES)
SOCKET_NAME = "voice-typing.sock"


def lock_dir(env: Mapping[str, str], *, uid: int | None = None, tmp: str | None = None) -> Path:
    """``$XDG_RUNTIME_DIR`` (per-user, tmpfs), else a per-user folder in the temp dir."""
    runtime = env.get("XDG_RUNTIME_DIR")
    if runtime:
        return Path(runtime)
    uid = os.getuid() if uid is None else uid
    return Path(tmp or tempfile.gettempdir()) / f"voice-typing-{uid}"


def control_socket_path(env: Mapping[str, str], *, uid: int | None = None, tmp: str | None = None) -> Path:
    return lock_dir(env, uid=uid, tmp=tmp) / SOCKET_NAME


class FlockLock:
    def __init__(self, fds: list[int]) -> None:
        self._fds = fds

    def release(self) -> None:
        for fd in self._fds:
            os.close(fd)  # closing the descriptor drops its flock
        self._fds = []


def acquire(directory: Path) -> FlockLock | None:
    """Lock every name in ``LOCK_NAMES`` (new and legacy) or none; ``None`` = already running."""
    import fcntl

    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    fds: list[int] = []
    already: list[bool] = []
    for name in LOCK_NAMES:
        fd = os.open(directory / name, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
        fds.append(fd)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            already.append(False)
        except BlockingIOError:
            already.append(True)
    if may_start(already):
        for fd in fds:
            os.ftruncate(fd, 0)
            os.write(fd, f"{os.getpid()}\n".encode())
        return FlockLock(fds)
    for fd in fds:
        os.close(fd)
    return None
