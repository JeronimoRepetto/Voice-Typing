"""Make the pip-installed NVIDIA runtime libraries (cuBLAS, cuDNN) loadable on Linux.

CTranslate2 needs ``libcublas.so.12`` and ``libcudnn*.so.9``. The ``nvidia-*-cu12`` wheels
put them in ``site-packages/nvidia/*/lib``, which is not on the loader path, and changing
``LD_LIBRARY_PATH`` inside a running process does not affect the loader. Loading them by
full path with ``RTLD_GLOBAL`` first works: later lookups by soname (ctranslate2's
dependencies, cuDNN's own ``dlopen`` of its sub-libraries) reuse the loaded copies.
No-op without an NVIDIA driver (``libcuda.so.1``); the CPU fallback is unaffected.
"""

from __future__ import annotations

import ctypes
import logging
from collections.abc import Callable, Iterable
from pathlib import Path

log = logging.getLogger(__name__)
_done = False


def library_files(roots: Iterable[Path]) -> list[Path]:
    """Versioned shared objects (``lib*.so.<n>``) in every ``<root>/*/lib`` folder.

    NVBLAS is skipped: it is a BLAS interposer nobody here needs, and it complains on
    stderr when loaded without its config file.
    """
    files: list[Path] = []
    for root in roots:
        for lib in sorted(Path(root).glob("*/lib")):
            files += sorted(
                p for p in lib.glob("lib*.so.*") if p.is_file() and not p.name.startswith("libnvblas")
            )
    return files


def has_nvidia_driver() -> bool:
    try:
        ctypes.CDLL("libcuda.so.1")  # native driver and WSL (/usr/lib/wsl/lib) alike
    except OSError:
        return False
    return True


def _load_global(path: Path) -> None:
    ctypes.CDLL(str(path), mode=ctypes.RTLD_GLOBAL)


def preload(
    roots: Iterable[Path],
    *,
    load: Callable[[Path], object] = _load_global,
    has_gpu: Callable[[], bool] = has_nvidia_driver,
) -> list[Path]:
    """Load every library, retrying the ones whose dependencies were not loaded yet."""
    if not has_gpu():
        log.info("no NVIDIA driver (libcuda.so.1); CUDA libraries not preloaded")
        return []
    pending = library_files(roots)
    loaded: list[Path] = []
    while pending:
        failed: list[Path] = []
        errors: dict[Path, str] = {}
        for path in pending:
            try:
                load(path)
            except OSError as exc:
                failed.append(path)
                errors[path] = str(exc)
            else:
                loaded.append(path)
        if len(failed) == len(pending):  # no progress: give up on the rest
            for path in failed:
                log.debug("could not preload %s: %s", path.name, errors[path])
            break
        pending = failed
    log.debug("preloaded NVIDIA libraries: %s", [p.name for p in loaded])
    return loaded


def prepare() -> list[Path]:
    global _done
    if _done:
        return []
    _done = True
    try:
        import nvidia  # namespace package from nvidia-*-cu12 wheels
    except ImportError:
        log.info("nvidia runtime wheels not installed; relying on system CUDA")
        return []
    return preload(map(Path, nvidia.__path__))
