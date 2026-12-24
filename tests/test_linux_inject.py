"""Linux text injection: tool choice, command building and the adapters over a fake runner.

Pure: every OS (no subprocess is started; the runner is injected).
"""

from __future__ import annotations

import pytest

from voice_typing.core.paste import InjectionError
from voice_typing.platform.linux import inject_plan as plan
from voice_typing.platform.linux.guard import InjectionGuard
from voice_typing.platform.linux.injector import LinuxClipboard, LinuxKeys, LinuxTyper, ToolBox

ALL = frozenset({"xdotool", "ydotool", "wtype", "wl-copy", "wl-paste", "xclip", "xsel"})
ACCENTED = "Canción número 3: ¿listo?"


# --- typing tool decision table -------------------------------------------------
@pytest.mark.parametrize("mode", ["auto", "type"])
def test_x11_types_ascii_with_xdotool(mode: str) -> None:
    assert plan.choose_typer(mode, "x11", ALL, "hello, world 42!") == "xdotool"


def test_x11_auto_pastes_non_ascii_text() -> None:
    # xdotool's keysym remapping dropped accents under XWayland (observed in WSLg): paste.
    assert plan.choose_typer("auto", "x11", ALL, ACCENTED) is None


def test_x11_type_mode_lets_xdotool_try_any_text() -> None:
    assert plan.choose_typer("type", "x11", ALL, ACCENTED) == "xdotool"


def test_clipboard_mode_never_types() -> None:
    assert plan.choose_typer("clipboard", "x11", ALL, "hi") is None
    assert plan.choose_typer("clipboard", "wayland", ALL, "hi") is None


def test_wayland_prefers_wtype() -> None:
    assert plan.choose_typer("auto", "wayland", ALL, ACCENTED) == "wtype"


def test_wayland_auto_never_types_with_ydotool() -> None:
    # ydotool types US-layout key codes: wrong characters on other layouts.
    tools = frozenset({"ydotool", "wl-copy", "wl-paste"})
    assert plan.choose_typer("auto", "wayland", tools, "hello") is None


def test_wayland_type_mode_uses_ydotool_for_ascii_only() -> None:
    tools = frozenset({"ydotool", "wl-copy", "wl-paste"})
    assert plan.choose_typer("type", "wayland", tools, "hello, world 42!") == "ydotool"
    assert plan.choose_typer("type", "wayland", tools, ACCENTED) is None  # -> clipboard


def test_xdotool_is_not_used_to_type_on_wayland() -> None:
    # It would only reach XWayland windows and fail silently elsewhere.
    assert plan.choose_typer("auto", "wayland", frozenset({"xdotool"}), "hi") is None


def test_missing_typing_tool_falls_back_to_clipboard() -> None:
    assert plan.choose_typer("type", "x11", frozenset({"xclip"}), "hi") is None


def test_no_session_never_types() -> None:
    assert plan.choose_typer("auto", "none", ALL, "hi") is None


@pytest.mark.parametrize(
    ("session", "tools", "tool"),
    [
        ("x11", ALL, "xdotool"),
        ("wayland", ALL, "wtype"),
        ("wayland", frozenset({"ydotool"}), "ydotool"),
        ("wayland", frozenset({"xdotool"}), None),
        ("x11", frozenset({"wtype"}), None),
    ],
)
def test_key_tool(session: str, tools: frozenset[str], tool: str | None) -> None:
    assert plan.choose_key_tool(session, tools) == tool


@pytest.mark.parametrize(
    ("session", "tools", "tool"),
    [
        ("wayland", ALL, "wl-clipboard"),
        ("wayland", frozenset({"wl-copy"}), None),  # needs wl-paste too
        ("x11", ALL, "xclip"),
        ("x11", frozenset({"xsel"}), "xsel"),
        ("x11", frozenset({"wl-copy", "wl-paste"}), None),
    ],
)
def test_clipboard_tool(session: str, tools: frozenset[str], tool: str | None) -> None:
    assert plan.choose_clipboard_tool(session, tools) == tool


# --- commands ------------------------------------------------------------------------
def test_type_commands_end_options_before_the_text() -> None:
    assert plan.type_command("xdotool", "-rf") == [
        "xdotool", "type", "--clearmodifiers", "--delay", "4", "--", "-rf",
    ]
    assert plan.type_command("wtype", "-x") == ["wtype", "--", "-x"]
    assert plan.type_command("ydotool", "-x") == ["ydotool", "type", "--", "-x"]


