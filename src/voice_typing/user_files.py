"""Create the per-user files on startup: one-time migration and first-run config."""

from __future__ import annotations

import shutil
from importlib.resources import files
from importlib.resources.abc import Traversable
from pathlib import Path

from voice_typing.core.paths import AppPaths, plan_migration


def packaged_example() -> Traversable:
    """The example config shipped inside the package (works from a checkout and a wheel)."""
    return files("voice_typing").joinpath("data", "config.example.toml")


def prepare_user_files(
    paths: AppPaths,
    legacy_dir: Path | None,
    example: Traversable | None,
    *,
    legacy_user: AppPaths | None = None,
) -> list[str]:
    """Copy older files once and/or write the example config; return what was done.

    Sources: the previous project's (voice-typer) per-user files, else repo-local files
    (see ``plan_migration``). Nothing is ever deleted or overwritten: the plan only
    targets free destinations, and only while the user config file is missing.
    """
    plan = plan_migration(legacy_dir, paths, Path.exists, legacy_user=legacy_user)
    actions: list[str] = []
    for src, dest in plan.copies:
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        actions.append(f"copied {src} -> {dest}")
    if plan.write_example and example is not None and example.is_file():
        paths.config.parent.mkdir(parents=True, exist_ok=True)
        paths.config.write_bytes(example.read_bytes())
        actions.append(f"wrote {paths.config} from {example}")
    return actions
