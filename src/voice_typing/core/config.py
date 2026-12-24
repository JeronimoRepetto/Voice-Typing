"""Configuration loading. Pure: reads a TOML file, returns an immutable Config."""

from __future__ import annotations

import sys
import tomllib
from dataclasses import dataclass, field, fields, replace
from pathlib import Path

from voice_typing.core.enrollment_texts import normalize_setting
from voice_typing.core.keys import KeyNameError, default_ptt_key, parse_combo
from voice_typing.core.mouse import normalize_button
from voice_typing.core.prompt import normalize_language
from voice_typing.core.stt_engine import ENGINES


class ConfigError(ValueError):
    """Raised when config.toml exists but is malformed."""


# Popular technical terms Whisper tends to misspell. Add your own names in config.toml.
DEFAULT_VOCABULARY: tuple[str, ...] = (
    "GitHub", "Python", "JavaScript", "TypeScript", "Docker", "Kubernetes", "Linux", "API",
    "JSON", "OpenAI", "ChatGPT", "Claude", "VS Code", "npm", "commit", "pull request",
)


@dataclass(frozen=True)
class LlmConfig:
    """Optional post-correction of the final transcript by a local LLM (LM Studio)."""

    enabled: bool = False
    # 127.0.0.1, not localhost: a refused connection costs ~2 s instead of ~4 s on Windows.
    base_url: str = "http://127.0.0.1:1234/v1"  # OpenAI-compatible server
    model: str = "qwen/qwen3-4b-2507"
    timeout_s: float = 5.0  # request to an already loaded model; on timeout the raw text is pasted
    load_timeout_s: float = 60.0  # request that may have to wait for a just-in-time model load
    ttl_s: int = 600  # LM Studio unloads the JIT-loaded model after this many idle seconds
    autostart_server: bool = True  # run `lms server start` when the server is unreachable
    prewarm: bool = True  # start loading the model when push-to-talk is pressed
    max_tokens: int = 512


@dataclass(frozen=True)
class WhisperConfig:
    """Whisper model lifecycle (the model itself is configured by the top-level keys)."""

    idle_unload_min: int = 15  # unload after this many minutes without dictation; 0 = never


@dataclass(frozen=True)
class GpuConfig:
    """GPU lock consumer (AI-Tools/shared/gpu-coordination.md)."""

    lock_path: str = ""  # empty = per-OS default (core.gpu_lock.default_lock_path)
    poll_interval_s: float = 2.0


@dataclass(frozen=True)
class SpeakerConfig:
    """Only-my-voice: drop speech whose speaker embedding does not match the voiceprint."""

    enabled: bool = False  # the tray toggle (state.json) wins; needs an enrolled voiceprint
    threshold: float = 0.6  # cosine similarity to the voiceprint; lower = more permissive
    min_segment_s: float = 0.7  # shorter windows are not embedded, they follow their neighbours
    max_window_s: float = 3.0  # longer speech is split into windows of at most this length
    merge_gap_s: float = 0.3  # VAD segments closer than this are one segment
    max_prints: int = 12  # stored prints; "Add more of my voice" drops the oldest extra beyond it
    append_min_similarity: float = 0.3  # a new print below this vs. every stored one is rejected


INJECT_MODES = ("auto", "type", "clipboard")

_TABLES = {"llm": LlmConfig, "whisper": WhisperConfig, "gpu": GpuConfig, "speaker": SpeakerConfig}


