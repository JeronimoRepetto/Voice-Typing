"""Local control socket (POSIX): lets ``voice-typing --settings`` / ``--quit`` reach the
running instance where the tray has no menu (Linux without AppIndicator) or no tray at all.

One command per connection, one line of ASCII; the reply is ``ok`` or ``unknown``. The
socket lives in the per-user runtime dir with mode 0600, so only the same user can use it.
"""

from __future__ import annotations

import logging
import os
import socket
import threading
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger(__name__)

COMMANDS = ("settings", "quit")


def send(path: Path, command: str, timeout: float = 2.0) -> bool:
    """Send ``command`` to a running instance; ``False`` if none answers."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(timeout)
            sock.connect(str(path))
            sock.sendall(command.encode("ascii") + b"\n")
            return sock.recv(16).strip() == b"ok"
    except OSError:
        return False


class ControlServer:
    """Accept loop on its own thread; ``on_command`` runs there (it must only post work)."""

    def __init__(self, path: Path, on_command: Callable[[str], None]) -> None:
        self._path = path
        self._on_command = on_command
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        # Called while holding the single-instance lock: any socket file left is stale.
        try:
            self._path.unlink(missing_ok=True)
            self._path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            old_umask = os.umask(0o177)
            try:
                sock.bind(str(self._path))
            finally:
                os.umask(old_umask)
            sock.listen(4)
        except OSError as exc:
            log.warning("control socket unavailable at %s: %s", self._path, exc)
            return
        self._sock = sock
        self._thread = threading.Thread(target=self._serve, name="control", daemon=True)
        self._thread.start()
        log.info("control socket listening at %s", self._path)

    def _serve(self) -> None:
        sock = self._sock
        while sock is not None:
            try:
                conn, _ = sock.accept()
            except OSError:
                return  # closed by stop()
            with conn:
                try:
                    conn.settimeout(2.0)
                    command = conn.recv(64).decode("ascii", "replace").strip()
                    known = command in COMMANDS
                    conn.sendall(b"ok\n" if known else b"unknown\n")
                    if known:
                        log.info("control command: %s", command)
                        self._on_command(command)
                except Exception:  # noqa: BLE001 - one bad client must not stop the server
                    log.exception("control connection failed")

    def stop(self) -> None:
        sock, self._sock = self._sock, None
        if sock is None:
            return
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        sock.close()
        self._path.unlink(missing_ok=True)
