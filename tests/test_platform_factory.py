"""Platform factory selection and the not-yet-implemented adapters. Pure: every OS."""

from __future__ import annotations

import sys

import pytest

from voice_typing import platform
from voice_typing.platform import PlatformNotSupportedError, select_backend


@pytest.mark.parametrize(
    ("sys_platform", "backend"),
    [("win32", "windows"), ("linux", "linux"), ("darwin", "macos"), ("freebsd14", None)],
)
def test_select_backend(sys_platform: str, backend: str | None) -> None:
    assert select_backend(sys_platform) == backend


def test_macos_gets_its_own_adapters() -> None:
    from voice_typing.platform.darwin.backend import MacPlatform

    plat = platform.get("darwin")
    assert isinstance(plat, MacPlatform)
    assert plat.name == "macos"
    assert plat.prepare_gpu_runtime() == []  # no CUDA on macOS


def test_linux_gets_its_own_adapters() -> None:
    from voice_typing.platform.linux.backend import LinuxPlatform

    plat = platform.get("linux")
    assert isinstance(plat, LinuxPlatform)
    assert plat.name == "linux"


def test_unknown_platform_is_reported() -> None:
    plat = platform.get("freebsd14")
    with pytest.raises(PlatformNotSupportedError, match="freebsd14"):
        plat.ensure_supported()


def test_linux_knows_its_gpu_lock_path() -> None:
    path = platform.get("linux").gpu_lock_path({"XDG_RUNTIME_DIR": "/run/user/7"})
    assert path.parts[-3:] == ("7", "AI-Tools", "gpu-lock.json")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows adapters")
def test_windows_is_selected_and_supported_on_windows() -> None:
    plat = platform.get()
    assert plat.name == "windows"
    plat.ensure_supported()  # no error


def test_default_is_the_running_os() -> None:
    assert platform.get().name == select_backend(sys.platform)
