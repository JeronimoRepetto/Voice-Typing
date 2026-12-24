import sys
from pathlib import Path

import pytest

from voice_typing.core.keys import default_ptt_key
from voice_typing.core.config import Config, ConfigError, load_config


def test_missing_file_returns_defaults(tmp_path: Path) -> None:
    cfg = load_config(tmp_path / "nope.toml")
    assert cfg == Config()
    assert cfg.model == "large-v3-turbo"
    assert cfg.cpu_model == "small"
    assert cfg.language == "auto"
    assert cfg.device == "cuda"
    assert cfg.compute_type == "float16"
    assert cfg.toggle_hotkey == "ctrl+alt+shift+1"
    assert cfg.ptt_key == default_ptt_key(sys.platform)
    assert cfg.auto_enter is True
    assert cfg.live_preview_interval == 1.0


def test_partial_file_overrides_only_given_keys(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('language = "en"\nauto_enter = false\n', encoding="utf-8")
    cfg = load_config(path)
    assert cfg.language == "en"
    assert cfg.auto_enter is False
    assert cfg.model == "large-v3-turbo"


def test_unknown_keys_are_ignored(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('foo = 1\nmodel = "small"\n', encoding="utf-8")
    assert load_config(path).model == "small"


def test_wrong_type_raises(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('auto_enter = "yes"\n', encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)


def test_int_interval_is_accepted_as_float(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text("live_preview_interval = 2\n", encoding="utf-8")
    assert load_config(path).live_preview_interval == 2.0


def test_invalid_toml_raises(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text("model = \n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)


def test_empty_language_means_autodetect(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('language = ""\n', encoding="utf-8")
    assert load_config(path).whisper_language is None
    assert Config().whisper_language is None  # default "auto"
    assert Config(language="auto").whisper_language is None
    assert Config(language=" AUTO ").whisper_language is None
    assert Config(language="es").whisper_language == "es"
    assert Config(language="EN").whisper_language == "en"


def test_vocabulary_and_replacements_defaults(tmp_path: Path) -> None:
    cfg = load_config(tmp_path / "nope.toml")
    assert cfg.model == "large-v3-turbo"
    assert "GitHub" in cfg.vocabulary
    assert cfg.replacements == {}
    assert cfg.initial_prompt == ""


def test_vocabulary_parsing_and_empty_allowed(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('vocabulary = ["Foo", "Bar"]\n', encoding="utf-8")
    assert load_config(path).vocabulary == ("Foo", "Bar")
    path.write_text("vocabulary = []\n", encoding="utf-8")
    assert load_config(path).vocabulary == ()


def test_vocabulary_wrong_type_raises(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('vocabulary = "Foo"\n', encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)
    path.write_text("vocabulary = [1, 2]\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)


def test_replacements_table_parsing(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('initial_prompt = "Hola."\n[replacements]\n"Antropic" = "Anthropic"\n', encoding="utf-8")
    cfg = load_config(path)
    assert cfg.replacements == {"Antropic": "Anthropic"}
    assert cfg.initial_prompt == "Hola."


def test_replacements_non_string_value_raises(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text("[replacements]\nfoo = 1\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)


def test_llm_defaults_disabled(tmp_path: Path) -> None:
    llm = load_config(tmp_path / "nope.toml").llm
    assert llm.enabled is False
    assert llm.base_url == "http://127.0.0.1:1234/v1"  # localhost costs ~2 s more when refused
    assert llm.model == "qwen/qwen3-4b-2507"
    assert llm.timeout_s == 5.0
    assert llm.load_timeout_s >= 30.0
    assert llm.ttl_s == 600
    assert llm.autostart_server is True
    assert llm.prewarm is True
    assert llm.max_tokens > 0


def test_llm_table_parsing(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(
        '[llm]\nenabled = true\nmodel = "m"\ntimeout_s = 3\nmax_tokens = 100\n', encoding="utf-8"
    )
    llm = load_config(path).llm
    assert llm.enabled is True
    assert llm.model == "m"
    assert llm.timeout_s == 3.0
    assert llm.max_tokens == 100
    assert llm.base_url == "http://127.0.0.1:1234/v1"


def test_llm_lifecycle_keys_parsing(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(
        "[llm]\nttl_s = 120\nload_timeout_s = 45\nautostart_server = false\nprewarm = false\n",
        encoding="utf-8",
    )
    llm = load_config(path).llm
    assert llm.ttl_s == 120
    assert llm.load_timeout_s == 45.0
    assert llm.autostart_server is False
    assert llm.prewarm is False


def test_llm_wrong_type_raises(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('[llm]\nenabled = "yes"\n', encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)
    path.write_text('llm = "on"\n', encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)


def test_whisper_and_gpu_defaults(tmp_path: Path) -> None:
    cfg = load_config(tmp_path / "nope.toml")
    assert cfg.whisper.idle_unload_min == 15
    assert cfg.gpu.lock_path == ""  # empty = %LOCALAPPDATA%\AI-Tools\gpu-lock.json
    assert cfg.gpu.poll_interval_s == 2.0


def test_whisper_and_gpu_tables_parsing(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(
        '[whisper]\nidle_unload_min = 0\n[gpu]\nlock_path = "C:/tmp/lock.json"\npoll_interval_s = 1\n',
        encoding="utf-8",
    )
    cfg = load_config(path)
    assert cfg.whisper.idle_unload_min == 0
    assert cfg.gpu.lock_path == "C:/tmp/lock.json"
    assert cfg.gpu.poll_interval_s == 1.0


def test_whisper_and_gpu_bad_values_raise(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    for text in (
        "[whisper]\nidle_unload_min = -1\n",
        '[whisper]\nidle_unload_min = "15"\n',
        "whisper = 3\n",
        "[gpu]\npoll_interval_s = 0\n",
        "gpu = 1\n",
    ):
        path.write_text(text, encoding="utf-8")
        with pytest.raises(ConfigError):
            load_config(path)


def test_log_transcripts_default_on_and_can_be_disabled(tmp_path: Path) -> None:
    assert load_config(tmp_path / "nope.toml").log_transcripts is True
    path = tmp_path / "config.toml"
    path.write_text("log_transcripts = false\n", encoding="utf-8")
    assert load_config(path).log_transcripts is False


def test_speaker_defaults(tmp_path: Path) -> None:
    sp = load_config(tmp_path / "nope.toml").speaker
    assert sp.enabled is False
    assert 0.0 < sp.threshold < 1.0
    assert sp.min_segment_s == 0.7
    assert sp.max_window_s >= 2 * sp.min_segment_s
    assert sp.max_prints == 12
    assert sp.append_min_similarity == 0.3


def test_speaker_table_parsing(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text("[speaker]\nenabled = true\nthreshold = 0.3\nmin_segment_s = 1\n", encoding="utf-8")
    sp = load_config(path).speaker
    assert (sp.enabled, sp.threshold, sp.min_segment_s) == (True, 0.3, 1.0)


@pytest.mark.parametrize(
    "body",
    [
        "threshold = 1.5", "threshold = -1.5", "min_segment_s = 0", "max_window_s = 0.5",
        "max_prints = 2", "append_min_similarity = 1.5",
    ],
)
def test_speaker_invalid_values_raise(tmp_path: Path, body: str) -> None:
    path = tmp_path / "config.toml"
    path.write_text(f"[speaker]\n{body}\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)


def test_start_armed_defaults_to_true_and_can_be_disabled(tmp_path: Path) -> None:
    assert load_config(tmp_path / "nope.toml").start_armed is True
    path = tmp_path / "config.toml"
    path.write_text("start_armed = false\n", encoding="utf-8")
    assert load_config(path).start_armed is False


def test_incremental_defaults_and_overrides(tmp_path: Path) -> None:
    cfg = Config()
    assert cfg.incremental is True
    assert (cfg.chunk_min_pause_s, cfg.chunk_max_s, cfg.commit_lag_s) == (0.5, 25.0, 1.5)
    path = tmp_path / "config.toml"
    path.write_text(
        "incremental = false\nchunk_min_pause_s = 0.8\nchunk_max_s = 20\ncommit_lag_s = 2\n",
        encoding="utf-8",
    )
    cfg = load_config(path)
    assert cfg.incremental is False
    assert (cfg.chunk_min_pause_s, cfg.chunk_max_s, cfg.commit_lag_s) == (0.8, 20.0, 2.0)


@pytest.mark.parametrize(
    "body", ["chunk_min_pause_s = 0", "chunk_max_s = 4", "commit_lag_s = -1"]
)
def test_invalid_incremental_values_are_rejected(tmp_path: Path, body: str) -> None:
    path = tmp_path / "config.toml"
    path.write_text(body + "\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)


def test_cpu_model_parsing(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('cpu_model = "base"\n', encoding="utf-8")
    assert load_config(path).cpu_model == "base"


def test_load_plan_cuda_first_then_cpu_fallback_model() -> None:
    cfg = Config(model="large-v3-turbo", cpu_model="small", compute_type="float16", cpu_compute_type="int8")
    assert cfg.whisper_load_plan() == (
        ("large-v3-turbo", "cuda", "float16"),
        ("small", "cpu", "int8"),
    )


def test_load_plan_empty_cpu_model_reuses_main_model() -> None:
    cfg = Config(model="large-v3", cpu_model="")
    assert cfg.whisper_load_plan()[-1] == ("large-v3", "cpu", "int8")


def test_load_plan_cpu_device_uses_main_model_only() -> None:
    # An explicit CPU choice means the user picked `model` for the CPU: no silent downgrade.
    cfg = Config(model="medium", cpu_model="small", device="cpu")
    assert cfg.whisper_load_plan() == (("medium", "cpu", "int8"),)


def test_default_vocabulary_is_generic() -> None:
    from voice_typing.core.config import DEFAULT_VOCABULARY

    assert DEFAULT_VOCABULARY, "a small generic tech vocabulary ships by default"
    assert all(term[:1].isalnum() for term in DEFAULT_VOCABULARY)
    assert not {"voice-typing", "voice-typer"} & set(DEFAULT_VOCABULARY)


def test_packaged_example_config_matches_code_defaults() -> None:
    from voice_typing.user_files import packaged_example

    example = packaged_example()
    assert example.is_file()
    assert load_config(Path(str(example))) == Config()


def test_repo_root_has_no_stale_copy_of_the_example() -> None:
    # One source of truth: the example ships inside the package (installed wheels need it).
    assert not (Path(__file__).resolve().parents[1] / "config.example.toml").exists()


def test_injection_defaults(tmp_path: Path) -> None:
    cfg = load_config(tmp_path / "nope.toml")
    assert cfg.inject_mode == "auto"
    assert cfg.paste_shortcut == ""  # the OS default (Linux: ctrl+shift+v)


@pytest.mark.parametrize("mode", ["auto", "type", "clipboard", "TYPE"])
def test_inject_mode_values(tmp_path: Path, mode: str) -> None:
    path = tmp_path / "config.toml"
    path.write_text(f'inject_mode = "{mode}"\n', encoding="utf-8")
    assert load_config(path).inject_mode == mode.lower()


def test_invalid_inject_mode_raises(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('inject_mode = "magic"\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="inject_mode"):
        load_config(path)


def test_paste_shortcut_is_normalized(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('paste_shortcut = " Ctrl+V "\n', encoding="utf-8")
    assert load_config(path).paste_shortcut == "ctrl+v"


@pytest.mark.parametrize("bad", ["v", "ctrl+shift", "ctrl+nope"])
def test_invalid_paste_shortcut_raises(tmp_path: Path, bad: str) -> None:
    path = tmp_path / "config.toml"
    path.write_text(f'paste_shortcut = "{bad}"\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="paste_shortcut"):
        load_config(path)
