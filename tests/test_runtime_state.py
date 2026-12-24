from pathlib import Path

from voice_typing.core.config import Config, LlmConfig
from voice_typing.core.runtime_state import apply_state, load_state, save_state


def test_missing_state_file_is_empty(tmp_path: Path) -> None:
    assert load_state(tmp_path / "state.json") == {}


def test_corrupt_state_file_is_ignored(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    path.write_text("{not json", encoding="utf-8")
    assert load_state(path) == {}
    path.write_text("[1, 2]", encoding="utf-8")
    assert load_state(path) == {}


def test_save_then_load_round_trip_merges_keys(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    path.write_text('{"other": 1}', encoding="utf-8")
    save_state(path, {"llm_enabled": True})
    assert load_state(path) == {"other": 1, "llm_enabled": True}


def test_apply_state_overrides_llm_enabled() -> None:
    cfg = Config(llm=LlmConfig(enabled=False))
    assert apply_state(cfg, {"llm_enabled": True}).llm.enabled is True
    assert apply_state(cfg, {}).llm.enabled is False


def test_apply_state_ignores_non_bool_value() -> None:
    cfg = Config(llm=LlmConfig(enabled=False))
    assert apply_state(cfg, {"llm_enabled": "yes"}).llm.enabled is False


def test_apply_state_overrides_only_my_voice() -> None:
    cfg = Config()
    assert apply_state(cfg, {"only_my_voice": True}).speaker.enabled is True
    assert apply_state(cfg, {"only_my_voice": 1}).speaker.enabled is False
    assert apply_state(cfg, {}).speaker.enabled is False
