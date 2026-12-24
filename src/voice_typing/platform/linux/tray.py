"""Linux tray: pystray, degrading gracefully.

pystray picks AppIndicator or GTK when PyGObject (``gi``) is importable, else its Xorg
backend (XEmbed tray icon, no menu: a click toggles Armed). Without a tray (GNOME without
the AppIndicator extension, WSLg) the app runs without an icon; ``voice-typing --settings``
and ``--quit`` reach it through the control socket.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

log = logging.getLogger(__name__)

NO_MENU_HINT = (
    "use `voice-typing --settings` and `voice-typing --quit`; for the full tray menu install "
    "PyGObject and an AppIndicator library (see README, Linux)"
)


def tray_plan(backend: str, xembed_tray: bool) -> tuple[bool, str | None]:
    """``(show the icon, warning)`` for a pystray backend and whether an XEmbed tray runs."""
    if backend == "appindicator":
        return True, None
    if backend in ("gtk", "xorg") and not xembed_tray:
        return False, f"no system tray found: running without a tray icon; {NO_MENU_HINT}"
    if backend == "xorg":
        return True, f"tray icon without menu (pystray Xorg backend; a click toggles Armed): {NO_MENU_HINT}"
    if backend == "gtk":
        return True, None
    return False, f"tray backend {backend!r} unavailable: running without a tray icon; {NO_MENU_HINT}"


def xembed_tray_present() -> bool:
    try:
        from Xlib import X, display

        disp = display.Display()
    except Exception:  # noqa: BLE001
        return False
    try:
        atom = disp.intern_atom(f"_NET_SYSTEM_TRAY_S{disp.get_default_screen()}")
        return disp.get_selection_owner(atom) != X.NONE
    except Exception:  # noqa: BLE001
        return False
    finally:
        disp.close()


class NullTray:
    def start(self) -> None:
        pass

    def set_state(self, state: str, tooltip: str) -> None:
        pass

    def stop(self) -> None:
        pass


class SafeTray:
    """A tray failure is logged once and never reaches the app."""

    def __init__(self, tray) -> None:
        self._tray = tray
        self._failed = False

    def _call(self, name: str, *args) -> None:
        if self._failed:
            return
        try:
            getattr(self._tray, name)(*args)
        except Exception:  # noqa: BLE001
            self._failed = True
            log.warning("tray %s failed; continuing without a tray icon", name, exc_info=True)

    def start(self) -> None:
        self._call("start")

    def set_state(self, state: str, tooltip: str) -> None:
        self._call("set_state", state, tooltip)

    def stop(self) -> None:
        self._call("stop")


def make_tray(**callbacks: Callable):
    try:
        import pystray

        backend = pystray.Icon.__module__.rsplit(".", 1)[-1].lstrip("_")
    except Exception as exc:  # noqa: BLE001 - e.g. no display for the Xorg backend
        log.warning("tray unavailable (%s): running without a tray icon; %s", exc, NO_MENU_HINT)
        return NullTray()
    show, warning = tray_plan(backend, xembed_tray_present() if backend != "appindicator" else True)
    log.info("tray backend: pystray %s", backend)
    if warning:
        log.warning("%s", warning)
    if not show:
        return NullTray()
    try:
        from voice_typing.adapters.tray import Tray

        return SafeTray(Tray(**callbacks))
    except Exception as exc:  # noqa: BLE001
        log.warning("tray unavailable (%s): running without a tray icon; %s", exc, NO_MENU_HINT)
        return NullTray()
