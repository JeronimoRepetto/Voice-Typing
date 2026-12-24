"""Menu-bar icon (``NSStatusItem``) with the same menu as the Windows/Linux tray.

Why not pystray: AppKit objects must only be touched on the main thread, and on macOS the
main thread already runs Tk's event loop (Tk refuses any other thread there). pystray's
darwin backend calls AppKit from whatever thread updates the icon and, in ``stop``, stops
``NSApp``'s loop, which would end Tk's. Here every AppKit call is handed to the Tk thread
(``call_on_main``, i.e. ``Overlay.post_call``), and the menu actions run there too.
"""

from __future__ import annotations

import io
import logging
from collections.abc import Callable

log = logging.getLogger(__name__)

MENU_TITLES: tuple[str, ...] = (
    "Armed", "Correct with local LLM", "Only my voice", "Enroll my voice…",
    "Add more of my voice…", "Reset my voice", "Settings…", "Quit voice-typing",
)
ICON_POINTS = 18  # menu-bar icon size

_target_class = None


def _menu_target_class():
    """The Objective-C class receiving menu actions (defined once per process)."""
    global _target_class
    if _target_class is None:
        from Foundation import NSObject

        class VoiceTypingMenuTarget(NSObject):
            def menuAction_(self, sender) -> None:
                self.tray.invoke(int(sender.tag()))

            def menuNeedsUpdate_(self, menu) -> None:
                self.tray.refresh_checks(menu)

        _target_class = VoiceTypingMenuTarget
    return _target_class


class MacTray:
    def __init__(
        self,
        call_on_main: Callable[[Callable[[], None]], None],
        *,
        is_armed: Callable[[], bool],
        on_toggle: Callable[[], None],
        on_quit: Callable[[], None],
        is_llm_enabled: Callable[[], bool],
        on_toggle_llm: Callable[[], None],
        is_only_mine: Callable[[], bool],
        on_toggle_only_mine: Callable[[], None],
        on_enroll: Callable[[], None],
        on_add_voice: Callable[[], None],
        on_reset_voice: Callable[[], None],
        on_settings: Callable[[], None] | None = None,
    ) -> None:
        self._main = call_on_main
        self._actions: tuple[Callable[[], None] | None, ...] = (
            on_toggle, on_toggle_llm, on_toggle_only_mine, on_enroll, on_add_voice,
            on_reset_voice, on_settings, on_quit,
        )
        self._checks: tuple[Callable[[], bool] | None, ...] = (
            is_armed, is_llm_enabled, is_only_mine, None, None, None, None, None,
        )
        self._state = ("loading", "voice-typing: loading model…")
        self._item = None
        self._target = None
        self._images: dict[str, object] = {}

    # --- any thread -------------------------------------------------------------------------
    def start(self) -> None:
        self._main(self._build)

    def set_state(self, state: str, tooltip: str) -> None:
        self._main(lambda: self._apply(state, tooltip))

    def stop(self) -> None:
        self._main(self._remove)

    # --- main thread ------------------------------------------------------------------------
    def invoke(self, index: int) -> None:
        action = self._actions[index]
        if action is None:
            return
        try:
            action()
        except Exception:  # an exception must never reach AppKit
            log.exception("menu item %r failed", MENU_TITLES[index])

    def checked_states(self) -> tuple[bool | None, ...]:
        return tuple(None if check is None else bool(check()) for check in self._checks)

    def refresh_checks(self, menu) -> None:
        for index, checked in enumerate(self.checked_states()):
            if checked is not None:
                menu.itemWithTag_(index).setState_(1 if checked else 0)

    def _build(self) -> None:
        import AppKit

        target = _menu_target_class().alloc().init()
        target.tray = self
        self._target = target
        menu = AppKit.NSMenu.alloc().init()
        menu.setAutoenablesItems_(False)
        menu.setDelegate_(target)
        for index, title in enumerate(MENU_TITLES):
            item = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, "menuAction:", "")
            item.setTarget_(target)
            item.setTag_(index)
            item.setHidden_(self._actions[index] is None)
            if index == len(MENU_TITLES) - 1:
                menu.addItem_(AppKit.NSMenuItem.separatorItem())
            menu.addItem_(item)
        status = AppKit.NSStatusBar.systemStatusBar().statusItemWithLength_(
            AppKit.NSVariableStatusItemLength
        )
        status.setMenu_(menu)
        self._item = status
        self._apply(*self._state)
        log.info("menu-bar icon shown")

    def _ns_image(self, state: str):
        if state not in self._images:
            from AppKit import NSImage
            from Foundation import NSData

            from voice_typing.adapters.tray_icons import icon_images

            buf = io.BytesIO()
            icon_images()[state].save(buf, format="PNG")
            raw = buf.getvalue()
            image = NSImage.alloc().initWithData_(NSData.dataWithBytes_length_(raw, len(raw)))
            image.setSize_((ICON_POINTS, ICON_POINTS))
            self._images[state] = image
        return self._images[state]

    def _apply(self, state: str, tooltip: str) -> None:
        self._state = (state, tooltip)
        if self._item is None:
            return  # shown by _build
        button = self._item.button()
        button.setImage_(self._ns_image(state))
        button.setToolTip_(tooltip)

    def _remove(self) -> None:
        if self._item is not None:
            import AppKit

            AppKit.NSStatusBar.systemStatusBar().removeStatusItem_(self._item)
            self._item = None
