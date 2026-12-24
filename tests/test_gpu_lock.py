import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from voice_typing.core.gpu_lock import default_lock_path, lock_is_valid, parse_timestamp

NOW = datetime(2026, 12, 21, 10, 0, 30, tzinfo=UTC)
LIVE = {12345}


def alive(pid: int) -> bool:
    return pid in LIVE


def lock_text(**overrides) -> str:
    body = {
        "version": 1,
        "owner": "meeting-agent",
        "pid": 12345,
        "reason": "meeting",
        "acquired_at": "2026-12-21T10:00:00Z",
        "heartbeat_at": "2026-12-21T10:00:20Z",
    }
    body.update(overrides)
    return json.dumps({k: v for k, v in body.items() if v is not _DROP})


_DROP = object()


def valid(text: str | None, now: datetime = NOW) -> bool:
    return lock_is_valid(text, now=now, pid_alive=alive)


def test_contract_example_is_valid() -> None:
    assert valid(lock_text())


def test_missing_file_means_free() -> None:
    assert not valid(None)


@pytest.mark.parametrize("text", ["", "   ", "{not json", "[]", "42", '"str"', "null"])
def test_garbage_means_free(text: str) -> None:
    assert not valid(text)


def test_dead_pid_means_free() -> None:
    assert not valid(lock_text(pid=999))


@pytest.mark.parametrize("pid", [0, -1, "12345", True, 1.5, None])
def test_bad_pid_means_free(pid) -> None:
    assert not valid(lock_text(pid=pid))


def test_pid_checker_exception_means_free() -> None:
    def boom(pid: int) -> bool:
        raise OSError("nope")

    assert not lock_is_valid(lock_text(), now=NOW, pid_alive=boom)


def test_stale_heartbeat_means_free() -> None:
    assert not valid(lock_text(heartbeat_at="2026-12-21T10:00:00Z"))  # exactly 30 s old
    assert valid(lock_text(heartbeat_at="2026-12-21T10:00:01Z"))  # 29 s old


def test_future_heartbeat_beyond_tolerance_means_free() -> None:
    assert valid(lock_text(heartbeat_at="2026-12-21T10:00:33Z"))  # 3 s ahead: clock jitter
    assert not valid(lock_text(heartbeat_at="2026-12-21T11:00:00Z"))


@pytest.mark.parametrize("hb", ["yesterday", "", 123, None, "2026-13-40T99:00:00Z"])
def test_unparsable_heartbeat_means_free(hb) -> None:
    assert not valid(lock_text(heartbeat_at=hb))


def test_missing_heartbeat_means_free() -> None:
    assert not valid(lock_text(heartbeat_at=_DROP))


def test_own_owner_is_ignored() -> None:
    assert not valid(lock_text(owner="voice-typing"))
    assert not valid(lock_text(owner=" Voice-Typing "))


def test_legacy_owner_name_is_also_self() -> None:
    # A lock written under the old project name is ours too, never a foreign holder.
    assert not valid(lock_text(owner="voice-typer"))
    assert not valid(lock_text(owner=" Voice-Typer "))


def test_own_owners_set() -> None:
    from voice_typing.core.gpu_lock import OWN_OWNERS

    assert OWN_OWNERS == frozenset({"voice-typing", "voice-typer"})


@pytest.mark.parametrize("owner", ["", None, 7])
def test_bad_owner_means_free(owner) -> None:
    assert not valid(lock_text(owner=owner))


def test_any_other_owner_counts() -> None:
    assert valid(lock_text(owner="some-future-tool"))


def test_version_field() -> None:
    assert valid(lock_text(version=_DROP))  # tolerated: treated as version 1
    assert valid(lock_text(version=2))  # forward compatible while the fields keep their meaning
    for bad in (0, "1", True, 1.0):
        assert not valid(lock_text(version=bad))


def test_z_suffix_offset_and_naive_timestamps() -> None:
    assert parse_timestamp("2026-12-21T10:00:20Z") == datetime(2026, 12, 21, 10, 0, 20, tzinfo=UTC)
    assert parse_timestamp("2026-12-21T11:00:20+01:00") == datetime(2026, 12, 21, 10, 0, 20, tzinfo=UTC)
    assert parse_timestamp("2026-12-21T10:00:20.123456Z") is not None
    assert parse_timestamp("2026-12-21T10:00:20") == datetime(2026, 12, 21, 10, 0, 20, tzinfo=UTC)
    assert parse_timestamp("nope") is None
    assert parse_timestamp(None) is None


def test_offset_heartbeat_is_compared_in_utc() -> None:
    assert valid(lock_text(heartbeat_at="2026-12-21T11:00:20+01:00"))


def test_now_must_be_aware_or_is_taken_as_utc() -> None:
    assert valid(lock_text(), now=NOW.replace(tzinfo=None))
    assert not valid(lock_text(), now=NOW + timedelta(minutes=5))


def test_default_lock_path_uses_localappdata() -> None:
    env = {"LOCALAPPDATA": r"C:\Users\x\AppData\Local"}
    assert default_lock_path(env, platform="win32") == Path(
        r"C:\Users\x\AppData\Local"
    ) / "AI-Tools" / "gpu-lock.json"


def test_default_lock_path_without_localappdata() -> None:
    path = default_lock_path({}, platform="win32", home=Path("/home/x"))
    assert path == Path("/home/x") / "AppData" / "Local" / "AI-Tools" / "gpu-lock.json"


def test_default_lock_path_linux_prefers_the_runtime_dir() -> None:
    env = {"XDG_RUNTIME_DIR": "/run/user/1000", "XDG_STATE_HOME": "/home/x/.st"}
    path = default_lock_path(env, platform="linux", home=Path("/home/x"))
    assert path == Path("/run/user/1000") / "AI-Tools" / "gpu-lock.json"


def test_default_lock_path_linux_falls_back_to_the_state_dir() -> None:
    path = default_lock_path({"XDG_STATE_HOME": "/home/x/.st"}, platform="linux", home=Path("/h"))
    assert path == Path("/home/x/.st") / "AI-Tools" / "gpu-lock.json"
    path = default_lock_path({"XDG_RUNTIME_DIR": "  "}, platform="linux", home=Path("/h"))
    assert path == Path("/h") / ".local" / "state" / "AI-Tools" / "gpu-lock.json"


def test_default_lock_path_macos() -> None:
    path = default_lock_path({"XDG_RUNTIME_DIR": "/tmp/x"}, platform="darwin", home=Path("/Users/x"))
    assert path == Path("/Users/x/Library/Application Support/AI-Tools/gpu-lock.json")


def test_default_lock_path_on_windows_ignores_xdg() -> None:
    env = {"LOCALAPPDATA": r"C:\L", "XDG_RUNTIME_DIR": "/run/user/1"}
    assert default_lock_path(env, platform="win32") == Path(r"C:\L") / "AI-Tools" / "gpu-lock.json"
