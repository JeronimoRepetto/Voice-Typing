"""Linux single instance (flock), process liveness, GPU runtime preloading, control socket
path. Pure logic runs on every OS; real flock only on Linux."""

from __future__ import annotations

import errno
import sys
from pathlib import Path

import pytest

from voice_typing.platform.linux import gpu_runtime, process
from voice_typing.platform.linux import single_instance as si


# --- process liveness ------------------------------------------------------------------
def kill_raising(exc: BaseException | None):
    def kill(pid: int, sig: int) -> None:
        assert sig == 0
        if exc is not None:
            raise exc

    return kill


def test_pid_alive_when_signal_zero_succeeds() -> None:
    assert process.pid_alive(1234, kill=kill_raising(None)) is True


def test_pid_gone() -> None:
    assert process.pid_alive(1234, kill=kill_raising(ProcessLookupError())) is False


def test_pid_of_another_user_is_alive() -> None:
    assert process.pid_alive(1, kill=kill_raising(PermissionError(errno.EPERM, "nope"))) is True


def test_non_positive_pids_are_never_alive() -> None:
    # os.kill(0, 0) / os.kill(-1, 0) would signal process groups.
    assert process.pid_alive(0, kill=kill_raising(None)) is False
    assert process.pid_alive(-5, kill=kill_raising(None)) is False


# --- single instance -----------------------------------------------------------------
def test_lock_file_names_are_the_new_and_legacy_names() -> None:
    assert si.LOCK_NAMES == ("voice-typing.lock", "voice-typer.lock")


def test_lock_dir_prefers_xdg_runtime_dir() -> None:
    assert si.lock_dir({"XDG_RUNTIME_DIR": "/run/user/7"}, uid=7, tmp="/tmp") == Path("/run/user/7")
    assert si.lock_dir({}, uid=7, tmp="/tmp") == Path("/tmp/voice-typing-7")


def test_control_socket_lives_next_to_the_locks() -> None:
    assert si.control_socket_path({"XDG_RUNTIME_DIR": "/run/user/7"}, uid=7, tmp="/tmp") == Path(
        "/run/user/7/voice-typing.sock"
    )


@pytest.mark.skipif(sys.platform != "linux", reason="flock is POSIX")
def test_second_instance_is_refused_until_the_first_releases(tmp_path: Path) -> None:
    first = si.acquire(tmp_path)
    assert first is not None
    assert si.acquire(tmp_path) is None
    first.release()
    again = si.acquire(tmp_path)
    assert again is not None
    again.release()


@pytest.mark.skipif(sys.platform != "linux", reason="flock is POSIX")
def test_a_legacy_lock_alone_also_refuses(tmp_path: Path) -> None:
    import fcntl
    import os

    fd = os.open(tmp_path / "voice-typer.lock", os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        assert si.acquire(tmp_path) is None
    finally:
        os.close(fd)


# --- GPU runtime ---------------------------------------------------------------------
def make_wheel_tree(root: Path) -> list[Path]:
    files = []
    for sub, names in {
        "cublas": ["libcublasLt.so.12", "libcublas.so.12", "libnvblas.so.12"],
        "cudnn": ["libcudnn_graph.so.9", "libcudnn.so.9", "libcudnn_ops.so.9"],
    }.items():
        lib = root / sub / "lib"
        lib.mkdir(parents=True)
        (root / sub / "include").mkdir()
        (lib / "__init__.py").write_text("")
        for name in names:
            (lib / name).write_bytes(b"")
            files.append(lib / name)
    return files


def test_library_files_are_the_versioned_shared_objects_except_nvblas(tmp_path: Path) -> None:
    files = make_wheel_tree(tmp_path)
    expected = sorted(f for f in files if f.name != "libnvblas.so.12")
    assert sorted(gpu_runtime.library_files([tmp_path])) == expected


def test_preload_retries_until_dependencies_are_loaded(tmp_path: Path) -> None:
    make_wheel_tree(tmp_path)
    deps = {"libcublas.so.12": {"libcublasLt.so.12"}, "libcudnn_ops.so.9": {"libcudnn_graph.so.9"}}
    loaded: list[str] = []

    def load(path: Path) -> None:
        if not deps.get(path.name, set()) <= set(loaded):
            raise OSError(f"{path.name}: missing dependency")
        loaded.append(path.name)

    done = gpu_runtime.preload([tmp_path], load=load, has_gpu=lambda: True)
    assert len(done) == 5
    assert loaded.index("libcublasLt.so.12") < loaded.index("libcublas.so.12")


def test_preload_is_a_no_op_without_an_nvidia_driver(tmp_path: Path) -> None:
    make_wheel_tree(tmp_path)
    calls: list[Path] = []
    assert gpu_runtime.preload([tmp_path], load=calls.append, has_gpu=lambda: False) == []
    assert calls == []


def test_preload_gives_up_on_libraries_that_never_load(tmp_path: Path) -> None:
    make_wheel_tree(tmp_path)

    def load(path: Path) -> None:
        if path.name == "libcudnn_ops.so.9":
            raise OSError("broken")

    done = gpu_runtime.preload([tmp_path], load=load, has_gpu=lambda: True)
    assert len(done) == 4
