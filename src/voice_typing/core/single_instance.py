"""Single-instance decision. Pure.

The app holds one OS-level lock per name below (a named mutex on Windows). The legacy
name belongs to builds from before the rename (voice-typer): holding both means an old
build and a new one can never run side by side and fight over the global hotkeys,
whichever starts first.
"""

from __future__ import annotations

from collections.abc import Iterable

INSTANCE_NAMES = (
    "voice-typing",
    "voice-typer",  # legacy compatibility: pre-rename builds
)


def may_start(already_exists: Iterable[bool]) -> bool:
    """``True`` iff none of the lock names was already held by another process."""
    return not any(already_exists)
