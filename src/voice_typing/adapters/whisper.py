"""faster-whisper adapter: load (CUDA first, CPU fallback) and unload to free VRAM.

On macOS (no CUDA) the factory passes ``cuda_possible=False``: CPU with ``cpu_model``.
"""

from __future__ import annotations

import gc
import logging
import threading

import numpy as np

from voice_typing import platform
from voice_typing.core.config import Config
from voice_typing.core.prompt import build_initial_prompt

log = logging.getLogger(__name__)


class Transcriber:
    def __init__(self, cfg: Config, *, cuda_possible: bool = True) -> None:
        self._cfg = cfg
        self.load_plan = cfg.whisper_load_plan(cuda_possible)
        self._model = None
        # initial_prompt only (not hotwords): it biases spelling and shows punctuation style.
        self._prompt = (
            build_initial_prompt(cfg.vocabulary, cfg.initial_prompt, cfg.language) or None
        )
        self._lock = threading.Lock()  # one inference at a time
        self._lifecycle = threading.Lock()  # one load/unload at a time
        self.device: str | None = None
        self.compute_type: str | None = None

    @property
    def base_prompt(self) -> str | None:
        """The vocabulary prompt every transcription uses unless told otherwise."""
        return self._prompt

    @property
    def ready(self) -> bool:
        return self._model is not None

    def load(self) -> None:
        """Load the model and run a tiny warm-up; fall back to CPU on any CUDA error.

        No-op when already loaded; serialised against ``unload``.
        """
        with self._lifecycle:
            if self._model is None:
                self._load()

    def unload(self) -> bool:
        """Drop the model and free its VRAM; waits for a running transcription.

        Returns ``True`` if a model was loaded. A small CUDA context stays in the process.
        """
        with self._lifecycle, self._lock:
            model, self._model = self._model, None
            if model is None:
                return False
            inner = getattr(model, "model", None)  # ctranslate2.models.Whisper
            try:
                if inner is not None and hasattr(inner, "unload_model"):
                    inner.unload_model()  # frees device memory even if a reference lingers
            except Exception:  # noqa: BLE001 - dropping the reference below still frees it
                log.warning("ctranslate2 unload_model failed", exc_info=True)
            del inner, model
        gc.collect()
        log.info("model unloaded")
        return True

    def _load(self) -> None:
        platform.get().prepare_gpu_runtime()  # e.g. CUDA DLL search path on Windows
        from faster_whisper import WhisperModel

        last_exc: Exception | None = None
        for name, device, compute_type in self.load_plan:
            try:
                log.info("loading %s on %s/%s", name, device, compute_type)
                model = WhisperModel(name, device=device, compute_type=compute_type)
                self._warm_up(model)
            except Exception as exc:  # noqa: BLE001 - any backend failure means fallback
                last_exc = exc
                log.warning("model load on %s/%s failed: %s", device, compute_type, exc)
                continue
            self._model = model
            self.device, self.compute_type = device, compute_type
            if device != self.load_plan[0][1]:  # the first (preferred) attempt failed
                log.warning("running on CPU fallback (%s); expect slower transcription", compute_type)
            log.info("model ready on %s/%s", device, compute_type)
            return
        raise RuntimeError(f"could not load whisper model: {last_exc}") from last_exc

    @staticmethod
    def _warm_up(model) -> None:
        # Low-level noise, VAD off, so the encoder/decoder kernels actually run.
        audio = (np.random.default_rng(0).standard_normal(16000) * 0.001).astype(np.float32)
        segments, _ = model.transcribe(audio, language="en", beam_size=1, vad_filter=False)
        list(segments)

    def transcribe(self, audio: np.ndarray, *, fast: bool = False, prompt: str | None = None) -> str:
        """Transcribe float32 mono 16 kHz audio. ``fast`` is for live previews; ``prompt``
        replaces the vocabulary prompt (incremental chunks add the previous text to it)."""
        with self._lock:
            model = self._model
            if model is None:
                raise RuntimeError("model not loaded")
            segments, _ = model.transcribe(
                audio,
                language=self._cfg.whisper_language,
                beam_size=1 if fast else 5,
                vad_filter=True,
                condition_on_previous_text=False,
                initial_prompt=self._prompt if prompt is None else prompt,
            )
            return "".join(s.text for s in segments).strip()