@dataclass(frozen=True)
class Config:
    # Speech-to-text engine: "auto" (mlx-whisper on Apple Silicon when installed, else
    # faster-whisper), "faster-whisper" or "mlx" (core.stt_engine).
    engine: str = "auto"
    model: str = "large-v3-turbo"
    # Model used when CUDA is unavailable and the load falls back to the CPU; "" = `model`.
    cpu_model: str = "small"
    language: str = "auto"  # ISO code ("es", "en", ...); "auto" or "" = let Whisper detect it
    # Language of the "Only my voice" enrollment reading texts: "auto" (follow `language`, then
    # the OS UI language, else English), "en" or "es".
    enrollment_language: str = "auto"
    device: str = "cuda"  # "cuda" or "cpu"; cuda falls back to cpu (with cpu_model) automatically
    compute_type: str = "float16"
    cpu_compute_type: str = "int8"
    toggle_hotkey: str = "ctrl+alt+shift+1"
    voice_toggle_hotkey: str = "ctrl+alt+shift+2"  # flips "Only my voice"; "" = off
    # Right Ctrl on Windows/Linux, Right Command on macOS (core.keys.default_ptt_key).
    ptt_key: str = field(default_factory=lambda: default_ptt_key(sys.platform))
    ptt_mouse_button: str = "x1"  # second push-to-talk trigger: "x1", "x2" or "none"
    auto_enter: bool = True
    start_armed: bool = True  # armed right after launch, no toggle hotkey needed
    enter_delay: float = 0.08  # seconds between Ctrl+V and Enter
    # How text reaches the focused app. Linux only for now (Windows/macOS always paste):
    # "auto" = type it when a typing tool can, else paste; "type" = also use ydotool (US
    # layout only); "clipboard" = always paste with `paste_shortcut`.
    inject_mode: str = "auto"
    # "" = OS default (Linux X11: ctrl+shift+v in terminals, ctrl+v elsewhere; Wayland:
    # ctrl+shift+v). Linux only for now: Windows always pastes with Ctrl+V.
    paste_shortcut: str = ""
    live_preview: bool = True
    live_preview_interval: float = 1.0  # seconds between partial re-transcriptions
    # Incremental transcription while speaking (core/incremental.py); false = whole recording on release.
    incremental: bool = True
    chunk_min_pause_s: float = 0.5  # a pause at least this long may end a committed chunk
    chunk_max_s: float = 25.0  # past this a chunk is cut at the best shorter pause (or hard)
    commit_lag_s: float = 1.5  # a cut must sit at least this far behind the live edge
    overlay_hide_after: float = 1.5  # seconds the final status stays visible
    sample_rate: int = 16000
    vocabulary: tuple[str, ...] = DEFAULT_VOCABULARY  # terms Whisper should spell correctly
    initial_prompt: str = ""  # raw override; wins over the prompt built from vocabulary
    replacements: dict[str, str] = field(default_factory=dict)  # whole-word, case-sensitive
    log_transcripts: bool = True  # log Whisper text, LLM reply and pasted text (local log only)
    llm: LlmConfig = field(default_factory=LlmConfig)
    whisper: WhisperConfig = field(default_factory=WhisperConfig)
    gpu: GpuConfig = field(default_factory=GpuConfig)
    speaker: SpeakerConfig = field(default_factory=SpeakerConfig)

    @property
    def whisper_language(self) -> str | None:
        """Language code for faster-whisper; ``None`` = auto-detect."""
        return normalize_language(self.language) or None

    def whisper_load_plan(self, cuda_possible: bool = True) -> tuple[tuple[str, str, str], ...]:
        """Ordered ``(model, device, compute_type)`` load attempts (faster-whisper).

        CUDA first (when configured), then the CPU with ``cpu_model``: a large model that
        is fast on a GPU is far too slow on a CPU. An explicit ``device = "cpu"`` keeps
        ``model`` as chosen. ``cuda_possible=False`` (macOS) skips the CUDA attempt.
        """
        if self.device != "cuda":
            return ((self.model, "cpu", self.cpu_compute_type),)
        if not cuda_possible:
            return ((self.cpu_model or self.model, "cpu", self.cpu_compute_type),)
        return (
            (self.model, "cuda", self.compute_type),
            (self.cpu_model or self.model, "cpu", self.cpu_compute_type),
        )


def _coerce_fields(path: Path, data: dict, defaults: object, prefix: str = "") -> dict[str, object]:
    """Type-check scalar keys of ``data`` against the dataclass ``defaults``."""
    overrides: dict[str, object] = {}
    for f in fields(defaults):
        if f.name not in data:
            continue
        value = data[f.name]
        expected = type(getattr(defaults, f.name))
        if expected is float and type(value) is int:
            value = float(value)
        if type(value) is not expected:
            raise ConfigError(
                f"{path}: '{prefix}{f.name}' must be {expected.__name__}, got {type(value).__name__}"
            )
        overrides[f.name] = value
    return overrides


