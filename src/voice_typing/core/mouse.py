"""Mouse side-button model. Pure: logical events and the config value.

Each platform adapter maps its raw mouse events to ``MouseEvent`` (see
``voice_typing.platform.windows.mouse_events``).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

log = logging.getLogger(__name__)

VALID_BUTTONS = ("x1", "x2", "none")


@dataclass(frozen=True)
class MouseEvent:
    button: str  # "x1" or "x2"
    is_down: bool


def normalize_button(value: str) -> str:
    """Config value -> "x1" | "x2" | "none". Unknown values warn and disable the trigger."""
    name = value.strip().lower()
    if name in VALID_BUTTONS:
        return name
    log.warning("unknown ptt_mouse_button %r (use x1, x2 or none); mouse trigger disabled", value)
    return "none"
