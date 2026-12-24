"""Marks the moments the app injects keys itself, so the hooks can ignore those events.

XTest (xdotool) and uinput (ydotool) events are indistinguishable from physical ones for the
X11 RECORD hook; a short grace period covers events delivered after the tool exited.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable


class InjectionGuard:
    def __init__(self, clock: Callable[[], float] = time.monotonic, grace_s: float = 0.15) -> None:
        self._clock = clock
        self._grace = grace_s
        self._lock = threading.Lock()
        self._depth = 0
        self._until = float("-inf")

    def __enter__(self) -> InjectionGuard:
        with self._lock:
            self._depth += 1
        return self

    def __exit__(self, *_exc) -> None:
        with self._lock:
            self._depth -= 1
            self._until = self._clock() + self._grace

    def active(self) -> bool:
        with self._lock:
            return self._depth > 0 or self._clock() < self._until
