"""Text injection: type it (where the platform can) or clipboard swap + paste shortcut
(+ Enter), always restoring the clipboard.

Pure orchestration over small ports so the ordering is unit-testable.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol


class InjectionError(RuntimeError):
    """Text could not be injected (missing tool, tool failed). The message is user-facing."""


class ClipboardPort(Protocol):
    def snapshot(self) -> object: ...
    def set_text(self, text: str) -> None: ...
    def restore(self, snap: object) -> None: ...


class KeysPort(Protocol):
    def release_modifiers(self) -> None: ...
    def paste(self) -> None: ...
    def enter(self) -> None: ...


class TyperPort(Protocol):
    def type_text(self, text: str) -> bool:
        """Type ``text`` as keystrokes; ``False`` = cannot type it here (use the clipboard)."""


def paste_text(
    text: str,
    *,
    clipboard: ClipboardPort,
    keys: KeysPort,
    sleep: Callable[[float], None],
    auto_enter: bool,
    enter_delay: float,
    restore_delay: float,
) -> None:
    snap = clipboard.snapshot()
    try:
        clipboard.set_text(text)
        # The push-to-talk key may still be logically down; Ctrl+V must be clean.
        keys.release_modifiers()
        keys.paste()
        if auto_enter:
            sleep(enter_delay)
            keys.enter()
        # The target app reads the clipboard asynchronously after Ctrl+V.
        sleep(restore_delay)
    finally:
        clipboard.restore(snap)


def inject_text(
    text: str,
    *,
    typer: TyperPort | None,
    clipboard: ClipboardPort,
    keys: KeysPort,
    sleep: Callable[[float], None],
    auto_enter: bool,
    enter_delay: float,
    restore_delay: float,
) -> str:
    """Type ``text`` when ``typer`` can, else paste it; returns ``"typed"`` or ``"pasted"``."""
    if typer is not None:
        keys.release_modifiers()
        if typer.type_text(text):
            if auto_enter:
                sleep(enter_delay)
                keys.enter()
            return "typed"
    paste_text(
        text, clipboard=clipboard, keys=keys, sleep=sleep, auto_enter=auto_enter,
        enter_delay=enter_delay, restore_delay=restore_delay,
    )
    return "pasted"
