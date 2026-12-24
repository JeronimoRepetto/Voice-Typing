from __future__ import annotations

import logging
from pathlib import Path

import pytest

from voice_typing.core.config import ConfigError, load_config
from voice_typing.core.keys import parse_combo
from voice_typing.core.mouse import MouseEvent, normalize_button
from voice_typing.core.ptt import Action, PushToTalk
from voice_typing.platform.windows.mouse_events import (
    LLMHF_INJECTED,
    WM_XBUTTONDOWN,
    WM_XBUTTONUP,
    parse_mouse_event,
)

RCTRL, LCTRL, LALT, LSHIFT = "right_ctrl", "left_ctrl", "left_alt", "left_shift"
ESC, A, ONE = "esc", "a", "1"
NONE: frozenset[str] = frozenset()


def xdata(button: int) -> int:
    return button << 16  # HIWORD(mouseData)


def machine(armed: bool = True, mouse: str | None = "x1") -> PushToTalk:
    m = PushToTalk(ptt_key=RCTRL, toggle=parse_combo("ctrl+alt+shift+1"), mouse_button=mouse)
    m.set_armed(armed)
    return m


# --- event mapping -------------------------------------------------------


def test_parse_xbutton_events() -> None:
    assert parse_mouse_event(WM_XBUTTONDOWN, xdata(1), 0) == MouseEvent("x1", True)
    assert parse_mouse_event(WM_XBUTTONUP, xdata(1), 0) == MouseEvent("x1", False)
    assert parse_mouse_event(WM_XBUTTONDOWN, xdata(2), 0) == MouseEvent("x2", True)
    assert parse_mouse_event(WM_XBUTTONUP, xdata(2), 0) == MouseEvent("x2", False)


def test_parse_ignores_low_word_of_mouse_data() -> None:
    assert parse_mouse_event(WM_XBUTTONDOWN, xdata(2) | 0x1234, 0) == MouseEvent("x2", True)


def test_parse_ignores_other_messages_buttons_and_injected() -> None:
    assert parse_mouse_event(0x0200, 0, 0) is None  # WM_MOUSEMOVE
    assert parse_mouse_event(0x0201, 0, 0) is None  # WM_LBUTTONDOWN
    assert parse_mouse_event(WM_XBUTTONDOWN, xdata(3), 0) is None  # unknown X button
    assert parse_mouse_event(WM_XBUTTONDOWN, xdata(1), LLMHF_INJECTED) is None


def test_normalize_button() -> None:
    assert normalize_button("x1") == "x1"
    assert normalize_button(" X2 ") == "x2"
    assert normalize_button("none") == "none"


def test_normalize_unknown_warns_and_disables(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING):
        assert normalize_button("middle") == "none"
    assert "middle" in caplog.text


# --- config --------------------------------------------------------------


def test_config_default_is_x1(tmp_path: Path) -> None:
    assert load_config(tmp_path / "nope.toml").ptt_mouse_button == "x1"


