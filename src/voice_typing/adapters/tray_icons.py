"""Tray / menu-bar icon images (Pillow), shared by the pystray tray and the macOS status item."""

from __future__ import annotations

from PIL import Image, ImageDraw

STATE_COLORS = {
    "loading": "#f0b429",
    "disarmed": "#7a7f87",
    "armed": "#4cd97b",
    "recording": "#ff5c5c",
    "error": "#8b1e1e",
    "paused": "#4a8fe7",  # another tool holds the GPU lock (meeting in progress)
}


def _icon_image(color: str) -> Image.Image:
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((4, 4, 60, 60), fill=color)
    # Simple microphone glyph.
    d.rounded_rectangle((24, 12, 40, 38), radius=8, fill="white")
    d.arc((18, 22, 46, 46), start=0, end=180, fill="white", width=3)
    d.line((32, 46, 32, 53), fill="white", width=3)
    return img


def _paused_image(color: str) -> Image.Image:
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((4, 4, 60, 60), fill=color)
    d.rectangle((21, 17, 28, 47), fill="white")  # pause bars instead of the microphone
    d.rectangle((36, 17, 43, 47), fill="white")
    return img


def icon_images() -> dict[str, Image.Image]:
    """State name -> icon (pause bars for ``paused``, a microphone otherwise)."""
    images = {k: _icon_image(c) for k, c in STATE_COLORS.items()}
    images["paused"] = _paused_image(STATE_COLORS["paused"])
    return images
