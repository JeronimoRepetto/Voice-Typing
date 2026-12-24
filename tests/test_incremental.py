"""T16: incremental transcription while speaking (pure planning, ledger, prompt, seams, fallback)."""

import pytest

from voice_typing.core.incremental import (
    Cut,
    Ledger,
    continuation_prompt,
    final_path,
    join_texts,
    plan_cut,
)
from voice_typing.core.speaker import Span

SR = 16000
PARAMS = dict(sample_rate=SR, min_pause_s=0.5, max_chunk_s=25.0, commit_lag_s=1.5, min_chunk_s=2.0)


def at(sec: float) -> int:
    return round(sec * SR)


def s(a: float, b: float) -> Span:
    return Span(at(a), at(b))


def cut(spans, start: float, end: float, **over) -> Cut | None:
    return plan_cut(spans, start=at(start), end=at(end), **{**PARAMS, **over})


# --- plan_cut -------------------------------------------------------------------------------
def test_no_cut_without_a_pause() -> None:
    assert cut([s(0.2, 9.0)], 0, 9.0) is None


def test_cuts_in_the_middle_of_a_long_enough_pause_behind_the_lag() -> None:
    assert cut([s(0.2, 4.0), s(5.0, 9.0)], 0, 9.0) == Cut(at(4.5), forced=False)


def test_short_pause_is_not_a_cut() -> None:
    assert cut([s(0.2, 4.0), s(4.3, 9.0)], 0, 9.0) is None


def test_pause_too_close_to_the_live_edge_waits() -> None:
    # Midpoint 4.5 s, live edge 5.5 s: only 1.0 s behind, lag is 1.5 s.
    assert cut([s(0.2, 4.0), s(5.0, 5.5)], 0, 5.5) is None
    assert cut([s(0.2, 4.0), s(5.0, 6.0)], 0, 6.0) == Cut(at(4.5), forced=False)


def test_chunk_shorter_than_min_chunk_is_not_cut() -> None:
    assert cut([s(0.2, 1.0), s(2.0, 9.0)], 0, 9.0) is None  # cut at 1.5 s < 2.0 s


def test_latest_qualifying_pause_wins() -> None:
    spans = [s(0.2, 4.0), s(5.0, 8.0), s(9.0, 14.0)]
    assert cut(spans, 0, 14.0) == Cut(at(8.5), forced=False)


def test_pause_beyond_max_chunk_is_ignored_for_a_natural_cut() -> None:
    spans = [s(0.2, 4.0), s(5.0, 27.0), s(28.0, 40.0)]
    # 27.5 s cut would make a 27.5 s chunk (> 25): fall back to the 4.5 s pause.
    assert cut(spans, 0, 40.0) == Cut(at(4.5), forced=False)


def test_trailing_silence_commits_once_it_is_long_enough() -> None:
    # Speech ended at 6 s; cut sits min_pause/2 after it and must be lag behind the edge.
    assert cut([s(0.2, 6.0)], 0, 7.5) is None
    assert cut([s(0.2, 6.0)], 0, 7.8) == Cut(at(6.25), forced=False)


