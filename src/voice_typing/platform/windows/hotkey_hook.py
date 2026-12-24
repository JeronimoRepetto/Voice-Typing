"""WH_KEYBOARD_LL hook thread. The callback must return fast: it only consults the
pure state machine and hands actions to a queue."""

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
from voice_typing.platform.windows.keymap import mods_from_vks, vk_to_key
from voice_typing.platform.windows.win32 import kernel32, user32

log = logging.getLogger(__name__)

WH_KEYBOARD_LL = 13
HC_ACTION = 0
WM_KEYDOWN, WM_SYSKEYDOWN = 0x0100, 0x0104
WM_QUIT = 0x0012
LLKHF_INJECTED = 0x10


class KeyboardHook:
    """Runs a message loop on its own thread with a low-level keyboard hook.

    ``decide(key, is_down, mods_down) -> Decision`` is called for every physical key
    event, with VKs translated to key names (``core.keys``); actions are put on ``actions`` (never processed on the hook thread).
    """

    def __init__(
        self,
        decide: Callable[[str, bool, frozenset[str]], Decision],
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
        self._thread = threading.Thread(target=self._run, name="kbd-hook", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        self._thread_id = kernel32.GetCurrentThreadId()
        self._hook = user32.SetWindowsHookExW(
            WH_KEYBOARD_LL, self._proc, kernel32.GetModuleHandleW(None), 0
        )
        if not self._hook:
            self.error = f"SetWindowsHookExW failed: {ctypes.get_last_error()}"
            log.error(self.error)
            self.installed.set()
            return
        log.info("keyboard hook installed")
        self.installed.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass
        user32.UnhookWindowsHookEx(self._hook)
        self._hook = None
        log.info("keyboard hook removed")

    def _callback(self, n_code: int, w_param: int, l_param: int) -> int:
        try:
            if n_code == HC_ACTION:
                kb = ctypes.cast(l_param, ctypes.POINTER(w.KBDLLHOOKSTRUCT)).contents
                if not kb.flags & LLKHF_INJECTED:
                    is_down = w_param in (WM_KEYDOWN, WM_SYSKEYDOWN)
                    mods = mods_from_vks(vk for vk in w.MODIFIER_VKS if w.is_down(vk))
                    key = vk_to_key(kb.vkCode)
                    sink = self._capture
                    verdict = None if sink is None else sink.on_key(key, is_down, mods)
                    if verdict is True:
                        return 1
                    if verdict is False:
                        return user32.CallNextHookEx(None, n_code, w_param, l_param)
                    decision = self._decide(key, is_down, mods)
                    if decision.action is not None:
                        self._actions.put(decision.action)
                    if decision.suppress:
                        return 1
        except Exception:  # never let an exception escape into the OS hook chain
            log.exception("keyboard hook callback failed")
        return user32.CallNextHookEx(None, n_code, w_param, l_param)

    def stop(self) -> None:
        if self._thread_id is not None and self._thread and self._thread.is_alive():
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            self._thread.join(timeout=2)