def test_paste_shortcut_commands() -> None:
    assert plan.combo_command("xdotool", "ctrl+shift+v") == [
        "xdotool", "key", "--clearmodifiers", "ctrl+shift+v",
    ]
    assert plan.combo_command("wtype", "ctrl+shift+v") == [
        "wtype", "-M", "ctrl", "-M", "shift", "-k", "v", "-m", "shift", "-m", "ctrl",
    ]
    assert plan.combo_command("ydotool", "ctrl+shift+v") == [
        "ydotool", "key", "29:1", "42:1", "47:1", "47:0", "42:0", "29:0",
    ]


def test_win_modifier_is_super_or_logo() -> None:
    assert plan.combo_command("xdotool", "win+v")[-1] == "super+v"
    assert plan.combo_command("wtype", "win+v")[:3] == ["wtype", "-M", "logo"]


def test_enter_commands() -> None:
    assert plan.enter_command("xdotool") == ["xdotool", "key", "--clearmodifiers", "Return"]
    assert plan.enter_command("wtype") == ["wtype", "-k", "Return"]
    assert plan.enter_command("ydotool") == ["ydotool", "key", "28:1", "28:0"]


def test_clipboard_commands() -> None:
    assert plan.clipboard_read_command("wl-clipboard") == ["wl-paste", "--no-newline", "--type", "text"]
    assert plan.clipboard_write_command("wl-clipboard") == ["wl-copy", "--type", "text/plain;charset=utf-8"]
    assert plan.clipboard_clear_command("wl-clipboard") == ["wl-copy", "--clear"]
    assert plan.clipboard_read_command("xclip") == ["xclip", "-selection", "clipboard", "-o", "-t", "UTF8_STRING"]
    assert plan.clipboard_write_command("xclip") == ["xclip", "-selection", "clipboard", "-i"]
    assert plan.clipboard_read_command("xsel") == ["xsel", "--clipboard", "--output"]
    assert plan.clipboard_write_command("xsel") == ["xsel", "--clipboard", "--input"]
    assert plan.clipboard_clear_command("xsel") == ["xsel", "--clipboard", "--clear"]


def test_missing_tool_messages_name_the_packages() -> None:
    x11 = plan.missing_tool_message("x11", "keys")
    assert "xdotool" in x11 and "apt install" in x11 and "dnf install" in x11 and "pacman -S" in x11
    wl = plan.missing_tool_message("wayland", "clipboard")
    assert "wl-clipboard" in wl
    assert "wtype" in plan.missing_tool_message("wayland", "keys")


def test_unsupported_wtype_message_points_to_ydotool() -> None:
    msg = plan.missing_tool_message("wayland", "keys", unsupported={"wtype"})
    assert "does not support wtype" in msg
    assert "ydotool" in msg and "ydotoold" in msg


# --- adapters over a fake runner -------------------------------------------------
class FakeRun:
    def __init__(self, results: dict[str, tuple[int, str, str]] | None = None) -> None:
        self.calls: list[tuple[list[str], str | None]] = []
        self.results = results or {}

    def __call__(self, cmd: list[str], input_text: str | None = None, timeout: float = 5.0):
        self.calls.append((cmd, input_text))
        return self.results.get(cmd[0], (0, "", ""))


def box(session: str, tools: frozenset[str]) -> ToolBox:
    return ToolBox(session, tools)


def test_typer_types_and_marks_the_guard() -> None:
    run, guard = FakeRun(), InjectionGuard(clock=lambda: 0.0)
    typer = LinuxTyper("auto", box("x11", ALL), run, guard)
    assert typer.type_text("hola") is True
    assert run.calls[0][0][:2] == ["xdotool", "type"]
    assert guard.active()  # injected events must not reach the hooks


def test_typer_declines_text_it_cannot_type() -> None:
    run = FakeRun()
    typer = LinuxTyper("type", box("wayland", frozenset({"ydotool", "wl-copy", "wl-paste"})), run)
    assert typer.type_text(ACCENTED) is False
    assert run.calls == []


def test_wtype_unsupported_by_the_compositor_falls_back_and_is_not_retried() -> None:
    run = FakeRun({"wtype": (1, "", "Compositor does not support the virtual keyboard protocol")})
    tools = box("wayland", ALL)
    typer = LinuxTyper("auto", tools, run)
    assert typer.type_text("hola") is False  # caller pastes instead
    assert typer.type_text("again") is False
    assert [c[0][0] for c in run.calls] == ["wtype"]  # marked broken after the first failure
    assert plan.choose_key_tool(tools.session, tools.usable()) == "ydotool"


