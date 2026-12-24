"""Engine factory and the mlx-whisper adapter, with a fake mlx_whisper module. Every OS."""

from __future__ import annotations

import threading
import types

import numpy as np
import pytest

from voice_typing.adapters.mlx_whisper import MlxTranscriber
from voice_typing.adapters.stt import make_transcriber
from voice_typing.adapters.whisper import Transcriber as FasterWhisperTranscriber
from voice_typing.core.config import Config


def _fake_mlx(calls: list):
    holder = types.SimpleNamespace(model=None, model_path=None)

    def get_model(path, dtype):
        calls.append(("load", path, dtype, threading.current_thread().name))
        holder.model, holder.model_path = object(), path
        return holder.model

    holder.get_model = get_model

    def transcribe(audio, **kwargs):
        calls.append(("transcribe", kwargs, threading.current_thread().name))
        return {"text": "  hola mundo ", "segments": [], "language": "es"}

    module = types.SimpleNamespace(transcribe=transcribe)
    module.transcribe_module = types.SimpleNamespace(ModelHolder=holder)
    mx = types.SimpleNamespace(float16="f16", clear_cache=lambda: calls.append(("clear",)))
    return module, mx, holder


def _mlx(calls: list, cfg: Config | None = None) -> tuple[MlxTranscriber, object]:
    module, mx, holder = _fake_mlx(calls)
    cfg = cfg or Config(language="es", vocabulary=("GitHub",))
    return MlxTranscriber(cfg, "mlx-community/whisper-large-v3-turbo", modules=lambda: (module, mx)), holder


def test_factory_picks_mlx_on_apple_silicon_with_mlx() -> None:
    t = make_transcriber(Config(), sys_platform="darwin", machine="arm64", mlx_installed=True)
    assert isinstance(t, MlxTranscriber)


def test_factory_falls_back_to_faster_whisper_on_the_mac_cpu(caplog) -> None:
    with caplog.at_level("WARNING"):
        t = make_transcriber(Config(), sys_platform="darwin", machine="arm64", mlx_installed=False)
    assert isinstance(t, FasterWhisperTranscriber)
    assert t.load_plan == (("small", "cpu", "int8"),)
    assert "mlx-whisper" in caplog.text


def test_factory_keeps_cuda_first_on_windows() -> None:
    t = make_transcriber(Config(), sys_platform="win32", machine="AMD64", mlx_installed=False)
    assert isinstance(t, FasterWhisperTranscriber)
    assert t.load_plan[0][1] == "cuda"


def test_mlx_load_transcribe_unload_on_one_thread() -> None:
    calls: list = []
    t, holder = _mlx(calls)
    assert not t.ready
    t.load()
    assert t.ready and t.device == "mlx" and t.compute_type == "float16"
    text = t.transcribe(np.zeros(16000, dtype=np.float32))
    assert text == "hola mundo"
    assert t.unload() is True
    assert holder.model is None and not t.ready
    assert ("clear",) in calls
    threads = {c[-1] for c in calls if c[0] in ("load", "transcribe")}
    assert len(threads) == 1  # MLX streams are per thread: everything runs on one worker
    t.close()


def test_mlx_transcribe_options() -> None:
    calls: list = []
    t, _ = _mlx(calls)
    t.load()
    t.transcribe(np.zeros(8000, dtype=np.float32), fast=True, prompt="previous text")
    kwargs = [c[1] for c in calls if c[0] == "transcribe"][-1]
    assert kwargs["path_or_hf_repo"] == "mlx-community/whisper-large-v3-turbo"
    assert kwargs["language"] == "es"
    assert kwargs["initial_prompt"] == "previous text"
    assert kwargs["condition_on_previous_text"] is False
    assert kwargs["temperature"] == 0.0  # previews: one greedy pass
    t.transcribe(np.zeros(8000, dtype=np.float32))
    kwargs = [c[1] for c in calls if c[0] == "transcribe"][-1]
    assert kwargs["initial_prompt"] == t.base_prompt
    assert "GitHub" in t.base_prompt
    assert isinstance(kwargs["temperature"], tuple)  # final pass: fallback temperatures
    t.close()


def test_mlx_auto_language_is_none() -> None:
    calls: list = []
    t, _ = _mlx(calls, Config(language="auto"))
    t.load()
    t.transcribe(np.zeros(8000, dtype=np.float32))
    assert [c[1] for c in calls if c[0] == "transcribe"][-1]["language"] is None
    t.close()


def test_mlx_transcribe_before_load_raises() -> None:
    t, _ = _mlx([])
    with pytest.raises(RuntimeError, match="not loaded"):
        t.transcribe(np.zeros(10, dtype=np.float32))
    assert t.unload() is False
    t.close()
