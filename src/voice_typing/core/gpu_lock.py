"""GPU lock file validity (contract: AI-Tools/shared/gpu-coordination.md). Pure.

Another tool (meeting-agent) writes the lock file (``default_lock_path``) while it needs
the whole GPU. A lock is valid only when it parses, is held by another owner, its
``pid`` is alive and its ``heartbeat_at`` is fresh; anything else means the GPU is free,
so a crashed holder never blocks voice-typing for long.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path

OWN_OWNER = "voice-typing"
# Our own owner strings, never a foreign holder: the current name and the legacy one
# (voice-typer, the previous project name).
OWN_OWNERS = frozenset({OWN_OWNER, "voice-typer"})
MAX_HEARTBEAT_AGE_S = 30.0
FUTURE_TOLERANCE_S = 5.0  # a heartbeat slightly ahead of our clock is jitter, far ahead is garbage


LOCK_DIR_NAME = "AI-Tools"
LOCK_FILE_NAME = "gpu-lock.json"


def default_lock_path(
    env: Mapping[str, str] = os.environ,
    *,
    platform: str = sys.platform,
    home: Path | None = None,
) -> Path:
    """Where every AI-Tools program looks for the shared GPU lock, per OS.

    - Windows: ``%LOCALAPPDATA%\\AI-Tools\\gpu-lock.json`` (the meeting-agent contract);
    - macOS: ``~/Library/Application Support/AI-Tools/gpu-lock.json``;
    - Linux and other Unix: ``$XDG_RUNTIME_DIR/AI-Tools/gpu-lock.json`` (per-user, cleared at
      logout, so a lock never outlives the session), else
      ``${XDG_STATE_HOME:-~/.local/state}/AI-Tools/gpu-lock.json``.
    """
    home = home or Path.home()

    def var(name: str) -> str:
        return env.get(name, "").strip()

    if platform == "win32":
        base = Path(var("LOCALAPPDATA") or home / "AppData" / "Local")
    elif platform == "darwin":
        base = home / "Library" / "Application Support"
    else:
        base = Path(var("XDG_RUNTIME_DIR") or var("XDG_STATE_HOME") or home / ".local" / "state")
    return base / LOCK_DIR_NAME / LOCK_FILE_NAME


def parse_timestamp(value: object) -> datetime | None:
    """UTC ISO-8601 (``...Z``, ``+00:00`` or naive = UTC) -> aware datetime, else ``None``."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text[-1:] in ("Z", "z"):
        text = text[:-1] + "+00:00"
    try:
        stamp = datetime.fromisoformat(text)
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=UTC)
    return stamp.astimezone(UTC)


def _is_int(value: object) -> bool:
    return type(value) is int  # bool is an int subclass: excluded on purpose


def lock_is_valid(
    text: str | None,
    *,
    now: datetime,
    pid_alive: Callable[[int], bool],
    own_owners: Iterable[str] = OWN_OWNERS,
    max_age_s: float = MAX_HEARTBEAT_AGE_S,
) -> bool:
    """``True`` iff ``text`` (lock file contents, ``None`` = no file) is a live foreign lock."""
    if text is None:
        return False
    try:
        data = json.loads(text)
    except ValueError:
        return False
    if not isinstance(data, dict):
        return False

    version = data.get("version", 1)  # missing = version 1; newer versions keep the fields
    if not _is_int(version) or version < 1:
        return False

    owner = data.get("owner")
    if not isinstance(owner, str) or not owner.strip():
        return False
    if owner.strip().lower() in {name.lower() for name in own_owners}:
        return False

    pid = data.get("pid")
    if not _is_int(pid) or pid <= 0:
        return False

    heartbeat = parse_timestamp(data.get("heartbeat_at"))
    if heartbeat is None:
        return False
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)
    age = now - heartbeat
    if age >= timedelta(seconds=max_age_s) or age < -timedelta(seconds=FUTURE_TOLERANCE_S):
        return False

    try:
        return bool(pid_alive(pid))
    except Exception:  # noqa: BLE001 - cannot tell: treat the GPU as free, like a dead pid
        return False