def test_config_parses_and_normalizes(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('ptt_mouse_button = "X2"\n', encoding="utf-8")
    assert load_config(path).ptt_mouse_button == "x2"


def test_config_unknown_button_becomes_none(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    path = tmp_path / "config.toml"
    path.write_text('ptt_mouse_button = "left"\n', encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        assert load_config(path).ptt_mouse_button == "none"
    assert "left" in caplog.text


def test_config_wrong_type_raises(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text("ptt_mouse_button = 4\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)


# --- mouse push-to-talk --------------------------------------------------


def test_mouse_hold_and_release_records_then_commits_and_is_swallowed() -> None:
    m = machine()
    d = m.on_mouse("x1", True)
    assert d.action is Action.START and d.suppress
    assert m.recording
    u = m.on_mouse("x1", False)
    assert u.action is Action.STOP and u.suppress
    assert not m.recording


def test_mouse_other_button_is_untouched() -> None:
    m = machine()
    d = m.on_mouse("x2", True)
    assert d.action is None and not d.suppress
    assert not m.on_mouse("x2", False).suppress


def test_mouse_disabled_is_untouched() -> None:
    m = machine(mouse=None)
    assert m.on_mouse("x1", True).action is None
    assert not m.on_mouse("x1", True).suppress


def test_mouse_disarmed_passes_through() -> None:
    m = machine(armed=False)
    d = m.on_mouse("x1", True)
    assert d.action is None and not d.suppress
    u = m.on_mouse("x1", False)
    assert u.action is None and not u.suppress


def test_mouse_up_is_swallowed_when_its_down_was_even_if_disarmed_meanwhile() -> None:
    m = machine()
    m.on_mouse("x1", True)
    assert m.set_armed(False) is Action.CANCEL
    u = m.on_mouse("x1", False)
    assert u.action is None and u.suppress


def test_mouse_up_passes_when_its_down_passed_even_if_armed_meanwhile() -> None:
    m = machine(armed=False)
    m.on_mouse("x1", True)
    m.set_armed(True)
    u = m.on_mouse("x1", False)
    assert u.action is None and not u.suppress


def test_mouse_recording_ignores_plain_keys_instead_of_aborting() -> None:
    m = machine()
    m.on_mouse("x1", True)
    d = m.on_key(A, True, NONE)
    assert d.action is None and not d.suppress
    assert m.recording
    assert m.on_key(A, False, NONE).action is None
    assert m.on_mouse("x1", False).action is Action.STOP


def test_mouse_recording_ignores_ptt_key_press_and_release() -> None:
    m = machine()
    m.on_mouse("x1", True)
    assert m.on_key(RCTRL, True, frozenset({RCTRL})).action is None
    assert m.recording
    assert m.on_key(RCTRL, False, NONE).action is None  # releasing the other trigger
    assert m.recording
    assert m.on_mouse("x1", False).action is Action.STOP


def test_key_recording_ignores_mouse_button_but_swallows_it() -> None:
    m = machine()
    assert m.on_key(RCTRL, True, NONE).action is Action.START
    d = m.on_mouse("x1", True)
    assert d.action is None and d.suppress
    assert m.recording
    u = m.on_mouse("x1", False)
    assert u.action is None and u.suppress
    assert m.recording  # releasing the other trigger does not stop it
    assert m.on_key(RCTRL, False, NONE).action is Action.STOP


def test_escape_cancels_mouse_recording_and_mouse_release_is_silent() -> None:
    m = machine()
    m.on_mouse("x1", True)
    d = m.on_key(ESC, True, NONE)
    assert d.action is Action.CANCEL and d.suppress
    assert not m.recording
    assert m.on_key(ESC, False, NONE).suppress
    u = m.on_mouse("x1", False)
    assert u.action is None and u.suppress
    assert m.on_mouse("x1", True).action is Action.START  # next press starts a new session


def test_after_cancel_other_trigger_cannot_restart_while_first_is_held() -> None:
    m = machine()
    m.on_mouse("x1", True)
    m.on_key(ESC, True, NONE)
    assert m.on_key(RCTRL, True, NONE).action is None  # mouse still down
    assert not m.recording
    m.on_key(RCTRL, False, NONE)
    assert m.on_mouse("x1", False).action is None  # discarded session ends silently


def test_toggle_while_mouse_recording_disarms_and_discards() -> None:
    m = machine()
    m.on_mouse("x1", True)
    d = m.on_key(ONE, True, frozenset({LCTRL, LALT, LSHIFT}))
    assert d.action is Action.TOGGLE
    assert not m.armed and not m.recording
    assert m.on_mouse("x1", False).action is None


def test_mouse_start_after_key_abort_session_ends() -> None:
    m = machine()
    m.on_key(RCTRL, True, NONE)
    m.on_key(A, True, frozenset({RCTRL}))  # abort
    assert m.on_mouse("x1", True).action is None  # key session still holds the slot
    m.on_mouse("x1", False)
    m.on_key(RCTRL, False, NONE)
    assert m.on_mouse("x1", True).action is Action.START
