"""Key names (``core.keys``) <-> Windows virtual-key codes. Pure data, no Win32 calls."""

from __future__ import annotations

from collections.abc import Iterable

from voice_typing.core.keys import KEY_NAMES

KEY_TO_VK: dict[str, int] = {
    "left_shift": 0xA0, "right_shift": 0xA1,
    "left_ctrl": 0xA2, "right_ctrl": 0xA3,
    "left_alt": 0xA4, "right_alt": 0xA5,
    "left_win": 0x5B, "right_win": 0x5C,
    "caps_lock": 0x14, "scroll_lock": 0x91, "pause": 0x13,
    "esc": 0x1B, "space": 0x20, "enter": 0x0D, "tab": 0x09,
}
KEY_TO_VK.update({f"f{i}": 0x70 + i - 1 for i in range(1, 25)})
KEY_TO_VK.update({str(d): 0x30 + d for d in range(10)})
KEY_TO_VK.update({chr(c): c - 32 for c in range(ord("a"), ord("z") + 1)})
assert set(KEY_TO_VK) == KEY_NAMES, "keymap out of sync with core.keys"

VK_TO_KEY: dict[int, str] = {vk: name for name, vk in KEY_TO_VK.items()}

# Left/right modifier VKs, as a low-level hook reports them.
MODIFIER_VKS: tuple[int, ...] = (0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0x5B, 0x5C)


def key_to_vk(name: str) -> int:
    return KEY_TO_VK[name]


def vk_to_key(vk: int) -> str:
    """VK -> key name; VKs the model does not know get ``vk_xx``, which no config key matches."""
    return VK_TO_KEY.get(vk) or f"vk_{vk:02x}"


def mods_from_vks(vks: Iterable[int]) -> frozenset[str]:
    return frozenset(vk_to_key(vk) for vk in vks)
