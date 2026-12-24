"""The Windows adapter's key-name <-> virtual-key table. Pure: runs on every OS."""

from __future__ import annotations

import pytest

from voice_typing.core.keys import KEY_NAMES, MODIFIER_GROUPS, parse_key
from voice_typing.platform.windows.keymap import (
    MODIFIER_VKS,
    key_to_vk,
    mods_from_vks,
    vk_to_key,
)


@pytest.mark.parametrize(
    ("name", "vk"),
    [
        ("left_shift", 0xA0), ("right_shift", 0xA1),
        ("left_ctrl", 0xA2), ("right_ctrl", 0xA3),
        ("left_alt", 0xA4), ("right_alt", 0xA5),
        ("left_win", 0x5B), ("right_win", 0x5C),
        ("caps_lock", 0x14), ("scroll_lock", 0x91), ("pause", 0x13),
        ("esc", 0x1B), ("space", 0x20), ("enter", 0x0D), ("tab", 0x09),
        ("f1", 0x70), ("f13", 0x7C), ("f24", 0x87),
        ("0", 0x30), ("9", 0x39), ("a", 0x41), ("z", 0x5A),
    ],
)
def test_names_map_to_the_same_vks_as_before(name: str, vk: int) -> None:
    assert key_to_vk(name) == vk
    assert vk_to_key(vk) == name


def test_every_core_key_has_a_vk_and_round_trips() -> None:
    for name in KEY_NAMES:
        assert vk_to_key(key_to_vk(name)) == name


def test_config_aliases_resolve_to_the_same_vk() -> None:
    assert key_to_vk(parse_key("Escape")) == 0x1B


def test_unknown_vks_get_distinct_names_that_match_no_config_key() -> None:
    oem = vk_to_key(0xBA)
    assert oem == "vk_ba"
    assert oem not in KEY_NAMES
    assert vk_to_key(0xBB) != oem


def test_modifier_vks_become_key_names() -> None:
    assert set(MODIFIER_VKS) == {0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0x5B, 0x5C}
    assert mods_from_vks([0xA3, 0xA4]) == frozenset({"right_ctrl", "left_alt"})
    assert set().union(*MODIFIER_GROUPS.values()) == {vk_to_key(vk) for vk in MODIFIER_VKS}
