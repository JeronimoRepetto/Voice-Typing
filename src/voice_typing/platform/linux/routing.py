"""Physical input event -> capture sink or push-to-talk decision. Shared by the evdev and the
X11 hooks; pure (no OS calls).

Linux hooks cannot swallow single events (``Decision.suppress`` and a capture's "swallow"
are not honoured): the key also reaches the focused app.
"""

from __future__ import annotations

import queue
from collections.abc import Iterable

from voice_typing.core.keys import MODIFIER_KEYS
from voice_typing.platform.linux.guard import InjectionGuard
from voice_typing.platform.ports import CaptureSink, KeyDecider, MouseDecider


class KeyRouter:
    def __init__(
        self, decide: KeyDecider, actions: queue.SimpleQueue, guard: InjectionGuard | None = None
    ) -> None:
        self._decide = decide
        self._actions = actions
        self._guard = guard
        self._held: set[str] = set()
        self.capture: CaptureSink | None = None  # swapped by ``set_capture`` (one reference)

    def seed(self, keys_down: Iterable[str]) -> None:
        """Keys already held when the device was opened."""
        self._held |= set(keys_down) & MODIFIER_KEYS

    def on_key(self, key: str, is_down: bool) -> None:
        mods = frozenset(self._held)  # as on Windows: the state before this event
        if key in MODIFIER_KEYS:
            if is_down:
                self._held.add(key)
            else:
                self._held.discard(key)
        if self._guard is not None and self._guard.active():
            return
        sink = self.capture
        if sink is not None and sink.on_key(key, is_down, mods) is not None:
            return
        decision = self._decide(key, is_down, mods)
        if decision.action is not None:
            self._actions.put(decision.action)


class MouseRouter:
    def __init__(
        self, decide: MouseDecider, actions: queue.SimpleQueue, guard: InjectionGuard | None = None
    ) -> None:
        self._decide = decide
        self._actions = actions
        self._guard = guard
        self.capture: CaptureSink | None = None

    def on_button(self, button: str, is_down: bool) -> None:
        if self._guard is not None and self._guard.active():
            return
        sink = self.capture
        if sink is not None and sink.on_mouse(button, is_down) is not None:
            return
        decision = self._decide(button, is_down)
        if decision.action is not None:
            self._actions.put(decision.action)
