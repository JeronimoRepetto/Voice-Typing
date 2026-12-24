"""Push-to-talk + toggle hotkey state machine, fed with raw key events.

Pure and synchronous: the low-level hook calls ``on_key`` and must return within
milliseconds, so this only flips flags and reports what the app should do.
The push-to-talk key itself is never suppressed, so normal combos keep working.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass

from voice_typing.core.keys import ESC, Combo, generic_mods


class Action(enum.Enum):
    TOGGLE = "toggle"  # armed state flipped (read .armed)
    START = "start"  # begin recording
    STOP = "stop"  # PTT released: transcribe and paste
    CANCEL = "cancel"  # Esc while holding (or disarmed mid-recording): discard
    ABORT = "abort"  # another key pressed while holding: discard silently
    TOGGLE_VOICE = "toggle_voice"  # "Only my voice" hotkey pressed (the app flips the preference)
    PAUSED = "paused"  # a trigger was used while paused (GPU lock held elsewhere): show a notice


@dataclass(frozen=True)
class Decision:
    action: Action | None = None
    suppress: bool = False


_PASS = Decision()


class _Hold(enum.Enum):
    IDLE = enum.auto()
    RECORDING = enum.auto()
    DISCARDED = enum.auto()  # PTT still physically down, session already ended


class _Source(enum.Enum):
    KEY = enum.auto()
    MOUSE = enum.auto()


class PushToTalk:
    """Two triggers feed one session: the PTT key and an optional mouse side button.

    The trigger that started a session owns it: only its release ends the session, and
    the other trigger is ignored meanwhile. Esc cancels either way; the "another key
    aborts" rule only applies to key-started sessions (it guards Ctrl+C-style combos).
    """

    def __init__(
        self,
        ptt_key: str | None,
        toggle: Combo,
        mouse_button: str | None = None,
        voice_toggle: Combo | None = None,
    ) -> None:
        self._bind(ptt_key, toggle, mouse_button, voice_toggle)
        self._source: _Source | None = None  # trigger that owns the current session
        self._mouse_swallowed = False  # the physical press in progress was eaten
        self.armed = False
        self.paused = False  # another tool holds the GPU lock: triggers only show a notice
        self._hold = _Hold.IDLE
        self._ptt_down = False
        self._swallow: set[str] = set()  # keys whose down we ate: eat repeats + up

    def _bind(
        self, ptt_key: str | None, toggle: Combo, mouse_button: str | None, voice_toggle: Combo | None
    ) -> None:
        self._ptt = None if ptt_key in (None, "none") else ptt_key  # None: mouse trigger only
        self._toggle = toggle
        self._voice_toggle = voice_toggle
        self._mouse = None if mouse_button in (None, "none") else mouse_button

    def rebind(
        self, ptt_key: str | None, toggle: Combo, mouse_button: str | None, voice_toggle: Combo | None
    ) -> Action | None:
        """Switch the bindings live (Settings window). ``armed`` and ``paused`` are kept; a
        dictation in progress is discarded (``CANCEL``): its trigger may no longer exist."""
        action = None
        if self._hold is _Hold.RECORDING:
            action = Action.CANCEL
        self._hold = _Hold.IDLE
        self._source = None
        self._ptt_down = False
        self._mouse_swallowed = False
        self._bind(ptt_key, toggle, mouse_button, voice_toggle)
        return action

    @property
    def recording(self) -> bool:
        return self._hold is _Hold.RECORDING

    def set_armed(self, armed: bool) -> Action | None:
        self.armed = armed
        if not armed and self._hold is _Hold.RECORDING:
            self._hold = _Hold.DISCARDED
            return Action.CANCEL
        return None

    def set_paused(self, paused: bool) -> Action | None:
        """Pausing mid-recording discards it. ``armed`` is kept, so resuming restores it."""
        self.paused = paused
        if paused and self._hold is _Hold.RECORDING:
            self._hold = _Hold.DISCARDED
            return Action.CANCEL
        return None

    def on_key(self, key: str, is_down: bool, mods_down: frozenset[str]) -> Decision:
        """``key``: key name (``core.keys``); ``mods_down``: modifier keys physically held."""
        if key in self._swallow:
            if not is_down:
                self._swallow.discard(key)
            return Decision(suppress=True)
        if is_down:
            return self._on_down(key, mods_down)
        return self._on_up(key)

    def _on_down(self, key: str, mods_down: frozenset[str]) -> Decision:
        if key == self._toggle.key and self._toggle.mods <= generic_mods(mods_down):
            self._swallow.add(key)
            if self.paused:
                return Decision(Action.PAUSED, suppress=True)
            # Disarming mid-recording discards it; the app drops any live capture on TOGGLE.
            self.set_armed(not self.armed)
            return Decision(Action.TOGGLE, suppress=True)

        vt = self._voice_toggle
        if vt is not None and key == vt.key and vt.mods <= generic_mods(mods_down):
            self._swallow.add(key)  # eats auto-repeat and the release: one flip per press
            if self._hold is _Hold.RECORDING:
                return Decision(suppress=True)  # swallowed, ignored: never disturbs a dictation
            return Decision(Action.TOGGLE_VOICE, suppress=True)  # also while disarmed or paused

        if key == self._ptt:
            if self._ptt_down:  # auto-repeat
                return _PASS
            self._ptt_down = True
            others = generic_mods(mods_down - {self._ptt})
            if self.paused:
                ready = self.armed and not others and self._hold is _Hold.IDLE
                return Decision(Action.PAUSED) if ready else _PASS
            if self.armed and not others and self._hold is _Hold.IDLE:
                self._hold = _Hold.RECORDING
                self._source = _Source.KEY
                return Decision(Action.START)
            return _PASS

        if self._hold is _Hold.RECORDING:
            if key == ESC:
                self._hold = _Hold.DISCARDED
                self._swallow.add(key)
                return Decision(Action.CANCEL, suppress=True)
            if self._source is _Source.MOUSE:
                return _PASS  # typing while holding the mouse button is not a combo
            self._hold = _Hold.DISCARDED
            return Decision(Action.ABORT)
        return _PASS

    def _on_up(self, key: str) -> Decision:
        if key != self._ptt:
            return _PASS
        self._ptt_down = False
        if self._source is _Source.MOUSE:
            return _PASS  # the mouse session ends with the mouse button
        return self._end_session()

    def _end_session(self, suppress: bool = False) -> Decision:
        was, self._hold = self._hold, _Hold.IDLE
        self._source = None
        if was is _Hold.RECORDING:
            return Decision(Action.STOP, suppress=suppress)
        return Decision(suppress=suppress)

    def on_mouse(self, button: str, is_down: bool) -> Decision:
        """Side-button event (``"x1"``/``"x2"``). While armed the configured button is
        swallowed (no browser back/forward); a release is swallowed iff its press was."""
        if self._mouse is None or button != self._mouse:
            return _PASS
        if is_down:
            if self.paused:  # never swallowed while paused: back/forward keep working
                self._mouse_swallowed = False
                ready = self.armed and self._hold is _Hold.IDLE
                return Decision(Action.PAUSED) if ready else _PASS
            self._mouse_swallowed = self.armed
            if not self.armed:
                return _PASS
            if self._hold is _Hold.IDLE:
                self._hold = _Hold.RECORDING
                self._source = _Source.MOUSE
                return Decision(Action.START, suppress=True)
            return Decision(suppress=True)
        swallowed, self._mouse_swallowed = self._mouse_swallowed, False
        if self._source is _Source.MOUSE:
            return self._end_session(suppress=swallowed)
        return Decision(suppress=swallowed)
