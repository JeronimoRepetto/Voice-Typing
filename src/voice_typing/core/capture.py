"""Binding capture: the next key, combination or mouse side button, for the Settings window.

Pure state machine fed by the platform input hooks (``InputHook.set_capture``) on their own
threads. Every handler returns:

``True``  swallow the event (it never reaches other apps nor the push-to-talk machine),
``False`` let it reach other apps but keep it from the push-to-talk machine,
``None``  not ours: normal handling (the push-to-talk state machine decides).

While capturing, normal push-to-talk and hotkey handling is suspended: key presses are
swallowed and side-button presses only reach other apps. Esc (with or without modifiers)
cancels. Releases and auto-repeats of swallowed keys stay swallowed after the capture ended,
so no stray key-up leaks out; a release whose press happened before the capture goes to
normal handling, so a push-to-talk session can never get stuck.
"""

from __future__ import annotations

import enum
import threading
from collections.abc import Callable
from dataclasses import dataclass, field

from voice_typing.core.keys import ESC, MODIFIER_KEYS, generic_mods


class CaptureMode(enum.Enum):
    KEY = "key"  # push-to-talk: the first key pressed (a modifier counts as the key itself)
    COMBO = "combo"  # toggle hotkeys: modifiers + the first non-modifier key
    MOUSE = "mouse"  # mouse trigger: the first side button pressed


_MODES = {
    "ptt_key": CaptureMode.KEY,
    "ptt_mouse_button": CaptureMode.MOUSE,
    "toggle_hotkey": CaptureMode.COMBO,
    "voice_toggle_hotkey": CaptureMode.COMBO,
}


def mode_for(binding_id: str) -> CaptureMode:
    return _MODES[binding_id]


@dataclass(frozen=True)
class CaptureResult:
    cancelled: bool
    value: str = ""  # key name or mouse button
    mods: frozenset[str] = field(default_factory=frozenset)  # generic modifier names held
    reason: str = ""  # why it was cancelled: "esc", "timeout", "closed", ...


class BindingCapture:
    def __init__(self, mode: CaptureMode, on_result: Callable[[CaptureResult], None]) -> None:
        self.mode = mode
        self._on_result = on_result
        self._lock = threading.Lock()  # fed by the keyboard and the mouse hook threads
        self.active = True
        self._held_mods: set[str] = set()  # modifier keys whose (swallowed) down we saw
        self._swallowed_keys: set[str] = set()
        self._swallowed_buttons: set[str] = set()
        self._passed_buttons: set[str] = set()

    def _finish(self, result: CaptureResult) -> CaptureResult | None:
        if not self.active:
            return None
        self.active = False
        return result

    def _report(self, result: CaptureResult | None) -> None:
        if result is not None:
            self._on_result(result)

    def cancel(self, reason: str) -> bool:
        """Stop capturing (timeout, window closed, ...). ``True`` if it was still capturing."""
        with self._lock:
            result = self._finish(CaptureResult(cancelled=True, reason=reason))
        self._report(result)
        return result is not None

    def on_key(self, key: str, is_down: bool, mods_down: frozenset[str]) -> bool | None:
        result = None
        with self._lock:
            verdict = self._key(key, is_down, mods_down)
            if isinstance(verdict, CaptureResult):
                result, verdict = self._finish(verdict), True
        self._report(result)
        return verdict

    def _key(self, key: str, is_down: bool, mods_down: frozenset[str]) -> bool | None | CaptureResult:
        if key in self._swallowed_keys:
            if not is_down:
                self._swallowed_keys.discard(key)
                self._held_mods.discard(key)
            return True
        if not is_down or not self.active:
            return None
        self._swallowed_keys.add(key)
        if key == ESC:
            return CaptureResult(cancelled=True, reason="esc")
        mods = generic_mods(frozenset((mods_down | self._held_mods) - {key}))
        if self.mode is CaptureMode.KEY:
            return CaptureResult(cancelled=False, value=key, mods=mods)
        if self.mode is CaptureMode.COMBO:
            if key in MODIFIER_KEYS:
                self._held_mods.add(key)
                return True
            return CaptureResult(cancelled=False, value=key, mods=mods)
        return True  # mouse mode: keys are suspended, only Esc matters

    def on_mouse(self, button: str, is_down: bool) -> bool | None:
        result = None
        with self._lock:
            verdict = self._mouse(button, is_down)
            if isinstance(verdict, CaptureResult):
                result, verdict = self._finish(verdict), True
        self._report(result)
        return verdict

    def _mouse(self, button: str, is_down: bool) -> bool | None | CaptureResult:
        if button in self._swallowed_buttons:
            if not is_down:
                self._swallowed_buttons.discard(button)
            return True
        if button in self._passed_buttons:
            if not is_down:
                self._passed_buttons.discard(button)
            return False
        if not is_down or not self.active:
            return None
        if self.mode is CaptureMode.MOUSE:
            self._swallowed_buttons.add(button)
            return CaptureResult(cancelled=False, value=button)
        self._passed_buttons.add(button)
        return False
