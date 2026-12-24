"""Model warm-up bookkeeping for the just-in-time loaded correction LLM. Pure, thread-safe.

LM Studio loads the model on the first request and unloads it after ``ttl_s`` idle seconds.
Pressing push-to-talk starts a warm-up request so the load overlaps with speaking; this
tracker debounces those warm-ups and tells the correction request whether the model is
probably loaded (short timeout) or may still need a load (long timeout).
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

TTL_SAFETY_MARGIN_S = 5.0  # treat the model as cold slightly before LM Studio unloads it


def correction_timeout(*, warm: bool, timeout_s: float, load_timeout_s: float) -> float:
    """Timeout for a correction request: tolerate a cold load unless the model is warm."""
    return timeout_s if warm else max(timeout_s, load_timeout_s)


class WarmupTracker:
    def __init__(
        self,
        *,
        ttl_s: float,
        debounce_s: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl = ttl_s
        self._debounce = debounce_s
        self._clock = clock
        self._last_ok: float | None = None
        self._in_flight = False
        self._cond = threading.Condition()

    @property
    def in_flight(self) -> bool:
        with self._cond:
            return self._in_flight

    def try_begin(self) -> bool:
        """Claim a warm-up slot; ``False`` if one is running or the model answered recently."""
        with self._cond:
            if self._in_flight or self._recent(self._debounce):
                return False
            self._in_flight = True
            return True

    def finish(self, *, ok: bool) -> None:
        with self._cond:
            self._in_flight = False
            if ok:
                self._last_ok = self._clock()
            self._cond.notify_all()

    def note_success(self) -> None:
        """A correction request succeeded: the model is loaded and its TTL was reset."""
        with self._cond:
            self._last_ok = self._clock()

    def is_warm(self) -> bool:
        with self._cond:
            return self._recent(self._ttl - TTL_SAFETY_MARGIN_S)

    def wait_idle(self, timeout: float) -> bool:
        """Block until no warm-up is in flight; ``False`` on timeout."""
        with self._cond:
            return self._cond.wait_for(lambda: not self._in_flight, timeout)

    def _recent(self, window: float) -> bool:
        return self._last_ok is not None and self._clock() - self._last_ok < window
