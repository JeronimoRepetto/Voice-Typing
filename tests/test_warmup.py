from voice_typing.core.warmup import WarmupTracker, correction_timeout


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def make(ttl_s: float = 600.0, debounce_s: float = 60.0) -> tuple[WarmupTracker, Clock]:
    clock = Clock()
    return WarmupTracker(ttl_s=ttl_s, debounce_s=debounce_s, clock=clock), clock


# --- debounce -------------------------------------------------------------------
def test_first_warmup_starts() -> None:
    tracker, _ = make()
    assert tracker.try_begin() is True
    assert tracker.in_flight is True


def test_no_second_warmup_while_one_is_in_flight() -> None:
    tracker, _ = make()
    assert tracker.try_begin() is True
    assert tracker.try_begin() is False


def test_no_warmup_within_debounce_after_success() -> None:
    tracker, clock = make(debounce_s=60.0)
    tracker.try_begin()
    tracker.finish(ok=True)
    clock.now += 59.0
    assert tracker.try_begin() is False
    clock.now += 2.0
    assert tracker.try_begin() is True


def test_correction_success_also_debounces() -> None:
    tracker, clock = make(debounce_s=60.0)
    tracker.note_success()
    clock.now += 10.0
    assert tracker.try_begin() is False


def test_failed_warmup_allows_next_attempt() -> None:
    tracker, _ = make()
    tracker.try_begin()
    tracker.finish(ok=False)
    assert tracker.in_flight is False
    assert tracker.try_begin() is True


# --- warm state -----------------------------------------------------------------
def test_not_warm_before_any_success() -> None:
    tracker, _ = make()
    assert tracker.is_warm() is False


def test_warm_until_close_to_ttl_expiry() -> None:
    tracker, clock = make(ttl_s=600.0)
    tracker.note_success()
    clock.now += 500.0
    assert tracker.is_warm() is True
    clock.now += 99.0  # 599 s: LM Studio may be unloading it right now
    assert tracker.is_warm() is False


def test_failed_warmup_does_not_mark_warm() -> None:
    tracker, _ = make()
    tracker.try_begin()
    tracker.finish(ok=False)
    assert tracker.is_warm() is False


def test_wait_returns_immediately_when_idle() -> None:
    tracker, _ = make()
    assert tracker.wait_idle(0.0) is True


def test_wait_times_out_while_in_flight() -> None:
    tracker, _ = make()
    tracker.try_begin()
    assert tracker.wait_idle(0.01) is False
    tracker.finish(ok=True)
    assert tracker.wait_idle(0.0) is True


# --- timeout selection ----------------------------------------------------------
def test_warm_model_uses_short_timeout() -> None:
    assert correction_timeout(warm=True, timeout_s=5.0, load_timeout_s=60.0) == 5.0


def test_cold_model_tolerates_a_load() -> None:
    assert correction_timeout(warm=False, timeout_s=5.0, load_timeout_s=60.0) == 60.0


def test_load_timeout_never_shorter_than_timeout() -> None:
    assert correction_timeout(warm=False, timeout_s=8.0, load_timeout_s=3.0) == 8.0
