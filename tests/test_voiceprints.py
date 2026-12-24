"""Multi-condition voiceprints: max-of-prints scoring, storage + legacy migration, append/cap,
dissimilar-append guard, 3-round enrollment pieces and the reset confirmation."""

from pathlib import Path

import numpy as np
import pytest

from voice_typing.core.config import SpeakerConfig
from voice_typing.core.enrollment_texts import extra_round_for, rounds_for
from voice_typing.core.speaker import (
    ConfirmTwice,
    Print,
    Span,
    Voiceprint,
    add_print,
    best_match,
    check_consistent,
    enroll_round,
    format_segment_log,
    load_voiceprint,
    save_voiceprint,
    verify_speech,
)

SR = 16000


def unit(*xs: float) -> np.ndarray:
    v = np.asarray(xs, dtype=np.float32)
    return v / np.linalg.norm(v)


def pr(label: str, *xs: float, created: float = 0.0, base: bool = True) -> Print:
    return Print(unit(*xs), label, created, base)


# --- scoring: max over prints -------------------------------------------------------
def test_best_match_is_max_cosine_and_its_index() -> None:
    vp = Voiceprint((pr("normal", 1, 0, 0), pr("far", 0, 1, 0)), "m")
    sim, idx = best_match(np.array([0.1, 0.9, 0.0]), vp)
    assert idx == 1
    assert sim == pytest.approx(0.9 / np.hypot(0.1, 0.9))


def test_max_of_prints_accepts_what_their_average_rejects() -> None:
    # Two opposite-ish conditions: their mean sits between them and matches neither well.
    vp = Voiceprint((pr("close", 1, 0.2), pr("far", -0.2, 1)), "m")
    probe = unit(-0.15, 1)
    mean = unit(*(vp.prints[0].embedding + vp.prints[1].embedding))
    assert float(np.dot(probe, mean)) < 0.8
    assert best_match(probe, vp)[0] > 0.99


def test_verify_speech_scores_each_window_against_best_print_and_logs_it() -> None:
    owner_far = unit(0, 1, 0)
    other = unit(0, 0, 1)

    def embed(a: np.ndarray) -> np.ndarray:
        return owner_far if float(a.mean()) > 0 else other

    audio = np.concatenate([np.full(SR, 0.5), np.zeros(SR), np.full(SR, -0.5)]).astype(np.float32)
    vp = Voiceprint((pr("normal", 1, 0, 0), pr("far-soft", 0, 1, 0)), "m")
    res = verify_speech(
        audio, vp, segment=lambda a: [Span(0, SR), Span(2 * SR, 3 * SR)], embed=embed,
        cfg=SpeakerConfig(threshold=0.5), sample_rate=SR, pad_s=0.0,
    )
    assert res.keep == [True, False]
    assert res.matches == [1, 0]
    line = format_segment_log(res.windows, res.similarities, res.keep, SR,
                              labels=[vp.prints[i].label if i is not None else None for i in res.matches])
    assert "sim=1.000 far-soft kept" in line


# --- storage --------------------------------------------------------------------------
def test_multi_print_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "voiceprint.npz"
    vp = Voiceprint(
        (Print(unit(1, 0), "normal", 100.0, True, (0.9, 0.8)),
         Print(unit(0, 1), "extra", 200.5, False, (0.7,))),
        "m",
    )
    save_voiceprint(path, vp)
    got = load_voiceprint(path)
    assert got is not None and got.model == "m"
    assert [p.label for p in got.prints] == ["normal", "extra"]
    assert [p.base for p in got.prints] == [True, False]
    assert [p.created for p in got.prints] == [100.0, 200.5]
    assert np.allclose(got.prints[1].embedding, unit(0, 1))
    assert got.prints[0].chunk_similarities == pytest.approx((0.9, 0.8))
    assert got.prints[1].chunk_similarities == pytest.approx((0.7,))


def test_legacy_single_centroid_file_loads_as_one_legacy_print(tmp_path: Path) -> None:
    path = tmp_path / "voiceprint.npz"
    np.savez(path, embedding=np.array([0.6, 0.8], dtype=np.float32),
             chunk_similarities=np.array([0.9, 0.85], dtype=np.float32), model=np.asarray("m"))
    got = load_voiceprint(path)
    assert got is not None and got.model == "m"
    assert len(got.prints) == 1
    legacy = got.prints[0]
    assert legacy.label == "legacy" and legacy.base
    assert np.allclose(legacy.embedding, [0.6, 0.8])
    assert legacy.chunk_similarities == pytest.approx((0.9, 0.85))
    assert legacy.created > 0  # file time, so it is the oldest print once others are added


def test_load_rejects_empty_or_malformed(tmp_path: Path) -> None:
    path = tmp_path / "v.npz"
    np.savez(path, embeddings=np.zeros((0, 4), np.float32), labels=np.asarray([], dtype=str),
             created=np.zeros(0), base=np.zeros(0, bool), chunk_sims=np.zeros(0, np.float32),
             chunk_counts=np.zeros(0, np.int32), model=np.asarray("m"))
    assert load_voiceprint(path) is None
    np.savez(path, embeddings=np.ones((2, 4), np.float32), labels=np.asarray(["a"]),
             created=np.zeros(2), base=np.ones(2, bool), chunk_sims=np.zeros(0, np.float32),
             chunk_counts=np.zeros(2, np.int32), model=np.asarray("m"))
    assert load_voiceprint(path) is None  # labels do not match the embeddings


