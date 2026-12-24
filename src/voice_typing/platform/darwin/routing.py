"""Physical input event -> capture sink or push-to-talk decision, for the Quartz event tap.

Unlike Linux, a macOS active event tap can swallow an event (the tap callback returns
``None``), so ``Decision.suppress`` and a capture's "swallow" verdict are honoured as on
Windows. Pure (no OS calls).
"""

from __future__ import annotations

import queue

from voice_typing.platform.ports import CaptureSink, KeyDecider, MouseDecider

# kCGEventSourceUserData stamped on every event the app posts ("voic"): the tap lets these
# through unreported, like LLKHF_INJECTED on Windows.
OWN_EVENT_MARK = 0x766F6963


def is_own_event(user_data: int) -> bool:
    return user_data == OWN_EVENT_MARK


class TapRouter:
    def __init__(
        self,
        decide: KeyDecider | MouseDecider,
        actions: queue.SimpleQueue,
    ) -> None:
        self._decide = decide
        self._actions = actions
        self.capture: CaptureSink | None = None  # swapped by ``set_capture`` (one reference)

    def _apply(self, decision) -> bool:
        if decision.action is not None:
            self._actions.put(decision.action)
        return bool(decision.suppress)

    def on_key(self, key: str, is_down: bool, mods: frozenset[str]) -> bool:
        """Returns ``True`` when the event must be swallowed."""
        sink = self.capture
        verdict = None if sink is None else sink.on_key(key, is_down, mods)
        if verdict is not None:
            return verdict
        return self._apply(self._decide(key, is_down, mods))

    def on_button(self, button: str, is_down: bool) -> bool:
        sink = self.capture
        verdict = None if sink is None else sink.on_mouse(button, is_down)
        if verdict is not None:
            return verdict
        return self._apply(self._decide(button, is_down))
