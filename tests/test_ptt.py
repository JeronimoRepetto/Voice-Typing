from __future__ import annotations

import pytest

from voice_typing.core.keys import KeyNameError, parse_combo, parse_key
from voice_typing.core.ptt import Action, PushToTalk

RCTRL, LCTRL, LSHIFT, LALT = "right_ctrl", "left_ctrl", "left_shift", "left_alt"
ESC, ONE, A, C = "esc", "1", "a", "c"
NONE: frozenset[str] = frozenset()


def machine(armed: bool = True) -> PushToTalk:
    m = PushToTalk(ptt_key=RCTRL, toggle=parse_combo("ctrl+alt+shift+1"))
    m.set_armed(armed)
    return m


def down(m: PushToTalk, key: str, mods: frozenset[str] = NONE):
    return m.on_key(key, True, mods)


def up(m: PushToTalk, key: str, mods: frozenset[str] = NONE):
    return m.on_key(key, False, mods)


# --- key parsing ---------------------------------------------------------


def test_parse_key_names() -> None:
    assert parse_key("right_ctrl") == RCTRL
    assert parse_key("F13") == "f13"
    assert parse_key(" Escape ") == "esc"
    assert parse_key("1") == ONE
    with pytest.raises(KeyNameError):
        parse_key("hyper")


def test_parse_combo() -> None:
    combo = parse_combo("Ctrl+Alt+Shift+1")
    assert combo.key == ONE
    assert combo.mods == frozenset({"ctrl", "alt", "shift"})
    with pytest.raises(KeyNameError):
        parse_combo("ctrl+alt")  # no main key


# --- push-to-talk --------------------------------------------------------


def test_hold_and_release_records_then_commits() -> None:
    m = machine()
    d = down(m, RCTRL)
    assert d.action is Action.START and not d.suppress
    assert m.recording
    u = up(m, RCTRL)
    assert u.action is Action.STOP and not u.suppress
    assert not m.recording


def test_auto_repeat_is_ignored() -> None:
    m = machine()
    down(m, RCTRL)
    for _ in range(5):
        d = down(m, RCTRL)
        assert d.action is None and not d.suppress
    assert up(m, RCTRL).action is Action.STOP


def test_disarmed_ptt_is_untouched() -> None:
    m = machine(armed=False)
    assert down(m, RCTRL).action is None
    assert up(m, RCTRL).action is None
    assert not m.recording


def test_ptt_with_other_modifier_held_does_not_start() -> None:
    m = machine()
    d = down(m, RCTRL, frozenset({LSHIFT}))
    assert d.action is None
    assert up(m, RCTRL).action is None


def test_ptt_own_vk_in_mods_still_counts_as_alone() -> None:
    m = machine()
    assert down(m, RCTRL, frozenset({RCTRL})).action is Action.START


def test_combo_while_holding_aborts_and_passes_through() -> None:
    m = machine()
    down(m, RCTRL)
    d = down(m, C, frozenset({RCTRL}))
    assert d.action is Action.ABORT and not d.suppress
    assert not m.recording
    assert up(m, C).action is None
    assert up(m, RCTRL).action is None  # no commit after abort


def test_escape_cancels_and_is_swallowed() -> None:
    m = machine()
    down(m, RCTRL)
    d = down(m, ESC, frozenset({RCTRL}))
    assert d.action is Action.CANCEL and d.suppress
    assert not m.recording
    assert up(m, ESC).suppress
    assert up(m, RCTRL).action is None


def test_escape_repeat_after_cancel_is_swallowed() -> None:
    m = machine()
    down(m, RCTRL)
    down(m, ESC)
    d = down(m, ESC)
    assert d.suppress and d.action is None


def test_escape_when_not_recording_passes() -> None:
    m = machine()
    d = down(m, ESC)
    assert d.action is None and not d.suppress


def test_new_session_after_abort_works() -> None:
    m = machine()
    down(m, RCTRL)
    down(m, A)
    up(m, A)
    up(m, RCTRL)
    assert down(m, RCTRL).action is Action.START


# --- toggle hotkey -------------------------------------------------------


def test_toggle_hotkey_flips_armed_and_is_swallowed() -> None:
    m = machine(armed=False)
    mods = frozenset({LCTRL, LALT, LSHIFT})
    d = down(m, ONE, mods)
    assert d.action is Action.TOGGLE and d.suppress
    assert m.armed
    assert up(m, ONE, mods).suppress
    assert down(m, ONE, mods).action is Action.TOGGLE
    assert not m.armed


def test_toggle_needs_all_modifiers() -> None:
    m = machine(armed=False)
    d = down(m, ONE, frozenset({LCTRL, LALT}))
    assert d.action is None and not d.suppress
    assert not m.armed


def test_toggle_key_repeat_does_not_flip_twice() -> None:
    m = machine(armed=False)
    mods = frozenset({LCTRL, LALT, LSHIFT})
    down(m, ONE, mods)
    d = down(m, ONE, mods)
    assert d.action is None and d.suppress
    assert m.armed


def test_disarm_while_recording_cancels() -> None:
    m = machine()
    down(m, RCTRL)
    assert m.set_armed(False) is Action.CANCEL
    assert not m.recording
    assert up(m, RCTRL).action is None


def test_set_armed_when_idle_returns_none() -> None:
    m = machine(armed=False)
    assert m.set_armed(True) is None
    assert m.armed


def test_toggle_while_recording_disarms_and_discards() -> None:
    m = machine()
    down(m, RCTRL)
    d = down(m, ONE, frozenset({RCTRL, LALT, LSHIFT}))
    assert d.action is Action.TOGGLE
    assert not m.armed and not m.recording
    assert up(m, RCTRL).action is None
