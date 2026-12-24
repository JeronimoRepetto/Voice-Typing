"""T13: speaker-filtered live preview (incremental per-window score cache)."""

import numpy as np

from voice_typing.core.config import SpeakerConfig
from voice_typing.core.speaker import (
    Print,
    ScoreCache,
    Span,
    Voiceprint,
    preview_hint,
    provisional,
    verify_speech,
)

SR = 16000
OWNER, OTHER = 0.5, -0.5  # synthetic "voices": constant sample values


def s(start_s: float, end_s: float) -> Span:
    return Span(int(start_s * SR), int(end_s * SR))


def vp() -> Voiceprint:
    return Voiceprint((Print(np.array([1.0, 0.0], dtype=np.float32), "normal", 0.0, True),), "m")


def runs(audio: np.ndarray) -> list[Span]:
    """Fake VAD: contiguous non-zero runs."""
    nz = np.concatenate([[0], (audio != 0).astype(np.int8), [0]])
    edges = np.flatnonzero(np.diff(nz))
    return [Span(int(a), int(b)) for a, b in zip(edges[::2], edges[1::2])]


class CountingEmbed:
    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, audio: np.ndarray) -> np.ndarray:
        self.calls += 1
        return np.array([1.0, 0.0]) if float(audio.mean()) > 0 else np.array([0.0, 1.0])


def clip(*parts: tuple[float, float]) -> np.ndarray:
    """``(value, seconds)`` pieces joined; 0.0 is silence."""
    return np.concatenate([np.full(int(sec * SR), v, dtype=np.float32) for v, sec in parts])


VP = vp()
CFG = SpeakerConfig(threshold=0.5, min_segment_s=0.7, max_window_s=3.0, merge_gap_s=0.3)
ABA = clip((OWNER, 2.0), (0.0, 0.5), (OTHER, 2.0), (0.0, 0.5), (OWNER, 2.0), (0.0, 0.5))


def run(audio, cache, embed, voice=None):
    return verify_speech(
        audio, voice or VP, segment=runs, embed=embed, cfg=CFG, sample_rate=SR, pad_s=0.1,
        cache=cache,
    )


# --- cache: each finished window is embedded once ----------------------------------
def test_growing_buffer_embeds_each_finished_window_once() -> None:
    cache, embed = ScoreCache(), CountingEmbed()
    for end_s in (2.5, 5.0, 7.5):  # three ticks, one new A/B/A segment each
        run(ABA[: int(end_s * SR)], cache, embed)
    assert embed.calls == 3
    assert (cache.hits, cache.misses) == (3, 3)  # tick 2 reuses 1, tick 3 reuses 2


def test_final_pass_reuses_identical_windows_and_matches_uncached() -> None:
    cache, embed = ScoreCache(), CountingEmbed()
    for end_s in (2.5, 5.0):
        run(ABA[: int(end_s * SR)], cache, embed)
    final = run(ABA, cache, embed)
    fresh = run(ABA, None, CountingEmbed())
    assert final.keep == fresh.keep == [True, False, True]
    assert final.similarities == fresh.similarities
    assert np.array_equal(final.audio, fresh.audio)
    assert embed.calls == 3  # the final pass only embedded the window it had not seen


def test_same_span_with_different_samples_is_recomputed() -> None:
    cache, embed = ScoreCache(), CountingEmbed()
    run(clip((OWNER, 2.0), (0.0, 0.5)), cache, embed)
    res = run(clip((OTHER, 2.0), (0.0, 0.5)), cache, embed)  # e.g. a resampled tail
    assert embed.calls == 2
    assert res.keep == [False]


def test_cache_is_reset_when_the_voiceprint_changes() -> None:
    cache, embed = ScoreCache(), CountingEmbed()
    run(ABA, cache, embed)
    other = Voiceprint((Print(np.array([0.0, 1.0], dtype=np.float32), "normal", 0.0, True),), "m")
    res = run(ABA, cache, embed, voice=other)
    assert embed.calls == 6
    assert res.keep == [False, True, False]


# --- preview ticks agree with the final pass ---------------------------------------
def test_last_preview_tick_on_full_audio_equals_final() -> None:
    cache, embed = ScoreCache(), CountingEmbed()
    ticks = [run(ABA[: int(t * SR)], cache, embed).keep for t in np.arange(1.0, 8.0, 1.0)]
    final = run(ABA, cache, embed)
    assert ticks[-1] == final.keep  # 7 s tick already holds all three segments
    assert ticks[3] == [True, False]  # at 4 s: A kept, B (1.5 s so far) dropped


# --- provisional rule ------------------------------------------------------------------
def test_window_touching_the_growing_tail_is_provisional() -> None:
    windows = [s(0.0, 2.0), s(2.5, 4.0)]
    flags = provisional(windows, [0.9, 0.1], audio_len=int(4.2 * SR), settle=int(0.8 * SR))
    assert flags == [False, True]


def test_short_window_is_final_only_with_a_settled_checked_neighbour_on_its_right() -> None:
    windows = [s(0.0, 2.0), s(2.5, 3.0), s(3.5, 5.5), s(6.0, 6.4)]
    sims = [0.9, None, 0.1, None]
    flags = provisional(windows, sims, audio_len=20 * SR, settle=int(0.8 * SR))
    # window 1 ties left/right, both settled: final. Window 3 has nothing to its right yet:
    # a later checked window at the same distance as window 2 could still flip it to kept.
    assert flags == [False, False, False, True]


def test_nothing_checked_yet_is_provisional() -> None:
    flags = provisional([s(0.0, 0.5)], [None], audio_len=10 * SR, settle=int(0.8 * SR))
    assert flags == [True]


# --- overlay hint ----------------------------------------------------------------------
def test_hint_only_when_the_latest_window_was_dropped() -> None:
    assert preview_hint([True, False]) == "· ignoring other voice"
    assert preview_hint([False, True]) is None
    assert preview_hint([]) is None
