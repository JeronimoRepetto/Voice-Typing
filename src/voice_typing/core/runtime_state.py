"""Runtime toggles persisted in a small JSON file (``state.json`` in the user data dir).

Toggles changed from the tray (``llm_enabled``, ``only_my_voice``) are stored here instead
of rewriting ``config.toml``, so the hand-written comments in that file are never lost.
A key present in the state file wins over the corresponding ``config.toml`` value;
delete the file to fall back to ``config.toml``.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from voice_typing.core.config import Config


def load_state(path: Path) -> dict[str, object]:
    """Return the stored toggles; a missing or unreadable file means no overrides."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_state(path: Path, updates: dict[str, object]) -> None:
    """Merge ``updates`` into the state file (written via a temp file + replace)."""
    data = load_state(path)
    data.update(updates)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def apply_state(cfg: Config, state: dict[str, object]) -> Config:
    """Return ``cfg`` with valid state overrides applied."""
    enabled = state.get("llm_enabled")
    if isinstance(enabled, bool):
        cfg = replace(cfg, llm=replace(cfg.llm, enabled=enabled))
    only_mine = state.get("only_my_voice")
    if isinstance(only_mine, bool):
        cfg = replace(cfg, speaker=replace(cfg.speaker, enabled=only_mine))
    return cfg
