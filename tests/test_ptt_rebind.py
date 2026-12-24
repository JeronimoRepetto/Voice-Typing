from __future__ import annotations

from voice_typing.core.keys import parse_combo
from voice_typing.core.ptt import Action, PushToTalk

NONE: frozenset[str] = frozenset()
TOGGLE = parse_combo("ctrl+alt+shift+1")


def armed(**kwargs) -> PushToTalk:
    m = PushToTalk(**kwargs)
    m.set_armed(True)
    return m


def test_no_push_to_talk_key_only_mouse_triggers() -> None:
    m = armed(ptt_key=None, toggle=TOGGLE, mouse_button="x1")
    assert m.on_key("right_ctrl", True, NONE).action is None
    assert m.on_mouse("x1", True).action is Action.START


def test_rebind_switches_keys_live() -> None:
    m = armed(ptt_key="right_ctrl", toggle=TOGGLE, mouse_button="x1")
    assert m.rebind("f13", parse_combo("ctrl+f9"), "none", None) is None
    assert m.on_key("right_ctrl", True, NONE).action is None
    m.on_key("right_ctrl", False, NONE)
    assert m.on_key("f13", True, NONE).action is Action.START
    assert m.on_key("f13", False, NONE).action is Action.STOP
    assert m.on_mouse("x1", True).action is None
    assert m.on_key("f9", True, frozenset({"left_ctrl"})).action is Action.TOGGLE
    assert m.armed is False


def test_rebind_keeps_armed_and_paused() -> None:
    m = armed(ptt_key="right_ctrl", toggle=TOGGLE)
    m.set_paused(True)
    m.rebind("f13", TOGGLE, "x1", parse_combo("ctrl+alt+shift+2"))
    assert m.armed and m.paused


def test_rebind_while_recording_cancels_the_dictation() -> None:
    m = armed(ptt_key="right_ctrl", toggle=TOGGLE)
    assert m.on_key("right_ctrl", True, NONE).action is Action.START
    assert m.rebind("f13", TOGGLE, "x1", None) is Action.CANCEL
    assert not m.recording
    assert m.on_key("f13", True, NONE).action is Action.START


def test_rebind_voice_toggle() -> None:
    m = armed(ptt_key="right_ctrl", toggle=TOGGLE, voice_toggle=None)
    m.rebind("right_ctrl", TOGGLE, "x1", parse_combo("ctrl+alt+shift+2"))
    mods = frozenset({"left_ctrl", "left_alt", "left_shift"})
    assert m.on_key("2", True, mods).action is Action.TOGGLE_VOICE
