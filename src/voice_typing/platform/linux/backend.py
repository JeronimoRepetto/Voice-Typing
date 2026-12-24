"""Linux ``Platform`` (X11 and Wayland).

- Hotkeys: evdev (``/dev/input``, needs the ``input`` group; X11 and Wayland), else the X11
  RECORD extension. Neither can swallow keys: hotkeys also reach the focused app.
- Text: typed with xdotool (X11) / wtype or ydotool (Wayland), else clipboard + paste
  shortcut (``inject_mode``, ``paste_shortcut``); clipboard via xclip/xsel or wl-clipboard.
- Single instance: flock in ``$XDG_RUNTIME_DIR``; liveness: signal 0.
- GPU: preloads the pip NVIDIA libraries; tray: pystray, optional; overlay: Tk (X11/XWayland).

OS-specific modules are imported on first use, so selecting the platform stays cheap and the
module imports on every OS (the tests use it on Windows too).
"""

from __future__ import annotations

import logging
import os
import queue
from collections.abc import Callable, Mapping
from pathlib import Path

from voice_typing.core.gpu_lock import default_lock_path
from voice_typing.core.paste import TyperPort
from voice_typing.platform.linux import inject_plan
from voice_typing.platform.linux.guard import InjectionGuard
from voice_typing.platform.linux.session import InputPlan, detect_session, plan_input_backend
from voice_typing.platform.pending import PlatformNotSupportedError
from voice_typing.platform.ports import (
    ClipboardPort,
    InputHook,
    InstanceLock,
    KeyDecider,
    KeysPort,
    MouseDecider,
    OverlayPort,
    TrayPort,
)

log = logging.getLogger(__name__)
_summary_logged = False

_PORTAUDIO_FIX = (
    "voice-typing needs the PortAudio library for the microphone. Install it: "
    "sudo apt install libportaudio2 / sudo dnf install portaudio / sudo pacman -S portaudio"
)
_TK_FIX = (
    "voice-typing needs Tk for its overlay. Install it: "
    "sudo apt install python3-tk tk / sudo dnf install python3-tkinter tk / sudo pacman -S tk"
)


class LinuxPlatform:
    name = "linux"

    def __init__(self, env: Mapping[str, str] | None = None) -> None:
        self._env = os.environ if env is None else env
        self._session = detect_session(self._env)
        self._guard = InjectionGuard()
        self._input: InputPlan | None = None
        self._box = None

    # --- checks -----------------------------------------------------------------------
    def input_plan(self) -> InputPlan:
        if self._input is None:
            from voice_typing.platform.linux.evdev_input import probe_access
            from voice_typing.platform.linux.x11_input import record_available

            evdev = probe_access()
            has_display = bool(self._env.get("DISPLAY"))
            xrecord = evdev != "ok" and has_display and record_available()
            self._input = plan_input_backend(
                evdev=evdev, session=self._session, has_display=has_display, xrecord=xrecord
            )
        return self._input

    def ensure_supported(self) -> None:
        if self._session == "none":
            raise PlatformNotSupportedError(
                "voice-typing needs a graphical desktop session (X11 or Wayland): "
                "DISPLAY and WAYLAND_DISPLAY are not set."
            )
        try:
            import sounddevice  # noqa: F401 - loads libportaudio
        except OSError:
            raise PlatformNotSupportedError(_PORTAUDIO_FIX) from None
        try:
            import tkinter  # noqa: F401
        except ImportError:
            raise PlatformNotSupportedError(_TK_FIX) from None
        plan = self.input_plan()
        if plan.backend is None:
            raise PlatformNotSupportedError(plan.error)
        self._log_summary(plan)

    def _log_summary(self, plan: InputPlan) -> None:
        global _summary_logged
        if _summary_logged:
            return  # ensure_supported runs twice per start (main, run_app)
        _summary_logged = True
        box = self._toolbox()
        tools = box.usable()
        log.info(
            "linux: session=%s hotkeys=%s typing=%s keys=%s clipboard=%s (tools found: %s)",
            self._session, plan.backend,
            inject_plan.choose_typer("auto", self._session, tools, "a") or "clipboard",
            inject_plan.choose_key_tool(self._session, tools) or "-",
            inject_plan.choose_clipboard_tool(self._session, tools) or "-",
            ", ".join(sorted(tools)) or "none",
        )
        if plan.warning:
            log.warning("%s", plan.warning)
        if inject_plan.choose_key_tool(self._session, tools) is None:
            log.warning("%s", inject_plan.missing_tool_message(self._session, "keys"))
        if inject_plan.choose_clipboard_tool(self._session, tools) is None:
            log.warning("%s", inject_plan.missing_tool_message(self._session, "clipboard"))

    def _toolbox(self):
        if self._box is None:
            from voice_typing.platform.linux.injector import ToolBox, available_tools

            self._box = ToolBox(self._session, available_tools())
        return self._box

    # --- ports ------------------------------------------------------------------------
    def prepare_gpu_runtime(self) -> list[Path]:
        from voice_typing.platform.linux.gpu_runtime import prepare

        return prepare()

    def acquire_single_instance(self) -> InstanceLock | None:
        from voice_typing.platform.linux.single_instance import acquire, lock_dir

        return acquire(lock_dir(self._env))

    def control_path(self) -> Path | None:
        from voice_typing.platform.linux.single_instance import control_socket_path

        return control_socket_path(self._env)

    def pid_alive(self, pid: int) -> bool:
        from voice_typing.platform.linux.process import pid_alive

        return pid_alive(pid)

    def gpu_lock_path(self, env: Mapping[str, str]) -> Path:
        return default_lock_path(env, platform="linux")

    def _hook(self, kind: str, decide, actions: queue.SimpleQueue) -> InputHook:
        if self.input_plan().backend == "x11":
            from voice_typing.platform.linux.x11_input import XRecordHook

            return XRecordHook(kind, decide, actions, self._guard)
        from voice_typing.platform.linux.evdev_input import EvdevHook

        return EvdevHook(kind, decide, actions, self._guard)

    def keyboard_hook(self, decide: KeyDecider, actions: queue.SimpleQueue) -> InputHook:
        return self._hook("keyboard", decide, actions)

    def mouse_hook(self, decide: MouseDecider, actions: queue.SimpleQueue) -> InputHook:
        return self._hook("mouse", decide, actions)

    def clipboard(self) -> ClipboardPort:
        from voice_typing.platform.linux.injector import LinuxClipboard

        return LinuxClipboard(self._toolbox())

    def keys(self, paste_shortcut: str = "") -> KeysPort:
        from voice_typing.platform.linux.injector import LinuxKeys
        from voice_typing.platform.linux.x11_input import active_window_class

        return LinuxKeys(
            paste_shortcut, self._toolbox(), guard=self._guard, window_class=active_window_class
        )

    def typer(self, inject_mode: str) -> TyperPort | None:
        from voice_typing.platform.linux.injector import LinuxTyper

        return LinuxTyper(inject_mode, self._toolbox(), guard=self._guard)

    def tray(self, **callbacks: Callable) -> TrayPort:
        from voice_typing.platform.linux.tray import make_tray

        return make_tray(**callbacks)

    def overlay(self, hide_after: float) -> OverlayPort:
        from voice_typing.adapters.overlay import Overlay
        from voice_typing.platform.linux.overlay_style import show_overlay_window

        return Overlay(hide_after, show_overlay_window, visibility="map")
