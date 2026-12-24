"""Start LM Studio's local server when it is unreachable (``lms server start``).

Only the server is started; no model is loaded here (models load just in time on the
first request and unload after their TTL). ``unload_model`` unloads voice-typing's own
correction model explicitly (GPU lock pause) and never touches other loaded models.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import urllib.request
from collections.abc import Callable
from pathlib import Path

PROBE_TIMEOUT_S = 1.5
START_TIMEOUT_S = 60.0
_CREATE_NO_WINDOW = 0x08000000


def models_url(base_url: str) -> str:
    return base_url.rstrip("/") + "/models"


def probe(base_url: str, timeout: float = PROBE_TIMEOUT_S) -> bool:
    """``True`` if the OpenAI-compatible server answers ``GET /models``."""
    try:
        with urllib.request.urlopen(models_url(base_url), timeout=timeout) as resp:  # noqa: S310
            return 200 <= resp.status < 300
    except OSError:
        return False


def find_lms(
    *, home: Path | None = None, which=shutil.which, os_name: str = os.name
) -> str | None:
    """``lms`` on PATH, else LM Studio's default install (``~/.lmstudio/bin``)."""
    found = which("lms")
    if found:
        return found
    home = Path(os.path.expanduser("~")) if home is None else home
    default = home / ".lmstudio" / "bin" / ("lms.exe" if os_name == "nt" else "lms")
    return str(default) if default.exists() else None


def start_server() -> bool:
    """Run ``lms server start``; ``True`` when it exits with status 0."""
    exe = find_lms()
    if exe is None:
        raise FileNotFoundError("lms CLI not found (PATH or ~/.lmstudio/bin)")
    result = subprocess.run(  # noqa: S603
        [exe, "server", "start"],
        capture_output=True,
        timeout=START_TIMEOUT_S,
        creationflags=_CREATE_NO_WINDOW if os.name == "nt" else 0,
        check=False,
    )
    return result.returncode == 0


def ensure_server(*, probe: Callable[[], bool], start: Callable[[], bool]) -> str:
    """Start the server if needed. Returns an outcome label; never raises."""
    if probe():
        return "running"
    try:
        ok = start()
    except Exception as exc:  # noqa: BLE001 - outcome is logged by the caller
        return f"start-failed: {type(exc).__name__}: {exc}"
    if not ok:
        return "start-failed"
    return "started" if probe() else "still-unreachable"


UNLOAD_TIMEOUT_S = 20.0


def _model_key(name: str) -> str:
    return name.split("@", 1)[0].strip().lower()  # "qwen/x@q6_k" -> "qwen/x"


def loaded_instances(ps: object, model: str) -> list[str]:
    """Identifiers in ``lms ps --json`` output that are instances of ``model``.

    Matches the model key (quantisation suffix and case ignored) or an identifier equal to
    it, including LM Studio's ``:2``-style duplicate suffixes. Other models are never picked.
    """
    key = _model_key(model)
    if not key or not isinstance(ps, list):
        return []
    found: list[str] = []
    for entry in ps:
        if not isinstance(entry, dict):
            continue
        ident = entry.get("identifier")
        if not isinstance(ident, str) or not ident:
            continue
        mkey = entry.get("modelKey")
        base = ident.lower().rsplit(":", 1)[0] if ":" in ident else ident.lower()
        if (isinstance(mkey, str) and _model_key(mkey) == key) or _model_key(base) == key:
            found.append(ident)
    return found


def _run_lms(*args: str, timeout: float = UNLOAD_TIMEOUT_S) -> subprocess.CompletedProcess:
    exe = find_lms()
    if exe is None:
        raise FileNotFoundError("lms CLI not found (PATH or ~/.lmstudio/bin)")
    return subprocess.run(  # noqa: S603
        [exe, *args],
        capture_output=True,
        timeout=timeout,
        creationflags=_CREATE_NO_WINDOW if os.name == "nt" else 0,
        check=False,
    )


def unload_model(base_url: str, model: str) -> list[str]:
    """Unload every loaded instance of ``model``; returns the unloaded identifiers.

    Skips everything when the server is unreachable (nothing of ours can be loaded then, and
    ``lms`` must not wake LM Studio up). Raises on CLI failures; the caller logs and moves on.
    """
    if not probe(base_url):
        return []
    result = _run_lms("ps", "--json")
    if result.returncode != 0:
        raise RuntimeError(f"lms ps failed ({result.returncode})")
    instances = loaded_instances(json.loads(result.stdout.decode("utf-8", "replace") or "[]"), model)
    for ident in instances:  # always by identifier: a bare `lms unload` would prompt
        done = _run_lms("unload", ident)
        if done.returncode != 0:
            raise RuntimeError(f"lms unload {ident} failed ({done.returncode})")
    return instances
