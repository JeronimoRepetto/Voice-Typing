"""Linux input plumbing shared by the evdev and X11 hooks: event routing (held modifiers,
capture sink, injection guard), raw evdev parsing and device selection. Pure: every OS."""

from __future__ import annotations

import queue
import struct
import sys

import pytest

from voice_typing.core.ptt import Decision
from voice_typing.platform.linux import evdev_input
from voice_typing.platform.linux.guard import InjectionGuard
from voice_typing.platform.linux.routing import KeyRouter, MouseRouter


class Sink:
    def __init__(self, verdict: bool | None) -> None:
        self.verdict = verdict
        self.keys: list[tuple[str, bool, frozenset[str]]] = []
        self.buttons: list[tuple[str, bool]] = []

    def on_key(self, key: str, is_down: bool, mods: frozenset[str]) -> bool | None:
        self.keys.append((key, is_down, mods))
        return self.verdict

    def on_mouse(self, button: str, is_down: bool) -> bool | None:
        self.buttons.append((button, is_down))
        return self.verdict


def recording_decider(calls: list, action: object | None = None):
    def decide(*args) -> Decision:
        calls.append(args)
        return Decision(action=action, suppress=True)

    return decide


def test_key_router_reports_modifiers_held_before_the_event() -> None:
    calls: list = []
    router = KeyRouter(recording_decider(calls), queue.SimpleQueue())
    router.on_key("left_ctrl", True)
    router.on_key("left_alt", True)
    router.on_key("1", True)
    router.on_key("left_ctrl", False)
    router.on_key("1", False)
    assert calls == [
        ("left_ctrl", True, frozenset()),
        ("left_alt", True, frozenset({"left_ctrl"})),
        ("1", True, frozenset({"left_ctrl", "left_alt"})),
        ("left_ctrl", False, frozenset({"left_ctrl", "left_alt"})),
        ("1", False, frozenset({"left_alt"})),
    ]


def test_key_router_queues_actions() -> None:
    actions: queue.SimpleQueue = queue.SimpleQueue()
    router = KeyRouter(recording_decider([], action="START"), actions)
    router.on_key("right_ctrl", True)
    assert actions.get_nowait() == "START"


def test_key_router_seeds_modifiers_already_held() -> None:
    calls: list = []
    router = KeyRouter(recording_decider(calls), queue.SimpleQueue())
    router.seed({"right_shift", "a"})
    router.on_key("f13", True)
    assert calls[0][2] == frozenset({"right_shift"})


def test_capture_sink_sees_keys_first_and_skips_decide() -> None:
    for verdict in (True, False):
        calls: list = []
        router = KeyRouter(recording_decider(calls), queue.SimpleQueue())
        sink = Sink(verdict)
        router.capture = sink
        router.on_key("f9", True)
        assert sink.keys == [("f9", True, frozenset())]
        assert calls == []


def test_capture_sink_returning_none_lets_decide_run() -> None:
    calls: list = []
    router = KeyRouter(recording_decider(calls), queue.SimpleQueue())
    router.capture = Sink(None)
    router.on_key("f9", True)
    assert calls == [("f9", True, frozenset())]


def test_events_while_injecting_are_ignored_but_modifiers_stay_tracked() -> None:
    now = [0.0]
    guard = InjectionGuard(clock=lambda: now[0], grace_s=0.2)
    calls: list = []
    router = KeyRouter(recording_decider(calls), queue.SimpleQueue(), guard)
    with guard:
        router.on_key("left_ctrl", True)  # e.g. xdotool --clearmodifiers restoring Ctrl
    now[0] = 0.1
    router.on_key("v", True)  # still within the grace period
    now[0] = 0.5
    router.on_key("f13", True)
    assert calls == [("f13", True, frozenset({"left_ctrl"}))]


def test_mouse_router_capture_and_decide() -> None:
    calls: list = []
    actions: queue.SimpleQueue = queue.SimpleQueue()
    router = MouseRouter(recording_decider(calls, action="GO"), actions)
    router.on_button("x1", True)
    assert calls == [("x1", True)] and actions.get_nowait() == "GO"
    sink = Sink(True)
    router.capture = sink
    router.on_button("x2", False)
    assert sink.buttons == [("x2", False)] and len(calls) == 1


def test_guard_nests_and_expires() -> None:
    now = [0.0]
    guard = InjectionGuard(clock=lambda: now[0], grace_s=0.1)
    assert not guard.active()
    with guard:
        with guard:
            pass
        assert guard.active()
    now[0] = 0.05
    assert guard.active()
    now[0] = 0.2
    assert not guard.active()


# --- raw evdev -------------------------------------------------------------------------
def test_parse_events_reads_native_input_event_structs() -> None:
    fmt = evdev_input.EVENT
    data = fmt.pack(1, 2, 1, 97, 1) + fmt.pack(1, 3, 0, 0, 0) + fmt.pack(1, 4, 1, 97, 0)
    assert evdev_input.parse_events(data) == [(1, 97, 1), (0, 0, 0), (1, 97, 0)]


