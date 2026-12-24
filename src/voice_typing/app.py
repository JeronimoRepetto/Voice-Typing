"""Wiring: hook -> state machine -> controller thread -> recorder/transcriber/injector.

Threads:
  main        Tk overlay mainloop
  kbd-hook    global keyboard hook (Windows: WH_KEYBOARD_LL loop; decides only, never blocks)
  mouse-hook  global mouse hook for the side-button trigger (same rules)
  controller  consumes actions, starts/stops the recorder
  preview     one per dictation: commits incremental chunks at pauses (dictation.py) and shows
              committed text + a fast transcription of the uncommitted tail
  whisper     single worker for every transcription (chunks, preview tail, final pass)
  mlx         mlx-whisper only (Apple Silicon): the one thread MLX loads and runs on
  llm-chunks  single worker correcting committed chunks with the local LLM while recording
  finisher    single worker: final transcription + optional LLM correction + paste, and the
              model unloads (queued behind any in-flight dictation so it finishes first)
  loader      loads whisper (startup, arming, push-to-talk while unloaded)
  gpu-lock    polls the shared GPU lock file every ~2 s and ticks the idle-unload check
  llm-warmup  background request that makes LM Studio load the LLM while the user speaks
  lms-server  starts LM Studio's server (`lms server start`) when it is unreachable
  enroll      "Enroll my voice…" (3 guided rounds) / "Add more of my voice…" (1 round): records
              the read-aloud texts and builds/extends the voiceprints (CPU)
"""

from __future__ import annotations

import logging
import os
import queue
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path

from voice_typing.adapters.audio import Recorder
from voice_typing.adapters.settings_window import SettingsWindow
from voice_typing.adapters import lms_server
from voice_typing.adapters.gpu_lock_watcher import GpuLockWatcher
from voice_typing.adapters.llm import LlmClient
from voice_typing.adapters.speaker import MODEL_ID as SPEAKER_MODEL_ID
from voice_typing.adapters.speaker import SpeakerEmbedder, speech_spans
from voice_typing.adapters.stt import make_transcriber
from voice_typing.core.bindings import (
    Bindings,
    bindings_from_config,
    combo_label,
    config_values,
    key_label,
    mouse_label,
)
from voice_typing.core.capture import BindingCapture, CaptureMode, CaptureResult, mode_for
from voice_typing.core.config import Config
from voice_typing.core.config_writer import update_config_file
from voice_typing.core.correction import CooldownGate, CorrectionResult, correct_transcript
from voice_typing.core.enrollment_texts import (
    Round,
    extra_round_for,
    get_ready_line,
    read_aloud_line,
    resolve_enrollment_language,
    round_tag,
    rounds_for,
)
from voice_typing.core.incremental import join_texts
from voice_typing.core.keys import parse_combo, parse_key
from voice_typing.core.model_lifecycle import Effect, Event, ModelLifecycle
from voice_typing.core.paste import InjectionError, inject_text
from voice_typing.core.ptt import Action, Decision, PushToTalk
from voice_typing.core.runtime_state import save_state
from voice_typing.core.speaker import (
    ConfirmTwice,
    Print,
    ScoreCache,
    Voiceprint,
    add_print,
    check_consistent,
    cosine,
    enroll_round,
    format_segment_log,
    load_voiceprint,
    preview_hint,
    provisional,
    save_voiceprint,
    verify_speech,
)
from voice_typing.core.text_filter import apply_replacements, clean_transcript
from voice_typing.core.ui_language import detect_os_ui_language
from voice_typing.core.voice_toggle import flip_only_mine
from voice_typing.core.warmup import WarmupTracker, correction_timeout
from voice_typing.dictation import ChunkParams, IncrementalRun, Outcome
from voice_typing.platform import Platform
from voice_typing.platform import get as get_platform
from voice_typing.adapters.control_socket import ControlServer
from voice_typing.platform.ports import ClipboardPort, InputHook, TyperPort

log = logging.getLogger(__name__)

MIN_AUDIO_SECONDS = 0.3
MIN_PREVIEW_SECONDS = 0.6
CLIPBOARD_RESTORE_DELAY = 0.25
LLM_RETRY_AFTER = 60.0  # seconds to skip the LLM after it was unreachable
LLM_WARMUP_DEBOUNCE = 60.0  # no new warm-up within this many seconds of a successful request
_REPLIED = ("ok", "unchanged", "rejected")  # correction reasons that mean the server answered
PAUSED_NOTICE = "Paused: meeting in progress"
LLM_UNLOAD_WAIT_S = 15.0  # wait this long for a running LLM warm-up before unloading the LLM
NOT_YOUR_VOICE = "Not your voice"
ENROLL_COUNTDOWN_S = 3  # "get ready" seconds before recording starts
ROUND_SECONDS = 20  # each guided round's text takes ~15 s to read
ROUND_MIN_SPEECH_S = 8.0
ROUND_MIN_CHUNKS = 3
ROUND_MAX_ATTEMPTS = 3  # a failed round is retried this many times in total, then the session fails
ROUND_RETRY_PAUSE_S = 3.0  # time to read why a round failed before it restarts
RESET_CONFIRM_S = 5.0  # "Reset my voice" must be clicked twice within this many seconds
SPEAKER_PAD_S = 0.2  # silence between kept segments sent to whisper
# Preview windows ending this close to the live edge may still grow or be re-split (VAD
# hangover + merge gap): their decision is provisional (logged at debug level).
PREVIEW_SETTLE_S = 0.8
_STOP = object()
_TICK = object()  # idle-unload check, posted by the gpu-lock watcher on every poll


