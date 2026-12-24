"""Win32 clipboard + SendInput adapters for core.paste."""

from __future__ import annotations

import ctypes
import logging
import time
from ctypes import wintypes

from voice_typing.platform.windows import win32 as w
from voice_typing.platform.windows.win32 import kernel32, user32

log = logging.getLogger(__name__)

# Marker in dwExtraInfo so our own hook can recognise our injected keys.
INJECT_MARKER = 0x56545950  # "VTYP"

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
# Formats whose handle is not an HGLOBAL (GDI objects, owner-display, private).
_NON_HGLOBAL = {2, 3, 9, 14, 0x80, 0x82, 0x83, 0x8E}

user32.MapVirtualKeyW.argtypes = (wintypes.UINT, wintypes.UINT)
user32.MapVirtualKeyW.restype = wintypes.UINT
user32.RegisterClipboardFormatW.argtypes = (wintypes.LPCWSTR,)
user32.RegisterClipboardFormatW.restype = wintypes.UINT
user32.CreateWindowExW.argtypes = (
    wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
)
user32.CreateWindowExW.restype = wintypes.HWND


def _skip_format(fmt: int) -> bool:
    return fmt in _NON_HGLOBAL or 0x200 <= fmt <= 0x3FF


class Win32Clipboard:
    """Snapshot/restore every HGLOBAL clipboard format; set transient text."""

    def __init__(self) -> None:
        self._hwnd = None
        self._no_history = user32.RegisterClipboardFormatW("CanIncludeInClipboardHistory")
        self._no_monitor = user32.RegisterClipboardFormatW(
            "ExcludeClipboardContentFromMonitorProcessing"
        )

    def _owner(self):
        # SetClipboardData needs a real owner window (NULL owner can fail).
        if self._hwnd is None:
            self._hwnd = user32.CreateWindowExW(
                0, "STATIC", "voice-typing-clipboard", 0, 0, 0, 0, 0, None, None, None, None
            )
        return self._hwnd

    def _open(self) -> None:
        for _ in range(25):
            if user32.OpenClipboard(self._owner()):
                return
            time.sleep(0.02)
        raise OSError("could not open the clipboard (held by another app)")

    def snapshot(self) -> list[tuple[int, bytes]]:
        self._open()
        try:
            items: list[tuple[int, bytes]] = []
            fmt = user32.EnumClipboardFormats(0)
            while fmt:
                if not _skip_format(fmt):
                    data = self._read(fmt)
                    if data is not None:
                        items.append((fmt, data))
                fmt = user32.EnumClipboardFormats(fmt)
            return items
        finally:
            user32.CloseClipboard()

    @staticmethod
    def _read(fmt: int) -> bytes | None:
        handle = user32.GetClipboardData(fmt)
        if not handle:
            return None
        size = kernel32.GlobalSize(handle)
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return None
        try:
            return ctypes.string_at(ptr, size)
        finally:
            kernel32.GlobalUnlock(handle)

    @staticmethod
    def _put(fmt: int, data: bytes) -> None:
        handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, max(len(data), 1))
        if not handle:
            raise MemoryError("GlobalAlloc failed")
        ptr = kernel32.GlobalLock(handle)
        ctypes.memmove(ptr, data, len(data))
        kernel32.GlobalUnlock(handle)
        if not user32.SetClipboardData(fmt, handle):
            kernel32.GlobalFree(handle)  # ownership only transfers on success
            log.debug("SetClipboardData(%d) failed: %d", fmt, ctypes.get_last_error())

    def set_text(self, text: str) -> None:
        self._open()
        try:
            user32.EmptyClipboard()
            self._put(CF_UNICODETEXT, (text + "\0").encode("utf-16-le"))
            # Keep dictations out of Win+V history and clipboard monitors.
            self._put(self._no_history, (0).to_bytes(4, "little"))
            self._put(self._no_monitor, (0).to_bytes(4, "little"))
        finally:
            user32.CloseClipboard()

    def restore(self, snap: list[tuple[int, bytes]]) -> None:
        self._open()
        try:
            user32.EmptyClipboard()
            for fmt, data in snap:
                self._put(fmt, data)
        finally:
            user32.CloseClipboard()


def _key(vk: int, up: bool) -> w.INPUT:
    flags = w.KEYEVENTF_KEYUP if up else 0
    if vk in w.EXTENDED_VKS:
        flags |= w.KEYEVENTF_EXTENDEDKEY
    inp = w.INPUT(type=w.INPUT_KEYBOARD)
    inp.ki = w.KEYBDINPUT(
        wVk=vk,
        wScan=user32.MapVirtualKeyW(vk, 0),
        dwFlags=flags,
        time=0,
        dwExtraInfo=INJECT_MARKER,
    )
    return inp


def _send(*events: tuple[int, bool]) -> None:
    arr = (w.INPUT * len(events))(*(_key(vk, up) for vk, up in events))
    sent = user32.SendInput(len(events), arr, ctypes.sizeof(w.INPUT))
    if sent != len(events):
        raise OSError(f"SendInput sent {sent}/{len(events)} events: {ctypes.get_last_error()}")


class Win32Keys:
    def release_modifiers(self) -> None:
        held = [vk for vk in w.MODIFIER_VKS if w.is_down(vk)]
        if held:
            log.debug("releasing held modifiers: %s", [hex(v) for v in held])
            _send(*((vk, True) for vk in held))

    def paste(self) -> None:
        _send((w.VK_CONTROL, False), (w.VK_V, False), (w.VK_V, True), (w.VK_CONTROL, True))

    def enter(self) -> None:
        _send((w.VK_RETURN, False), (w.VK_RETURN, True))
