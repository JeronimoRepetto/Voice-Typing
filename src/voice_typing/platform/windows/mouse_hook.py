"""WH_MOUSE_LL hook thread for the side-button push-to-talk trigger. Like the keyboard
hook, the callback only consults the pure state machine and enqueues actions."""

from __future__ import annotations

import ctypes
import logging
import queue
import threading
from collections.abc import Callable
from ctypes import wintypes

from voice_typing.core.ptt import Decision
from voice_typing.platform.ports import CaptureSink
from voice_typing.platform.windows import win32 as w
from voice_typing.platform.windows.mouse_events import (
    WM_XBUTTONDOWN,
    WM_XBUTTONUP,
    parse_mouse_event,
)
from voice_typing.platform.windows.win32 import kernel32, user32

log = logging.getLogger(__name__)

WH_MOUSE_LL = 14
HC_ACTION = 0
WM_QUIT = 0x0012


class MouseHook:
    """Message loop on its own thread with a low-level mouse hook.

    ``decide(button, is_down) -> Decision`` is called for every physical X-button event;
    actions are put on ``actions`` (never processed on the hook thread).
    """

    def __init__(
        self,
        decide: Callable[[str, bool], Decision],
        actions: queue.SimpleQueue,
    ) -> None:
        self._decide = decide
        self._actions = actions
        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None
        self._hook = None
        self._proc = w.HOOKPROC(self._callback)  # keep a reference: GC would crash
        self._capture: CaptureSink | None = None
        self.installed = threading.Event()
        self.error: str | None = None

    def set_capture(self, sink: CaptureSink | None) -> None:
        self._capture = sink  # read once per event by the hook thread

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="mouse-hook", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        self._thread_id = kernel32.GetCurrentThreadId()
        self._hook = user32.SetWindowsHookExW(
            WH_MOUSE_LL, self._proc, kernel32.GetModuleHandleW(None), 0
        )
        if not self._hook:
            self.error = f"SetWindowsHookExW failed: {ctypes.get_last_error()}"
            log.error(self.error)
            self.installed.set()
            return
        log.info("mouse hook installed")
        self.installed.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass
        user32.UnhookWindowsHookEx(self._hook)
        self._hook = None
        log.info("mouse hook removed")

    def _callback(self, n_code: int, w_param: int, l_param: int) -> int:
        try:
            if n_code == HC_ACTION and w_param in (WM_XBUTTONDOWN, WM_XBUTTONUP):  # cheap pre-filter
                ms = ctypes.cast(l_param, ctypes.POINTER(w.MSLLHOOKSTRUCT)).contents
                event = parse_mouse_event(w_param, ms.mouseData, ms.flags)
                if event is not None:
                    sink = self._capture
                    verdict = None if sink is None else sink.on_mouse(event.button, event.is_down)
                    if verdict is True:
                        return 1
                    if verdict is False:
                        return user32.CallNextHookEx(None, n_code, w_param, l_param)
                    decision = self._decide(event.button, event.is_down)
                    if decision.action is not None:
                        self._actions.put(decision.action)
                    if decision.suppress:
                        return 1
        except Exception:  # never let an exception escape into the OS hook chain
            log.exception("mouse hook callback failed")
        return user32.CallNextHookEx(None, n_code, w_param, l_param)

    def stop(self) -> None:
        if self._thread_id is not None and self._thread and self._thread.is_alive():
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            self._thread.join(timeout=2)
