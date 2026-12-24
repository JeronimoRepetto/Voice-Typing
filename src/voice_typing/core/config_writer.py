"""Write settings back into ``config.toml`` without losing the user's comments or other keys.

Used by the Settings window. Editing ``config.toml`` by hand keeps working: this only
rewrites the given top-level keys, in place when they exist.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Mapping
from pathlib import Path

import tomlkit
from tomlkit.exceptions import ParseError


def update_config_file(path: Path, updates: Mapping[str, object]) -> None:
    """Set top-level ``updates`` in the TOML file at ``path`` (created when missing).

    Written atomically: a temp file in the same folder, then ``os.replace``; on any error
    the original file is untouched. Raises ``ValueError`` when the file is not valid TOML
    (it is never overwritten then) and ``OSError`` when it cannot be written.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        text = ""
    try:
        doc = tomlkit.parse(text)
    except ParseError as exc:
        raise ValueError(f"{path}: invalid TOML, not rewritten: {exc}") from exc
    for key, value in updates.items():
        # An existing key is replaced in place (its comment and position are kept); tomlkit
        # puts a new top-level key before the first [table] (tested).
        doc[key] = value
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(tomlkit.dumps(doc))
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
