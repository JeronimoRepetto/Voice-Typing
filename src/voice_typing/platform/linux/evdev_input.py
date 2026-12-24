"""Global hooks reading ``/dev/input/event*`` directly (the kernel evdev interface).

Works on X11 and Wayland alike; needs read access to the devices (the ``input`` group).
Pure Python (``struct`` + ``fcntl.ioctl``), so no compiler is needed to install it. Events
are only observed, never grabbed: Linux cannot swallow a single key without taking the
whole device away from every other app, so hotkeys also reach the focused app.
"""

from __future__ import annotations

import errno
import logging
import os
import queue
import selectors
import struct
import threading
import time
from collections.abc import Iterable
from pathlib import Path

from voice_typing.platform.linux.guard import InjectionGuard
from voice_typing.platform.linux.keymap import (
    BTN_EXTRA,
    BTN_SIDE,
    CODE_TO_KEY,
    EV_KEY,
    button_name,
    code_to_key,
)
from voice_typing.platform.linux.routing import KeyRouter, MouseRouter
from voice_typing.platform.ports import CaptureSink, KeyDecider, MouseDecider

log = logging.getLogger(__name__)

INPUT_DIR = Path("/dev/input")
# struct input_event { struct timeval time; __u16 type; __u16 code; __s32 value; }
EVENT = struct.Struct("llHHi")
KEY_BYTES = 96  # KEY_MAX (0x2ff) / 8 + 1
RESCAN_S = 3.0  # look for newly plugged devices this often
SKIP_NAMES = ("ydotool",)  # virtual devices of injection tools: our own synthetic input
_IOC_READ = 2


def _ioc_read(nr: int, size: int) -> int:
    return (_IOC_READ << 30) | (size << 16) | (ord("E") << 8) | nr


def eviocgname(size: int) -> int:
    return _ioc_read(0x06, size)


def eviocgkey(size: int) -> int:
    return _ioc_read(0x18, size)


def eviocgbit(ev: int, size: int) -> int:
    return _ioc_read(0x20 + ev, size)


def parse_events(data: bytes) -> list[tuple[int, int, int]]:
    """Raw read -> ``(type, code, value)`` tuples (a trailing partial struct is ignored)."""
    usable = len(data) - len(data) % EVENT.size
    return [(t, c, v) for _s, _us, t, c, v in EVENT.iter_unpack(data[:usable])]


def has_bit(buf: bytes, bit: int) -> bool:
    byte = bit // 8
    return byte < len(buf) and bool(buf[byte] & (1 << (bit % 8)))


def wants_device(kind: str, name: str, key_bits: bytes) -> bool:
    """Should the ``"keyboard"`` or ``"mouse"`` hook read a device with these EV_KEY bits?"""
    if any(skip in name.lower() for skip in SKIP_NAMES):
        return False
    if kind == "mouse":
        return has_bit(key_bits, BTN_SIDE) or has_bit(key_bits, BTN_EXTRA)
    return any(has_bit(key_bits, code) for code in CODE_TO_KEY)


def access_status(readable: Iterable[bool]) -> str:
    """``"ok"``, ``"permission"`` (devices, none readable) or ``"no_devices"``."""
    flags = list(readable)
    if not flags:
        return "no_devices"
    return "ok" if any(flags) else "permission"


def event_paths(directory: Path = INPUT_DIR) -> list[Path]:
    try:
        return sorted(directory.glob("event*"))
    except OSError:
        return []


def probe_access(directory: Path = INPUT_DIR) -> str:
    return access_status(os.access(p, os.R_OK) for p in event_paths(directory))


class _Device:
    def __init__(self, path: Path, fd: int, name: str) -> None:
        self.path, self.fd, self.name = path, fd, name


def _open_device(path: Path, kind: str) -> tuple[_Device | None, bytes]:
    import fcntl

    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
    except OSError:
        return None, b""
    try:
        name_buf = bytearray(256)
        fcntl.ioctl(fd, eviocgname(len(name_buf)), name_buf)
        name = bytes(name_buf).split(b"\0", 1)[0].decode("utf-8", "replace")
        bits = bytearray(KEY_BYTES)
        fcntl.ioctl(fd, eviocgbit(EV_KEY, len(bits)), bits)
        if not wants_device(kind, name, bytes(bits)):
            os.close(fd)
            return None, b""
        held = bytearray(KEY_BYTES)
        fcntl.ioctl(fd, eviocgkey(len(held)), held)
        return _Device(path, fd, name), bytes(held)
    except OSError:
        os.close(fd)
        return None, b""


