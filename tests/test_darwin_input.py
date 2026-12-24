"""macOS permission decisions, event-tap routing and the menu-bar threading rule. Pure: every OS."""

from __future__ import annotations

import queue

import pytest

from voice_typing.core.ptt import Action, Decision
from voice_typing.platform.darwin.permissions import assess, settings_path
from voice_typing.platform.darwin.routing import TapRouter, is_own_event

# --- permissions ------------------------------------------------------------------------------


def test_everything_granted() -> None:
    report = assess(ax_trusted=True, listen_ok=True, macos_major=14, host="Terminal")
    assert report.ready and report.missing == () and report.message is None


def test_accessibility_missing_blocks_with_exact_steps() -> None:
    report = assess(ax_trusted=False, listen_ok=True, macos_major=14, host="Terminal")
    assert not report.ready
    assert report.missing == ("Accessibility",)
    assert "System Settings → Privacy & Security → Accessibility" in report.message
    assert "Terminal" in report.message
    assert "restart" in report.message.lower()


def test_both_missing_lists_both() -> None:
    report = assess(ax_trusted=False, listen_ok=False, macos_major=15, host="iTerm2")
    assert report.missing == ("Accessibility", "Input Monitoring")
    assert "Privacy & Security → Input Monitoring" in report.message


def test_input_monitoring_alone_is_a_warning() -> None:
    # An active (filtering) tap is authorised by Accessibility; Input Monitoring may still be
    # asked for by some macOS versions, so it is reported without blocking the start.
    report = assess(ax_trusted=True, listen_ok=False, macos_major=14, host="Terminal")
    assert report.ready
    assert report.missing == ("Input Monitoring",)
    assert "Input Monitoring" in report.message


def test_unknown_input_monitoring_state_is_ignored() -> None:
    report = assess(ax_trusted=True, listen_ok=None, macos_major=10, host="Terminal")
    assert report.ready and report.message is None


@pytest.mark.parametrize(
    ("major", "path"),
    [
        (13, "System Settings → Privacy & Security → Accessibility"),
        (15, "System Settings → Privacy & Security → Accessibility"),
        (12, "System Preferences → Security & Privacy → Privacy → Accessibility"),
    ],
)
def test_settings_path_per_macos_version(major: int, path: str) -> None:
    assert settings_path("Accessibility", major) == path


# --- event-tap routing -----------------------------------------------------------------------


class Sink:
    def __init__(self, verdict: bool | None) -> None:
        self.verdict = verdict
        self.keys: list[tuple] = []
        self.buttons: list[tuple] = []

    def on_key(self, key, is_down, mods):
        self.keys.append((key, is_down, mods))
        return self.verdict

    def on_mouse(self, button, is_down):
        self.buttons.append((button, is_down))
        return self.verdict


def _router(decision: Decision):
    seen: list[tuple] = []
    actions: queue.SimpleQueue = queue.SimpleQueue()

    def decide(*args):
        seen.append(args)
        return decision

    return TapRouter(decide, actions), seen, actions


def test_decision_suppress_is_honoured_and_action_queued() -> None:
    router, seen, actions = _router(Decision(Action.TOGGLE, suppress=True))
    assert router.on_key("1", True, frozenset({"left_ctrl"})) is True
    assert seen == [("1", True, frozenset({"left_ctrl"}))]
    assert actions.get_nowait() is Action.TOGGLE


def test_pass_through_decision() -> None:
    router, _, actions = _router(Decision())
    assert router.on_key("a", True, frozenset()) is False
    assert actions.empty()


@pytest.mark.parametrize(("verdict", "suppress"), [(True, True), (False, False)])
def test_capture_sink_wins_and_skips_decide(verdict: bool, suppress: bool) -> None:
    router, seen, _ = _router(Decision(Action.START))
    router.capture = Sink(verdict)
    assert router.on_key("f13", True, frozenset()) is suppress
    assert router.on_button("x1", True) is suppress
    assert seen == []


def test_capture_sink_none_falls_through_to_decide() -> None:
    router, seen, _ = _router(Decision(Action.START))
    router.capture = Sink(None)
    router.on_key("f13", True, frozenset())
    assert seen == [("f13", True, frozenset())]


def test_mouse_decisions() -> None:
    router, seen, actions = _router(Decision(Action.START, suppress=True))
    assert router.on_button("x2", True) is True
    assert seen == [("x2", True)]
    assert actions.get_nowait() is Action.START


def test_own_events_are_recognised_by_their_user_data() -> None:
    assert is_own_event(0x766F6963)
    assert not is_own_event(0)


@pytest.mark.parametrize(
    ("term", "host"),
    [("Apple_Terminal", "Terminal"), ("iTerm.app", "iTerm2"), ("vscode", "Visual Studio Code")],
)
def test_host_app_from_term_program(term: str, host: str) -> None:
    from voice_typing.platform.darwin.permissions import host_from_env

    assert host_from_env({"TERM_PROGRAM": term}) == host


def test_unknown_host_app_is_described() -> None:
    from voice_typing.platform.darwin.permissions import GENERIC_HOST, host_from_env

    assert host_from_env({}) == GENERIC_HOST
