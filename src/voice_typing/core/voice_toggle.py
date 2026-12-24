"""Rule for the "Only my voice" global hotkey. Pure: no I/O, no UI."""

from __future__ import annotations

from dataclasses import dataclass

ENROLL_FIRST_NOTICE = "Enroll your voice first (tray → Enroll my voice…)"


@dataclass(frozen=True)
class VoiceToggleResult:
    only_mine: bool  # the preference after the press
    notice: str  # overlay text
    changed: bool  # False: nothing to persist or refresh


def flip_only_mine(current: bool, *, has_voiceprint: bool) -> VoiceToggleResult:
    """Flip the preference. Unlike the tray item, turning it on without a voiceprint never
    starts the enrollment (a hotkey must not open a 2-minute mic session): it stays off."""
    if current:
        return VoiceToggleResult(False, "Only my voice: OFF", True)
    if not has_voiceprint:
        return VoiceToggleResult(False, ENROLL_FIRST_NOTICE, False)
    return VoiceToggleResult(True, "Only my voice: ON", True)
