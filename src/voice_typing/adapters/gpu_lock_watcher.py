"""Polls the shared GPU lock file and reports changes (no GPU work, a stat plus a tiny read)."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from voice_typing.core.gpu_lock import lock_is_valid

log = logging.getLogger(__name__)

MAX_LOCK_BYTES = 64 * 1024


def read_lock_text(path: Path) -> str | None:
    try:
        if path.stat().st_size > MAX_LOCK_BYTES:
            return ""  # not a lock we understand: invalid
        return path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError):
        return ""  # mid-replace or unreadable: treated as invalid this round


def check_lock(path: Path, pid_alive: Callable[[int], bool]) -> bool:
    return lock_is_valid(read_lock_text(path), now=datetime.now(UTC), pid_alive=pid_alive)


class GpuLockWatcher:
    """Calls ``on_change(valid)`` once at start and whenever validity flips; ``on_tick`` every poll."""

    def __init__(
        self,
        path: Path,
        interval_s: float,
        on_change: Callable[[bool], None],
        on_tick: Callable[[], None] | None = None,
        *,
        pid_alive: Callable[[int], bool],
    ) -> None:
        self.path = path
        self._pid_alive = pid_alive
        self._interval = interval_s
        self._on_change = on_change
        self._on_tick = on_tick
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.valid: bool | None = None

    def poll(self) -> bool:
        try:
            valid = check_lock(self.path, self._pid_alive)
        except Exception:  # noqa: BLE001 - never let the watcher die
            log.exception("gpu lock check failed")
            valid = False
        if valid != self.valid:
            self.valid = valid
            log.info("gpu lock %s (%s)", "held by another tool" if valid else "free", self.path)
            self._on_change(valid)
        return valid

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="gpu-lock", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.wait(self._interval):
            self.poll()
            if self._on_tick is not None:
                self._on_tick()

    def stop(self) -> None:
        self._stop.set()
