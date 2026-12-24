"""Speech-to-text engine choice and the transcriber port. Pure: no imports of either engine.

- faster-whisper (CTranslate2): CUDA on Windows/Linux, CPU everywhere. It has no Apple GPU
  (Metal) backend, so on macOS it runs on the CPU with ``cpu_model``.
- mlx-whisper (Apple MLX): the Apple Silicon GPU; an optional dependency installed only on
  macOS arm64. Its models are the ``mlx-community`` conversions of the same Whisper models.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import numpy as np

ENGINES: tuple[str, ...] = ("auto", "faster-whisper", "mlx")

# faster-whisper model names -> mlx-community repos (checked on huggingface.co, 2026-12).
_MLX_REPOS: dict[str, str] = {
    "large-v3-turbo": "mlx-community/whisper-large-v3-turbo",
    "turbo": "mlx-community/whisper-large-v3-turbo",
    "large-v3": "mlx-community/whisper-large-v3-mlx",
    "large": "mlx-community/whisper-large-v3-mlx",  # faster-whisper's "large" is large-v3
    "large-v2": "mlx-community/whisper-large-v2-mlx",
    "large-v1": "mlx-community/whisper-large-v1-mlx",
    "distil-large-v3": "mlx-community/distil-whisper-large-v3",
    "distil-medium.en": "mlx-community/distil-whisper-medium.en",
}
for _size in ("tiny", "base", "small", "medium"):
    _MLX_REPOS[_size] = f"mlx-community/whisper-{_size}-mlx"
    _MLX_REPOS[f"{_size}.en"] = f"mlx-community/whisper-{_size}.en-mlx"

_MLX_INSTALL = "uv sync --extra mlx"


class Transcriber(Protocol):
    """What the app needs from a speech-to-text engine (both adapters implement it)."""

    device: str | None  # where the loaded model runs ("cuda", "cpu", "mlx"), else None
    compute_type: str | None

    @property
    def base_prompt(self) -> str | None: ...
    @property
    def ready(self) -> bool: ...
    def load(self) -> None: ...
    def unload(self) -> bool: ...
    def transcribe(self, audio: np.ndarray, *, fast: bool = False, prompt: str | None = None) -> str: ...


@dataclass(frozen=True)
class EngineChoice:
    engine: str  # "faster-whisper" or "mlx"
    mlx_repo: str | None = None  # Hugging Face repo mlx-whisper loads
    cuda_possible: bool = True  # faster-whisper may try CUDA first
    note: str | None = None  # user-facing reason the preferred engine is not used


def mlx_repo_for(model: str) -> str | None:
    """Configured model -> mlx-community repo; ``None`` when there is no mlx equivalent.

    A Hugging Face repo id (``owner/name``, no local path) is used as is, unless it is a
    CTranslate2 (faster-whisper) conversion.
    """
    name = model.strip()
    if not name:
        return None
    if "/" in name and "\\" not in name and not name.startswith((".", "/", "~")):
        return None if "faster-whisper" in name.lower() else name
    return _MLX_REPOS.get(name.lower())


def choose_engine(
    engine: str, model: str, sys_platform: str, machine: str, *, mlx_installed: bool
) -> EngineChoice:
    """Decide which engine loads ``model`` on this machine."""
    on_mac = sys_platform == "darwin"
    apple_silicon = on_mac and machine.lower() == "arm64"
    fallback = EngineChoice("faster-whisper", cuda_possible=not on_mac)
    if engine == "faster-whisper":
        return fallback
    if engine == "mlx" and not apple_silicon:
        return _with_note(fallback, "engine = \"mlx\" needs a Mac with Apple Silicon: using faster-whisper.")
    if not apple_silicon:
        return fallback  # auto elsewhere
    if not mlx_installed:
        return _with_note(
            fallback,
            "mlx-whisper is not installed: faster-whisper runs on the CPU (slower). "
            f"Install it for the Apple GPU: {_MLX_INSTALL}",
        )
    repo = mlx_repo_for(model)
    if repo is None:
        return _with_note(
            fallback, f"model {model!r} has no mlx-whisper version: using faster-whisper on the CPU."
        )
    return EngineChoice("mlx", mlx_repo=repo, cuda_possible=False)


def _with_note(choice: EngineChoice, note: str) -> EngineChoice:
    return EngineChoice(choice.engine, choice.mlx_repo, choice.cuda_possible, note)