def test_keys_paste_with_the_configured_shortcut_and_enter() -> None:
    run = FakeRun()
    keys = LinuxKeys("ctrl+shift+v", box("x11", ALL), run)
    keys.release_modifiers()
    keys.paste()
    keys.enter()
    assert [c[0] for c in run.calls] == [
        ["xdotool", "key", "--clearmodifiers", "ctrl+shift+v"],
        ["xdotool", "key", "--clearmodifiers", "Return"],
    ]


def test_keys_after_wtype_failed_explain_the_compositor_lacks_support() -> None:
    run = FakeRun({"wtype": (1, "", "Compositor does not support the virtual keyboard protocol")})
    keys = LinuxKeys("ctrl+shift+v", box("wayland", frozenset({"wtype", "wl-copy", "wl-paste"})), run)
    with pytest.raises(InjectionError, match="does not support wtype"):
        keys.paste()


def test_keys_without_any_tool_raise_a_friendly_error() -> None:
    keys = LinuxKeys("ctrl+shift+v", box("x11", frozenset({"xclip"})), FakeRun())
    with pytest.raises(InjectionError, match="xdotool"):
        keys.paste()


def test_failing_key_tool_raises_injection_error() -> None:
    run = FakeRun({"xdotool": (1, "", "Can't open display")})
    keys = LinuxKeys("ctrl+v", box("x11", ALL), run)
    with pytest.raises(InjectionError, match="Can't open display"):
        keys.paste()


def test_clipboard_snapshot_set_and_restore_text() -> None:
    run = FakeRun({"xclip": (0, "previous", "")})
    clip = LinuxClipboard(box("x11", ALL), run)
    snap = clip.snapshot()
    clip.set_text("nuevo")
    clip.restore(snap)
    assert [c for c in run.calls] == [
        (["xclip", "-selection", "clipboard", "-o", "-t", "UTF8_STRING"], None),
        (["xclip", "-selection", "clipboard", "-i"], "nuevo"),
        (["xclip", "-selection", "clipboard", "-i"], "previous"),
    ]


def test_empty_or_non_text_clipboard_is_cleared_on_restore() -> None:
    run = FakeRun({"wl-paste": (1, "", "No suitable type of content copied")})
    clip = LinuxClipboard(box("wayland", ALL), run)
    snap = clip.snapshot()
    clip.restore(snap)
    assert run.calls[-1][0] == ["wl-copy", "--clear"]


def test_clipboard_without_tool_raises_a_friendly_error() -> None:
    clip = LinuxClipboard(box("wayland", frozenset({"wtype"})), FakeRun())
    with pytest.raises(InjectionError, match="wl-clipboard"):
        clip.set_text("x")


# --- paste shortcut: terminals need Ctrl+Shift+V, other apps Ctrl+V -------------------
@pytest.mark.parametrize("cls", ["gnome-terminal-server", "Gnome-terminal", "konsole", "XTerm", "kitty", "Alacritty"])
def test_x11_terminals_get_ctrl_shift_v(cls: str) -> None:
    assert plan.paste_shortcut_for("", "x11", cls) == "ctrl+shift+v"


@pytest.mark.parametrize("cls", ["firefox", "Gedit", "Tk", "libreoffice-writer"])
def test_x11_other_apps_get_ctrl_v(cls: str) -> None:
    assert plan.paste_shortcut_for("", "x11", cls) == "ctrl+v"


def test_unknown_window_or_wayland_uses_the_linux_default() -> None:
    assert plan.paste_shortcut_for("", "x11", None) == "ctrl+shift+v"
    assert plan.paste_shortcut_for("", "wayland", "firefox") == "ctrl+shift+v"


def test_configured_shortcut_always_wins() -> None:
    assert plan.paste_shortcut_for("ctrl+v", "x11", "konsole") == "ctrl+v"


def test_keys_ask_for_the_window_class_only_when_no_shortcut_is_configured() -> None:
    run = FakeRun()
    asked: list[bool] = []
    keys = LinuxKeys("", box("x11", ALL), run, window_class=lambda: asked.append(True) or "Tk")
    keys.paste()
    assert run.calls[0][0][-1] == "ctrl+v" and asked == [True]
    asked.clear()
    LinuxKeys("ctrl+shift+v", box("x11", ALL), run, window_class=lambda: asked.append(True) or "Tk").paste()
    assert asked == []
