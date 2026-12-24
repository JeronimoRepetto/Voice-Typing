import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

from voice_typing.core.paths import (
    APP_NAME,
    LEGACY_APP_NAME,
    AppPaths,
    legacy_env_in_use,
    plan_migration,
    resolve_paths,
)


@dataclass
class FakeDirs:
    user_config_dir: str = "/cfg/voice-typing"
    user_data_dir: str = "/data/voice-typing"
    user_log_dir: str = "/data/voice-typing/log"


# --- resolve_paths --------------------------------------------------------------
def test_defaults_come_from_platform_dirs() -> None:
    paths = resolve_paths(FakeDirs(), env={})
    assert paths == AppPaths(
        config=Path("/cfg/voice-typing/config.toml"),
        state=Path("/data/voice-typing/state.json"),
        voiceprint=Path("/data/voice-typing/voiceprint.npz"),
        log=Path("/data/voice-typing/log/voice-typing.log"),
    )


def test_env_overrides_config_and_data_dir() -> None:
    env = {"VOICE_TYPING_CONFIG": "/tmp/x/my.toml", "VOICE_TYPING_DATA_DIR": "/tmp/d"}
    paths = resolve_paths(FakeDirs(), env=env)
    assert paths.config == Path("/tmp/x/my.toml")
    assert paths.state == Path("/tmp/d/state.json")
    assert paths.voiceprint == Path("/tmp/d/voiceprint.npz")
    assert paths.log == Path("/tmp/d/voice-typing.log")  # a data-dir override keeps logs with it


def test_cli_wins_over_env() -> None:
    env = {"VOICE_TYPING_CONFIG": "/env.toml", "VOICE_TYPING_DATA_DIR": "/envdata"}
    paths = resolve_paths(
        FakeDirs(), env=env, config=Path("/cli.toml"), data_dir=Path("/clidata"), log=Path("/l.log")
    )
    assert paths.config == Path("/cli.toml")
    assert paths.state == Path("/clidata/state.json")
    assert paths.log == Path("/l.log")


def test_blank_env_values_are_ignored() -> None:
    paths = resolve_paths(FakeDirs(), env={"VOICE_TYPING_CONFIG": "  ", "VOICE_TYPING_DATA_DIR": ""})
    assert paths.config == Path("/cfg/voice-typing/config.toml")


def test_platform_dirs_linux_layout(monkeypatch: pytest.MonkeyPatch) -> None:
    from platformdirs.unix import Unix

    monkeypatch.setenv("XDG_CONFIG_HOME", "/home/u/.config")
    monkeypatch.setenv("XDG_DATA_HOME", "/home/u/.local/share")
    monkeypatch.setenv("XDG_STATE_HOME", "/home/u/.local/state")
    paths = resolve_paths(Unix(APP_NAME, appauthor=False), env={})
    assert paths.config == Path("/home/u/.config/voice-typing/config.toml")
    assert paths.state == Path("/home/u/.local/share/voice-typing/state.json")
    assert paths.log == Path("/home/u/.local/state/voice-typing/log/voice-typing.log")


def test_platform_dirs_macos_layout(monkeypatch: pytest.MonkeyPatch) -> None:
    from platformdirs.macos import MacOS

    # platformdirs' MacOS honours XDG_* overrides (CI runners set XDG_CONFIG_HOME).
    for var in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME"):
        monkeypatch.delenv(var, raising=False)

    paths = resolve_paths(MacOS(APP_NAME, appauthor=False), env={})
    assert paths.config.parts[-4:] == ("Library", "Application Support", "voice-typing", "config.toml")
    assert paths.log.parts[-3:] == ("Logs", "voice-typing", "voice-typing.log")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows known-folder lookup")
