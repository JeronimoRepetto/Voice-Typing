from __future__ import annotations

from voice_typing.core.capture import BindingCapture, CaptureMode, CaptureResult, mode_for

NONE: frozenset[str] = frozenset()


def capture(mode: CaptureMode) -> tuple[BindingCapture, list[CaptureResult]]:
    results: list[CaptureResult] = []
    return BindingCapture(mode, results.append), results


def test_mode_for_binding() -> None:
    assert mode_for("ptt_key") is CaptureMode.KEY
    assert mode_for("toggle_hotkey") is CaptureMode.COMBO
    assert mode_for("voice_toggle_hotkey") is CaptureMode.COMBO
    assert mode_for("ptt_mouse_button") is CaptureMode.MOUSE


# --- key mode (push-to-talk) ----------------------------------------------------------------


def test_key_mode_reports_first_key_and_swallows_it() -> None:
    cap, results = capture(CaptureMode.KEY)
    assert cap.on_key("f13", True, NONE) is True
    assert results == [CaptureResult(cancelled=False, value="f13", mods=NONE)]
    assert not cap.active


def test_key_mode_accepts_a_modifier_as_the_key() -> None:
    cap, results = capture(CaptureMode.KEY)
    # Windows may already report the key itself as held: it is not a modifier "of" itself.
    cap.on_key("right_ctrl", True, frozenset({"right_ctrl"}))
    assert results == [CaptureResult(cancelled=False, value="right_ctrl", mods=NONE)]


def test_key_mode_reports_modifiers_held_with_the_key() -> None:
    cap, results = capture(CaptureMode.KEY)
    cap.on_key("f13", True, frozenset({"left_alt"}))
    assert results[0].mods == frozenset({"alt"})


def test_release_and_repeats_of_the_captured_key_are_swallowed_after_capture() -> None:
    cap, _ = capture(CaptureMode.KEY)
    cap.on_key("f13", True, NONE)
    assert cap.on_key("f13", True, NONE) is True  # auto-repeat
    assert cap.on_key("f13", False, NONE) is True  # release
    assert cap.on_key("f13", True, NONE) is None  # a later press is normal again


def test_after_capture_other_keys_go_to_normal_handling() -> None:
    cap, _ = capture(CaptureMode.KEY)
    cap.on_key("f13", True, NONE)
    assert cap.on_key("a", True, NONE) is None
    assert cap.on_key("a", False, NONE) is None


def test_release_of_a_key_pressed_before_capture_goes_to_normal_handling() -> None:
    cap, _ = capture(CaptureMode.KEY)
    assert cap.on_key("right_ctrl", False, NONE) is None
    assert cap.active


# --- esc / timeout / close -------------------------------------------------------------------


def test_esc_cancels_and_is_swallowed() -> None:
    cap, results = capture(CaptureMode.COMBO)
    assert cap.on_key("esc", True, NONE) is True
    assert results == [CaptureResult(cancelled=True, reason="esc")]
    assert cap.on_key("esc", False, NONE) is True


def test_esc_with_modifiers_also_cancels() -> None:
    cap, results = capture(CaptureMode.COMBO)
    cap.on_key("left_ctrl", True, NONE)
    cap.on_key("esc", True, frozenset({"left_ctrl"}))
    assert results == [CaptureResult(cancelled=True, reason="esc")]


def test_cancel_reports_once() -> None:
    cap, results = capture(CaptureMode.KEY)
    assert cap.cancel("timeout") is True
    assert cap.cancel("timeout") is False
    assert results == [CaptureResult(cancelled=True, reason="timeout")]
    assert cap.on_key("f13", True, NONE) is None  # no longer capturing


def test_no_result_after_finish() -> None:
    cap, results = capture(CaptureMode.KEY)
    cap.on_key("f13", True, NONE)
    cap.cancel("closed")
    assert len(results) == 1 and not results[0].cancelled


# --- combo mode (toggle hotkeys) --------------------------------------------------------------


def test_combo_mode_waits_for_a_non_modifier_and_tracks_swallowed_modifiers() -> None:
    cap, results = capture(CaptureMode.COMBO)
    # Swallowed modifier downs never reach the OS key state, so mods_down stays empty.
    assert cap.on_key("left_ctrl", True, NONE) is True
    assert cap.on_key("left_alt", True, NONE) is True
    assert cap.on_key("left_shift", True, NONE) is True
    assert results == []
    assert cap.on_key("1", True, NONE) is True
    assert results == [
        CaptureResult(cancelled=False, value="1", mods=frozenset({"ctrl", "alt", "shift"}))
    ]


def test_combo_mode_uses_modifiers_held_before_capture() -> None:
    cap, results = capture(CaptureMode.COMBO)
    cap.on_key("f9", True, frozenset({"right_ctrl"}))
    assert results[0] == CaptureResult(cancelled=False, value="f9", mods=frozenset({"ctrl"}))


def test_combo_mode_released_modifier_no_longer_counts() -> None:
    cap, results = capture(CaptureMode.COMBO)
    cap.on_key("left_ctrl", True, NONE)
    assert cap.on_key("left_ctrl", False, NONE) is True
    cap.on_key("left_alt", True, NONE)
    cap.on_key("2", True, NONE)
    assert results[0].mods == frozenset({"alt"})


def test_combo_mode_key_without_modifiers_is_reported_for_validation() -> None:
    cap, results = capture(CaptureMode.COMBO)
    cap.on_key("f9", True, NONE)
    assert results == [CaptureResult(cancelled=False, value="f9", mods=NONE)]


def test_combo_mode_modifier_releases_after_capture_are_swallowed() -> None:
    cap, _ = capture(CaptureMode.COMBO)
    cap.on_key("left_ctrl", True, NONE)
    cap.on_key("1", True, NONE)
    assert cap.on_key("1", False, NONE) is True
    assert cap.on_key("left_ctrl", False, NONE) is True


def test_combo_mode_ignores_mouse_buttons_but_keeps_them_from_push_to_talk() -> None:
    cap, results = capture(CaptureMode.COMBO)
    assert cap.on_mouse("x1", True) is False  # reaches other apps, never the state machine
    assert cap.on_mouse("x1", False) is False
    assert results == []


# --- mouse mode ---------------------------------------------------------------------------


def test_mouse_mode_reports_the_side_button_and_swallows_press_and_release() -> None:
    cap, results = capture(CaptureMode.MOUSE)
    assert cap.on_mouse("x2", True) is True
    assert results == [CaptureResult(cancelled=False, value="x2")]
    assert cap.on_mouse("x2", False) is True
    assert cap.on_mouse("x2", True) is None  # normal again


def test_mouse_mode_swallows_keys_except_esc_cancels() -> None:
    cap, results = capture(CaptureMode.MOUSE)
    assert cap.on_key("a", True, NONE) is True
    assert cap.on_key("a", False, NONE) is True
    assert results == []
    cap.on_key("esc", True, NONE)
    assert results == [CaptureResult(cancelled=True, reason="esc")]


def test_mouse_release_of_a_press_before_capture_goes_to_normal_handling() -> None:
    cap, _ = capture(CaptureMode.MOUSE)
    assert cap.on_mouse("x1", False) is None
    assert cap.active
