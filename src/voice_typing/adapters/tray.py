"""System tray icon (pystray). Color = state (pause bars when paused); menu = Armed, LLM correction, Only my voice, Enroll / Add more / Reset my voice, Settings, Quit."""

from __future__ import annotations

from collections.abc import Callable

import pystray

from voice_typing.adapters.tray_icons import STATE_COLORS, icon_images

__all__ = ["STATE_COLORS", "Tray"]


class Tray:
    def __init__(
        self,
        is_armed: Callable[[], bool],
        on_toggle: Callable[[], None],
        on_quit: Callable[[], None],
        is_llm_enabled: Callable[[], bool],
        on_toggle_llm: Callable[[], None],
        *,
        is_only_mine: Callable[[], bool],
        on_toggle_only_mine: Callable[[], None],
        on_enroll: Callable[[], None],
        on_add_voice: Callable[[], None],
        on_reset_voice: Callable[[], None],
        on_settings: Callable[[], None] | None = None,
    ) -> None:
        self._images = icon_images()
        menu = pystray.Menu(
            pystray.MenuItem("Armed", lambda: on_toggle(), checked=lambda _: is_armed(), default=True),
            pystray.MenuItem(
                "Correct with local LLM", lambda: on_toggle_llm(), checked=lambda _: is_llm_enabled()
            ),
            pystray.MenuItem(
                "Only my voice", lambda: on_toggle_only_mine(), checked=lambda _: is_only_mine()
            ),
            pystray.MenuItem("Enroll my voice…", lambda: on_enroll()),
            pystray.MenuItem("Add more of my voice…", lambda: on_add_voice()),
            pystray.MenuItem("Reset my voice", lambda: on_reset_voice()),
            pystray.MenuItem(
                "Settings…", lambda: on_settings(), visible=on_settings is not None
            ),
            pystray.MenuItem("Quit", lambda: on_quit()),
        )
        self._icon = pystray.Icon("voice-typing", self._images["loading"], "voice-typing: loading model…", menu)

    def start(self) -> None:
        self._icon.run_detached()

    def set_state(self, state: str, tooltip: str) -> None:
        self._icon.icon = self._images[state]
        self._icon.title = tooltip[:127]
        self._icon.update_menu()

    def stop(self) -> None:
        self._icon.stop()
