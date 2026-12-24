from pathlib import Path

import numpy as np
import pytest

from voice_typing.core.speaker import (
    Print,
    Span,
    Voiceprint,
    build_print,
    concat_kept,
    cosine,
    decide,
    format_segment_log,
    load_voiceprint,
    plan_windows,
    validate_enrollment,
)

SR = 16000


def s(start_s: float, end_s: float) -> Span:
    return Span(int(start_s * SR), int(end_s * SR))


# --- cosine -----------------------------------------------------------------
def test_cosine_identical_orthogonal_opposite() -> None:
    a = np.array([1.0, 2.0, 3.0])
    assert cosine(a, a * 5) == pytest.approx(1.0)
    assert cosine(np.array([1.0, 0.0]), np.array([0.0, 2.0])) == pytest.approx(0.0)
    assert cosine(a, -a) == pytest.approx(-1.0)


def test_cosine_zero_vector_is_zero_not_nan() -> None:
    assert cosine(np.zeros(3), np.array([1.0, 0.0, 0.0])) == 0.0


# --- windows: merge tiny gaps, split long segments ----------------------------
def test_plan_merges_gaps_shorter_than_merge_gap() -> None:
    spans = [s(0.0, 1.0), s(1.2, 2.0), s(3.0, 4.0)]
    out = plan_windows(spans, SR, merge_gap_s=0.3, max_window_s=10.0)
    assert out == [s(0.0, 2.0), s(3.0, 4.0)]


def test_plan_splits_long_segments_into_equal_windows() -> None:
    out = plan_windows([s(0.0, 7.0)], SR, merge_gap_s=0.3, max_window_s=3.0)
    assert len(out) == 3  # ceil(7 / 3)
    assert out[0].start == 0 and out[-1].end == 7 * SR
    assert all(a.end == b.start for a, b in zip(out, out[1:]))  # contiguous, no samples lost
    lengths = [w.end - w.start for w in out]
    assert max(lengths) - min(lengths) <= 1


def test_plan_keeps_short_segments_and_order() -> None:
    out = plan_windows([s(2.0, 2.3), s(0.0, 0.5)], SR, merge_gap_s=0.1, max_window_s=3.0)
    assert out == [s(0.0, 0.5), s(2.0, 2.3)]


def test_plan_empty() -> None:
    assert plan_windows([], SR, merge_gap_s=0.3, max_window_s=3.0) == []


# --- decisions ------------------------------------------------------------------
def test_decide_thresholds_embedded_segments() -> None:
    assert decide([0.7, 0.2, 0.5], threshold=0.5) == [True, False, True]


def test_short_segment_inherits_nearest_embedded_neighbor() -> None:
    # index 1 is nearer to index 0 (kept) than to index 4 (dropped)
    assert decide([0.8, None, None, None, 0.1], threshold=0.5) == [True, True, True, False, False]


def test_short_segment_tie_between_neighbors_is_kept() -> None:
    assert decide([0.1, None, 0.9], threshold=0.5) == [False, True, True]
    assert decide([0.9, None, 0.1], threshold=0.5) == [True, True, False]


def test_short_segment_at_edges_takes_only_neighbor() -> None:
    assert decide([None, 0.1], threshold=0.5) == [False, False]
    assert decide([0.1, None], threshold=0.5) == [False, False]


def test_all_short_segments_are_kept() -> None:
    assert decide([None, None], threshold=0.5) == [True, True]
    assert decide([], threshold=0.5) == []


# --- concatenation ---------------------------------------------------------------------
def test_concat_kept_joins_kept_spans_with_silence_padding() -> None:
    audio = np.arange(10, dtype=np.float32) + 1
    out = concat_kept(audio, [Span(0, 2), Span(4, 6), Span(7, 9)], [True, False, True], pad=1)
    assert out.tolist() == [0, 1, 2, 0, 8, 9, 0]
    assert out.dtype == np.float32


def test_concat_kept_nothing_kept_is_empty() -> None:
    audio = np.ones(10, dtype=np.float32)
    assert concat_kept(audio, [Span(0, 5)], [False], pad=3).size == 0


