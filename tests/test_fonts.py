"""UI font family choice: the first installed family of the chain. Pure: every OS."""

from __future__ import annotations

from voice_typing.adapters.fonts import FONT_CHAIN, pick_family


def test_windows_keeps_segoe_ui() -> None:
    assert pick_family({"Segoe UI", "Arial"}) == "Segoe UI"


def test_linux_falls_back_along_the_chain() -> None:
    assert pick_family({"DejaVu Sans", "Noto Sans"}) == "Noto Sans"
    assert pick_family({"DejaVu Sans", "FreeSans"}) == "DejaVu Sans"


def test_unknown_system_gets_tk_default() -> None:
    assert pick_family(set()) == "TkDefaultFont"


def test_chain_contains_common_linux_fonts() -> None:
    assert {"Noto Sans", "DejaVu Sans", "Liberation Sans"} <= set(FONT_CHAIN)
