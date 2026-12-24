"""packaging/linux-deps.toml stays machine-readable for the installer. Pure: every OS."""

from __future__ import annotations

import tomllib
from pathlib import Path

DEPS = Path(__file__).resolve().parents[1] / "packaging" / "linux-deps.toml"


def test_every_distro_lists_every_group() -> None:
    data = tomllib.loads(DEPS.read_text(encoding="utf-8"))
    assert set(data) == {"debian", "fedora", "arch"}
    for distro in data.values():
        assert distro["install"].startswith("sudo ")
        for group in ("required", "x11", "wayland", "tray"):
            assert distro[group] and all(isinstance(p, str) for p in distro[group])


def test_packages_named_in_error_messages_are_listed() -> None:
    from voice_typing.platform.linux.inject_plan import PACKAGES

    data = tomllib.loads(DEPS.read_text(encoding="utf-8"))
    listed = set(data["debian"]["x11"]) | set(data["debian"]["wayland"])
    assert set(PACKAGES.values()) - {"xsel"} <= listed
