"""Cocoa window settings for the Tk status overlay on macOS.

- The process becomes an "accessory" app: no Dock icon, no menu bar of its own, and
  showing the overlay never activates it (focus stays in the app you dictate into).
- The overlay window floats at status-bar level on every Space (also over full-screen
  apps) and lets clicks through (``ignoresMouseEvents``).

Tk on macOS (Aqua) draws ``-alpha`` itself, so the overlay is mapped once and faded like
on Windows (``Overlay(visibility="alpha")``). Must run on the main (Tk) thread.
"""

from __future__ import annotations

import logging
import tkinter as tk

log = logging.getLogger(__name__)


def show_overlay_window(root: tk.Tk) -> None:
    app = None
    try:
        import AppKit

        app = AppKit.NSApplication.sharedApplication()  # Tk's own NSApplication
        app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)
    except Exception:  # noqa: BLE001 - cosmetic: the overlay still works without it
        log.warning("overlay: could not make voice-typing an accessory app", exc_info=True)
    root.attributes("-alpha", 0.0)
    root.attributes("-topmost", True)
    root.deiconify()
    root.update_idletasks()
    if app is None:
        return
    try:
        behavior = (
            AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces
            | AppKit.NSWindowCollectionBehaviorStationary
            | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary
            | AppKit.NSWindowCollectionBehaviorIgnoresCycle
        )
        for window in app.windows():  # only the overlay exists at this point
            window.setIgnoresMouseEvents_(True)
            window.setLevel_(AppKit.NSStatusWindowLevel)
            window.setCollectionBehavior_(behavior)
            window.setHidesOnDeactivate_(False)
    except Exception:  # noqa: BLE001
        log.warning("overlay: could not set the window level / click-through", exc_info=True)
