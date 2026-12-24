"""Raw WH_MOUSE_LL fields -> logical side-button events. Pure, no Win32 calls."""

from __future__ import annotations

from voice_typing.core.mouse import MouseEvent

WM_XBUTTONDOWN = 0x020B
WM_XBUTTONUP = 0x020C
LLMHF_INJECTED = 0x01
XBUTTON1, XBUTTON2 = 1, 2

BUTTON_NAMES = {XBUTTON1: "x1", XBUTTON2: "x2"}


def parse_mouse_event(message: int, mouse_data: int, flags: int) -> MouseEvent | None:
    """Map a low-level mouse message to an X-button event; ``None`` = not ours.

    Injected events (our own SendInput, other tools) are ignored.
    """
    if message not in (WM_XBUTTONDOWN, WM_XBUTTONUP) or flags & LLMHF_INJECTED:
        return None
    button = BUTTON_NAMES.get((mouse_data >> 16) & 0xFFFF)
    if button is None:
        return None
    return MouseEvent(button, message == WM_XBUTTONDOWN)
