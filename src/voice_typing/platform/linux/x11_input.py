"""Fallback global hooks over the X11 RECORD extension (python-xlib), for users who are not
in the ``input`` group.

It sees what the X server sees: every X11 app on an X11 session, but on Wayland only the
keys typed into XWayland windows. Like evdev, it observes and cannot swallow events. XTest
input (xdotool) is recorded too, so the injection guard hides the app's own keystrokes.
"""

from __future__ import annotations

import logging
import queue
import threading

from voice_typing.platform.linux.guard import InjectionGuard
from voice_typing.platform.linux.keymap import x_button_name, x_keycode_to_key
from voice_typing.platform.linux.routing import KeyRouter, MouseRouter
from voice_typing.platform.ports import CaptureSink, KeyDecider, MouseDecider

log = logging.getLogger(__name__)


def record_available() -> bool:
    """An X display is reachable and offers RECORD."""
    try:
        from Xlib import display

        disp = display.Display()
    except Exception:  # noqa: BLE001 - no display, no python-xlib, connection refused...
        return False
    try:
        return disp.has_extension("RECORD")
    finally:
        disp.close()


def active_window_class() -> str | None:
    """WM_CLASS class of the focused X11 window (``_NET_ACTIVE_WINDOW``), or ``None``."""
    try:
        from Xlib import X, display

        disp = display.Display()
    except Exception:  # noqa: BLE001
        return None
    try:
        root = disp.screen().root
        prop = root.get_full_property(disp.intern_atom("_NET_ACTIVE_WINDOW"), X.AnyPropertyType)
        if not prop or not prop.value or not prop.value[0]:
            return None
        window = disp.create_resource_object("window", prop.value[0])
        wm_class = window.get_wm_class()
        return wm_class[1] if wm_class else None
    except Exception:  # noqa: BLE001 - window gone, bad match...
        return None
    finally:
        disp.close()


class XRecordHook:
    def __init__(
        self,
        kind: str,
        decide: KeyDecider | MouseDecider,
        actions: queue.SimpleQueue,
        guard: InjectionGuard | None = None,
    ) -> None:
        self._kind = kind
        self._router: KeyRouter | MouseRouter = (
            KeyRouter(decide, actions, guard) if kind == "keyboard" else MouseRouter(decide, actions, guard)
        )
        self._thread: threading.Thread | None = None
        self._ctrl = None  # display used to disable the context from another thread
        self._ctx = None
        self.installed = threading.Event()
        self.error: str | None = None

    def set_capture(self, sink: CaptureSink | None) -> None:
        self._router.capture = sink

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name=f"xrecord-{self._kind}", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        from Xlib import X, display
        from Xlib.ext import record

        try:
            self._ctrl = display.Display()
            data = display.Display()
            first, last = (
                (X.KeyPress, X.KeyRelease) if self._kind == "keyboard" else (X.ButtonPress, X.ButtonRelease)
            )
            self._ctx = data.record_create_context(0, [record.AllClients], [{
                "core_requests": (0, 0), "core_replies": (0, 0),
                "ext_requests": (0, 0, 0, 0), "ext_replies": (0, 0, 0, 0),
                "delivered_events": (0, 0), "device_events": (first, last),
                "errors": (0, 0), "client_started": False, "client_died": False,
            }])
        except Exception as exc:  # noqa: BLE001
            self.error = f"X11 RECORD hook failed: {exc}"
            log.error(self.error)
            self.installed.set()
            return
        log.info("%s hook installed (X11 RECORD)", self._kind)
        self.installed.set()
        try:
            data.record_enable_context(self._ctx, lambda reply: self._on_reply(data, reply))  # blocks
        except Exception:  # noqa: BLE001
            log.exception("%s hook (X11 RECORD) stopped", self._kind)
        finally:
            try:
                data.record_free_context(self._ctx)
                data.close()
            except Exception:  # noqa: BLE001
                pass
            log.info("%s hook removed", self._kind)

    def _on_reply(self, disp, reply) -> None:
        from Xlib import X
        from Xlib.ext import record
        from Xlib.protocol import rq

        if reply.category != record.FromServer or reply.client_swapped or not reply.data:
            return
        data = reply.data
        while len(data):
            event, data = rq.EventField(None).parse_binary_value(data, disp.display, None, None)
            try:
                if event.type in (X.KeyPress, X.KeyRelease):
                    self._router.on_key(x_keycode_to_key(event.detail), event.type == X.KeyPress)
                elif event.type in (X.ButtonPress, X.ButtonRelease):
                    button = x_button_name(event.detail)
                    if button is not None:
                        self._router.on_button(button, event.type == X.ButtonPress)
            except Exception:  # noqa: BLE001 - a failing decide must not stop the hook
                log.exception("%s hook callback failed", self._kind)

    def stop(self) -> None:
        if self._ctrl is not None and self._ctx is not None:
            try:
                self._ctrl.record_disable_context(self._ctx)
                self._ctrl.flush()
            except Exception:  # noqa: BLE001
                pass
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2)
        if self._ctrl is not None:
            try:
                self._ctrl.close()
            except Exception:  # noqa: BLE001
                pass
            self._ctrl = None
