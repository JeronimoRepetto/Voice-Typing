"""macOS platform wiring that runs without macOS: permission flow, paths, menu-bar threading."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from voice_typing.platform import PlatformNotSupportedError
from voice_typing.platform.darwin.backend import MacPlatform
from voice_typing.platform.darwin.tray import MENU_TITLES, MacTray

ENV = {"TMPDIR": "/var/folders/ab/T/", "TERM_PROGRAM": "Apple_Terminal"}


def _platform(ax: bool, listen: bool | None, requested: list) -> MacPlatform:
    return MacPlatform(
        ENV,
        probe=lambda: (ax, listen),
        request=lambda missing: requested.append(missing),
        macos_major=lambda: 14,
    )


def test_missing_accessibility_prompts_once_and_stops_with_the_steps() -> None:
    requested: list = []
    plat = _platform(False, True, requested)
    with pytest.raises(PlatformNotSupportedError, match="Privacy & Security → Accessibility"):
        plat.ensure_supported()
    with pytest.raises(PlatformNotSupportedError, match="Terminal"):
        plat.ensure_supported()  # main() and run_app() both check: one system prompt only
    assert requested == [("Accessibility",)]


def test_granted_permissions_start(caplog) -> None:
    requested: list = []
    _platform(True, True, requested).ensure_supported()
    assert requested == []


def test_input_monitoring_only_warns_and_prompts(caplog) -> None:
    requested: list = []
    with caplog.at_level("WARNING"):
        _platform(True, False, requested).ensure_supported()
    assert requested == [("Input Monitoring",)]
    assert "Input Monitoring" in caplog.text


def test_paths_and_ports_without_os_calls() -> None:
    plat = MacPlatform(ENV)
    if sys.platform != "win32":
        assert plat.control_path().name == "voice-typing.sock"
    assert plat.typer("auto") is None  # macOS always pastes
    lock = plat.gpu_lock_path({"HOME": "/Users/x"})
    assert lock.parts[-2:] == ("AI-Tools", "gpu-lock.json")


def test_control_socket_path_fits_the_macos_limit() -> None:
    # AF_UNIX paths are limited to 104 bytes on macOS.
    from voice_typing.platform.linux.single_instance import control_socket_path

    long_tmp = "/var/folders/zz/zyxvpxvq6csfxvn_n0000000000000/T/"
    path = control_socket_path({}, uid=501, tmp=long_tmp)
    assert len(str(path).encode()) < 104


# --- menu bar: AppKit only on the main thread --------------------------------------------------


class MainThread:
    def __init__(self) -> None:
        self.queued: list = []

    def __call__(self, fn) -> None:
        self.queued.append(fn)


def _callbacks(calls: list) -> dict:
    def cb(name):
        return lambda: calls.append(name)

    return dict(
        is_armed=lambda: True, on_toggle=cb("toggle"), on_quit=cb("quit"),
        is_llm_enabled=lambda: False, on_toggle_llm=cb("llm"),
        is_only_mine=lambda: False, on_toggle_only_mine=cb("mine"),
        on_enroll=cb("enroll"), on_add_voice=cb("add"), on_reset_voice=cb("reset"),
        on_settings=cb("settings"),
    )


def test_tray_never_touches_appkit_off_the_main_thread() -> None:
    main = MainThread()
    tray = MacTray(main, **_callbacks([]))
    tray.start()
    tray.set_state("armed", "voice-typing: armed")
    tray.stop()
    assert len(main.queued) == 3  # everything was handed to the Tk (main) thread


def test_tray_menu_matches_the_other_platforms() -> None:
    assert MENU_TITLES == (
        "Armed", "Correct with local LLM", "Only my voice", "Enroll my voice…",
        "Add more of my voice…", "Reset my voice", "Settings…", "Quit voice-typing",
    )


def test_tray_menu_items_run_their_callbacks_and_report_checks() -> None:
    calls: list = []
    tray = MacTray(MainThread(), **_callbacks(calls))
    for index in range(len(MENU_TITLES)):
        tray.invoke(index)
    assert calls == ["toggle", "llm", "mine", "enroll", "add", "reset", "settings", "quit"]
    assert tray.checked_states() == (True, False, False, None, None, None, None, None)


def test_a_failing_callback_never_escapes_into_appkit() -> None:
    def boom():
        raise RuntimeError("x")

    callbacks = _callbacks([])
    callbacks["on_toggle"] = boom
    MacTray(MainThread(), **callbacks).invoke(0)  # logged, not raised


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")
def test_real_permission_probe_runs_on_macos() -> None:
    from voice_typing.platform.darwin.permissions import check

    ax, listen = check()
    assert isinstance(ax, bool)


def test_darwin_modules_import_anywhere() -> None:
    import importlib

    for name in ("backend", "quartz_input", "injector", "tray", "overlay_style"):
        importlib.import_module(f"voice_typing.platform.darwin.{name}")
    assert Path(__file__).exists()
