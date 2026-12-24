"""Linux text injection adapters: they run the commands chosen by ``inject_plan``.

The runner is injected (tests use a fake); the default runs a subprocess with a timeout.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass

from voice_typing.core.paste import InjectionError
from voice_typing.platform.linux import inject_plan as plan
from voice_typing.platform.linux.guard import InjectionGuard

log = logging.getLogger(__name__)

# run(cmd, input_text, timeout) -> (returncode, stdout, stderr)
Runner = Callable[..., tuple[int, str, str]]


def run_command(cmd: list[str], input_text: str | None = None, timeout: float = 5.0) -> tuple[int, str, str]:
    """Run ``cmd``; ``input_text`` goes to stdin. Output pipes are only used without stdin:
    clipboard writers fork a server that keeps inherited pipes open, so stderr goes to a
    temporary file there (never waited on)."""
    try:
        if input_text is None:
            proc = subprocess.run(
                cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout
            )
            return proc.returncode, proc.stdout, proc.stderr
        with tempfile.TemporaryFile() as err:
            proc = subprocess.run(
                cmd, input=input_text.encode("utf-8"), stdout=subprocess.DEVNULL, stderr=err,
                timeout=timeout,
            )
            err.seek(0)
            return proc.returncode, "", err.read().decode("utf-8", "replace")
    except FileNotFoundError:
        return 127, "", f"{cmd[0]}: not found"
    except subprocess.TimeoutExpired:
        return 124, "", f"{cmd[0]}: timed out after {timeout:.0f}s"


def available_tools(which: Callable[[str], str | None] = shutil.which) -> frozenset[str]:
    return frozenset(tool for tool in plan.TOOLS if which(tool))


@dataclass
class ToolBox:
    """The session and the tools found on PATH; a tool that failed is not tried again."""

    session: str
    tools: frozenset[str]

    def __post_init__(self) -> None:
        self._broken: set[str] = set()

    def usable(self) -> frozenset[str]:
        return self.tools - self._broken

    def broken(self) -> frozenset[str]:
        return frozenset(self._broken)

    def mark_broken(self, tool: str, reason: str) -> None:
        if tool not in self._broken:
            log.warning("%s failed (%s); not using it again this session", tool, reason.strip())
        self._broken.add(tool)


def _timeout_for(text: str) -> float:
    return 5.0 + 0.02 * len(text)


class LinuxTyper:
    def __init__(self, mode: str, box: ToolBox, run: Runner = run_command, guard: InjectionGuard | None = None) -> None:
        self._mode = mode
        self._box = box
        self._run = run
        self._guard = guard or InjectionGuard()

    def type_text(self, text: str) -> bool:
        tool = plan.choose_typer(self._mode, self._box.session, self._box.usable(), text)
        if tool is None:
            return False
        with self._guard:
            code, _out, err = self._run(plan.type_command(tool, text), None, _timeout_for(text))
        if code != 0:
            self._box.mark_broken(tool, err or f"exit {code}")
            return False
        return True


class LinuxKeys:
    def __init__(
        self,
        shortcut: str,
        box: ToolBox,
        run: Runner = run_command,
        guard: InjectionGuard | None = None,
        window_class: Callable[[], str | None] | None = None,
    ) -> None:
        self._shortcut = shortcut  # "" = per focused window (X11) or the Linux default
        self._box = box
        self._run = run
        self._guard = guard or InjectionGuard()
        self._window_class = window_class or (lambda: None)

    def release_modifiers(self) -> None:
        pass  # xdotool --clearmodifiers does it per command; wtype/ydotool cannot query them

    def paste(self) -> None:
        window_class = None if self._shortcut or self._box.session != "x11" else self._window_class()
        shortcut = plan.paste_shortcut_for(self._shortcut, self._box.session, window_class)
        log.debug("paste shortcut %s (focused window class %r)", shortcut, window_class)
        self._press(lambda tool: plan.combo_command(tool, shortcut))

    def enter(self) -> None:
        self._press(plan.enter_command)

    def _press(self, command: Callable[[str], list[str]]) -> None:
        while True:
            tool = plan.choose_key_tool(self._box.session, self._box.usable())
            if tool is None:
                raise InjectionError(
                    plan.missing_tool_message(self._box.session, "keys", self._box.broken())
                )
            with self._guard:
                code, _out, err = self._run(command(tool), None, 5.0)
            if code == 0:
                return
            if tool == "wtype":  # compositor without the virtual-keyboard protocol: try ydotool
                self._box.mark_broken(tool, err or f"exit {code}")
                continue
            raise InjectionError(f"{tool} failed: {(err or f'exit {code}').strip()}")


@dataclass(frozen=True)
class TextSnapshot:
    text: str | None  # None: empty or non-text (images are not kept on Linux)


class LinuxClipboard:
    def __init__(self, box: ToolBox, run: Runner = run_command) -> None:
        self._box = box
        self._run = run

    def _tool(self) -> str:
        tool = plan.choose_clipboard_tool(self._box.session, self._box.usable())
        if tool is None:
            raise InjectionError(plan.missing_tool_message(self._box.session, "clipboard"))
        return tool

    def snapshot(self) -> TextSnapshot:
        code, out, _err = self._run(plan.clipboard_read_command(self._tool()), None, 3.0)
        return TextSnapshot(out if code == 0 else None)

    def set_text(self, text: str) -> None:
        self._write(self._tool(), text)

    def restore(self, snap: object) -> None:
        tool = self._tool()
        text = snap.text if isinstance(snap, TextSnapshot) else None
        if text is not None:
            self._write(tool, text)
            return
        clear = plan.clipboard_clear_command(tool)
        if clear is None:
            self._write(tool, "")
        else:
            self._run(clear, None, 3.0)

    def _write(self, tool: str, text: str) -> None:
        code, _out, err = self._run(plan.clipboard_write_command(tool), text, 3.0)
        if code != 0:
            raise InjectionError(f"{tool} could not set the clipboard: {(err or f'exit {code}').strip()}")
