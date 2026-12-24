"""Whisper model lifecycle: lazy load, idle unload, pause while another tool owns the GPU.

Pure and synchronous: the app feeds events and executes the returned effects off the hook
threads (loads on a loader thread, unloads on the finisher so in-flight dictations finish
first). Not thread-safe on its own; the app serialises access with a lock.

States
  UNLOADED  no model in VRAM
  LOADING   a load is running
  LOADED    model in VRAM
  PAUSED    a valid GPU lock is held by another tool: nothing loads; a load that was
            already running is unloaded as soon as it lands
"""

from __future__ import annotations

import enum


class State(enum.Enum):
    UNLOADED = "unloaded"
    LOADING = "loading"
    LOADED = "loaded"
    PAUSED = "paused"


class Event(enum.Enum):
    LOCK_VALID = "lock_valid"
    LOCK_INVALID = "lock_invalid"
    IDLE_TIMEOUT = "idle_timeout"
    PTT_PRESS = "ptt_press"
    ARM = "arm"  # arming, and app start (eager first load)
    LOAD_DONE = "load_done"
    LOAD_FAILED = "load_failed"
    DICTATION_DONE = "dictation_done"


class Effect(enum.Enum):
    LOAD = "load"  # start loading whisper in the background
    UNLOAD = "unload"  # drop whisper and free its VRAM
    PAUSE = "pause"  # cancel any recording, unload the LLM, show the paused state
    RESUME = "resume"  # show the normal state again (whisper reloads lazily)


_ACTIVITY = (Event.PTT_PRESS, Event.ARM, Event.LOAD_DONE, Event.DICTATION_DONE)


class ModelLifecycle:
    def __init__(self, idle_unload_s: float = 0.0) -> None:
        self._idle_unload_s = idle_unload_s
        self.state = State.UNLOADED
        self._load_running = False  # a load started before a pause is still running
        self.last_activity = 0.0

    @property
    def paused(self) -> bool:
        return self.state is State.PAUSED

    @property
    def load_in_flight(self) -> bool:
        return self.state is State.LOADING or self._load_running

    @property
    def wants_model(self) -> bool:
        """``False`` means a queued unload may proceed (nobody needs the model now)."""
        return self.state in (State.LOADING, State.LOADED)

    def idle_due(self, now: float) -> bool:
        return (
            self.state is State.LOADED
            and self._idle_unload_s > 0
            and now - self.last_activity >= self._idle_unload_s
        )

    def handle(self, event: Event, now: float = 0.0) -> tuple[Effect, ...]:
        if event in _ACTIVITY and self.state is not State.PAUSED:
            self.last_activity = now
        return self._transition(event)

    def _transition(self, event: Event) -> tuple[Effect, ...]:
        state = self.state
        if event is Event.LOCK_VALID:
            if state is State.PAUSED:
                return ()
            self._load_running = state is State.LOADING
            self.state = State.PAUSED
            return (Effect.PAUSE, Effect.UNLOAD) if state is State.LOADED else (Effect.PAUSE,)

        if state is State.PAUSED:
            if event is Event.LOCK_INVALID:
                self.state = State.LOADING if self._load_running else State.UNLOADED
                self._load_running = False
                return (Effect.RESUME,)
            if event in (Event.LOAD_DONE, Event.LOAD_FAILED) and self._load_running:
                self._load_running = False
                return (Effect.UNLOAD,) if event is Event.LOAD_DONE else ()
            return ()  # never load while paused

        if event in (Event.PTT_PRESS, Event.ARM):
            if state is State.UNLOADED:
                self.state = State.LOADING
                return (Effect.LOAD,)
            return ()
        if state is State.LOADING and event is Event.LOAD_DONE:
            self.state = State.LOADED
        elif state is State.LOADING and event is Event.LOAD_FAILED:
            self.state = State.UNLOADED
        elif state is State.LOADED and event is Event.IDLE_TIMEOUT:
            self.state = State.UNLOADED
            return (Effect.UNLOAD,)
        return ()