class App:
    def __init__(
        self,
        cfg: Config,
        state_path: Path | None = None,
        platform: Platform | None = None,
        config_path: Path | None = None,
    ) -> None:
        self.cfg = cfg
        self._platform = platform or get_platform()
        self._state_path = state_path
        self._config_path = config_path  # where the Settings window saves the bindings
        self._llm = LlmClient(cfg.llm)
        self._llm_enabled = cfg.llm.enabled  # flipped at runtime from the tray
        self._llm_gate = CooldownGate(LLM_RETRY_AFTER)
        self._llm_warmup = WarmupTracker(ttl_s=cfg.llm.ttl_s, debounce_s=LLM_WARMUP_DEBOUNCE)
        self._server_lock = threading.Lock()
        self._machine = PushToTalk(*_machine_bindings(bindings_from_config(cfg)))
        self._machine_lock = threading.Lock()
        self._actions: queue.SimpleQueue = queue.SimpleQueue()
        self._hook = self._platform.keyboard_hook(self._decide, self._actions)
        # Created on demand (see _sync_mouse_hook): only while a side button is bound or captured.
        self._mouse_hook: InputHook | None = None
        self._capture: BindingCapture | None = None  # Settings window capturing a binding
        self._settings = SettingsWindow(self)
        self._recorder = Recorder(cfg.sample_rate)
        self._transcriber = make_transcriber(cfg)  # faster-whisper or mlx-whisper
        self._first_load = threading.Event()  # first load attempt finished (selftest, tray)
        self._model_error: str | None = None
        # Whisper lifecycle; touched by the controller thread, read by the finisher.
        self._lifecycle = ModelLifecycle(idle_unload_s=cfg.whisper.idle_unload_min * 60)
        self._lc_cond = threading.Condition()
        lock_path = (
            Path(cfg.gpu.lock_path) if cfg.gpu.lock_path else self._platform.gpu_lock_path(os.environ)
        )
        self._watcher = GpuLockWatcher(
            lock_path,
            cfg.gpu.poll_interval_s,
            on_change=lambda valid: self._actions.put(
                Event.LOCK_VALID if valid else Event.LOCK_INVALID
            ),
            on_tick=lambda: self._actions.put(_TICK),
            pid_alive=self._platform.pid_alive,
        )
        # "Only my voice": the voiceprint lives next to state.json (user data dir, local only).
        self._voiceprint_path = state_path.with_name("voiceprint.npz") if state_path else None
        self._voiceprint = self._load_voiceprint()
        self._only_mine = cfg.speaker.enabled  # flipped at runtime from the tray
        if self._only_mine and self._voiceprint is None:
            log.warning("only-my-voice is on but no voiceprint is enrolled: filter inactive")
        self._embedder = SpeakerEmbedder()  # CPU onnxruntime, created on first use
        self._enroll_lock = threading.Lock()
        self._enrolling = False
        self._enroll_cancel = threading.Event()
        self._reset_confirm = ConfirmTwice(RESET_CONFIRM_S)
        self._score_cache = ScoreCache()  # replaced on every PTT press (one per dictation)
        self._overlay = self._platform.overlay(cfg.overlay_hide_after)
        self._tray = self._platform.tray(
            is_armed=lambda: self._machine.armed,
            on_toggle=self.toggle_armed,
            on_quit=self.quit,
            is_llm_enabled=lambda: self._llm_enabled,
            on_toggle_llm=self.toggle_llm,
            is_only_mine=lambda: self._only_mine and self._voiceprint is not None,
            on_toggle_only_mine=self.toggle_only_mine,
            on_enroll=self.enroll_voice,
            on_add_voice=self.add_voice,
            on_reset_voice=self.reset_voice,
            on_settings=self.open_settings,
        )
        self._finisher = ThreadPoolExecutor(max_workers=1, thread_name_prefix="finisher")
        # One worker per model: Whisper is shared by chunks, preview and final pass.
        self._stt = ThreadPoolExecutor(max_workers=1, thread_name_prefix="whisper")
        self._llm_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="llm-chunks")
        self._run: IncrementalRun | None = None  # current dictation's incremental chunks
        self._clipboard: ClipboardPort | None = None  # created on the finisher thread
        self._typer: TyperPort | None = None  # created on the finisher thread (Linux only)
        self._typer_ready = False
        self._control: ControlServer | None = None
        self._session = 0  # bumps on every start/stop/cancel; stale work checks it
        self._quitting = False
        self._exit_code = 0

    # --- hook thread --------------------------------------------------------
    def _decide(self, key: str, is_down: bool, mods: frozenset[str]) -> Decision:
        with self._machine_lock:
            return self._machine.on_key(key, is_down, mods)

    def _decide_mouse(self, button: str, is_down: bool) -> Decision:
        with self._machine_lock:
            return self._machine.on_mouse(button, is_down)

    # --- lifecycle ----------------------------------------------------------
    def run(self, *, selftest: bool = False, open_settings: bool = False) -> int:
        self._overlay.build()
        self._tray.start()
        control_path = self._platform.control_path()
        if control_path is not None:
            self._control = ControlServer(control_path, self._on_control)
            self._control.start()
        if open_settings:
            self.open_settings()
        self._hook.start()
        self._sync_mouse_hook()
        threading.Thread(target=self._report_hook_error, name="hook-check", daemon=True).start()
        # Read the lock before the eager startup load so a meeting in progress wins.
        if self.cfg.start_armed:
            # `armed` survives a pause, so a meeting in progress just defers it.
            with self._machine_lock:
                self._machine.set_armed(True)
            log.info("armed=True (start_armed)")
        paused_at_start = self._watcher.poll()  # enqueues LOCK_VALID/LOCK_INVALID
        self._actions.put(Event.ARM)  # eager first load (a no-op when paused)
        threading.Thread(target=self._controller, name="controller", daemon=True).start()
        self._watcher.start()
        if self._llm_enabled and not selftest:
            self._ensure_llm_server_async()
        if selftest:
            threading.Thread(target=self._selftest, name="selftest", daemon=True).start()
        if not paused_at_start:
            self._overlay.post_status("Loading speech model…", "busy")
        self._overlay.mainloop()
        self._shutdown()
        return self._exit_code

    def _report_hook_error(self) -> None:
        """Show why the global keyboard hook could not start (e.g. a missing macOS permission)."""
        if self._hook.installed.wait(10) and self._hook.error:
            self._overlay.post_status(self._hook.error, "listening")

    def _selftest(self) -> None:
        ok = self._hook.installed.wait(10) and self._hook.error is None
        log.info("selftest: keyboard hook installed=%s", ok)
        if self._mouse_hook is None:
            log.info("selftest: mouse hook disabled (ptt_mouse_button = none)")
        else:
            mouse_ok = self._mouse_hook.installed.wait(10) and self._mouse_hook.error is None
            log.info("selftest: mouse hook installed=%s", mouse_ok)
            ok = ok and mouse_ok
        self._first_load.wait(600)
        log.info(
            "selftest: model ready=%s device=%s compute_type=%s error=%s",
            self._transcriber.ready, self._transcriber.device,
            self._transcriber.compute_type, self._model_error,
        )
        self._exit_code = 0 if ok and self._transcriber.ready else 1
        log.info("selftest: %s", "PASS" if self._exit_code == 0 else "FAIL")
        self.quit()

    def quit(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        log.info("quitting")
        self._actions.put(_STOP)
        self._overlay.post_quit()

    def _on_control(self, command: str) -> None:
        """Control socket thread: ``voice-typing --settings`` / ``--quit`` from a shell."""
        if command == "settings":
            self.open_settings()
        elif command == "quit":
            self.quit()

    def _shutdown(self) -> None:
        if self._control is not None:
            self._control.stop()
        self._watcher.stop()
        self._hook.stop()
        if self._mouse_hook is not None:
            self._mouse_hook.stop()
        self._recorder.stop()
        self._tray.stop()
        if self._run is not None:
            self._run.cancel()
        self._finisher.shutdown(wait=True, cancel_futures=True)  # may still use the workers below
        self._stt.shutdown(wait=True, cancel_futures=True)
        self._llm_pool.shutdown(wait=True, cancel_futures=True)
        log.info("stopped")

    # --- whisper lifecycle (see core/model_lifecycle.py) -------------------------
    def _lifecycle_event(self, event: Event) -> None:
        """Controller thread only: feed the state machine and run its effects off-thread."""
        with self._lc_cond:
            effects = self._lifecycle.handle(event, time.monotonic())
            self._lc_cond.notify_all()
        for effect in effects:
            if effect is Effect.LOAD:
                threading.Thread(target=self._load_model, name="loader", daemon=True).start()
            elif effect is Effect.UNLOAD:
                self._finisher.submit(self._unload_whisper, event.value)
            elif effect is Effect.PAUSE:
                self._enter_pause()
            elif effect is Effect.RESUME:
                self._exit_pause()

    def _on_tick(self) -> None:
        if self._recorder.recording:
            return
        with self._lc_cond:
            due = self._lifecycle.idle_due(time.monotonic())
        if due:
            log.info("no dictation for %d min: unloading whisper", self.cfg.whisper.idle_unload_min)
            self._lifecycle_event(Event.IDLE_TIMEOUT)
            self._refresh_tray()

    def _load_model(self) -> None:
        with self._lc_cond:
            paused = self._lifecycle.paused
        if paused:  # a pause landed before this thread ran: never load while paused
            self._actions.put(Event.LOAD_FAILED)
            return
        first = not self._first_load.is_set()
        started = time.perf_counter()
        try:
            self._transcriber.load()
        except Exception as exc:  # noqa: BLE001
            log.exception("model load failed")
            self._model_error = str(exc)
            if not self._machine.paused:
                self._tray.set_state("error", f"voice-typing: model failed ({exc})")
            self._overlay.post_status("Speech model failed to load (see voice-typing.log)", "listening", sticky=False)
            self._actions.put(Event.LOAD_FAILED)
        else:
            self._model_error = None
            dev = f"{self._transcriber.device}/{self._transcriber.compute_type}"
            log.info("whisper loaded in %.2fs (%s)", time.perf_counter() - started, dev)
            self._actions.put(Event.LOAD_DONE)
            if self._recorder.recording:
                self._overlay.post_status("Listening…", "listening")
            elif first:
                arm = combo_label(self.cfg.toggle_hotkey)
                self._overlay.post_status(f"Model ready ({dev}) · {arm} to arm", "ok", sticky=False)
            self._refresh_tray()
        finally:
            self._first_load.set()

    def _unload_whisper(self, reason: str) -> None:
        """Finisher thread: runs after any queued dictation. Skipped if a load was requested since."""
        with self._lc_cond:
            if self._lifecycle.wants_model:
                return
        started = time.perf_counter()
        if self._transcriber.unload():
            log.info("whisper unloaded (%s) in %.2fs", reason, time.perf_counter() - started)
        self._refresh_tray()

    def _unload_llm(self) -> None:
        """Finisher thread: unload voice-typing's correction model from LM Studio, nothing else."""
        self._llm_warmup.wait_idle(LLM_UNLOAD_WAIT_S)
        llm = self.cfg.llm
        started = time.perf_counter()
        try:
            unloaded = lms_server.unload_model(llm.base_url, llm.model)
        except Exception as exc:  # noqa: BLE001 - best effort; its TTL frees it anyway
            log.warning("llm unload failed (%s: %s)", type(exc).__name__, exc)
            return
        log.info(
            "llm unload: %s in %.2fs", ", ".join(unloaded) or "nothing loaded",
            time.perf_counter() - started,
        )

    def _enter_pause(self) -> None:
        with self._machine_lock:
            self._machine.set_paused(True)
        log.info("paused: another tool holds the GPU lock")
        if self._recorder.recording:
            self._discard(PAUSED_NOTICE)  # the utterance is cancelled, nothing is pasted
        else:
            self._overlay.post_status(PAUSED_NOTICE, "busy", sticky=False)
        self._first_load.set()
        self._finisher.submit(self._unload_llm)
        self._refresh_tray()

    def _exit_pause(self) -> None:
        with self._machine_lock:
            self._machine.set_paused(False)
        log.info("resumed: GPU lock released (whisper reloads on the next use)")
        self._overlay.post_status("GPU free again · voice-typing resumed", "ok", sticky=False)
        self._refresh_tray()

    def _show_paused_notice(self) -> None:
        self._overlay.post_status(PAUSED_NOTICE, "busy", sticky=False)

    def _refresh_tray(self) -> None:
        if self._machine.paused:
            self._tray.set_state("paused", f"voice-typing: {PAUSED_NOTICE}")
            return
        if self._model_error:
            return
        if not self._first_load.is_set() and not self._transcriber.ready:
            return
        dev = self._transcriber.device or "?"
        model = dev if self._transcriber.ready else "model unloaded"
        if self._recorder.recording:
            self._tray.set_state("recording", f"voice-typing: recording ({model})")
        elif self._machine.armed:
            self._tray.set_state("armed", f"voice-typing: armed, hold {self._ptt_label()} ({model})")
        else:
            self._tray.set_state("disarmed", f"voice-typing: disarmed ({model})")

    def _ptt_label(self) -> str:
        triggers = []
        if self.cfg.ptt_key != "none":
            triggers.append(key_label(self.cfg.ptt_key))
        if self.cfg.ptt_mouse_button != "none":
            triggers.append(mouse_label(self.cfg.ptt_mouse_button))
        return " or ".join(triggers) or "nothing (no push-to-talk trigger)"

    # --- settings window: capture and live rebinding -------------------------------------
    def open_settings(self) -> None:
        """Tray menu entry (tray thread): the window opens on the overlay's Tk thread."""
        self._overlay.post_call(self._settings.show)

    def current_bindings(self) -> Bindings:
        return bindings_from_config(self.cfg)

    def begin_capture(self, binding_id: str, on_result: Callable[[CaptureResult], None]) -> None:
        """Tk thread. The hooks report the next key/combo/side button to ``on_result`` (back
        on the Tk thread); push-to-talk and the hotkeys are suspended meanwhile."""
        mode = mode_for(binding_id)
        capture = BindingCapture(
            mode, lambda result: self._overlay.post_call(lambda _root: on_result(result))
        )
        self._capture = capture
        self._sync_mouse_hook()
        self._hook.set_capture(capture)
        if self._mouse_hook is not None:
            self._mouse_hook.set_capture(capture)
        log.info("settings: capturing %s (%s)", binding_id, mode.value)

    def cancel_capture(self, reason: str) -> None:
        if self._capture is not None:
            self._capture.cancel(reason)

    def end_capture(self) -> None:
        """Settings window closed: stop capturing and restore normal handling."""
        self.cancel_capture("closed")
        self._capture = None
        self._hook.set_capture(None)
        if self._mouse_hook is not None:
            self._mouse_hook.set_capture(None)
        self._sync_mouse_hook()

    def enrollment_language(self) -> str:
        """Language of the enrollment texts: the setting, else `language`, else the OS UI."""
        return resolve_enrollment_language(
            self.cfg.enrollment_language, self.cfg.language, detect_os_ui_language()
        )

    def current_enrollment_setting(self) -> str:
        return self.cfg.enrollment_language

    def set_enrollment_language(self, value: str) -> str | None:
        """Apply live (the next enrollment uses it) and save to the config file, keeping its
        comments. Returns a warning when saving failed."""
        self.cfg = replace(self.cfg, enrollment_language=value)
        log.info("settings: enrollment_language = %s", value)
        if self._config_path is None:
            return "Applied for this session only (no config file to save to)."
        try:
            update_config_file(self._config_path, {"enrollment_language": value})
        except (OSError, ValueError) as exc:
            log.exception("could not save enrollment_language to %s", self._config_path)
            return f"Applied, but not saved: {exc}"
        return None

    def apply_bindings(self, bindings: Bindings) -> str | None:
        """Apply new bindings live (state machine, mouse hook, tray) and save them to the
        config file, keeping its comments. Returns a warning when saving failed."""
        with self._machine_lock:
            action = self._machine.rebind(*_machine_bindings(bindings))
        if action is not None:
            self._actions.put(action)  # a dictation in progress is discarded
        self.cfg = replace(self.cfg, **asdict(bindings))
        log.info("settings: bindings %s", bindings)
        self._sync_mouse_hook()
        self._refresh_tray()
        if self._config_path is None:
            return "Applied for this session only (no config file to save to)."
        try:
            update_config_file(self._config_path, config_values(bindings))  # macOS: right_cmd...
        except (OSError, ValueError) as exc:
            log.exception("could not save bindings to %s", self._config_path)
            return f"Applied, but not saved: {exc}"
        log.info("settings: saved to %s", self._config_path)
        return None

    def _sync_mouse_hook(self) -> None:
        """Run the mouse hook only while a side button is bound or being captured."""
        capturing_mouse = self._capture is not None and self._capture.mode is CaptureMode.MOUSE
        needed = self.cfg.ptt_mouse_button != "none" or capturing_mouse
        if needed and self._mouse_hook is None:
            self._mouse_hook = self._platform.mouse_hook(self._decide_mouse, self._actions)
            if self._capture is not None:
                self._mouse_hook.set_capture(self._capture)
            self._mouse_hook.start()
        elif not needed and self._mouse_hook is not None:
            hook, self._mouse_hook = self._mouse_hook, None
            hook.stop()

    def toggle_armed(self) -> None:
        """Tray menu entry. Goes through the controller like the hotkey."""
        with self._machine_lock:
            if self._machine.paused:
                self._actions.put(Action.PAUSED)
                return
            self._machine.set_armed(not self._machine.armed)
        self._actions.put(Action.TOGGLE)  # handler drops any live recording

    def toggle_llm(self) -> None:
        """Tray menu entry: flip LLM correction and persist it in the state file."""
        self._llm_enabled = not self._llm_enabled
        self._llm_gate.record_success()  # re-enabling retries the server right away
        log.info("llm correction=%s", self._llm_enabled)
        if self._llm_enabled:
            self._ensure_llm_server_async()
        if self._state_path is not None:
            try:
                save_state(self._state_path, {"llm_enabled": self._llm_enabled})
            except OSError:
                log.exception("could not persist llm toggle to %s", self._state_path)
        self._overlay.post_status(
            f"LLM correction {'on' if self._llm_enabled else 'off'}", "ok", sticky=False
        )

    # --- only my voice: tray, enrollment, filter ----------------------------------------
    def _load_voiceprint(self):
        if self._voiceprint_path is None:
            return None
        vp = load_voiceprint(self._voiceprint_path)
        if vp is not None and vp.model != SPEAKER_MODEL_ID:
            log.warning("voiceprint was made with %s, not %s: re-enroll", vp.model, SPEAKER_MODEL_ID)
            return None
        if vp is not None:
            log.info("voiceprint: %d prints (%s)", len(vp.prints), ", ".join(p.label for p in vp.prints))
        return vp

    def _persist(self, updates: dict[str, object]) -> None:
        if self._state_path is None:
            return
        try:
            save_state(self._state_path, updates)
        except OSError:
            log.exception("could not persist %s to %s", updates, self._state_path)

    def toggle_only_mine(self) -> None:
        """Tray menu entry. Turning it on without a voiceprint starts the enrollment instead."""
        if self._voiceprint is None:
            self._start_enrollment(extra=False, enable_after=True)
            return
        self._only_mine = not self._only_mine
        log.info("only my voice=%s", self._only_mine)
        self._persist({"only_my_voice": self._only_mine})
        self._overlay.post_status(
            f"Only my voice {'on' if self._only_mine else 'off'}", "ok", sticky=False
        )

    def _on_voice_hotkey(self) -> None:
        """Controller thread: the "Only my voice" hotkey. Same state/persistence as the tray
        item, but never starts the enrollment. Works armed, disarmed and paused (it loads
        nothing, like the tray toggle). Ignored while enrolling (log only, no notice); while
        recording the state machine already swallows it."""
        if self._enrolling:
            log.info("only-my-voice hotkey ignored: enrollment in progress")
            return
        res = flip_only_mine(self._only_mine, has_voiceprint=self._voiceprint is not None)
        if res.changed:
            self._only_mine = res.only_mine
            log.info("only my voice=%s (hotkey)", self._only_mine)
            self._persist({"only_my_voice": self._only_mine})
            self._refresh_tray()  # updates the tray checkmark
        self._overlay.post_status(res.notice, "ok" if res.changed else "muted", sticky=False)

    def enroll_voice(self) -> None:
        """Tray: 3 guided rounds that replace the voiceprint; clicking again cancels."""
        self._start_enrollment(extra=False, enable_after=False)

    def add_voice(self) -> None:
        """Tray: one extra guided round appended to the voiceprint; clicking again cancels."""
        if self._voiceprint is None and not self._enrolling:
            self._start_enrollment(extra=False, enable_after=False)  # nothing to add to yet
            return
        self._start_enrollment(extra=True, enable_after=False)

    def reset_voice(self) -> None:
        """Tray: delete the voiceprint after a second click within RESET_CONFIRM_S."""
        if self._enrolling:
            self._overlay.post_status("Cannot reset while enrolling", "muted", sticky=False)
            return
        if self._voiceprint is None and not (self._voiceprint_path and self._voiceprint_path.exists()):
            self._overlay.post_status("No voiceprint to reset", "muted", sticky=False)
            return
        if not self._reset_confirm.press():
            self._overlay.post_status(
                f"Click 'Reset my voice' again within {RESET_CONFIRM_S:.0f} s to delete your voiceprint",
                "listening", sticky=False,
            )
            return
        try:
            if self._voiceprint_path is not None:
                self._voiceprint_path.unlink(missing_ok=True)
        except OSError:
            log.exception("could not delete %s", self._voiceprint_path)
            self._overlay.post_status("Reset failed (see voice-typing.log)", "listening", sticky=False)
            return
        self._voiceprint = None
        self._only_mine = False
        self._persist({"only_my_voice": False})
        log.info("voiceprint deleted")
        self._overlay.post_status("Voiceprint deleted · Only my voice off", "ok", sticky=False)

    def _start_enrollment(self, *, extra: bool, enable_after: bool) -> None:
        with self._enroll_lock:
            if self._enrolling:
                self._enroll_cancel.set()
                return
            if self._machine.paused:
                self._overlay.post_status(f"Cannot enroll: {PAUSED_NOTICE}", "muted", sticky=False)
                return
            if self._recorder.recording:
                self._overlay.post_status("Cannot enroll while recording", "muted", sticky=False)
                return
            self._enrolling = True
            self._enroll_cancel.clear()
        threading.Thread(
            target=self._enroll, args=(extra, enable_after), name="enroll", daemon=True
        ).start()

    def _wait_or_cancel(self, seconds: float) -> None:
        if self._enroll_cancel.wait(seconds):
            raise _EnrollCancelled

    def _guided_round(
        self, recorder: Recorder, rnd: Round, tag: str, *, base: bool,
        compare_to: tuple[Print, ...], guard: bool, lang: str = "en",
    ) -> Print:
        """Record one round until it passes (or ROUND_MAX_ATTEMPTS fail -> _EnrollFailed).

        ``compare_to`` is logged; with ``guard`` a print unlike all of them is refused at once
        (no retry: likely another person or the TV). The full enrollment does not guard: its
        rounds are supervised and deliberately different (far/soft can sit far from normal).
        """
        reason = ""
        for attempt in range(1, ROUND_MAX_ATTEMPTS + 1):
            for left in range(ENROLL_COUNTDOWN_S, 0, -1):
                self._overlay.post_status(f"{tag} · {rnd.instruction} · {get_ready_line(lang, left)}", "busy")
                self._overlay.post_script(rnd.text)
                self._wait_or_cancel(1.0)
            recorder.start()
            deadline = time.monotonic() + ROUND_SECONDS
            while (left := deadline - time.monotonic()) > 0:
                self._overlay.post_status(
                    f"{tag} · {rnd.instruction} · {read_aloud_line(lang, left)}",
                    "listening",
                )
                self._overlay.post_script(rnd.text)
                self._wait_or_cancel(min(1.0, left))
            audio = recorder.stop()
            self._overlay.post_status(f"{tag} · analysing…", "busy")
            p, reason = enroll_round(
                audio, segment=speech_spans, embed=self._embedder.embed, cfg=self.cfg.speaker,
                sample_rate=self.cfg.sample_rate, label=rnd.label, created=time.time(), base=base,
                min_speech_s=ROUND_MIN_SPEECH_S, min_chunks=ROUND_MIN_CHUNKS,
            )
            if p is not None:
                reason = check_consistent(
                    p, compare_to, min_similarity=self.cfg.speaker.append_min_similarity
                ) if guard else None
                sims = p.chunk_similarities
                log.info(
                    "%s (%s) attempt %d: %d chunks, chunk similarity min=%.3f mean=%.3f, "
                    "vs stored prints: %s -> %s",
                    tag, rnd.label, attempt, len(sims), min(sims), sum(sims) / len(sims),
                    ", ".join(f"{q.label}={cosine(p.embedding, q.embedding):.3f}" for q in compare_to)
                    or "none", reason or "ok",
                )
                if reason is None:
                    return p
                raise _EnrollFailed(reason)
            else:
                log.info("%s (%s) attempt %d rejected: %s", tag, rnd.label, attempt, reason)
            if attempt < ROUND_MAX_ATTEMPTS:
                self._overlay.post_status(f"{tag} failed: {reason} Retrying…", "listening")
                self._wait_or_cancel(ROUND_RETRY_PAUSE_S)
        raise _EnrollFailed(reason)

    def _enroll(self, extra: bool, enable_after: bool) -> None:
        recorder = Recorder(self.cfg.sample_rate)  # own stream: never mixed with dictation audio
        try:
            if enable_after:
                self._overlay.post_status("No voiceprint yet: enroll first", "busy")
                time.sleep(1.5)
            current = self._voiceprint
            lang = self.enrollment_language()
            if extra and current is not None:
                new = self._guided_round(
                    recorder, extra_round_for(lang), "Add more of my voice" if lang == "en" else "Añadir más de mi voz",
                    base=False, compare_to=current.prints, guard=True, lang=lang,
                )
                vp = add_print(current, new, cap=self.cfg.speaker.max_prints)
                if not any(p is new for p in vp.prints):
                    raise _EnrollFailed(
                        f"All {self.cfg.speaker.max_prints} slots hold enrollment prints; "
                        "raise [speaker] max_prints."
                    )
                done = f"Voice added ({len(vp.prints)} prints)"
            else:
                prints: list[Print] = []
                rounds = rounds_for(lang)
                for n, rnd in enumerate(rounds, 1):
                    prints.append(self._guided_round(
                        recorder, rnd, round_tag(lang, n, len(rounds)), base=True,
                        compare_to=tuple(prints), guard=False, lang=lang,
                    ))
                vp = Voiceprint(tuple(prints), SPEAKER_MODEL_ID)
                done = "Voice enrolled (3 rounds)"
            # Saved only now: a cancelled or failed session keeps the previous voiceprint.
            if self._voiceprint_path is not None:
                save_voiceprint(self._voiceprint_path, vp)
            self._voiceprint = vp
            log.info("voiceprint saved: %d prints (%s)", len(vp.prints), ", ".join(p.label for p in vp.prints))
            if enable_after:
                self._only_mine = True
                self._persist({"only_my_voice": True})
            state = "on" if self._only_mine else "off (enable it in the tray)"
            self._overlay.post_status(f"{done} · Only my voice {state}", "ok", sticky=False)
        except _EnrollCancelled:
            log.info("enrollment cancelled")
            self._overlay.post_status("Enrollment cancelled · previous voiceprint kept", "muted", sticky=False)
        except _EnrollFailed as exc:
            log.info("enrollment failed: %s", exc)
            self._overlay.post_status(f"Enrollment failed: {exc}", "listening", sticky=False)
        except Exception:
            log.exception("enrollment failed")
            self._overlay.post_status("Enrollment failed (see voice-typing.log)", "listening", sticky=False)
        finally:
            recorder.stop()
            with self._enroll_lock:
                self._enrolling = False

    def _speaker_filter(self):
        """The voiceprint when "Only my voice" is active, else ``None`` (filter off)."""
        vp = self._voiceprint
        return vp if self._only_mine and vp is not None else None

    def _verify(self, audio, vp, cache: ScoreCache):
        return verify_speech(
            audio, vp, segment=speech_spans, embed=self._embedder.embed,
            cfg=self.cfg.speaker, sample_rate=self.cfg.sample_rate, pad_s=SPEAKER_PAD_S,
            cache=cache,
        )

    def _keep_only_my_voice(self, audio, cache: ScoreCache, label: str | None = None):
        """Drop speech that does not match the voiceprint; ``None`` when nothing is left.

        ``label`` names an incremental chunk ("chunk 2", "tail"): no overlay status then.
        Each chunk is verified on its own audio (cut inside a pause longer than the merge
        gap, so its windows are fixed once committed and its decisions are final).

        Same ``verify_speech`` as the live preview, so the preview shows what gets pasted.
        Windows the preview already scored with byte-identical samples come from ``cache``
        (identical result to recomputing); new or changed windows are embedded here.

        A failure here passes the audio through unfiltered (logged): losing the owner's own
        dictation is worse than letting a stranger through once.
        """
        vp = self._speaker_filter()
        if vp is None:
            return audio
        if label is None:
            self._overlay.post_status("Checking voice…", "busy")
        started = time.perf_counter()
        hits = cache.hits
        try:
            res = self._verify(audio, vp, cache)
        except Exception:
            log.exception("only-my-voice filter failed; transcribing unfiltered audio")
            return audio
        log.info(
            "speaker filter%s in %.2fs (threshold %.2f, %d windows reused from preview): kept %d/%d: %s",
            f" ({label})" if label else "",
            time.perf_counter() - started, self.cfg.speaker.threshold, cache.hits - hits,
            sum(res.keep), len(res.keep),
            format_segment_log(
                res.windows, res.similarities, res.keep, self.cfg.sample_rate, labels=res.labels(vp)
            ),
        )
        if res.audio.size == 0:
            return None
        return res.audio

    # --- controller thread ------------------------------------------------------
    def _controller(self) -> None:
        handlers = {
            Action.START: self._on_start,
            Action.STOP: self._on_stop,
            Action.CANCEL: lambda: self._discard("Cancelled"),
            Action.ABORT: lambda: self._discard(None),
            Action.TOGGLE: self._on_toggle,
            Action.PAUSED: self._show_paused_notice,
            Action.TOGGLE_VOICE: self._on_voice_hotkey,
            _TICK: self._on_tick,
        }
        while True:
            action = self._actions.get()
            if action is _STOP:
                return
            try:
                if isinstance(action, Event):
                    self._lifecycle_event(action)
                    if action in (Event.LOCK_VALID, Event.LOCK_INVALID):
                        self._refresh_tray()
                else:
                    handlers[action]()
            except Exception:
                log.exception("error handling %s", action)
                self._overlay.post_status("Error (see voice-typing.log)", "listening", sticky=False)

    def _on_toggle(self) -> None:
        armed = self._machine.armed
        if not armed and self._recorder.recording:
            self._discard(None)
        log.info("armed=%s", armed)
        if armed:
            self._lifecycle_event(Event.ARM)  # arming loads whisper if it was unloaded
        loading = armed and not self._transcriber.ready
        self._overlay.post_status(
            "Armed · loading model…" if loading else ("Armed" if armed else "Disarmed"),
            "ok" if armed else "muted", sticky=False,
        )
        self._refresh_tray()

    def _on_start(self) -> None:
        self._session += 1
        if self._enrolling:  # the enrollment owns the mic; the matching STOP finds nothing
            self._overlay.post_status("Enrolling your voice…", "busy")
            return
        self._recorder.start()  # audio capture is CPU-only: start before the model is there
        self._lifecycle_event(Event.PTT_PRESS)  # loads whisper in the background if unloaded
        self._overlay.post_status(
            "Listening…" if self._transcriber.ready else "Loading model… (listening)",
            "listening",
        )
        self._refresh_tray()
        self._maybe_prewarm_llm()
        self._score_cache = ScoreCache()
        self._run = self._new_run(self._score_cache)
        if self.cfg.live_preview or self._run is not None:
            threading.Thread(
                target=self._preview_loop, args=(self._session, self._score_cache, self._run),
                name="preview", daemon=True,
            ).start()

    def _new_run(self, cache: ScoreCache) -> IncrementalRun | None:
        """Incremental chunks for this dictation (``None`` = whole recording on release)."""
        if not self.cfg.incremental:
            return None
        if self._recorder.resampling:
            log.info("incremental transcription off for this dictation: resampled capture")
            return None
        cfg = self.cfg
        return IncrementalRun(
            params=ChunkParams(cfg.sample_rate, cfg.chunk_min_pause_s, cfg.chunk_max_s, cfg.commit_lag_s),
            stt=self._stt, llm=self._llm_pool,
            transcribe=lambda audio, fast, prompt: self._transcriber.transcribe(audio, fast=fast, prompt=prompt),
            segment=speech_spans,
            filter_audio=lambda audio, label: self._keep_only_my_voice(audio, cache, label),
            correct=self._correct_chunk,
            clean=lambda raw: clean_transcript(raw, cfg.replacements),
            base_prompt=self._transcriber.base_prompt,
            keep_case=cfg.vocabulary,
        )

    def _discard(self, message: str | None) -> None:
        self._session += 1
        if self._run is not None:
            self._run.cancel()  # queued chunk work becomes a no-op
            self._run = None
        if self._recorder.recording:
            self._recorder.stop()
        if message:
            self._overlay.post_status(message, "muted", sticky=False)
        else:
            self._overlay.post_hide()
        self._refresh_tray()

    def _on_stop(self) -> None:
        self._session += 1
        if not self._recorder.recording:  # its START was refused (enrollment running)
            return
        released = time.perf_counter()
        resampled = self._recorder.resampling
        audio = self._recorder.stop()
        run, self._run = self._run, None
        self._refresh_tray()
        seconds = audio.size / self.cfg.sample_rate
        if seconds < MIN_AUDIO_SECONDS:
            if run is not None:
                run.cancel()
            self._overlay.post_status("Too short", "muted", sticky=False)
            return
        self._overlay.post_status("Transcribing…", "busy")
        self._finisher.submit(
            self._finish, audio, seconds, self._transcriber.ready, self._score_cache,
            run, resampled, released,
        )

    # --- workers ------------------------------------------------------------------
    def _preview_loop(self, session: int, cache: ScoreCache, run: IncrementalRun | None) -> None:
        """One thread per dictation; ticks run back to back, so a slow tick delays (skips) the
        next instead of overlapping it. With ``run`` each tick first commits the chunks that
        ended at a pause, and the preview shows the committed text plus a fast transcription of
        the uncommitted tail only (never the whole buffer). With "Only my voice" active the
        preview transcribes the speaker-filtered tail (the same decision as the final pass);
        ``cache`` keeps every finished window from being embedded again on each tick."""
        interval = max(self.cfg.live_preview_interval, 0.3)
        while True:
            time.sleep(interval)
            if session != self._session:
                return
            if not self._transcriber.ready:
                continue  # loading (or unloaded): no partials yet, and no model reference held
            audio = self._recorder.snapshot()
            committed, prompt = "", None
            if run is not None:
                try:
                    run.advance(audio)
                except Exception:
                    log.exception("incremental chunking failed; the release uses the whole recording")
                    run.cancel()
                    run = None
            if not self.cfg.live_preview:
                continue
            if run is not None:
                start, committed = run.preview_base()
                prompt = run.preview_prompt(committed)
                audio = audio[start:]
            if audio.size < MIN_PREVIEW_SECONDS * self.cfg.sample_rate:
                if committed and session == self._session:
                    self._overlay.post_partial(committed)
                continue
            hint = None
            vp = self._speaker_filter()
            if vp is not None:
                try:
                    res = self._verify(audio, vp, cache)
                except Exception:
                    log.exception("live preview speaker filter failed; preview stopped")
                    return  # never show unfiltered audio while the filter is on
                if log.isEnabledFor(logging.DEBUG):
                    pending = provisional(
                        res.windows, res.similarities, audio_len=audio.size,
                        settle=int(PREVIEW_SETTLE_S * self.cfg.sample_rate),
                    )
                    log.debug(
                        "preview filter: kept %d/%d (%d provisional, cache %d hits/%d misses)",
                        sum(res.keep), len(res.keep), sum(pending), cache.hits, cache.misses,
                    )
                hint = preview_hint(res.keep)
                audio = res.audio
                if audio.size < MIN_PREVIEW_SECONDS * self.cfg.sample_rate:
                    shown = " ".join(p for p in (committed, hint) if p)
                    if shown and session == self._session:
                        self._overlay.post_partial(shown)
                    continue
            try:
                tail = self._stt.submit(self._preview_transcribe, session, audio, prompt).result()
            except Exception:
                if not self._transcriber.ready:
                    continue  # unloaded between the check and the call
                log.exception("live preview failed")
                return
            if tail is None:
                return  # released or cancelled while queued
            text = join_texts([committed, apply_replacements(tail, self.cfg.replacements)], self.cfg.vocabulary)
            if hint:
                text = f"{text}  {hint}" if text else hint
            if session == self._session and text:
                self._overlay.post_partial(text)

    def _preview_transcribe(self, session: int, audio, prompt: str | None) -> str | None:
        """Whisper worker: a preview queued behind chunk work is skipped once it is stale."""
        if session != self._session:
            return None
        return self._transcriber.transcribe(audio, fast=True, prompt=prompt)

    def _finish(
        self, audio, seconds: float, model_was_ready: bool, cache: ScoreCache,
        run: IncrementalRun | None = None, resampled: bool = False, released: float | None = None,
    ) -> None:
        try:
            if self._wait_for_model(model_was_ready):
                outcome = None
                if run is not None:
                    try:
                        outcome = run.finish(audio, resampled=resampled)
                    except Exception:
                        log.exception("incremental finish failed; using the whole recording")
                if outcome is not None:
                    self._paste_incremental(outcome, seconds, released)
                else:
                    self._transcribe_and_paste(audio, seconds, cache, released)
            elif run is not None:
                run.cancel()
        finally:
            self._actions.put(Event.DICTATION_DONE)

    def _wait_for_model(self, model_was_ready: bool) -> bool:
        """Wait for a running load; ``False`` (utterance dropped) if it failed or a pause hit."""
        if not self._transcriber.ready:
            self._overlay.post_status("Loading model…", "busy")
        with self._lc_cond:
            self._lc_cond.wait_for(lambda: not self._lifecycle.load_in_flight, 600)
            paused = self._lifecycle.paused
        if paused and not model_was_ready:
            self._overlay.post_status(PAUSED_NOTICE, "busy", sticky=False)
            return False
        if not self._transcriber.ready:
            self._overlay.post_status("Speech model failed to load (see voice-typing.log)", "listening", sticky=False)
            return False
        return True

    def _transcribe_and_paste(
        self, audio, seconds: float, cache: ScoreCache, released: float | None = None
    ) -> None:
        """Whole-recording pass (incremental off, nothing committed, or its fallback)."""
        audio = self._keep_only_my_voice(audio, cache)
        if audio is None:
            self._overlay.post_status(NOT_YOUR_VOICE, "muted", sticky=False)
            return
        started = time.perf_counter()
        raw = self._stt.submit(self._transcriber.transcribe, audio).result()
        whisper_s = time.perf_counter() - started
        text = clean_transcript(raw, self.cfg.replacements)
        log.info(
            "transcribed %.1fs audio in %.2fs: %d chars%s",
            seconds, whisper_s, len(raw), "" if text else " (dropped)",
        )
        if text is None:
            self._overlay.post_status("Nothing heard", "muted", sticky=False)
            return
        if self.cfg.log_transcripts:
            log.info("transcript whisper: %r", text)
        started = time.perf_counter()
        if self._llm_allowed():
            text = self._correct(text)
        llm_s = time.perf_counter() - started
        paste_s = self._paste(text)
        if released is not None:
            log.info(
                "release->paste %.2fs (whole recording: whisper %.2fs, llm %.2fs, paste %.2fs)",
                time.perf_counter() - released, whisper_s, llm_s, paste_s,
            )

    def _paste_incremental(self, out: Outcome, seconds: float, released: float | None) -> None:
        sr = self.cfg.sample_rate
        n = len(out.chunks)
        if self.cfg.log_transcripts:
            for c in out.chunks:
                tag = f"transcript chunk {c.index + 1}/{n}{' (tail)' if c.tail else ''}"
                log.info("%s %.1f-%.1fs whisper%s: %r", tag, c.start / sr, c.end / sr,
                         " (not your voice)" if c.dropped else "", c.text or "")
                if c.llm is not None and c.llm.reply is not None:
                    verdict = "rejected by guardrails" if c.llm.reason == "rejected" else "accepted"
                    log.info("%s llm reply (%s): %r", tag, verdict, c.llm.reply)
                log.info("%s final: %r", tag, c.final or "")
        tail = out.chunks[-1]
        log.info(
            "incremental: %d chunks committed while recording (%.1fs of %.1fs audio); tail %.1fs",
            out.committed, tail.start / sr, seconds, (tail.end - tail.start) / sr,
        )
        if out.text is None:
            message = NOT_YOUR_VOICE if out.all_dropped else "Nothing heard"
            self._overlay.post_status(message, "muted", sticky=False)
            return
        if self.cfg.log_transcripts:
            log.info("transcript whisper: %r", join_texts((c.text for c in out.chunks), self.cfg.vocabulary))
        paste_s = self._paste(out.text)
        if released is not None:
            log.info(
                "release->paste %.2fs (incremental: chunk wait %.2fs, tail whisper %.2fs, "
                "tail llm %.2fs, paste %.2fs)",
                time.perf_counter() - released, out.wait_s, out.tail_whisper_s, out.llm_s, paste_s,
            )

    def _paste(self, text: str) -> float:
        """Paste ``text`` (and Enter); returns the seconds it took."""
        started = time.perf_counter()
        if self.cfg.log_transcripts:
            log.info("transcript pasted: %r", text)
        self._overlay.post_partial(text)
        if self._clipboard is None:
            self._clipboard = self._platform.clipboard()
        if not self._typer_ready:
            self._typer = self._platform.typer(self.cfg.inject_mode)
            self._typer_ready = True
        try:
            how = inject_text(
                text,
                typer=self._typer,
                clipboard=self._clipboard,
                keys=self._platform.keys(self.cfg.paste_shortcut),
                sleep=time.sleep,
                auto_enter=self.cfg.auto_enter,
                enter_delay=self.cfg.enter_delay,
                restore_delay=CLIPBOARD_RESTORE_DELAY,
            )
        except InjectionError as exc:
            log.error("text injection failed: %s", exc)
            self._overlay.post_status(f"Could not type the text: {exc}", "listening", sticky=False)
            return time.perf_counter() - started
        log.debug("text %s", how)
        self._overlay.post_status("Sent" if self.cfg.auto_enter else "Pasted", "ok", sticky=False)
        return time.perf_counter() - started


    # --- LLM lifecycle: server autostart, prewarm, correction ------------------------
    def _ensure_llm_server_async(self) -> None:
        if not self.cfg.llm.autostart_server:
            return
        threading.Thread(target=self._ensure_llm_server, name="lms-server", daemon=True).start()

    def _ensure_llm_server(self) -> None:
        if not self._server_lock.acquire(blocking=False):
            return  # another attempt is already running
        try:
            base_url = self.cfg.llm.base_url
            outcome = lms_server.ensure_server(
                probe=lambda: lms_server.probe(base_url), start=lms_server.start_server
            )
        finally:
            self._server_lock.release()
        if outcome in ("running", "started"):
            self._llm_gate.record_success()
            log.info("lm studio server %s at %s", outcome, base_url)
        else:
            log.warning("lm studio server not available (%s)", outcome)

    def _maybe_prewarm_llm(self) -> None:
        """Push-to-talk pressed: start loading the LLM in the background while the user speaks."""
        if not (self._llm_enabled and self.cfg.llm.prewarm and self._llm_gate.is_open()):
            return
        if self._machine.paused:
            return  # never load the LLM while another tool owns the GPU
        if self._llm_warmup.try_begin():
            threading.Thread(target=self._warm_up_llm, name="llm-warmup", daemon=True).start()

    def _warm_up_llm(self) -> None:
        started = time.perf_counter()
        try:
            self._llm.warm_up()
        except Exception as exc:  # noqa: BLE001 - the correction falls back on its own
            self._llm_warmup.finish(ok=False)
            if isinstance(exc, OSError):
                self._llm_gate.record_failure()
            log.warning(
                "llm warm-up failed after %.2fs (%s: %s)",
                time.perf_counter() - started, type(exc).__name__, exc,
            )
        else:
            self._llm_warmup.finish(ok=True)
            log.info("llm warm-up done in %.2fs", time.perf_counter() - started)

    def _llm_allowed(self) -> bool:
        # A dictation finishing after a pause began skips the LLM: no new VRAM during a meeting.
        return self._llm_enabled and self._llm_gate.is_open() and not self._machine.paused

    def _correct(self, text: str) -> str:
        """LLM post-correction; never raises, falls back to ``text``."""
        self._overlay.post_status("Correcting…", "busy")
        self._overlay.post_partial(text)
        result = self._run_correction(text, "")
        if self.cfg.log_transcripts and result.reply is not None:
            verdict = "rejected by guardrails" if result.reason == "rejected" else "accepted"
            log.info("transcript llm reply (%s): %r", verdict, result.reply)
        return result.text

    def _correct_chunk(self, text: str, label: str) -> CorrectionResult | None:
        """LLM worker: one incremental chunk; ``None`` when the LLM is off, closed or paused
        (checked when the job runs). Its reply is logged with the chunk on release."""
        if not self._llm_allowed():
            return None
        return self._run_correction(text, f" ({label})")

    def _run_correction(self, text: str, label: str) -> CorrectionResult:
        started = time.perf_counter()
        llm = self.cfg.llm
        # A warm-up started on key press may still be loading the model: wait for it
        # instead of racing it with a second load-triggering request.
        self._llm_warmup.wait_idle(max(llm.timeout_s, llm.load_timeout_s))
        timeout = correction_timeout(
            warm=self._llm_warmup.is_warm(), timeout_s=llm.timeout_s, load_timeout_s=llm.load_timeout_s
        )
        result = correct_transcript(
            text, lambda messages: self._llm.complete(messages, timeout), self.cfg.vocabulary
        )
        elapsed = time.perf_counter() - started
        if result.reason in _REPLIED:
            self._llm_warmup.note_success()
        if result.unreachable:
            self._llm_gate.record_failure()
        else:
            self._llm_gate.record_success()
        if result.corrected or result.reason == "unchanged":
            log.info("llm correction%s %s in %.2fs", label, result.reason, elapsed)
        else:
            log.warning(
                "llm correction%s skipped after %.2fs (%s); keeping raw text%s", label, elapsed,
                result.reason, f", not retrying for {LLM_RETRY_AFTER:.0f}s" if result.unreachable else "",
            )
        return result


class _EnrollCancelled(Exception):
    pass


class _EnrollFailed(Exception):
    """A round failed for good; the message is user-facing."""


def _machine_bindings(b: Bindings) -> tuple:
    """Bindings (config spelling) -> ``PushToTalk`` arguments."""
    return (
        None if b.ptt_key == "none" else parse_key(b.ptt_key),
        parse_combo(b.toggle_hotkey),
        b.ptt_mouse_button,
        parse_combo(b.voice_toggle_hotkey) if b.voice_toggle_hotkey else None,
    )


def run_app(
    cfg: Config,
    *,
    selftest: bool = False,
    state_path: Path | None = None,
    config_path: Path | None = None,
    open_settings: bool = False,
) -> int:
    platform = get_platform()
    platform.ensure_supported()
    instance = platform.acquire_single_instance()
    if instance is None:
        log.warning("another voice-typing (or legacy voice-typer) instance is running; exiting")
        return 2
    return App(cfg, state_path, platform, config_path).run(selftest=selftest, open_settings=open_settings)