def _normalize_shortcut(path: Path, spec: str) -> str:
    spec = spec.strip().lower().replace(" ", "")
    if not spec:
        return ""
    try:
        combo = parse_combo(spec)
    except KeyNameError as exc:
        raise ConfigError(f"{path}: 'paste_shortcut': {exc}") from None
    if not combo.mods:
        raise ConfigError(f"{path}: 'paste_shortcut' needs a modifier, e.g. \"ctrl+shift+v\"")
    return spec


def load_config(path: Path) -> Config:
    """Load config from ``path``; missing file or missing keys use defaults."""
    if not path.exists():
        return Config()
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: invalid TOML: {exc}") from exc

    overrides: dict[str, object] = {}
    defaults = Config()
    for f in fields(Config):
        if f.name not in data:
            continue
        value = data[f.name]
        if f.name == "vocabulary":
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                raise ConfigError(f"{path}: 'vocabulary' must be a list of strings")
            overrides[f.name] = tuple(value)
            continue
        if f.name == "replacements":
            if not isinstance(value, dict) or not all(
                isinstance(v, str) for v in value.values()
            ):
                raise ConfigError(f"{path}: 'replacements' must be a table of strings")
            overrides[f.name] = dict(value)
            continue
        if f.name in _TABLES:
            if not isinstance(value, dict):
                raise ConfigError(f"{path}: '{f.name}' must be a table")
            table = getattr(defaults, f.name)
            overrides[f.name] = replace(
                table, **_coerce_fields(path, value, table, f"{f.name}.")
            )
            continue
        overrides.update(_coerce_fields(path, {f.name: value}, defaults))
    if "ptt_mouse_button" in overrides:
        overrides["ptt_mouse_button"] = normalize_button(str(overrides["ptt_mouse_button"]))
    if "enrollment_language" in overrides:
        chosen = normalize_setting(str(overrides["enrollment_language"]))
        if chosen is None:
            raise ConfigError(f"{path}: 'enrollment_language' must be \"auto\", \"en\" or \"es\"")
        overrides["enrollment_language"] = chosen
    if "inject_mode" in overrides:
        mode = str(overrides["inject_mode"]).strip().lower()
        if mode not in INJECT_MODES:
            raise ConfigError(f"{path}: 'inject_mode' must be \"auto\", \"type\" or \"clipboard\"")
        overrides["inject_mode"] = mode
    if "engine" in overrides:
        engine = str(overrides["engine"]).strip().lower()
        if engine not in ENGINES:
            raise ConfigError(f"{path}: 'engine' must be \"auto\", \"faster-whisper\" or \"mlx\"")
        overrides["engine"] = engine
    if "paste_shortcut" in overrides:
        overrides["paste_shortcut"] = _normalize_shortcut(path, str(overrides["paste_shortcut"]))
    cfg = replace(defaults, **overrides)
    if cfg.whisper.idle_unload_min < 0:
        raise ConfigError(f"{path}: 'whisper.idle_unload_min' must be >= 0 (0 = never unload)")
    if cfg.gpu.poll_interval_s <= 0:
        raise ConfigError(f"{path}: 'gpu.poll_interval_s' must be > 0")
    if cfg.chunk_min_pause_s <= 0:
        raise ConfigError(f"{path}: 'chunk_min_pause_s' must be > 0")
    if cfg.chunk_max_s < 5:
        raise ConfigError(f"{path}: 'chunk_max_s' must be >= 5 seconds")
    if cfg.commit_lag_s < 0:
        raise ConfigError(f"{path}: 'commit_lag_s' must be >= 0")
    sp = cfg.speaker
    if not -1.0 <= sp.threshold <= 1.0:
        raise ConfigError(f"{path}: 'speaker.threshold' must be between -1 and 1 (cosine)")
    if sp.min_segment_s <= 0:
        raise ConfigError(f"{path}: 'speaker.min_segment_s' must be > 0")
    if sp.max_window_s < 2 * sp.min_segment_s:
        raise ConfigError(f"{path}: 'speaker.max_window_s' must be >= 2 x min_segment_s")
    if sp.max_prints < 3:
        raise ConfigError(f"{path}: 'speaker.max_prints' must be >= 3 (the 3 enrollment rounds)")
    if not -1.0 <= sp.append_min_similarity <= 1.0:
        raise ConfigError(f"{path}: 'speaker.append_min_similarity' must be between -1 and 1")
    return cfg