def test_parse_events_ignores_a_trailing_partial_struct() -> None:
    fmt = evdev_input.EVENT
    assert evdev_input.parse_events(fmt.pack(0, 0, 1, 30, 2) + b"\x00" * 5) == [(1, 30, 2)]


def test_has_bit() -> None:
    buf = bytes([0b0000_0010, 0, 0b1000_0000])
    assert evdev_input.has_bit(buf, 1)
    assert evdev_input.has_bit(buf, 23)
    assert not evdev_input.has_bit(buf, 0)
    assert not evdev_input.has_bit(buf, 400)  # beyond the buffer


def test_ioctl_numbers_match_linux_input_h() -> None:
    # _IOC(_IOC_READ, 'E', nr, len) from <linux/input.h>
    assert evdev_input.eviocgname(256) == 0x81004506
    assert evdev_input.eviocgbit(1, 96) == 0x80604521
    assert evdev_input.eviocgkey(96) == 0x80604518


def bits(*codes: int) -> bytes:
    buf = bytearray(96)
    for code in codes:
        buf[code // 8] |= 1 << (code % 8)
    return bytes(buf)


def test_keyboard_devices_are_those_with_mapped_keys() -> None:
    assert evdev_input.wants_device("keyboard", "AT keyboard", bits(30, 97))
    assert evdev_input.wants_device("keyboard", "Macro pad", bits(183))  # F13 only
    assert not evdev_input.wants_device("keyboard", "USB mouse", bits(0x110, 0x113))
    assert not evdev_input.wants_device("keyboard", "Power Button", bits(116))


def test_mouse_devices_are_those_with_side_buttons() -> None:
    assert evdev_input.wants_device("mouse", "USB mouse", bits(0x110, 0x113))
    assert not evdev_input.wants_device("mouse", "Plain mouse", bits(0x110, 0x111))


def test_virtual_devices_of_injection_tools_are_skipped() -> None:
    assert not evdev_input.wants_device("keyboard", "ydotoold virtual device", bits(30))


def test_device_access_status() -> None:
    assert evdev_input.access_status([]) == "no_devices"
    assert evdev_input.access_status([False, False]) == "permission"
    assert evdev_input.access_status([False, True]) == "ok"


def test_event_struct_is_24_bytes_on_64_bit() -> None:
    if struct.calcsize("l") == 8:
        assert evdev_input.EVENT.size == 24


# --- tray plan -------------------------------------------------------------------------
def test_tray_plan() -> None:
    from voice_typing.platform.linux.tray import tray_plan

    assert tray_plan("appindicator", False) == (True, None)
    assert tray_plan("gtk", True) == (True, None)
    show, warning = tray_plan("xorg", True)
    assert show and "--settings" in warning and "without menu" in warning
    show, warning = tray_plan("xorg", False)
    assert not show and "no system tray" in warning and "--quit" in warning
    assert tray_plan("gtk", False)[0] is False


# --- evdev reader thread over a fake device (a pipe) ----------------------------------
@pytest.mark.skipif(sys.platform != "linux", reason="select() on pipes and fcntl")
def test_evdev_hook_reads_events_and_drops_a_vanished_device(tmp_path, monkeypatch) -> None:
    import os
    import time

    (tmp_path / "event0").touch()
    read_fd, write_fd = os.pipe()
    os.set_blocking(read_fd, False)

    def fake_open(path, kind):
        held = bits(54)  # right shift already held when the device is opened
        return evdev_input._Device(path, read_fd, "fake keyboard"), held

    monkeypatch.setattr(evdev_input, "_open_device", fake_open)
    calls: list = []
    hook = evdev_input.EvdevHook("keyboard", recording_decider(calls), queue.SimpleQueue(), directory=tmp_path)
    hook.start()
    assert hook.installed.wait(2) and hook.error is None
    fmt = evdev_input.EVENT
    os.write(write_fd, fmt.pack(0, 0, 1, 97, 1) + fmt.pack(0, 0, 0, 0, 0) + fmt.pack(0, 0, 1, 97, 0))
    deadline = time.monotonic() + 2
    while len(calls) < 2 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert calls == [
        ("right_ctrl", True, frozenset({"right_shift"})),
        ("right_ctrl", False, frozenset({"right_shift", "right_ctrl"})),  # state before the event
    ]
    os.close(write_fd)  # EOF: the device went away
    deadline = time.monotonic() + 2
    while hook._devices and time.monotonic() < deadline:
        time.sleep(0.01)
    assert hook._devices == {}
    monkeypatch.setattr(evdev_input, "_open_device", lambda path, kind: (None, b""))
    hook.stop()
    assert not hook._thread.is_alive()
