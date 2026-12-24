"""Always-on-top, click-through, non-activating status overlay (tkinter).

The OS-specific part (window styles that keep it on top, click-through and from stealing
focus) is injected as ``show_window`` by the platform adapter. ``visibility`` says how it
appears: ``"alpha"`` (mapped once, faded in and out; Windows) or ``"map"`` (mapped and
unmapped; X11, where ``-alpha`` needs a compositing manager).

All Tk calls happen on the thread that runs ``mainloop``; other threads talk to it
through ``post_*`` methods, which only enqueue.
"""

from __future__ import annotations

import logging
import queue
import tkinter as tk
from collections.abc import Callable

from voice_typing.adapters.fonts import ui_family

log = logging.getLogger(__name__)

BG = "#1e1e24"
COLORS = {
    "listening": "#ff5c5c",
    "busy": "#f0b429",
    "ok": "#4cd97b",
    "muted": "#9aa0a6",
}
MAX_PARTIAL_CHARS = 220


class Overlay:
    def __init__(
        self, hide_after: float, show_window: Callable[[tk.Tk], None], visibility: str = "alpha"
    ) -> None:
        self._show_window = show_window
        self._visibility = visibility
        self._hide_after_ms = int(hide_after * 1000)
        self._queue: queue.SimpleQueue = queue.SimpleQueue()
        self._hide_job: str | None = None
        self._root: tk.Tk | None = None

    # --- thread-safe API --------------------------------------------------
    def post_status(self, text: str, tone: str = "muted", *, sticky: bool = True) -> None:
        """Show ``text``. Non-sticky statuses auto-hide after ``hide_after``."""
        self._queue.put(("status", text, tone, sticky))

    def post_partial(self, text: str) -> None:
        self._queue.put(("partial", text))

    def post_script(self, text: str) -> None:
        """Show a long text in full (no truncation), e.g. the enrollment text to read aloud."""
        self._queue.put(("script", text))

    def post_hide(self) -> None:
        self._queue.put(("hide",))

    def post_quit(self) -> None:
        self._queue.put(("quit",))

    def post_call(self, fn: Callable[[tk.Misc], None]) -> None:
        """Run ``fn(root)`` on the Tk thread (other windows share this one Tk root)."""
        self._queue.put(("call", fn))

    # --- Tk thread ----------------------------------------------------------
    def build(self) -> None:
        root = tk.Tk()
        self._root = root
        root.withdraw()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.configure(bg=BG)
        frame = tk.Frame(root, bg=BG, padx=18, pady=10)
        frame.pack(fill="both", expand=True)
        family = ui_family(root)
        self._status = tk.Label(frame, text="", bg=BG, fg=COLORS["muted"], font=(family, 12, "bold"))
        self._status.pack(anchor="w")
        self._partial = tk.Label(
            frame, text="", bg=BG, fg="#e8e8e8", font=(family, 11),
            wraplength=640, justify="left",
        )
        self._partial.pack(anchor="w")
        root.update_idletasks()
        self._show_window(root)  # mapped once, transparent, never activated
        self._place()
        root.after(30, self._pump)

    def _place(self) -> None:
        root = self._root
        root.update_idletasks()
        w = max(root.winfo_reqwidth(), 260)
        h = root.winfo_reqheight()
        x = (root.winfo_screenwidth() - w) // 2
        y = root.winfo_screenheight() - h - 110  # above the taskbar
        root.geometry(f"{w}x{h}+{x}+{y}")

    def _pump(self) -> None:
        try:
            while True:
                msg = self._queue.get_nowait()
                if msg[0] == "quit":
                    self._root.quit()
                    return
                try:
                    self._handle(msg)
                except Exception:  # never stop the pump: the overlay must keep working
                    log.exception("overlay message %s failed", msg[0])
        except queue.Empty:
            pass
        self._root.after(30, self._pump)

    def _handle(self, msg: tuple) -> None:
        kind = msg[0]
        if kind == "status":
            _, text, tone, sticky = msg
            self._status.configure(text=text, fg=COLORS.get(tone, COLORS["muted"]))
            if tone == "listening":
                self._partial.configure(text="")
            self._show(auto_hide=not sticky)
        elif kind == "partial":
            text = msg[1]
            if len(text) > MAX_PARTIAL_CHARS:
                text = "…" + text[-MAX_PARTIAL_CHARS:]
            self._partial.configure(text=text)
            self._place()
        elif kind == "script":
            self._partial.configure(text=msg[1])
            self._place()
        elif kind == "hide":
            self._hide()
        elif kind == "call":
            msg[1](self._root)

    def _show(self, *, auto_hide: bool) -> None:
        if self._hide_job is not None:
            self._root.after_cancel(self._hide_job)
            self._hide_job = None
        self._place()
        if self._visibility == "map":
            self._root.deiconify()
            self._root.lift()
        self._root.attributes("-alpha", 0.92)
        if auto_hide:
            self._hide_job = self._root.after(self._hide_after_ms, self._hide)

    def _hide(self) -> None:
        self._hide_job = None
        if self._visibility == "map":
            self._root.withdraw()
        else:
            self._root.attributes("-alpha", 0.0)
        self._partial.configure(text="")

    def mainloop(self) -> None:
        self._root.mainloop()
        self._root.destroy()