# --- append + cap ---------------------------------------------------------------------
def test_add_print_appends_without_touching_existing() -> None:
    vp = Voiceprint((pr("normal", 1, 0), pr("close-loud", 1, 0.1)), "m")
    out = add_print(vp, pr("extra", 1, 0.3, created=5.0, base=False), cap=12)
    assert [p.label for p in out.prints] == ["normal", "close-loud", "extra"]
    assert out.model == "m"


def test_add_print_cap_drops_oldest_non_base_print() -> None:
    base = tuple(pr(f"b{i}", 1, 0, created=float(i)) for i in range(3))
    extras = (pr("e-old", 1, 0.1, created=50.0, base=False), pr("e-new", 1, 0.2, created=60.0, base=False))
    vp = Voiceprint(base + extras, "m")
    out = add_print(vp, pr("e-newest", 1, 0.3, created=70.0, base=False), cap=5)
    labels = [p.label for p in out.prints]
    assert len(labels) == 5
    assert "e-old" not in labels
    assert labels[:3] == ["b0", "b1", "b2"]  # base prints are never dropped
    assert labels[-1] == "e-newest"


def test_add_print_cap_never_drops_base_even_if_older_than_extras() -> None:
    vp = Voiceprint((pr("legacy", 1, 0, created=1.0),), "m")
    out = add_print(vp, pr("e1", 1, 0.1, created=9.0, base=False), cap=1)
    assert [p.label for p in out.prints] == ["legacy"]  # cap reached by base prints: new one dropped


# --- guard against another person / TV ------------------------------------------------
def test_check_consistent_rejects_dissimilar_print() -> None:
    existing = (pr("normal", 1, 0, 0), pr("far", 0.9, 0.3, 0))
    tv = pr("extra", 0, 0, 1, base=False)
    reason = check_consistent(tv, existing, min_similarity=0.3)
    assert reason and "different voice" in reason


def test_check_consistent_accepts_if_close_to_any_print() -> None:
    existing = (pr("normal", 1, 0, 0), pr("far", 0, 1, 0))
    assert check_consistent(pr("extra", 0.1, 1, 0), existing, min_similarity=0.3) is None
    assert check_consistent(pr("first", 0, 0, 1), (), min_similarity=0.3) is None  # nothing to compare


# --- one guided round -----------------------------------------------------------------
OWNER = np.array([1.0, 0.0])


def test_enroll_round_builds_labelled_print() -> None:
    audio = np.full(12 * SR, 0.5, dtype=np.float32)
    p, err = enroll_round(
        audio, segment=lambda a: [Span(0, 12 * SR)], embed=lambda a: OWNER,
        cfg=SpeakerConfig(max_window_s=3.0), sample_rate=SR, label="far-soft", created=42.0,
        base=True, min_speech_s=8.0, min_chunks=3,
    )
    assert err is None and p is not None
    assert p.label == "far-soft" and p.created == 42.0 and p.base
    assert len(p.chunk_similarities) == 4
    assert np.allclose(p.embedding, OWNER)


def test_enroll_round_rejects_under_minimum_speech() -> None:
    audio = np.full(12 * SR, 0.5, dtype=np.float32)
    p, err = enroll_round(
        audio, segment=lambda a: [Span(0, 6 * SR)], embed=lambda a: OWNER,
        cfg=SpeakerConfig(max_window_s=3.0), sample_rate=SR, label="normal", created=0.0,
        base=True, min_speech_s=8.0, min_chunks=3,
    )
    assert p is None and err and "Too little speech" in err


def test_round_scripts() -> None:
    ENROLLMENT_ROUNDS, EXTRA_ROUND = rounds_for("en"), extra_round_for("en")
    assert [r.label for r in ENROLLMENT_ROUNDS] == ["normal", "close-loud", "far-soft"]
    assert "usual distance" in ENROLLMENT_ROUNDS[0].instruction
    assert "Closer" in ENROLLMENT_ROUNDS[1].instruction and "louder" in ENROLLMENT_ROUNDS[1].instruction
    assert "Further" in ENROLLMENT_ROUNDS[2].instruction and "softer" in ENROLLMENT_ROUNDS[2].instruction
    assert len({r.text for r in ENROLLMENT_ROUNDS}) == 3  # each round reads its own text
    assert EXTRA_ROUND.label == "extra" and EXTRA_ROUND.text


# --- reset confirmation ---------------------------------------------------------------
def test_confirm_twice_needs_second_press_within_window() -> None:
    now = [0.0]
    gate = ConfirmTwice(5.0, clock=lambda: now[0])
    assert gate.press() is False  # first press only arms
    now[0] = 3.0
    assert gate.press() is True  # confirmed
    now[0] = 4.0
    assert gate.press() is False  # confirming disarms: starts over
    now[0] = 10.0
    assert gate.press() is False  # too late: re-arms instead
    now[0] = 11.0
    assert gate.press() is True
