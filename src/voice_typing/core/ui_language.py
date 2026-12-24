"""Passive detection of the OS UI language (no probing, no network). Pure apart from the
default arguments, which are the real system sources; tests inject their own."""

from __future__ import annotations

import ctypes
import locale
import os
import sys
from collections.abc import Callable, Mapping

# Primary language ids (low 10 bits of a Windows LANGID) of the supported languages.
_PRIMARY = {0x09: "en", 0x0A: "es"}
_SUPPORTED = ("en", "es")


def langid_to_code(langid: int) -> str | None:
    """Windows LANGID (e.g. ``0x0C0A`` es-ES) -> ``"en"``/``"es"``, else ``None``."""
    return _PRIMARY.get(langid & 0x3FF)


def locale_to_code(value: str | None) -> str | None:
    """POSIX-style locale (``es_AR.UTF-8``, ``en_US``, ``es``) -> ``"en"``/``"es"``, else ``None``."""
    if not value:
        return None
    code = value.strip().lower().replace("-", "_").split(".", 1)[0].split("_", 1)[0]
    return code if code in _SUPPORTED else None


def _windows_ui_langid() -> int:
    return int(ctypes.windll.kernel32.GetUserDefaultUILanguage())  # type: ignore[attr-defined]


def _default_locale() -> str | None:
    return locale.getlocale()[0]


def detect_os_ui_language(
    *,
    platform: str | None = None,
    windows_langid: Callable[[], int] = _windows_ui_langid,
    env: Mapping[str, str] | None = None,
    default_locale: Callable[[], str | None] = _default_locale,
) -> str | None:
    """``"en"``, ``"es"`` or ``None`` (unknown or another language). Never raises."""
    platform = sys.platform if platform is None else platform
    try:
        if platform == "win32":
            return langid_to_code(windows_langid())
        env = os.environ if env is None else env
        for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
            if env.get(name):
                return locale_to_code(env[name])
        return locale_to_code(default_locale())
    except Exception:
        return None
