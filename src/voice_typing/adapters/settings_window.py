"""Settings window (tkinter): rebind push-to-talk and the hotkeys by pressing them.

Thin glue. It lives on the overlay's Tk root and thread (opened through
``OverlayPort.post_call``), never on a second Tk root. The rules are in ``core.bindings``
and ``core.capture``; capturing, applying and saving belong to the backend (the app).
"""

from __future__ import annotations

import logging
import tkinter as tk
from collections.abc import Callable
from typing import Protocol

from voice_typing.core.bindings import (
    BINDING_IDS,
    BINDING_TITLES,
    DEFAULT_BINDINGS,
    DISABLE_VALUES,
    Bindings,
    binding_label,
    propose,
)
from voice_typing.adapters.fonts import ui_family
from voice_typing.core.capture import CaptureMode, CaptureResult, mode_for

log = logging.getLogger(__name__)

CAPTURE_TIMEOUT_MS = 10_000
BG, FG, MUTED, ERROR, OK = "#1e1e24", "#e8e8e8", "#9aa0a6", "#ff7b7b", "#4cd97b"

_PROMPTS = {
    CaptureMode.KEY: "Press the new push-to-talk key…",
    CaptureMode.COMBO: "Press the new combination (modifiers + key)…",
    CaptureMode.MOUSE: "Press a mouse side button…",
}
ENROLLMENT_CHOICES = (("auto", "Auto"), ("en", "English"), ("es", "Español"))
_CANCEL_TEXT = {"esc": "Cancelled.", "timeout": "No key pressed: cancelled."}


class SettingsBackend(Protocol):
    def current_bindings(self) -> Bindings: ...

    def begin_capture(self, binding_id: str, on_result: Callable[[CaptureResult], None]) -> None:
        """Start capturing; ``on_result`` runs later on the Tk thread."""

    def cancel_capture(self, reason: str) -> None: ...
    def end_capture(self) -> None: ...

    def apply_bindings(self, bindings: Bindings) -> str | None:
        """Apply live and save; returns a user-facing warning, or ``None``."""

    def current_enrollment_setting(self) -> str:
        """``"auto"``, ``"en"`` or ``"es"``."""

    def set_enrollment_language(self, value: str) -> str | None:
        """Apply live and save; returns a user-facing warning, or ``None``."""