def test_platform_dirs_windows_layout(monkeypatch: pytest.MonkeyPatch) -> None:
    from voice_typing.core.paths import platform_dirs

    dirs = platform_dirs()
    paths = resolve_paths(dirs, env={})
    assert paths.config.parts[-3:] == ("Roaming", "voice-typing", "config.toml")  # %APPDATA%
    assert paths.state.parts[-3:] == ("Local", "voice-typing", "state.json")  # %LOCALAPPDATA%
    assert "Local" in paths.log.parts and "voice-typing" in paths.log.parts


def test_app_names() -> None:
    assert APP_NAME == "voice-typing"
    assert LEGACY_APP_NAME == "voice-typer"


# --- legacy VOICE_TYPER_* environment variables ----------------------------------
def test_legacy_env_names_are_still_accepted() -> None:
    env = {"VOICE_TYPER_CONFIG": "/old/my.toml", "VOICE_TYPER_DATA_DIR": "/old/d"}
    paths = resolve_paths(FakeDirs(), env=env)
    assert paths.config == Path("/old/my.toml")
    assert paths.state == Path("/old/d/state.json")
    assert paths.log == Path("/old/d/voice-typing.log")
    assert legacy_env_in_use(env) == ["VOICE_TYPER_CONFIG", "VOICE_TYPER_DATA_DIR"]


def test_new_env_names_win_over_legacy_ones() -> None:
    env = {
        "VOICE_TYPING_CONFIG": "/new.toml",
        "VOICE_TYPER_CONFIG": "/old.toml",
        "VOICE_TYPING_DATA_DIR": "/newd",
        "VOICE_TYPER_DATA_DIR": "/oldd",
    }
    paths = resolve_paths(FakeDirs(), env=env)
    assert paths.config == Path("/new.toml")
    assert paths.state == Path("/newd/state.json")
    assert legacy_env_in_use(env) == []  # ignored legacy names are not "in use"


def test_legacy_env_in_use_ignores_blank_values() -> None:
    assert legacy_env_in_use({"VOICE_TYPER_CONFIG": " ", "VOICE_TYPER_DATA_DIR": ""}) == []
    assert legacy_env_in_use({}) == []


def test_legacy_platform_dirs_use_the_old_app_name() -> None:
    from voice_typing.core.paths import legacy_platform_dirs

    dirs = legacy_platform_dirs()
    assert Path(dirs.user_config_dir).name == "voice-typer"
    assert Path(dirs.user_data_dir).name == "voice-typer"


# --- plan_migration ------------------------------------------------------------
NEW = AppPaths(
    config=Path("/new/cfg/config.toml"),
    state=Path("/new/data/state.json"),
    voiceprint=Path("/new/data/voiceprint.npz"),
    log=Path("/new/data/voice-typing.log"),
)
LEGACY = Path("/repo")


def _exists(*present: str):
    have = {Path(p) for p in present}
    return lambda p: Path(p) in have


def test_existing_user_config_means_nothing_to_do() -> None:
    plan = plan_migration(LEGACY, NEW, _exists(str(NEW.config), "/repo/config.toml", "/repo/state.json"))
    assert plan.copies == ()
    assert plan.write_example is False


def test_legacy_files_are_copied_once_when_user_config_is_missing() -> None:
    exists = _exists("/repo/pyproject.toml", "/repo/config.toml", "/repo/state.json", "/repo/voiceprint.npz")
    plan = plan_migration(LEGACY, NEW, exists)
    assert plan.copies == (
        (Path("/repo/config.toml"), NEW.config),
        (Path("/repo/state.json"), NEW.state),
        (Path("/repo/voiceprint.npz"), NEW.voiceprint),
    )
    assert plan.write_example is False


def test_only_present_legacy_files_are_copied_and_existing_targets_kept() -> None:
    exists = _exists("/repo/pyproject.toml", "/repo/config.toml", "/repo/voiceprint.npz", str(NEW.voiceprint))
    plan = plan_migration(LEGACY, NEW, exists)
    assert plan.copies == ((Path("/repo/config.toml"), NEW.config),)


