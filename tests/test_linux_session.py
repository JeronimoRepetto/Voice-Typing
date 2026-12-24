"""Linux session detection and the input-backend decision table. Pure: every OS."""

from __future__ import annotations

import pytest

from voice_typing.platform.linux.session import detect_session, plan_input_backend


@pytest.mark.parametrize(
    ("env", "session"),
    [
        ({"XDG_SESSION_TYPE": "x11", "DISPLAY": ":0"}, "x11"),
        ({"XDG_SESSION_TYPE": "wayland", "WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}, "wayland"),
        ({"XDG_SESSION_TYPE": "Wayland"}, "wayland"),
        ({"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}, "wayland"),  # e.g. WSLg
        ({"DISPLAY": ":1"}, "x11"),
        ({"XDG_SESSION_TYPE": "tty"}, "none"),
        ({}, "none"),
    ],
)
def test_detect_session(env: dict[str, str], session: str) -> None:
    assert detect_session(env) == session


def test_evdev_wins_when_readable() -> None:
    plan = plan_input_backend(evdev="ok", session="wayland", has_display=True, xrecord=True)
    assert plan.backend == "evdev"
    assert plan.warning is None and plan.error is None


def test_x11_fallback_without_input_group_explains_how_to_get_access() -> None:
    plan = plan_input_backend(evdev="permission", session="x11", has_display=True, xrecord=True)
    assert plan.backend == "x11"
    assert "sudo usermod -aG input $USER" in plan.warning
    assert plan.error is None


def test_x11_fallback_on_wayland_warns_it_only_sees_xwayland_apps() -> None:
    plan = plan_input_backend(evdev="permission", session="wayland", has_display=True, xrecord=True)
    assert plan.backend == "x11"
    assert "XWayland" in plan.warning


def test_no_backend_on_wayland_without_input_group_is_a_friendly_error() -> None:
    plan = plan_input_backend(evdev="permission", session="wayland", has_display=False, xrecord=False)
    assert plan.backend is None
    assert "sudo usermod -aG input $USER" in plan.error
    assert "log out" in plan.error


def test_no_input_devices_and_no_x11() -> None:
    plan = plan_input_backend(evdev="no_devices", session="none", has_display=False, xrecord=False)
    assert plan.backend is None
    assert "/dev/input" in plan.error


def test_display_without_record_extension_is_not_a_fallback() -> None:
    plan = plan_input_backend(evdev="permission", session="x11", has_display=True, xrecord=False)
    assert plan.backend is None
    assert "RECORD" in plan.error
