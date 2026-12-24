from __future__ import annotations

import pytest

from voice_typing.core.paste import InjectionError, inject_text, paste_text


class Recorder:
    def __init__(self, fail_on: str | None = None) -> None:
        self.calls: list[str] = []
        self.fail_on = fail_on

    def _rec(self, name: str) -> None:
        self.calls.append(name)
        if name == self.fail_on:
            raise OSError(f"{name} failed")


class FakeClipboard:
    def __init__(self, rec: Recorder) -> None:
        self.rec = rec

    def snapshot(self) -> object:
        self.rec._rec("snapshot")
        return "OLD"

    def set_text(self, text: str) -> None:
        self.rec._rec(f"set_text:{text}")

    def restore(self, snap: object) -> None:
        self.rec._rec(f"restore:{snap}")


class FakeKeys:
    def __init__(self, rec: Recorder) -> None:
        self.rec = rec

    def release_modifiers(self) -> None:
        self.rec._rec("release_modifiers")

    def paste(self) -> None:
        self.rec._rec("paste")

    def enter(self) -> None:
        self.rec._rec("enter")


def run(rec: Recorder, **kw) -> None:
    paste_text(
        "hola",
        clipboard=FakeClipboard(rec),
        keys=FakeKeys(rec),
        sleep=lambda s: rec.calls.append(f"sleep:{s}"),
        **kw,
    )


def test_full_sequence_with_auto_enter() -> None:
    rec = Recorder()
    run(rec, auto_enter=True, enter_delay=0.1, restore_delay=0.2)
    assert rec.calls == [
        "snapshot",
        "set_text:hola",
        "release_modifiers",
        "paste",
        "sleep:0.1",
        "enter",
        "sleep:0.2",
        "restore:OLD",
    ]


def test_without_auto_enter_no_enter_is_sent() -> None:
    rec = Recorder()
    run(rec, auto_enter=False, enter_delay=0.1, restore_delay=0.2)
    assert "enter" not in rec.calls
    assert rec.calls[-1] == "restore:OLD"
    assert rec.calls.index("paste") < rec.calls.index("restore:OLD")


def test_modifiers_are_released_before_paste() -> None:
    rec = Recorder()
    run(rec, auto_enter=True, enter_delay=0, restore_delay=0)
    assert rec.calls.index("release_modifiers") < rec.calls.index("paste")


def test_clipboard_is_restored_even_if_paste_fails() -> None:
    rec = Recorder(fail_on="paste")
    with pytest.raises(OSError):
        run(rec, auto_enter=True, enter_delay=0, restore_delay=0)
    assert rec.calls[-1] == "restore:OLD"
    assert "enter" not in rec.calls


def test_no_restore_if_snapshot_failed() -> None:
    rec = Recorder(fail_on="snapshot")
    with pytest.raises(OSError):
        run(rec, auto_enter=True, enter_delay=0, restore_delay=0)
    assert rec.calls == ["snapshot"]


# --- inject_text: type when the platform can, else paste ---------------------------------
class FakeTyper:
    def __init__(self, rec: Recorder, can_type: bool) -> None:
        self.rec = rec
        self.can_type = can_type

    def type_text(self, text: str) -> bool:
        self.rec._rec(f"type:{text}:{self.can_type}")
        return self.can_type


def inject(rec: Recorder, typer: FakeTyper | None, **kw) -> str:
    return inject_text(
        "hola",
        typer=typer,
        clipboard=FakeClipboard(rec),
        keys=FakeKeys(rec),
        sleep=lambda s: rec.calls.append(f"sleep:{s}"),
        enter_delay=0.1,
        restore_delay=0.2,
        **kw,
    )


def test_typing_skips_the_clipboard() -> None:
    rec = Recorder()
    assert inject(rec, FakeTyper(rec, True), auto_enter=True) == "typed"
    assert rec.calls == ["release_modifiers", "type:hola:True", "sleep:0.1", "enter"]


def test_typing_without_auto_enter() -> None:
    rec = Recorder()
    inject(rec, FakeTyper(rec, True), auto_enter=False)
    assert "enter" not in rec.calls


def test_text_the_typer_declines_is_pasted() -> None:
    rec = Recorder()
    assert inject(rec, FakeTyper(rec, False), auto_enter=True) == "pasted"
    assert rec.calls[1] == "type:hola:False"
    assert rec.calls[2:] == [
        "snapshot", "set_text:hola", "release_modifiers", "paste", "sleep:0.1", "enter",
        "sleep:0.2", "restore:OLD",
    ]


def test_no_typer_means_paste() -> None:
    rec = Recorder()
    assert inject(rec, None, auto_enter=False) == "pasted"
    assert rec.calls[0] == "snapshot"


def test_injection_error_is_user_facing() -> None:
    assert issubclass(InjectionError, RuntimeError)
