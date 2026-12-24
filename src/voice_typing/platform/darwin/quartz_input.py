"""Global hotkeys and mouse side buttons through a Quartz event tap (PyObjC).

One active (``kCGEventTapOptionDefault``) session tap per hook, each on its own thread with
its own ``CFRunLoop``. Active taps can swallow events (the callback returns ``None``), so
push-to-talk behaves as on Windows; they need the Accessibility permission. Events the app
posts itself carry ``OWN_EVENT_MARK`` in ``kCGEventSourceUserData`` and pass unreported.

macOS disables a tap whose callback is slow (``kCGEventTapDisabledByTimeout``); it is
re-enabled at once. Revoking Accessibility while an active tap runs can freeze input
system-wide, so a watchdog removes the tap as soon as the trust is gone.
"""

from __future__ import annotations

import logging
import queue
import threading

from voice_typing.platform.darwin import keymap
from voice_typing.platform.darwin.routing import TapRouter, is_own_event
from voice_typing.platform.ports import CaptureSink, KeyDecider, MouseDecider

log = logging.getLogger(__name__)

WATCHDOG_INTERVAL_S = 2.0
TAP_FAILED = (
    "macOS refused the {kind} event tap: grant Accessibility (and Input Monitoring) to the app "
    "that runs voice-typing in System Settings → Privacy & Security, then restart voice-typing."
)


class QuartzHook:
    def __init__(self, kind: str, decide: KeyDecider | MouseDecider, actions: queue.SimpleQueue) -> None:
        self._kind = kind
        self._router = TapRouter(decide, actions)
        self._thread: threading.Thread | None = None
        self._loop = None  # CFRunLoopRef of the tap thread
        self._tap = None
        self._stopping = threading.Event()
        self.installed = threading.Event()
        self.error: str | None = None

    def set_capture(self, sink: CaptureSink | None) -> None:
        self._router.capture = sink  # read once per event by the tap thread

    def start(self) -> None:
        name = "kbd-hook" if self._kind == "keyboard" else "mouse-hook"
        self._thread = threading.Thread(target=self._run, name=name, daemon=True)
        self._thread.start()

    def _mask(self, q) -> int:
        if self._kind == "keyboard":
            types = (q.kCGEventKeyDown, q.kCGEventKeyUp, q.kCGEventFlagsChanged)
        else:
            types = (q.kCGEventOtherMouseDown, q.kCGEventOtherMouseUp)
        mask = 0
        for event_type in types:
            mask |= 1 << event_type
        return mask

    def _run(self) -> None:
        try:
            import Quartz as q
        except ImportError:
            self.error = "PyObjC (pyobjc-framework-Quartz) is missing: run `uv sync`."
            log.error(self.error)
            self.installed.set()
            return
        tap = q.CGEventTapCreate(
            q.kCGSessionEventTap, q.kCGHeadInsertEventTap, q.kCGEventTapOptionDefault,
            self._mask(q), self._callback, None,
        )
        if tap is None:
            self.error = TAP_FAILED.format(kind=self._kind)
            log.error(self.error)
            self.installed.set()
            return
        self._tap = tap
        source = q.CFMachPortCreateRunLoopSource(None, tap, 0)
        self._loop = q.CFRunLoopGetCurrent()
        q.CFRunLoopAddSource(self._loop, source, q.kCFRunLoopCommonModes)
        q.CGEventTapEnable(tap, True)
        log.info("%s event tap installed", self._kind)
        self.installed.set()
        threading.Thread(target=self._watchdog, name=f"{self._kind}-tap-watchdog", daemon=True).start()
        if not self._stopping.is_set():
            q.CFRunLoopRun()  # returns when stop() or the watchdog calls CFRunLoopStop
        q.CGEventTapEnable(tap, False)
        q.CFRunLoopRemoveSource(self._loop, source, q.kCFRunLoopCommonModes)
        q.CFMachPortInvalidate(tap)
        self._tap = None
        log.info("%s event tap removed", self._kind)

    def _watchdog(self) -> None:
        from ApplicationServices import AXIsProcessTrusted

        while not self._stopping.wait(WATCHDOG_INTERVAL_S):
            if not AXIsProcessTrusted():
                self.error = "Accessibility permission was revoked: hotkeys stopped."
                log.error("%s (%s tap removed; restart voice-typing after granting it again)",
                          self.error, self._kind)
                self._stop_loop()
                return

    def _stop_loop(self) -> None:
        import Quartz as q

        tap, loop = self._tap, self._loop
        if tap is not None:
            q.CGEventTapEnable(tap, False)  # input flows untouched from now on
        if loop is not None:
            q.CFRunLoopStop(loop)

    def _callback(self, _proxy, event_type, event, _refcon):
        import Quartz as q

        try:
            if event_type in (q.kCGEventTapDisabledByTimeout, q.kCGEventTapDisabledByUserInput):
                if self._tap is not None and not self._stopping.is_set():
                    q.CGEventTapEnable(self._tap, True)
                    log.warning("%s event tap was disabled by macOS (%s); re-enabled",
                                self._kind, event_type)
                return event
            if is_own_event(q.CGEventGetIntegerValueField(event, q.kCGEventSourceUserData)):
                return event
            if self._kind == "keyboard":
                suppress = self._on_key_event(q, event_type, event)
            else:
                number = q.CGEventGetIntegerValueField(event, q.kCGMouseEventButtonNumber)
                button = keymap.button_name(number)
                if button is None:
                    return event
                suppress = self._router.on_button(button, event_type == q.kCGEventOtherMouseDown)
            return None if suppress else event
        except Exception:  # never let an exception escape into the event system
            log.exception("%s event tap callback failed", self._kind)
            return event

    def _on_key_event(self, q, event_type, event) -> bool:
        code = q.CGEventGetIntegerValueField(event, q.kCGKeyboardEventKeycode)
        flags = q.CGEventGetFlags(event)
        if event_type == q.kCGEventFlagsChanged:
            change = keymap.flags_changed(code, flags)
            if change is None:
                return False
            key, is_down = change
        else:
            key, is_down = keymap.code_to_key(code), event_type == q.kCGEventKeyDown
        return self._router.on_key(key, is_down, keymap.mods_before(flags, key, is_down))

    def stop(self) -> None:
        self._stopping.set()
        if self._thread is not None and self._thread.is_alive():
            self._stop_loop()
            self._thread.join(timeout=2)
