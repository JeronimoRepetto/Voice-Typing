"""mlx-whisper adapter (Apple Silicon GPU through Apple MLX). macOS arm64 only.

Same interface as the faster-whisper adapter (``core.stt_engine.Transcriber``). MLX keeps
its GPU streams per thread, so loading, every transcription and unloading run on one
dedicated worker thread. mlx-whisper has no VAD filter and no beam search: previews use
one greedy pass (temperature 0), the final pass its temperature fallback.
"""

from __future__ import annotations

import gc
import logging
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from voice_typing.core.config import Config
from voice_typing.core.prompt import build_initial_prompt

log = logging.getLogger(__name__)

_FINAL_TEMPERATURES = (0.0, 0.2, 0.4, 0.6, 0.8, 1.0)  # mlx-whisper's default fallback


def _import_modules():
    import mlx.core as mx
    import mlx_whisper

    return mlx_whisper, mx


class MlxTranscriber:
    def __init__(
        self, cfg: Config, repo: str, *, modules: Callable[[], tuple[object, object]] = _import_modules
    ) -> None:
        self._cfg = cfg
        self._repo = repo
        self._modules = modules
        self._prompt = build_initial_prompt(cfg.vocabulary, cfg.initial_prompt, cfg.language) or None
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="mlx")
        self._lifecycle = threading.Lock()
        self._loaded = False
        self.device: str | None = None
        self.compute_type: str | None = None

    @property
    def base_prompt(self) -> str | None:
        return self._prompt

    @property
    def ready(self) -> bool:
        return self._loaded

    def _on_worker(self, fn, *args, **kwargs):
        return self._worker.submit(fn, *args, **kwargs).result()

    def load(self) -> None:
        with self._lifecycle:
            if not self._loaded:
                self._on_worker(self._load)

    def _load(self) -> None:
        mlx_whisper, mx = self._modules()
        log.info("loading %s with mlx-whisper (Apple GPU)", self._repo)
        try:
            mlx_whisper.transcribe_module.ModelHolder.get_model(self._repo, mx.float16)
            silence = (np.random.default_rng(0).standard_normal(16000) * 0.001).astype(np.float32)
            mlx_whisper.transcribe(silence, path_or_hf_repo=self._repo, language="en",
                                   temperature=0.0, verbose=None)
        except Exception as exc:
            raise RuntimeError(f"could not load mlx-whisper model {self._repo}: {exc}") from exc
        self._loaded = True
        self.device, self.compute_type = "mlx", "float16"
        log.info("model ready on mlx/float16")

    def unload(self) -> bool:
        with self._lifecycle:
            if not self._loaded:
                return False
            self._on_worker(self._unload)
            return True

    def _unload(self) -> None:
        mlx_whisper, mx = self._modules()
        holder = mlx_whisper.transcribe_module.ModelHolder
        holder.model, holder.model_path = None, None
        self._loaded = False
        gc.collect()
        clear = getattr(mx, "clear_cache", None) or getattr(getattr(mx, "metal", None), "clear_cache", None)
        if clear is not None:
            clear()
        log.info("model unloaded")

    def transcribe(self, audio: np.ndarray, *, fast: bool = False, prompt: str | None = None) -> str:
        if not self._loaded:
            raise RuntimeError("model not loaded")
        return self._on_worker(self._transcribe, audio, fast, self._prompt if prompt is None else prompt)

    def _transcribe(self, audio: np.ndarray, fast: bool, prompt: str | None) -> str:
        mlx_whisper, _ = self._modules()
        result = mlx_whisper.transcribe(
            audio,
            path_or_hf_repo=self._repo,
            language=self._cfg.whisper_language,
            initial_prompt=prompt,
            condition_on_previous_text=False,
            temperature=0.0 if fast else _FINAL_TEMPERATURES,
            verbose=None,
        )
        return str(result.get("text", "")).strip()

    def close(self) -> None:
        self._worker.shutdown(wait=False)
