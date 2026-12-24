"""Push-to-talk while voice-typing is paused because another tool holds the GPU lock."""

from __future__ import annotations

from voice_typing.core.keys import parse_combo
from voice_typing.core.ptt import Action, Decision, PushToTalk

RCTRL, LCTRL, LALT, LSHIFT = "right_ctrl", "left_ctrl", "left_alt", "left_shift"
ONE = "1"
NONE: frozenset[str] = frozenset()
TOGGLE_MODS = frozenset({LCTRL, LALT, LSHIFT})


def machine(armed: bool = True) -> PushToTalk:
    m = PushToTalk(ptt_key=RCTRL, toggle=parse_combo("ctrl+alt+shift+1"), mouse_button="x1")
    m.set_armed(armed)
    return m


def test_pausing_mid_recording_cancels() -> None:
    m = machine()
    assert m.on_key(RCTRL, True, frozenset({RCTRL})).action is Action.START
    assert m.set_paused(True) is Action.CANCEL
    assert not m.recording
    # the release afterwards is just a release
    assert m.on_key(RCTRL, False, NONE) == Decision()


def test_pausing_idle_returns_nothing() -> None:
    m = machine()
    assert m.set_paused(True) is None
    assert m.paused


def test_ptt_key_while_paused_shows_notice_and_passes_through() -> None:
    m = machine()
    m.set_paused(True)
    assert m.on_key(RCTRL, True, frozenset({RCTRL})) == Decision(Action.PAUSED)
    assert m.on_key(RCTRL, True, frozenset({RCTRL})) == Decision()  # auto-repeat: no spam
    assert m.on_key(RCTRL, False, NONE) == Decision()
    assert not m.recording


def test_ptt_key_while_paused_and_disarmed_is_untouched() -> None:
    m = machine(armed=False)
    m.set_paused(True)
    assert m.on_key(RCTRL, True, frozenset({RCTRL})) == Decision()


def test_mouse_button_while_paused_is_not_swallowed() -> None:
    m = machine()
    m.set_paused(True)
    assert m.on_mouse("x1", True) == Decision(Action.PAUSED)
    assert m.on_mouse("x1", False) == Decision()


def test_mouse_release_after_pause_mid_session_stays_swallowed() -> None:
    m = machine()
    assert m.on_mouse("x1", True) == Decision(Action.START, suppress=True)
    assert m.set_paused(True) is Action.CANCEL
    # its press was eaten, so the release must be too (no stray browser "back")
    assert m.on_mouse("x1", False) == Decision(suppress=True)


def test_arm_hotkey_while_paused_shows_notice_and_keeps_state() -> None:
    m = machine(armed=False)
    m.set_paused(True)
    assert m.on_key(ONE, True, TOGGLE_MODS) == Decision(Action.PAUSED, suppress=True)
    assert m.armed is False
    assert m.on_key(ONE, False, TOGGLE_MODS) == Decision(suppress=True)


def test_resume_restores_previous_armed_state() -> None:
    m = machine(armed=True)
    m.set_paused(True)
    assert m.set_paused(False) is None
    assert m.armed and not m.paused
    assert m.on_key(RCTRL, True, frozenset({RCTRL})).action is Action.START
