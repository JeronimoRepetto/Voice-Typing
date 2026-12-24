"""Speech-to-text engine selection and the mlx-whisper model mapping. Pure: every OS."""

from __future__ import annotations

from pathlib import Path

import pytest

from voice_typing.core.config import Config, ConfigError, load_config
from voice_typing.core.stt_engine import ENGINES, choose_engine, mlx_repo_for

MAC_ARM = ("darwin", "arm64")


@pytest.mark.parametrize(
    ("engine", "os_arch", "mlx_installed", "expected", "cuda"),
    [
        # auto: Apple Silicon with mlx-whisper installed -> mlx (Metal GPU)
        ("auto", MAC_ARM, True, "mlx", False),
        # auto: Apple Silicon without mlx-whisper -> faster-whisper on the CPU
        ("auto", MAC_ARM, False, "faster-whisper", False),
        # Intel Macs and Rosetta Pythons -> faster-whisper on the CPU (no CUDA on macOS)
        ("auto", ("darwin", "x86_64"), True, "faster-whisper", False),
        # Windows / Linux -> faster-whisper with CUDA first
        ("auto", ("win32", "AMD64"), False, "faster-whisper", True),
        ("auto", ("linux", "x86_64"), False, "faster-whisper", True),
        ("auto", ("linux", "aarch64"), True, "faster-whisper", True),
        # explicit choices
        ("faster-whisper", MAC_ARM, True, "faster-whisper", False),
        ("mlx", MAC_ARM, True, "mlx", False),
        ("mlx", MAC_ARM, False, "faster-whisper", False),
        ("mlx", ("win32", "AMD64"), True, "faster-whisper", True),
    ],
)
def test_engine_table(engine, os_arch, mlx_installed, expected, cuda) -> None:
    choice = choose_engine(engine, "large-v3-turbo", *os_arch, mlx_installed=mlx_installed)
    assert choice.engine == expected
    assert choice.cuda_possible is cuda
    if expected == "mlx":
        assert choice.mlx_repo == "mlx-community/whisper-large-v3-turbo"
    else:
        assert choice.mlx_repo is None


def test_explicit_mlx_that_cannot_run_explains_why() -> None:
    choice = choose_engine("mlx", "large-v3-turbo", *MAC_ARM, mlx_installed=False)
    assert choice.note is not None and "mlx-whisper" in choice.note
    choice = choose_engine("mlx", "large-v3-turbo", "win32", "AMD64", mlx_installed=True)
    assert choice.note is not None and "Apple Silicon" in choice.note


def test_auto_on_apple_silicon_without_mlx_suggests_installing_it() -> None:
    choice = choose_engine("auto", "small", *MAC_ARM, mlx_installed=False)
    assert choice.note is not None and "mlx-whisper" in choice.note


def test_auto_elsewhere_is_silent() -> None:
    assert choose_engine("auto", "small", "win32", "AMD64", mlx_installed=False).note is None


def test_unmapped_model_falls_back_to_faster_whisper() -> None:
    choice = choose_engine("auto", "./my-ct2-model", *MAC_ARM, mlx_installed=True)
    assert choice.engine == "faster-whisper"
    assert choice.note is not None and "./my-ct2-model" in choice.note


@pytest.mark.parametrize(
    ("model", "repo"),
    [
        ("large-v3-turbo", "mlx-community/whisper-large-v3-turbo"),
        ("turbo", "mlx-community/whisper-large-v3-turbo"),
        ("large-v3", "mlx-community/whisper-large-v3-mlx"),
        ("large", "mlx-community/whisper-large-v3-mlx"),
        ("large-v2", "mlx-community/whisper-large-v2-mlx"),
        ("large-v1", "mlx-community/whisper-large-v1-mlx"),
        ("medium", "mlx-community/whisper-medium-mlx"),
        ("small", "mlx-community/whisper-small-mlx"),
        ("base", "mlx-community/whisper-base-mlx"),
        ("tiny", "mlx-community/whisper-tiny-mlx"),
        ("small.en", "mlx-community/whisper-small.en-mlx"),
        ("medium.en", "mlx-community/whisper-medium.en-mlx"),
        ("distil-large-v3", "mlx-community/distil-whisper-large-v3"),
        ("distil-medium.en", "mlx-community/distil-whisper-medium.en"),
        (" Large-V3-Turbo ", "mlx-community/whisper-large-v3-turbo"),
        # Already a Hugging Face repo id: used as is.
        ("mlx-community/whisper-small-mlx-4bit", "mlx-community/whisper-small-mlx-4bit"),
        # faster-whisper-only names and local paths have no mlx equivalent.
        ("Systran/faster-whisper-small", None),
        ("distil-large-v2", None),
        ("C:\\models\\ct2", None),
        ("./model", None),
        ("", None),
    ],
)
def test_mlx_repo_mapping(model: str, repo: str | None) -> None:
    assert mlx_repo_for(model) == repo


def test_engines_constant() -> None:
    assert ENGINES == ("auto", "faster-whisper", "mlx")


def test_config_engine_default_and_validation(tmp_path: Path) -> None:
    assert Config().engine == "auto"
    path = tmp_path / "config.toml"
    path.write_text('engine = "MLX"\n', encoding="utf-8")
    assert load_config(path).engine == "mlx"
    path.write_text('engine = "whisper.cpp"\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="engine"):
        load_config(path)


def test_load_plan_without_cuda_uses_the_cpu_model() -> None:
    # macOS: faster-whisper has no GPU backend, so skip the doomed CUDA attempt.
    cfg = Config(model="large-v3-turbo", cpu_model="small")
    assert cfg.whisper_load_plan(cuda_possible=False) == (("small", "cpu", "int8"),)
    assert Config(cpu_model="").whisper_load_plan(cuda_possible=False) == (
        ("large-v3-turbo", "cpu", "int8"),
    )
    # An explicit CPU device still keeps `model`.
    assert Config(model="medium", device="cpu").whisper_load_plan(cuda_possible=False) == (
        ("medium", "cpu", "int8"),
    )
