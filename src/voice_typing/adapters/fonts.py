"""UI font family: the first installed family of a cross-platform chain."""

from __future__ import annotations

from collections.abc import Collection

# Windows, then common Linux families, then macOS.
FONT_CHAIN: tuple[str, ...] = (
    "Segoe UI", "Noto Sans", "Cantarell", "Ubuntu", "DejaVu Sans", "Liberation Sans",
    "Helvetica Neue", "Helvetica", "Arial",
)
_cache: str | None = None


def pick_family(available: Collection[str], chain: tuple[str, ...] = FONT_CHAIN) -> str:
    """First family of ``chain`` in ``available``; Tk's default font when none is."""
    for family in chain:
        if family in available:
            return family
    return "TkDefaultFont"


def ui_family(root) -> str:
    """Family for every overlay/Settings label (needs a Tk root; computed once)."""
    global _cache
    if _cache is None:
        from tkinter import font

        _cache = pick_family(set(font.families(root)))
    return _cache