# --- enrollment -------------------------------------------------------------------------
def test_validate_enrollment_rejects_little_speech() -> None:
    assert validate_enrollment(speech_s=4.0, n_chunks=2, min_speech_s=10.0, min_chunks=3)
    assert validate_enrollment(speech_s=12.0, n_chunks=2, min_speech_s=10.0, min_chunks=3)
    assert validate_enrollment(speech_s=12.0, n_chunks=4, min_speech_s=10.0, min_chunks=3) is None


def test_build_print_is_normalized_mean_with_chunk_stats() -> None:
    embs = [np.array([2.0, 0.0]), np.array([0.0, 3.0]), np.array([1.0, 1.0])]
    p = build_print(embs, label="normal", created=1.0, base=True)
    assert np.linalg.norm(p.embedding) == pytest.approx(1.0)
    assert p.embedding[0] == pytest.approx(p.embedding[1])  # symmetric chunks
    assert len(p.chunk_similarities) == 3
    assert p.chunk_similarities[2] == pytest.approx(1.0)
    assert (p.label, p.created, p.base) == ("normal", 1.0, True)


def test_build_print_needs_embeddings() -> None:
    with pytest.raises(ValueError):
        build_print([], label="normal", created=0.0, base=True)


def test_load_voiceprint_missing_or_corrupt_is_none(tmp_path: Path) -> None:
    assert load_voiceprint(tmp_path / "nope.npz") is None
    bad = tmp_path / "bad.npz"
    bad.write_bytes(b"not a zip")
    assert load_voiceprint(bad) is None


# --- logging ------------------------------------------------------------------------------
def test_format_segment_log() -> None:
    line = format_segment_log([s(0.0, 1.5), s(2.0, 2.4)], [0.71234, None], [True, False], SR)
    assert line == "0.00-1.50s sim=0.712 kept | 2.00-2.40s sim=short dropped"


# --- orchestration with injected VAD/embedder ------------------------------------------------
from voice_typing.core.config import SpeakerConfig  # noqa: E402
from voice_typing.core.speaker import verify_speech  # noqa: E402

OWNER = np.array([1.0, 0.0])
OTHER = np.array([0.0, 1.0])


def fake_embed(audio: np.ndarray) -> np.ndarray:
    # Positive samples = owner, negative = someone else.
    return OWNER if float(audio.mean()) > 0 else OTHER


def test_verify_speech_drops_other_speaker_and_keeps_owner() -> None:
    audio = np.concatenate([np.full(SR, 0.5), np.zeros(SR), np.full(SR, -0.5)]).astype(np.float32)
    vp = Voiceprint((Print(OWNER.astype(np.float32), "normal", 0.0, True),), "m")
    res = verify_speech(
        audio, vp, segment=lambda a: [s(0.0, 1.0), s(2.0, 3.0)], embed=fake_embed,
        cfg=SpeakerConfig(threshold=0.5, min_segment_s=0.7), sample_rate=SR, pad_s=0.1,
    )
    assert res.keep == [True, False]
    assert res.similarities == [pytest.approx(1.0), pytest.approx(0.0)]
    assert res.audio.size == SR + 2 * int(0.1 * SR)
    assert float(res.audio.min()) >= 0.0


def test_verify_speech_short_segment_not_embedded() -> None:
    audio = np.full(2 * SR, 0.5, dtype=np.float32)
    calls: list[int] = []

    def embed(a: np.ndarray) -> np.ndarray:
        calls.append(a.size)
        return OWNER

    vp = Voiceprint((Print(OWNER.astype(np.float32), "normal", 0.0, True),), "m")
    res = verify_speech(
        audio, vp, segment=lambda a: [s(0.0, 1.0), s(1.5, 1.8)], embed=embed,
        cfg=SpeakerConfig(min_segment_s=0.7, merge_gap_s=0.1), sample_rate=SR, pad_s=0.0,
    )
    assert res.similarities[1] is None and res.keep == [True, True]
    assert calls == [SR]


def test_verify_speech_no_speech_keeps_nothing() -> None:
    vp = Voiceprint((Print(OWNER.astype(np.float32), "normal", 0.0, True),), "m")
    res = verify_speech(
        np.zeros(SR, dtype=np.float32), vp, segment=lambda a: [], embed=fake_embed,
        cfg=SpeakerConfig(), sample_rate=SR, pad_s=0.1,
    )
    assert res.audio.size == 0 and res.keep == []
