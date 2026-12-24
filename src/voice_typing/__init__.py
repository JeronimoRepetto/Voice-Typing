"""voice-typing: push-to-talk local dictation for Windows, Linux and macOS."""

from __future__ import annotations

import argparse
import logging
import os
from pathlib import Path

# Source checkout root. Only used to migrate files a previous version kept there
# (config.toml, state.json, voiceprint.npz); the example config ships inside the package.
PROJECT_DIR = Path(__file__).resolve().parents[2]


def _require_supported_platform(log: logging.Logger) -> None:
    """Stop with a friendly message (logged, so also on the console; exit code 3) on an OS
    without adapters.

    Runs before the app module is imported: its audio, tray and overlay dependencies may
    not even load where the adapters are missing.
    """
    from voice_typing.platform import PlatformNotSupportedError, get

    try:
        get().ensure_supported()
    except PlatformNotSupportedError as exc:
        log.error("%s", exc)
        raise SystemExit(3) from None


def _send_to_running_instance(log: logging.Logger, command: str) -> None:
    """Exit 0 once the running instance took ``command``; ``--settings`` without one falls
    through (the app starts with Settings open), ``--quit`` without one exits 1."""
    from voice_typing.adapters.control_socket import send
    from voice_typing.platform import get

    path = get().control_path()
    if path is not None and send(path, command):
        log.info("sent %r to the running voice-typing", command)
        raise SystemExit(0)
    if command == "quit":
        log.warning("no running voice-typing instance answered")
        raise SystemExit(1)
    log.info("no running voice-typing instance: starting one with Settings open")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="voice-typing")
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="config file (default: the per-user config dir; env VOICE_TYPING_CONFIG)",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="folder for state.json, voiceprint.npz and the log "
        "(default: the per-user data/log dirs; env VOICE_TYPING_DATA_DIR)",
    )
    parser.add_argument("--log", type=Path, default=None, help="log file (overrides --data-dir)")
    parser.add_argument(
        "--selftest",
        action="store_true",
        help="start everything (model, hook, tray, overlay), report, then exit",
    )
    remote = parser.add_mutually_exclusive_group()
    remote.add_argument(
        "--settings",
        action="store_true",
        help="open the Settings window of the running instance (Linux/macOS: works without "
        "a tray menu); starts voice-typing with it open when none runs",
    )
    remote.add_argument("--quit", action="store_true", help="quit the running instance (Linux/macOS)")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    from voice_typing.core.config import load_config
    from voice_typing.core.paths import (
        LEGACY_ENV,
        legacy_env_in_use,
        legacy_platform_dirs,
        platform_dirs,
        resolve_paths,
    )
    from voice_typing.core.runtime_state import apply_state, load_state
    from voice_typing.logging_setup import setup_logging
    from voice_typing.user_files import packaged_example, prepare_user_files

    paths = resolve_paths(
        platform_dirs(), os.environ, config=args.config, data_dir=args.data_dir, log=args.log
    )
    for folder in (paths.log.parent, paths.state.parent):
        folder.mkdir(parents=True, exist_ok=True)
    setup_logging(paths.log, verbose=args.verbose)
    log = logging.getLogger(__name__)
    _require_supported_platform(log)
    if args.settings or args.quit:
        _send_to_running_instance(log, "settings" if args.settings else "quit")
    new_names = {old: new for new, old in LEGACY_ENV.items()}
    for old in legacy_env_in_use(os.environ):
        log.warning("%s is deprecated; use %s instead", old, new_names[old])
    # The previous project name (voice-typer) kept its files in its own per-user dirs.
    legacy_user = resolve_paths(legacy_platform_dirs(), {})
    for action in prepare_user_files(
        paths, PROJECT_DIR, packaged_example(), legacy_user=legacy_user
    ):
        log.info("user files: %s", action)
    log.info("config file: %s; data: %s", paths.config, paths.state.parent)
    # Tray toggles live in state.json and override the config; voiceprint.npz sits next to it.
    cfg = apply_state(load_config(paths.config), load_state(paths.state))
    log.info("config: %s", cfg)

    from voice_typing.app import run_app

    raise SystemExit(
        run_app(
            cfg, selftest=args.selftest, state_path=paths.state, config_path=paths.config,
            open_settings=args.settings,
        )
    )
