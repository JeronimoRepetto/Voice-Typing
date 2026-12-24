from __future__ import annotations

from pathlib import Path

from voice_typing.core.config import Config, load_config
from voice_typing.core.keys import parse_combo
from voice_typing.core.ptt import Action, PushToTalk
from voice_typing.core.voice_toggle import ENROLL_FIRST_NOTICE, flip_only_mine

RCTRL, LCTRL, LSHIFT, LALT = "right_ctrl", "left_ctrl", "left_shift", "left_alt"
ONE, TWO = "1", "2"
MODS = frozenset({LCTRL, LALT, LSHIFT})


def machine(armed: bool = False) -> PushToTalk:
    m = PushToTalk(
        ptt_key=RCTRL,
        toggle=parse_combo("ctrl+alt+shift+1"),
        voice_toggle=parse_combo("ctrl+alt+shift+2"),
    )
    m.set_armed(armed)
    return m


def down(m: PushToTalk, key: str, mods: frozenset[str] = MODS):
    return m.on_key(key, True, mods)


def up(m: PushToTalk, key: str, mods: frozenset[str] = MODS):
    return m.on_key(key, False, mods)


# --- hotkey matching ------------------------------------------------------


def test_combo_emits_toggle_voice_and_is_swallowed_armed_or_not() -> None:
    for armed in (False, True):
        m = machine(armed)
        d = down(m, TWO)
        assert d.action is Action.TOGGLE_VOICE and d.suppress
        assert up(m, TWO).suppress and up(m, TWO).action is None
        assert m.armed is armed  # never touches the armed state


def test_auto_repeat_flips_once_per_press() -> None:
    m = machine()
    assert down(m, TWO).action is Action.TOGGLE_VOICE
    for _ in range(5):
        d = down(m, TWO)
        assert d.action is None and d.suppress
    up(m, TWO)
    assert down(m, TWO).action is Action.TOGGLE_VOICE


def test_needs_all_modifiers() -> None:
    m = machine()
    d = down(m, TWO, frozenset({LCTRL, LALT}))
    assert d.action is None and not d.suppress


def test_arm_hotkey_unchanged() -> None:
    m = machine()
    assert down(m, ONE).action is Action.TOGGLE and m.armed


def test_disabled_when_no_combo_configured() -> None:
    m = PushToTalk(ptt_key=RCTRL, toggle=parse_combo("ctrl+alt+shift+1"))
    d = down(m, TWO)
    assert d.action is None and not d.suppress


def test_while_paused_still_flips() -> None:
    m = machine(armed=True)
    m.set_paused(True)
    assert down(m, TWO).action is Action.TOGGLE_VOICE


def test_ignored_but_swallowed_while_recording() -> None:
    m = machine(armed=True)
    assert m.on_key(RCTRL, True, frozenset({RCTRL})).action is Action.START
    d = down(m, TWO, frozenset({RCTRL, LCTRL, LALT, LSHIFT}))
    assert d.action is None and d.suppress
    assert m.recording  # the dictation is not aborted by the combo
    assert up(m, TWO).suppress


# --- flip rule ------------------------------------------------------------


def test_flip_on_with_voiceprint() -> None:
    r = flip_only_mine(False, has_voiceprint=True)
    assert r.only_mine is True and r.notice == "Only my voice: ON" and r.changed


def test_flip_off() -> None:
    r = flip_only_mine(True, has_voiceprint=True)
    assert r.only_mine is False and r.notice == "Only my voice: OFF" and r.changed


def test_on_without_voiceprint_stays_off_and_asks_to_enroll() -> None:
    r = flip_only_mine(False, has_voiceprint=False)
    assert r.only_mine is False and not r.changed
    assert r.notice == ENROLL_FIRST_NOTICE == "Enroll your voice first (tray → Enroll my voice…)"


def test_off_without_voiceprint_still_turns_off() -> None:
    r = flip_only_mine(True, has_voiceprint=False)
    assert r.only_mine is False and r.changed and r.notice == "Only my voice: OFF"


# --- config ---------------------------------------------------------------


def test_config_default_and_override(tmp_path: Path) -> None:
    assert Config().voice_toggle_hotkey == "ctrl+alt+shift+2"
    p = tmp_path / "c.toml"
    p.write_text('voice_toggle_hotkey = "ctrl+alt+shift+3"\n', encoding="utf-8")
    assert load_config(p).voice_toggle_hotkey == "ctrl+alt+shift+3"