class EvdevHook:
    """One reader thread over every matching device (``kind`` = keyboard or mouse)."""

    def __init__(
        self,
        kind: str,
        decide: KeyDecider | MouseDecider,
        actions: queue.SimpleQueue,
        guard: InjectionGuard | None = None,
        directory: Path = INPUT_DIR,
    ) -> None:
        self._kind = kind
        self._dir = directory
        self._router: KeyRouter | MouseRouter = (
            KeyRouter(decide, actions, guard) if kind == "keyboard" else MouseRouter(decide, actions, guard)
        )
        self._devices: dict[Path, _Device] = {}
        self._stop = threading.Event()
        self._wake_r, self._wake_w = -1, -1
        self._thread: threading.Thread | None = None
        self.installed = threading.Event()
        self.error: str | None = None

    def set_capture(self, sink: CaptureSink | None) -> None:
        self._router.capture = sink

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name=f"evdev-{self._kind}", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._wake_w >= 0:
            try:
                os.write(self._wake_w, b"x")
            except OSError:
                pass
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2)

    def _scan(self, sel: selectors.BaseSelector) -> None:
        for path in event_paths(self._dir):
            if path in self._devices:
                continue
            device, held = _open_device(path, self._kind)
            if device is None:
                continue
            self._devices[path] = device
            sel.register(device.fd, selectors.EVENT_READ, device)
            if isinstance(self._router, KeyRouter):
                self._router.seed(name for code, name in CODE_TO_KEY.items() if has_bit(held, code))
            log.info("%s hook reads %s (%s)", self._kind, path, device.name)

    def _drop(self, sel: selectors.BaseSelector, device: _Device) -> None:
        sel.unregister(device.fd)
        os.close(device.fd)
        self._devices.pop(device.path, None)
        log.info("%s hook: %s (%s) went away", self._kind, device.path, device.name)

    def _run(self) -> None:
        sel = selectors.DefaultSelector()
        self._wake_r, self._wake_w = os.pipe()
        sel.register(self._wake_r, selectors.EVENT_READ, None)
        try:
            self._scan(sel)
            if not self._devices:
                kinds = "keyboard" if self._kind == "keyboard" else "mouse with side buttons"
                log.warning("%s hook: no readable %s found yet; watching for new devices", self._kind, kinds)
            log.info("%s hook installed (evdev)", self._kind)
            self.installed.set()
            next_scan = time.monotonic() + RESCAN_S
            while not self._stop.is_set():
                for key, _mask in sel.select(timeout=1.0):
                    if key.data is None:
                        continue
                    self._read(sel, key.data)
                if time.monotonic() >= next_scan:
                    self._scan(sel)
                    next_scan = time.monotonic() + RESCAN_S
        except Exception as exc:  # never die silently: the selftest reports it
            self.error = f"evdev hook failed: {exc}"
            log.exception("%s hook failed", self._kind)
        finally:
            self.installed.set()
            for device in list(self._devices.values()):
                self._drop(sel, device)
            sel.close()
            for fd in (self._wake_r, self._wake_w):
                os.close(fd)
            self._wake_r = self._wake_w = -1
            log.info("%s hook removed", self._kind)

    def _read(self, sel: selectors.BaseSelector, device: _Device) -> None:
        try:
            data = os.read(device.fd, EVENT.size * 64)
        except BlockingIOError:
            return
        except OSError as exc:
            if exc.errno in (errno.ENODEV, errno.EIO, errno.EBADF):
                self._drop(sel, device)
                return
            raise
        if not data:  # end of file: the device is gone
            self._drop(sel, device)
            return
        for ev_type, code, value in parse_events(data):
            if ev_type != EV_KEY:
                continue
            try:
                self._dispatch(code, value)
            except Exception:  # a failing decide must not stop the hook
                log.exception("%s hook callback failed", self._kind)

    def _dispatch(self, code: int, value: int) -> None:
        if isinstance(self._router, KeyRouter):
            self._router.on_key(code_to_key(code), value != 0)  # 1 down, 2 repeat, 0 up
            return
        button = button_name(code)
        if button is not None and value in (0, 1):
            self._router.on_button(button, value == 1)
