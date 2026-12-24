"""Make the pip-installed NVIDIA runtime DLLs (cuBLAS, cuDNN) findable on Windows.

CTranslate2 loads cuBLAS/cuDNN lazily with LoadLibrary, so the ``nvidia/*/bin``
folders from the ``nvidia-*-cu12`` wheels must be on the DLL search path *and*
on PATH before ``ctranslate2`` is imported.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

log = logging.getLogger(__name__)
_done = False


def register_nvidia_dll_dirs() -> list[Path]:
    global _done
    if _done or sys.platform != "win32":
        return []
    _done = True
    try:
        import nvidia  # namespace package from nvidia-*-cu12 wheels
    except ImportError:
        log.info("nvidia runtime wheels not installed; relying on system CUDA")
        return []

    added: list[Path] = []
    for root in map(Path, nvidia.__path__):
        for bin_dir in sorted(root.glob("*/bin")):
            os.add_dll_directory(str(bin_dir))
            added.append(bin_dir)
    if added:
        os.environ["PATH"] = os.pathsep.join(
            [*map(str, added), os.environ.get("PATH", "")]
        )
    log.debug("registered NVIDIA DLL dirs: %s", added)
    return added
