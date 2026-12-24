from __future__ import annotations

from pathlib import Path

import pytest

from voice_typing.core.config import load_config
from voice_typing.core.config_writer import update_config_file

SAMPLE = """\
# My voice-typing config.
model = "large-v3"   # the big one
language = "es"

# --- Hotkeys ---
toggle_hotkey = "ctrl+alt+shift+1"  # arm / disarm
ptt_key = "right_ctrl"

[llm]
# local server
enabled = true
"""


def test_updates_keys_and_keeps_comments_and_other_keys(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(SAMPLE, encoding="utf-8")

    update_config_file(path, {"ptt_key": "f13", "toggle_hotkey": "ctrl+f9"})

    text = path.read_text(encoding="utf-8")
    assert "# My voice-typing config." in text
    assert 'model = "large-v3"   # the big one' in text
    assert "# --- Hotkeys ---" in text
    assert 'toggle_hotkey = "ctrl+f9"  # arm / disarm' in text
    assert 'ptt_key = "f13"' in text
    assert "# local server" in text
    cfg = load_config(path)
    assert (cfg.ptt_key, cfg.toggle_hotkey, cfg.model, cfg.language) == ("f13", "ctrl+f9", "large-v3", "es")
    assert cfg.llm.enabled is True


def test_new_keys_stay_top_level_when_tables_exist(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(SAMPLE, encoding="utf-8")

    update_config_file(path, {"ptt_mouse_button": "x2", "voice_toggle_hotkey": ""})

    cfg = load_config(path)
    assert cfg.ptt_mouse_button == "x2"
    assert cfg.voice_toggle_hotkey == ""
    assert cfg.llm.enabled is True  # not swallowed into [llm]


def test_missing_file_is_created(tmp_path: Path) -> None:
    path = tmp_path / "sub" / "config.toml"
    update_config_file(path, {"ptt_key": "f14"})
    assert load_config(path).ptt_key == "f14"


def test_write_is_atomic_and_leaves_no_temp_file(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(SAMPLE, encoding="utf-8")
    update_config_file(path, {"ptt_key": "f13"})
    assert sorted(p.name for p in tmp_path.iterdir()) == ["config.toml"]


def test_failed_write_keeps_the_original(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "config.toml"
    path.write_text(SAMPLE, encoding="utf-8")

    def boom(*_args, **_kwargs):
        raise OSError("disk full")

    monkeypatch.setattr("voice_typing.core.config_writer.os.replace", boom)
    with pytest.raises(OSError):
        update_config_file(path, {"ptt_key": "f13"})
    assert path.read_text(encoding="utf-8") == SAMPLE
    assert sorted(p.name for p in tmp_path.iterdir()) == ["config.toml"]


def test_invalid_toml_is_not_overwritten(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text("model = = broken\n", encoding="utf-8")
    with pytest.raises(ValueError):
        update_config_file(path, {"ptt_key": "f13"})
    assert path.read_text(encoding="utf-8") == "model = = broken\n"
