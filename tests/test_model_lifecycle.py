import pytest

from voice_typing.core.model_lifecycle import Effect, Event, ModelLifecycle, State

L, U, P, R = Effect.LOAD, Effect.UNLOAD, Effect.PAUSE, Effect.RESUME


def at(state: State, *, idle_unload_s: float = 900.0) -> ModelLifecycle:
    m = ModelLifecycle(idle_unload_s=idle_unload_s)
    if state is State.UNLOADED:
        return m
    m.handle(Event.ARM)
    if state is State.LOADING:
        return m
    m.handle(Event.LOAD_DONE)
    if state is State.LOADED:
        return m
    m.handle(Event.LOCK_VALID)
    assert m.state is State.PAUSED
    return m


def test_starts_unloaded() -> None:
    m = ModelLifecycle()
    assert m.state is State.UNLOADED
    assert not m.paused and not m.load_in_flight and not m.wants_model


@pytest.mark.parametrize("trigger", [Event.ARM, Event.PTT_PRESS])
def test_load_triggers_from_unloaded(trigger: Event) -> None:
    m = ModelLifecycle()
    assert m.handle(trigger) == (L,)
    assert m.state is State.LOADING and m.load_in_flight and m.wants_model


def test_triggers_while_loading_do_not_start_a_second_load() -> None:
    m = at(State.LOADING)
    assert m.handle(Event.PTT_PRESS) == ()
    assert m.handle(Event.ARM) == ()
    assert m.state is State.LOADING


def test_load_done_and_failed() -> None:
    m = at(State.LOADING)
    assert m.handle(Event.LOAD_DONE) == ()
    assert m.state is State.LOADED and not m.load_in_flight
    m = at(State.LOADING)
    assert m.handle(Event.LOAD_FAILED) == ()
    assert m.state is State.UNLOADED and not m.load_in_flight


def test_triggers_while_loaded_do_nothing() -> None:
    m = at(State.LOADED)
    for ev in (Event.ARM, Event.PTT_PRESS, Event.LOCK_INVALID, Event.DICTATION_DONE, Event.LOAD_DONE):
        assert m.handle(ev) == ()
    assert m.state is State.LOADED


def test_lock_from_loaded_pauses_and_unloads() -> None:
    m = at(State.LOADED)
    assert m.handle(Event.LOCK_VALID) == (P, U)
    assert m.state is State.PAUSED and m.paused and not m.wants_model


def test_lock_from_unloaded_pauses_without_whisper_unload() -> None:
    m = ModelLifecycle()
    assert m.handle(Event.LOCK_VALID) == (P,)
    assert m.paused


def test_lock_while_loading_unloads_when_the_load_lands() -> None:
    m = at(State.LOADING)
    assert m.handle(Event.LOCK_VALID) == (P,)
    assert m.paused and m.load_in_flight
    assert m.handle(Event.LOAD_DONE) == (U,)
    assert m.paused and not m.load_in_flight


def test_lock_while_loading_then_failed_load() -> None:
    m = at(State.LOADING)
    m.handle(Event.LOCK_VALID)
    assert m.handle(Event.LOAD_FAILED) == ()
    assert m.paused and not m.load_in_flight


def test_repeated_lock_valid_is_idempotent() -> None:
    m = at(State.PAUSED)
    assert m.handle(Event.LOCK_VALID) == ()


@pytest.mark.parametrize(
    "ev", [Event.ARM, Event.PTT_PRESS, Event.IDLE_TIMEOUT, Event.DICTATION_DONE]
)
def test_never_loads_while_paused(ev: Event) -> None:
    m = at(State.PAUSED)
    assert m.handle(ev) == ()
    assert m.state is State.PAUSED and not m.wants_model


def test_resume_is_lazy() -> None:
    m = at(State.PAUSED)
    assert m.handle(Event.LOCK_INVALID) == (R,)
    assert m.state is State.UNLOADED and not m.paused
    assert m.handle(Event.PTT_PRESS) == (L,)


def test_resume_while_the_pre_pause_load_still_runs_keeps_it() -> None:
    m = at(State.LOADING)
    m.handle(Event.LOCK_VALID)
    assert m.handle(Event.LOCK_INVALID) == (R,)
    assert m.state is State.LOADING and m.wants_model
    assert m.handle(Event.LOAD_DONE) == ()
    assert m.state is State.LOADED


def test_lock_invalid_when_not_paused_is_noop() -> None:
    for state in (State.UNLOADED, State.LOADING, State.LOADED):
        m = at(state)
        assert m.handle(Event.LOCK_INVALID) == ()
        assert m.state is state


def test_idle_timeout_unloads_only_when_loaded() -> None:
    m = at(State.LOADED)
    assert m.handle(Event.IDLE_TIMEOUT) == (U,)
    assert m.state is State.UNLOADED
    for state in (State.UNLOADED, State.LOADING):
        m = at(state)
        assert m.handle(Event.IDLE_TIMEOUT) == ()
        assert m.state is state


def test_idle_due_counts_from_last_activity() -> None:
    m = ModelLifecycle(idle_unload_s=900)
    m.handle(Event.ARM, now=100.0)
    assert not m.idle_due(5000.0)  # not loaded yet
    m.handle(Event.LOAD_DONE, now=110.0)
    assert not m.idle_due(110.0 + 899)
    assert m.idle_due(110.0 + 900)
    m.handle(Event.DICTATION_DONE, now=2000.0)
    assert not m.idle_due(2000.0 + 899)
    assert m.idle_due(2900.0)


def test_ptt_press_counts_as_activity() -> None:
    m = at(State.LOADED)
    m.handle(Event.PTT_PRESS, now=5000.0)
    assert not m.idle_due(5000.0 + 899)


def test_idle_unload_disabled_with_zero() -> None:
    m = at(State.LOADED, idle_unload_s=0)
    assert not m.idle_due(10**9)


def test_idle_never_due_while_paused() -> None:
    m = at(State.PAUSED)
    assert not m.idle_due(10**9)