def test_forced_cut_at_best_short_pause_when_max_length_is_exceeded() -> None:
    spans = [s(0.0, 10.0), s(10.2, 18.0), s(18.35, 30.0)]  # only 0.2 s and 0.35 s gaps
    assert cut(spans, 0, 26.0) is None  # settled region 24.5 s: not over max yet
    assert cut(spans, 0, 27.0) == Cut((at(18.0) + at(18.35)) // 2, forced=True)  # longest gap


def test_forced_hard_cut_when_there_is_no_pause_at_all() -> None:
    assert cut([s(0.0, 40.0)], 0, 30.0) == Cut(at(25.0), forced=True)


def test_offsets_are_absolute_after_previous_commits() -> None:
    spans = [s(10.0, 14.0), s(15.0, 19.0)]
    assert cut(spans, 9.5, 19.0) == Cut(at(14.5), forced=False)


def test_spans_before_start_are_ignored() -> None:
    spans = [s(0.2, 4.0), s(5.0, 9.0), s(10.0, 14.0)]
    assert cut(spans, 9.5, 14.0) is None  # the 9.0-10.0 gap straddles start: not a cut


# --- continuation_prompt ---------------------------------------------------------------------
def test_prompt_without_previous_text_is_the_base() -> None:
    assert continuation_prompt("Hola. Uso uv.", "") == "Hola. Uso uv."


def test_prompt_appends_the_tail_of_the_previous_text_at_a_word_boundary() -> None:
    prev = "uno dos tres cuatro cinco"
    assert continuation_prompt("Base.", prev, max_tail_chars=12) == "Base. cuatro cinco"
    assert continuation_prompt("Base.", prev, max_tail_chars=11) == "Base. cinco"


def test_prompt_stays_within_the_total_cap() -> None:
    base = "B" * 50
    prev = " ".join(["palabra"] * 100)
    out = continuation_prompt(base, prev, max_tail_chars=200, max_total_chars=100)
    assert out.startswith(base + " ")
    assert len(out) <= 100
    assert not out[len(base) + 1:].startswith(" ")


def test_prompt_without_base_is_only_the_tail() -> None:
    assert continuation_prompt(None, "hola mundo") == "hola mundo"
    assert continuation_prompt(None, "") is None


def test_single_long_word_tail_is_cut_hard() -> None:
    out = continuation_prompt("", "x" * 500, max_tail_chars=10)
    assert out == "x" * 10


# --- join_texts ------------------------------------------------------------------------------
def test_join_skips_empty_parts_and_normalises_spaces() -> None:
    assert join_texts(["Hola.", "", None, "  Qué tal  "]) == "Hola. Qué tal"


def test_join_removes_ellipsis_at_a_seam() -> None:
    assert join_texts(["y entonces...", "...fui al test."]) == "y entonces fui al test."
    assert join_texts(["y entonces…", "fui."]) == "y entonces fui."


def test_join_keeps_a_final_ellipsis() -> None:
    assert join_texts(["Hola.", "y luego..."]) == "Hola. y luego..."


def test_join_drops_a_leading_punctuation_duplicate() -> None:
    assert join_texts(["Hola.", ". Qué tal"]) == "Hola. Qué tal"
    assert join_texts(["Hola,", ", qué tal"]) == "Hola, qué tal"


def test_join_lowercases_a_capital_after_a_comma() -> None:
    assert join_texts(["Primero el test,", "Después el build."]) == "Primero el test, después el build."


def test_join_lowercases_a_capital_after_a_word_without_punctuation() -> None:
    assert join_texts(["Primero el test", "Después el build."]) == "Primero el test después el build."


def test_join_keeps_capitals_of_acronyms_known_terms_and_after_a_period() -> None:
    assert join_texts(["Abre el,", "PR ahora."]) == "Abre el, PR ahora."
    assert join_texts(["Listo.", "Después."]) == "Listo. Después."
    assert join_texts(["Pregunta a", "Claude ahora."], keep_case=["Claude Code"]) == "Pregunta a Claude ahora."


def test_join_of_nothing_is_empty() -> None:
    assert join_texts([]) == ""


# --- Ledger (commit state machine) -----------------------------------------------------------
def test_ledger_commits_increasing_ranges() -> None:
    led = Ledger()
    assert led.commit(100) == (0, 0, 100)
    assert led.commit(250) == (1, 100, 250)
    assert led.committed_end == 250


def test_ledger_refuses_non_advancing_cuts() -> None:
    led = Ledger()
    led.commit(100)
    assert led.commit(100) is None
    assert led.commit(50) is None
    assert led.count == 1


def test_sealed_ledger_refuses_commits_and_reports_its_ranges() -> None:
    led = Ledger()
    led.commit(100)
    ranges = led.seal()
    assert ranges == [(0, 100)]
    assert led.commit(200) is None
    assert led.sealed


def test_cancelled_ledger_refuses_commits() -> None:
    led = Ledger()
    led.cancel()
    assert led.cancelled
    assert led.commit(100) is None


# --- final_path (fallback decision) ----------------------------------------------------------
def ok(**over):
    base = dict(enabled=True, resampled=False, failed_chunks=0, prefix_matches=True, final_len=1000,
                committed_end=500)
    return final_path(**{**base, **over})


def test_incremental_when_everything_is_consistent() -> None:
    assert ok() == ("incremental", "ok")


@pytest.mark.parametrize(
    ("over", "reason"),
    [
        (dict(enabled=False), "disabled"),
        (dict(resampled=True), "resampled capture"),
        (dict(failed_chunks=1), "chunk failed"),
        (dict(prefix_matches=False), "audio mismatch"),
        (dict(committed_end=2000), "audio mismatch"),
    ],
)
def test_whole_recording_fallbacks(over, reason) -> None:
    assert ok(**over) == ("whole", reason)


def test_no_committed_chunks_is_plain_whole_recording() -> None:
    assert ok(committed_end=0) == ("whole", "no chunks")