def test_legacy_state_without_config_still_writes_the_example() -> None:
    plan = plan_migration(LEGACY, NEW, _exists("/repo/pyproject.toml", "/repo/state.json"))
    assert plan.copies == ((Path("/repo/state.json"), NEW.state),)
    assert plan.write_example is True


def test_first_run_without_any_config_writes_the_example() -> None:
    plan = plan_migration(LEGACY, NEW, _exists("/repo/pyproject.toml"))
    assert plan.copies == ()
    assert plan.write_example is True


def test_no_legacy_dir_writes_the_example() -> None:
    plan = plan_migration(None, NEW, _exists())
    assert plan.copies == ()
    assert plan.write_example is True


def test_legacy_dir_must_be_a_source_checkout() -> None:
    # Installed packages: parents[2] of the module is not the repo, never copy stray files.
    plan = plan_migration(LEGACY, NEW, _exists("/repo/config.toml"))
    assert plan.copies == ()
    assert plan.write_example is True


# --- migration from the voice-typer per-user dirs (R1b) ----------------------------
OLD_USER = AppPaths(
    config=Path("/old/cfg/config.toml"),
    state=Path("/old/data/state.json"),
    voiceprint=Path("/old/data/voiceprint.npz"),
    log=Path("/old/data/voice-typer.log"),
)


def test_old_user_dirs_win_over_repo_files() -> None:
    exists = _exists(
        str(OLD_USER.config), str(OLD_USER.state), str(OLD_USER.voiceprint),
        "/repo/pyproject.toml", "/repo/config.toml", "/repo/state.json", "/repo/voiceprint.npz",
    )
    plan = plan_migration(LEGACY, NEW, exists, legacy_user=OLD_USER)
    assert plan.copies == (
        (OLD_USER.config, NEW.config),
        (OLD_USER.state, NEW.state),
        (OLD_USER.voiceprint, NEW.voiceprint),
    )
    assert plan.write_example is False


def test_old_user_dirs_are_one_source_never_mixed_with_repo_files() -> None:
    # The old dirs hold config but no voiceprint (e.g. the user reset it): a stale repo
    # voiceprint must not come back.
    exists = _exists(str(OLD_USER.config), "/repo/pyproject.toml", "/repo/voiceprint.npz")
    plan = plan_migration(LEGACY, NEW, exists, legacy_user=OLD_USER)
    assert plan.copies == ((OLD_USER.config, NEW.config),)


def test_old_user_state_without_config_still_counts_as_the_source() -> None:
    exists = _exists(str(OLD_USER.state), "/repo/pyproject.toml", "/repo/config.toml")
    plan = plan_migration(LEGACY, NEW, exists, legacy_user=OLD_USER)
    assert plan.copies == ((OLD_USER.state, NEW.state),)
    assert plan.write_example is True


def test_empty_old_user_dirs_fall_back_to_repo_files() -> None:
    exists = _exists("/repo/pyproject.toml", "/repo/config.toml", "/repo/state.json")
    plan = plan_migration(LEGACY, NEW, exists, legacy_user=OLD_USER)
    assert plan.copies == (
        (Path("/repo/config.toml"), NEW.config),
        (Path("/repo/state.json"), NEW.state),
    )


def test_existing_new_config_ignores_old_user_dirs() -> None:
    exists = _exists(str(NEW.config), str(OLD_USER.config), str(OLD_USER.state))
    plan = plan_migration(LEGACY, NEW, exists, legacy_user=OLD_USER)
    assert plan.copies == ()
    assert plan.write_example is False


def test_old_user_files_never_overwrite_present_destinations() -> None:
    exists = _exists(str(OLD_USER.config), str(OLD_USER.voiceprint), str(NEW.voiceprint))
    plan = plan_migration(None, NEW, exists, legacy_user=OLD_USER)
    assert plan.copies == ((OLD_USER.config, NEW.config),)