class SettingsWindow:
    def __init__(self, backend: SettingsBackend) -> None:
        self._backend = backend
        self._win: tk.Toplevel | None = None
        self._values: dict[str, tk.Label] = {}
        self._buttons: list[tk.Button] = []
        self._status: tk.Label | None = None
        self._enroll_var: tk.StringVar | None = None
        self._capturing: str | None = None
        self._timeout_job: str | None = None

    # --- Tk thread only -------------------------------------------------------------------
    def show(self, root: tk.Misc) -> None:
        if self._win is not None and self._win.winfo_exists():
            self._win.deiconify()
            self._win.lift()
            self._win.focus_force()
            return
        self._build(root)

    def _build(self, root: tk.Misc) -> None:
        win = tk.Toplevel(root, bg=BG, padx=16, pady=14)
        self._win = win
        win.title("voice-typing settings")
        win.resizable(False, False)
        win.attributes("-topmost", True)
        win.protocol("WM_DELETE_WINDOW", self.close)
        self._buttons = []
        family = ui_family(root)
        text_font = (family, 10)
        tk.Label(win, text="Key bindings", bg=BG, fg=FG, font=(family, 12, "bold")).grid(
            row=0, column=0, columnspan=4, sticky="w", pady=(0, 10)
        )
        for row, binding_id in enumerate(BINDING_IDS, start=1):
            tk.Label(win, text=BINDING_TITLES[binding_id], bg=BG, fg=MUTED, font=text_font).grid(
                row=row, column=0, sticky="w", padx=(0, 14), pady=3
            )
            value = tk.Label(win, text="", bg=BG, fg=FG, font=(family, 10, "bold"), width=22, anchor="w")
            value.grid(row=row, column=1, sticky="w")
            self._values[binding_id] = value
            change = tk.Button(win, text="Change", width=8, command=lambda b=binding_id: self._change(b))
            change.grid(row=row, column=2, padx=4)
            self._buttons.append(change)
            if binding_id in DISABLE_VALUES:
                disable = tk.Button(win, text="Disable", width=8, command=lambda b=binding_id: self._disable(b))
                disable.grid(row=row, column=3)
                self._buttons.append(disable)
        lang_row = len(BINDING_IDS) + 1
        tk.Label(win, text="Enrollment language", bg=BG, fg=MUTED, font=text_font).grid(
            row=lang_row, column=0, sticky="w", padx=(0, 14), pady=(10, 3)
        )
        choices = tk.Frame(win, bg=BG)
        choices.grid(row=lang_row, column=1, columnspan=3, sticky="w", pady=(10, 3))
        self._enroll_var = tk.StringVar(master=win, value=self._backend.current_enrollment_setting())
        for value, text in ENROLLMENT_CHOICES:
            button = tk.Radiobutton(
                choices, text=text, value=value, variable=self._enroll_var, command=self._set_enrollment,
                bg=BG, fg=FG, selectcolor=BG, activebackground=BG, activeforeground=FG, font=text_font,
            )
            button.pack(side="left", padx=(0, 10))
            self._buttons.append(button)
        self._status = tk.Label(
            win, text="Press Change, then the new key. Esc cancels.", bg=BG, fg=MUTED,
            font=text_font, wraplength=460, justify="left", anchor="w",
        )
        self._status.grid(row=len(BINDING_IDS) + 2, column=0, columnspan=4, sticky="we", pady=(12, 8))
        footer = tk.Frame(win, bg=BG)
        footer.grid(row=len(BINDING_IDS) + 3, column=0, columnspan=4, sticky="e")
        reset = tk.Button(footer, text="Reset to defaults", command=self._reset)
        reset.pack(side="left", padx=4)
        self._buttons.append(reset)
        tk.Button(footer, text="Close", width=8, command=self.close).pack(side="left")
        self._refresh()
        win.update_idletasks()
        x = (win.winfo_screenwidth() - win.winfo_reqwidth()) // 2
        y = (win.winfo_screenheight() - win.winfo_reqheight()) // 3
        win.geometry(f"+{x}+{y}")
        win.focus_force()

    def _refresh(self) -> None:
        bindings = self._backend.current_bindings()
        for binding_id, label in self._values.items():
            label.configure(text=binding_label(binding_id, bindings))

    def _say(self, text: str, color: str = MUTED) -> None:
        if self._status is not None:
            self._status.configure(text=text, fg=color)

    def _set_busy(self, busy: bool) -> None:
        for button in self._buttons:
            button.configure(state="disabled" if busy else "normal")

    def _change(self, binding_id: str) -> None:
        if self._capturing is not None:
            return
        self._capturing = binding_id
        self._set_busy(True)
        self._values[binding_id].configure(fg=OK)
        self._say(f"{_PROMPTS[mode_for(binding_id)]} (Esc cancels)", OK)
        self._timeout_job = self._win.after(CAPTURE_TIMEOUT_MS, lambda: self._backend.cancel_capture("timeout"))
        self._backend.begin_capture(binding_id, self._on_capture)

    def _on_capture(self, result: CaptureResult) -> None:
        binding_id, self._capturing = self._capturing, None
        if self._timeout_job is not None and self._win is not None and self._win.winfo_exists():
            self._win.after_cancel(self._timeout_job)
        self._timeout_job = None
        if self._win is None or not self._win.winfo_exists() or binding_id is None:
            return
        self._set_busy(False)
        self._values[binding_id].configure(fg=FG)
        if result.cancelled:
            self._say(_CANCEL_TEXT.get(result.reason, "Cancelled."))
            return
        self._propose(binding_id, result.value, result.mods)

    def _disable(self, binding_id: str) -> None:
        self._propose(binding_id, DISABLE_VALUES[binding_id], frozenset())

    def _propose(self, binding_id: str, value: str, mods: frozenset[str]) -> None:
        proposal = propose(self._backend.current_bindings(), binding_id, value, mods)
        if proposal.bindings is None:
            self._say(proposal.error or "Not accepted.", ERROR)
            return
        self._apply(
            proposal.bindings,
            f"{BINDING_TITLES[binding_id]}: {binding_label(binding_id, proposal.bindings)}. Saved.",
        )

    def _set_enrollment(self) -> None:
        if self._enroll_var is None:
            return
        value = self._enroll_var.get()
        warning = self._backend.set_enrollment_language(value)
        label = dict(ENROLLMENT_CHOICES)[value]
        if warning:
            self._say(warning, ERROR)
        else:
            self._say(f"Enrollment language: {label}. Saved.", OK)

    def _reset(self) -> None:
        self._apply(DEFAULT_BINDINGS, "Defaults restored. Saved.")

    def _apply(self, bindings: Bindings, done: str) -> None:
        warning = self._backend.apply_bindings(bindings)
        self._refresh()
        if warning:
            self._say(warning, ERROR)
        else:
            self._say(done, OK)

    def close(self) -> None:
        if self._timeout_job is not None and self._win is not None:
            self._win.after_cancel(self._timeout_job)
        self._timeout_job = None
        self._capturing = None
        self._backend.end_capture()
        if self._win is not None:
            self._win.destroy()
        self._win = None
        self._values = {}
        self._buttons = []
        self._enroll_var = None
