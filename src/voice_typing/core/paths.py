"""Per-user file locations and the one-time migration of older files. Pure.

Locations (via platformdirs):

- config: ``%APPDATA%\\voice-typing\\config.toml`` (Windows), ``~/.config/voice-typing/``
  (Linux), ``~/Library/Application Support/voice-typing/`` (macOS);
- ``state.json`` and ``voiceprint.npz``: the user data dir (``%LOCALAPPDATA%\\voice-typing``,
  ``~/.local/share/voice-typing``, ``~/Library/Application Support/voice-typing``);
- ``voice-typing.log``: the user log dir.

Overrides, strongest first: CLI flags, then ``VOICE_TYPING_CONFIG`` (config file) and
``VOICE_TYPING_DATA_DIR`` (state, voiceprint and log), then the platform defaults.

Legacy compatibility: the project used to be called ``voice-typer``. Its environment
variables (``VOICE_TYPER_CONFIG``, ``VOICE_TYPER_DATA_DIR``) are still read when the new
ones are unset, and its per-user dirs are a migration source (see ``plan_migration``).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

APP_NAME = "voice-typing"
CONFIG_ENV = "VOICE_TYPING_CONFIG"
DATA_DIR_ENV = "VOICE_TYPING_DATA_DIR"
CONFIG_NAME = "config.toml"
STATE_NAME = "state.json"
VOICEPRINT_NAME = "voiceprint.npz"
LOG_NAME = "voice-typing.log"

# Legacy compatibility with the previous project name, voice-typer.
LEGACY_APP_NAME = "voice-typer"
LEGACY_ENV = {CONFIG_ENV: "VOICE_TYPER_CONFIG", DATA_DIR_ENV: "VOICE_TYPER_DATA_DIR"}


class Dirs(Protocol):
    """The subset of ``platformdirs.PlatformDirs`` used here (injectable for tests)."""

    @property
    def user_config_dir(self) -> str: ...

    @property
    def user_data_dir(self) -> str: ...

    @property
    def user_log_dir(self) -> str: ...


@dataclass(frozen=True)
class AppPaths:
    config: Path
    state: Path
    voiceprint: Path
    log: Path


@dataclass(frozen=True)
class _PlatformDirs:
    user_config_dir: str
    user_data_dir: str
    user_log_dir: str


def platform_dirs(app_name: str = APP_NAME) -> Dirs:
    """platformdirs for this OS.

    On Windows the config roams (%APPDATA%) while state, voiceprint and log stay
    machine-local (%LOCALAPPDATA%); ``roaming`` changes nothing on Linux and macOS.
    """
    from platformdirs import PlatformDirs

    roaming = PlatformDirs(app_name, appauthor=False, roaming=True)
    local = PlatformDirs(app_name, appauthor=False, roaming=False)
    return _PlatformDirs(roaming.user_config_dir, local.user_data_dir, local.user_log_dir)


def legacy_platform_dirs() -> Dirs:
    """Where the previous project name (voice-typer) kept its per-user files."""
    return platform_dirs(LEGACY_APP_NAME)


def _env_value(env: Mapping[str, str], key: str) -> str:
    return env.get(key, "").strip()


def _env_path(env: Mapping[str, str], key: str) -> Path | None:
    """``key`` from ``env``, else its legacy ``VOICE_TYPER_*`` name; blank counts as unset."""
    value = _env_value(env, key) or _env_value(env, LEGACY_ENV.get(key, ""))
    return Path(value) if value else None


def legacy_env_in_use(env: Mapping[str, str]) -> list[str]:
    """Legacy variable names that are actually in effect (their new name is unset)."""
    return [
        old for new, old in LEGACY_ENV.items() if _env_value(env, old) and not _env_value(env, new)
    ]


def resolve_paths(
    dirs: Dirs,
    env: Mapping[str, str],
    *,
    config: Path | None = None,
    data_dir: Path | None = None,
    log: Path | None = None,
) -> AppPaths:
    """Resolve every user file location; CLI arguments win over env over ``dirs``."""
    config = config or _env_path(env, CONFIG_ENV) or Path(dirs.user_config_dir) / CONFIG_NAME
    data_override = data_dir or _env_path(env, DATA_DIR_ENV)
    data = data_override or Path(dirs.user_data_dir)
    log_dir = data_override or Path(dirs.user_log_dir)
    return AppPaths(
        config=config,
        state=data / STATE_NAME,
        voiceprint=data / VOICEPRINT_NAME,
        log=log or log_dir / LOG_NAME,
    )


@dataclass(frozen=True)
class MigrationPlan:
    copies: tuple[tuple[Path, Path], ...]  # (legacy source, new destination); never moves
    write_example: bool  # no config anywhere: write config.example.toml to the config path


def _sources(
    legacy_dir: Path | None, legacy_user: AppPaths | None, exists: Callable[[Path], bool]
) -> tuple[Path, Path, Path] | None:
    """The one place to migrate from: (config, state, voiceprint) sources, or ``None``."""
    if legacy_user is not None:
        old = (legacy_user.config, legacy_user.state, legacy_user.voiceprint)
        if any(exists(p) for p in old):
            return old
    if legacy_dir is not None and exists(legacy_dir / "pyproject.toml"):
        return (legacy_dir / CONFIG_NAME, legacy_dir / STATE_NAME, legacy_dir / VOICEPRINT_NAME)
    return None


def plan_migration(
    legacy_dir: Path | None,
    paths: AppPaths,
    exists: Callable[[Path], bool],
    *,
    legacy_user: AppPaths | None = None,
) -> MigrationPlan:
    """Decide the one-time copy of older files to the per-user locations.

    Runs only while the user config file does not exist yet, so it happens once. Sources,
    in priority order, and never mixed:

    1. ``legacy_user``: the per-user files of the previous project name (voice-typer),
       when any of its config, state or voiceprint exists;
    2. ``legacy_dir``: files a source checkout kept next to ``pyproject.toml`` (counts only
       when that file exists, so an installed package never copies stray files).

    Using one source keeps a stale repo copy (e.g. a voiceprint the user since reset) from
    coming back. Each file is copied only when its destination is free; originals are
    never deleted.
    """
    if exists(paths.config):
        return MigrationPlan(copies=(), write_example=False)
    copies: list[tuple[Path, Path]] = []
    sources = _sources(legacy_dir, legacy_user, exists)
    if sources is not None:
        for src, dest in zip(sources, (paths.config, paths.state, paths.voiceprint), strict=True):
            if exists(src) and not exists(dest):
                copies.append((src, dest))
    config_copied = any(dest == paths.config for _, dest in copies)
    return MigrationPlan(copies=tuple(copies), write_example=not config_copied)
