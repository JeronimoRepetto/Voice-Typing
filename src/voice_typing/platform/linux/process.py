"""Process liveness via signal 0 (POSIX)."""

from __future__ import annotations

import os
from collections.abc import Callable


def pid_alive(pid: int, kill: Callable[[int, int], None] = os.kill) -> bool:
    if pid <= 0:
        return False  # 0 / negative pids address process groups
    try:
        kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # exists, owned by another user
    except OSError:
        return False
    return True
