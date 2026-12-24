"""X11 window hints for the status overlay (Tk runs on X11 and on XWayland).

The overlay is an override-redirect window: the window manager neither decorates nor
focuses it. It is shown and hidden by mapping/unmapping (``Overlay(visibility="map")``)
because ``-alpha`` needs a compositing manager, which not every X11 desktop runs.
Click-through is not available.
"""

from __future__ import annotations

import logging
import tkinter as tk

log = logging.getLogger(__name__)


def show_overlay_window(root: tk.Tk) -> None:
    try:
        root.attributes("-type", "notification")  # X11 only; a hint for compositors
    except tk.TclError:
        log.debug("overlay: -type hint not supported")
    root.attributes("-topmost", True)
