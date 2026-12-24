"""The Windows hook callbacks route events to a capture sink first.

No hook is installed and nothing is injected: the real callbacks are called directly with
fabricated KBDLLHOOKSTRUCT / MSLLHOOKSTRUCT records, as the OS would call them.
"""

from __future__ import annotations

import ctypes
import queue
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Win32 hook callbacks")

from voice_typing.core.capture import BindingCapture, CaptureMode, CaptureResult  # noqa: E402
from voice_typing.core.ptt import Decision  # noqa: E402

WM_KEYDOWN, WM_KEYUP = 0x0100, 0x0101
WM_XBUTTONDOWN, WM_XBUTTONUP = 0x020B, 0x020C
VK_F13 = 0x7C


def _key_event(hook, vk: int, message: int, flags: int = 0) -> int:
    from voice_typing.platform.windows import win32 as w

    record = w.KBDLLHOOKSTRUCT(vkCode=vk, scanCode=0, flags=flags)
    return hook._callback(0, message, ctypes.addressof(record))


def _mouse_event(hook, xbutton: int, message: int) -> int:
    from voice_typing.platform.windows import win32 as w

    record = w.MSLLHOOKSTRUCT(mouseData=xbutton << 16, flags=0)
    return hook._callback(0, message, ctypes.addressof(record))


def test_keyboard_capture_swallows_and_reports_without_calling_decide() -> None:
    from voice_typing.platform.windows.hotkey_hook import KeyboardHook

    decided: list[str] = []
    hook = KeyboardHook(lambda k, d, m: decided.append(k) or Decision(), queue.SimpleQueue())
    results: list[CaptureResult] = []
    hook.set_capture(BindingCapture(CaptureMode.KEY, results.append))

    assert _key_event(hook, VK_F13, WM_KEYDOWN) == 1  # swallowed
    assert _key_event(hook, VK_F13, WM_KEYUP) == 1
    assert [r.value for r in results] == ["f13"]
    assert decided == []

    _key_event(hook, VK_F13, WM_KEYDOWN)  # capture done: normal handling again
    assert decided == ["f13"]

    hook.set_capture(None)
    _key_event(hook, VK_F13, WM_KEYUP)
    assert decided == ["f13", "f13"]


def test_injected_keys_still_never_reach_the_capture() -> None:
    from voice_typing.platform.windows.hotkey_hook import LLKHF_INJECTED, KeyboardHook

    hook = KeyboardHook(lambda k, d, m: Decision(), queue.SimpleQueue())
    results: list[CaptureResult] = []
    hook.set_capture(BindingCapture(CaptureMode.KEY, results.append))
    _key_event(hook, VK_F13, WM_KEYDOWN, flags=LLKHF_INJECTED)
    assert results == []


def test_mouse_capture_swallows_the_side_button() -> None:
    from voice_typing.platform.windows.mouse_hook import MouseHook

    decided: list[str] = []
    hook = MouseHook(lambda b, d: decided.append(b) or Decision(), queue.SimpleQueue())
    results: list[CaptureResult] = []
    hook.set_capture(BindingCapture(CaptureMode.MOUSE, results.append))

    assert _mouse_event(hook, 2, WM_XBUTTONDOWN) == 1
    assert _mouse_event(hook, 2, WM_XBUTTONUP) == 1
    assert [r.value for r in results] == ["x2"]
    assert decided == []
