"""Only-my-voice: pure speaker-verification bookkeeping.

The adapter (``adapters/speaker.py``) finds speech with Silero VAD and turns audio into
speaker embeddings; everything that decides *what to keep* lives here and is unit-tested:

* ``plan_windows``: merge VAD segments separated by tiny gaps, then split long ones into
  equal windows (<= ``max_window_s``) so a partner talking right after the owner, with no
  pause in between, lands in a different window.
* ``best_match``: a window's score is the **max** cosine over all stored prints (one
  L2-normalized centroid per enrollment condition: normal, close/loud, far/soft, extras).
  Why not one averaged centroid: the same voice close-and-loud vs. far-and-soft lands in
  different regions of embedding space; their average sits between them and can be far from
  both, so a far/soft window scores low against it. Max-of-centroids compares each window with
  the nearest recorded condition. The cost is that every extra print is one more chance for a
  stranger to match, hence the cap (``max_prints``) and the dissimilar-append guard.
* ``decide``: a window is kept when its score is >= threshold. Windows too short to embed
  reliably (``None``) inherit the decision of the nearest embedded window (a tie keeps); when
  no window could be embedded everything is kept.
* ``concat_kept``: kept windows joined with short silences, ready for Whisper.
* ``add_print`` / ``check_consistent``: append policy (cap drops the oldest non-base print;
  a print unlike every stored one, e.g. another person or the TV, is refused).
"""

from __future__ import annotations

import hashlib
import math
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from voice_typing.core.config import SpeakerConfig


@dataclass(frozen=True)
class Span:
    """Half-open sample range ``[start, end)``."""

    start: int
    end: int

    def seconds(self, sample_rate: int) -> float:
        return (self.end - self.start) / sample_rate


@dataclass(frozen=True)
class Print:
    """One recorded condition of the owner's voice."""

    embedding: np.ndarray  # L2-normalized mean of the round's chunk embeddings
    label: str  # "normal", "close-loud", "far-soft", "extra" or "legacy"
    created: float  # unix time
    base: bool  # from a full enrollment (or the migrated legacy print): never dropped by the cap
    chunk_similarities: tuple[float, ...] = ()  # each chunk vs. the centroid (calibration aid)


@dataclass(frozen=True)
class Voiceprint:
    prints: tuple[Print, ...]
    model: str  # embedding model id; prints from another model are not comparable


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    na, nb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


def l2_normalize(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v / n if n > 0.0 else v


def plan_windows(
    spans: Sequence[Span], sample_rate: int, *, merge_gap_s: float, max_window_s: float
) -> list[Span]:
    ordered = sorted(spans, key=lambda sp: sp.start)
    merged: list[Span] = []
    max_gap = merge_gap_s * sample_rate
    for sp in ordered:
        if merged and sp.start - merged[-1].end <= max_gap:
            merged[-1] = Span(merged[-1].start, max(merged[-1].end, sp.end))
        else:
            merged.append(sp)
    max_len = max_window_s * sample_rate
    windows: list[Span] = []
    for sp in merged:
        n = max(1, math.ceil((sp.end - sp.start) / max_len))
        bounds = np.linspace(sp.start, sp.end, n + 1).round().astype(int)
        windows.extend(Span(int(a), int(b)) for a, b in zip(bounds, bounds[1:]))
    return windows


def decide(similarities: Sequence[float | None], *, threshold: float) -> list[bool]:
    own = [None if sim is None else sim >= threshold for sim in similarities]
    embedded = [i for i, d in enumerate(own) if d is not None]
    if not embedded:
        return [True] * len(own)
    out: list[bool] = []
    for i, d in enumerate(own):
        if d is not None:
            out.append(d)
            continue
        nearest = min(abs(i - j) for j in embedded)
        # Any equally near embedded neighbour that was kept keeps this one (benefit of the doubt).
        out.append(any(own[j] for j in embedded if abs(i - j) == nearest))
    return out


def concat_kept(audio: np.ndarray, spans: Sequence[Span], keep: Sequence[bool], *, pad: int) -> np.ndarray:
    silence = np.zeros(pad, dtype=np.float32)
    parts: list[np.ndarray] = []
    for sp, kept in zip(spans, keep):
        if kept:
            parts += [silence, audio[sp.start:sp.end].astype(np.float32)]
    if not parts:
        return np.zeros(0, dtype=np.float32)
    parts.append(silence)
    return np.concatenate(parts)


def validate_enrollment(
    *, speech_s: float, n_chunks: int, min_speech_s: float, min_chunks: int
) -> str | None:
    """Return a user-facing reason to reject a round, or ``None`` if it is usable."""
    if speech_s < min_speech_s or n_chunks < min_chunks:
        return (
            f"Too little speech ({speech_s:.0f} s, need {min_speech_s:.0f} s). "
            "Read the whole text aloud."
        )
    return None


def build_print(
    embeddings: Sequence[np.ndarray], *, label: str, created: float, base: bool
) -> Print:
    if not embeddings:
        raise ValueError("no embeddings")
    normed = [l2_normalize(np.asarray(e, dtype=np.float64)) for e in embeddings]
    centroid = l2_normalize(np.mean(normed, axis=0))
    sims = tuple(cosine(e, centroid) for e in normed)
    return Print(centroid.astype(np.float32), label, created, base, sims)


def best_match(embedding: np.ndarray, vp: Voiceprint) -> tuple[float, int]:
    """Max cosine over the stored prints and the index of the print that gave it."""
    scores = [cosine(embedding, p.embedding) for p in vp.prints]
    idx = int(np.argmax(scores))
    return scores[idx], idx


def check_consistent(new: Print, existing: Sequence[Print], *, min_similarity: float) -> str | None:
    """Refuse a print unlike every stored one (likely another person or the TV)."""
    if not existing:
        return None
    best = max(cosine(new.embedding, p.embedding) for p in existing)
    if best < min_similarity:
        return (
            f"Sounds like a different voice (similarity {best:.2f} < {min_similarity:.2f}). "
            "Nothing was saved; speak yourself, without TV or other people."
        )
    return None


def add_print(vp: Voiceprint, new: Print, *, cap: int) -> Voiceprint:
    """Append ``new``; beyond ``cap`` drop the oldest non-base prints (base prints stay)."""
    prints = list(vp.prints) + [new]
    while len(prints) > cap:
        extras = [p for p in prints if not p.base]
        if not extras:
            break
        oldest = min(extras, key=lambda p: p.created)
        prints = [p for p in prints if p is not oldest]  # identity: == on arrays is ambiguous
    return Voiceprint(tuple(prints), vp.model)


def save_voiceprint(path: Path, vp: Voiceprint) -> None:
    tmp = path.with_name(path.stem + ".tmp.npz")
    sims = [x for p in vp.prints for x in p.chunk_similarities]
    np.savez(
        tmp,
        embeddings=np.stack([p.embedding.astype(np.float32) for p in vp.prints]),
        labels=np.asarray([p.label for p in vp.prints], dtype=str),
        created=np.asarray([p.created for p in vp.prints], dtype=np.float64),
        base=np.asarray([p.base for p in vp.prints], dtype=bool),
        chunk_sims=np.asarray(sims, dtype=np.float32),
        chunk_counts=np.asarray([len(p.chunk_similarities) for p in vp.prints], dtype=np.int32),
        model=np.asarray(vp.model),
    )
    tmp.replace(path)


def load_voiceprint(path: Path) -> Voiceprint | None:
    """Missing, unreadable or malformed file -> ``None`` (as if never enrolled).

    A T11 single-centroid file (``embedding`` key) loads as one base print labelled
    ``legacy`` dated by the file time; it is rewritten in the new format on the next save.
    """
    try:
        with np.load(path, allow_pickle=False) as data:
            model = str(data["model"])
            if "embeddings" not in data:
                emb = np.asarray(data["embedding"], dtype=np.float32)
                if emb.ndim != 1 or emb.size == 0:
                    return None
                sims = tuple(float(x) for x in data["chunk_similarities"])
                legacy = Print(emb, "legacy", path.stat().st_mtime, True, sims)
                return Voiceprint((legacy,), model)
            embs = np.asarray(data["embeddings"], dtype=np.float32)
            labels = [str(x) for x in data["labels"]]
            created = [float(x) for x in data["created"]]
            base = [bool(x) for x in data["base"]]
            flat = [float(x) for x in data["chunk_sims"]]
            counts = [int(x) for x in data["chunk_counts"]]
    except (OSError, ValueError, KeyError):
        return None
    n = embs.shape[0] if embs.ndim == 2 else 0
    if n == 0 or embs.shape[1] == 0 or not (len(labels) == len(created) == len(base) == len(counts) == n):
        return None
    if sum(counts) != len(flat):
        return None
    prints, at = [], 0
    for i in range(n):
        prints.append(Print(embs[i], labels[i], created[i], base[i], tuple(flat[at:at + counts[i]])))
        at += counts[i]
    return Voiceprint(tuple(prints), model)


def format_segment_log(
    spans: Sequence[Span], sims: Sequence[float | None], keep: Sequence[bool], sample_rate: int,
    labels: Sequence[str | None] | None = None,
) -> str:
    """One entry per window; ``labels`` (optional) names the print that matched best."""
    parts = []
    for i, (sp, sim, kept) in enumerate(zip(spans, sims, keep)):
        score = "short" if sim is None else f"{sim:.3f}"
        label = labels[i] if labels is not None and labels[i] else None
        parts.append(
            f"{sp.start / sample_rate:.2f}-{sp.end / sample_rate:.2f}s sim={score} "
            f"{label + ' ' if label else ''}{'kept' if kept else 'dropped'}"
        )
    return " | ".join(parts)


Segmenter = Callable[[np.ndarray], list[Span]]
Embedder = Callable[[np.ndarray], np.ndarray]


class ScoreCache:
    """Per-dictation memo of window scores, shared by the live preview and the final pass.

    The preview re-verifies the growing buffer every tick; without this every finished window
    would be embedded again on each tick. The key is the window's sample range **plus a digest
    of its samples**, so a hit is only possible when the embedder would see byte-identical
    input: reusing it gives exactly what recomputing would. That is why the final pass reuses
    it too (a resampled or otherwise changed tail simply misses). Scores depend on the
    voiceprint, so a different voiceprint object clears the cache. Thread-safe; the embedding
    itself runs outside the lock.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._vp: Voiceprint | None = None
        self._scores: dict[tuple[int, int, bytes], tuple[float, int]] = {}
        self.hits = 0
        self.misses = 0

    def score(self, audio: np.ndarray, w: Span, vp: Voiceprint, embed: Embedder) -> tuple[float, int]:
        chunk = np.ascontiguousarray(audio[w.start:w.end], dtype=np.float32)
        key = (w.start, w.end, hashlib.blake2b(chunk.tobytes(), digest_size=16).digest())
        with self._lock:
            if vp is not self._vp:
                self._scores.clear()
                self._vp = vp
            hit = self._scores.get(key)
            if hit is not None:
                self.hits += 1
                return hit
        result = best_match(embed(chunk), vp)
        with self._lock:
            if vp is self._vp:
                self._scores[key] = result
            self.misses += 1
        return result


def provisional(
    windows: Sequence[Span], sims: Sequence[float | None], *, audio_len: int, settle: int
) -> list[bool]:
    """Which preview decisions may still change as the recording grows.

    * A window ending within ``settle`` samples of the buffer end is provisional: VAD may still
      extend it, or the merge/split may move its boundaries (so its score is not final either).
    * A checked window that is settled is final: its samples never change.
    * A short (unchecked) settled window follows its nearest checked window. Windows added later
      only appear to the right, so its decision is final once a settled checked window sits on
      its right at that nearest distance; otherwise a later window at the same distance could
      still flip a drop into a keep (ties keep).
    * While no window is checked at all ("keep everything"), every decision is provisional.
    """
    settled = [w.end <= audio_len - settle for w in windows]
    embedded = [j for j, sim in enumerate(sims) if sim is not None]
    out: list[bool] = []
    for i, sim in enumerate(sims):
        if not settled[i]:
            out.append(True)
        elif sim is not None:
            out.append(False)
        elif not embedded:
            out.append(True)
        else:
            nearest = min(abs(i - j) for j in embedded)
            out.append(not any(j - i == nearest and settled[j] for j in embedded))
    return out


IGNORING_HINT = "· ignoring other voice"


def preview_hint(keep: Sequence[bool]) -> str | None:
    """Overlay hint when the most recent window was dropped (another voice is talking)."""
    return IGNORING_HINT if keep and not keep[-1] else None


@dataclass(frozen=True)
class Verification:
    audio: np.ndarray  # kept speech joined with silences; empty when nothing was kept
    windows: list[Span]
    similarities: list[float | None]  # best score over prints; None = shorter than min_segment_s
    matches: list[int | None]  # index of the best-matching print per window
    keep: list[bool]

    def labels(self, vp: Voiceprint) -> list[str | None]:
        return [None if i is None else vp.prints[i].label for i in self.matches]


def verify_speech(
    audio: np.ndarray, vp: Voiceprint, *, segment: Segmenter, embed: Embedder,
    cfg: SpeakerConfig, sample_rate: int, pad_s: float, cache: ScoreCache | None = None,
) -> Verification:
    """Same decision for the live preview and the final pass; ``cache`` only skips re-embedding."""
    windows = plan_windows(
        segment(audio), sample_rate, merge_gap_s=cfg.merge_gap_s, max_window_s=cfg.max_window_s
    )
    sims: list[float | None] = []
    matches: list[int | None] = []
    for w in windows:
        if w.seconds(sample_rate) < cfg.min_segment_s:
            sims.append(None)
            matches.append(None)
            continue
        if cache is not None:
            sim, idx = cache.score(audio, w, vp, embed)
        else:
            sim, idx = best_match(embed(audio[w.start:w.end]), vp)
        sims.append(sim)
        matches.append(idx)
    keep = decide(sims, threshold=cfg.threshold)
    kept = concat_kept(audio, windows, keep, pad=int(pad_s * sample_rate))
    return Verification(kept, windows, sims, matches, keep)


def enroll_round(
    audio: np.ndarray, *, segment: Segmenter, embed: Embedder, cfg: SpeakerConfig,
    sample_rate: int, label: str, created: float, base: bool, min_speech_s: float, min_chunks: int,
) -> tuple[Print | None, str | None]:
    """Print from one guided round's recording, or ``(None, reason)`` when it is unusable."""
    windows = [
        w for w in plan_windows(
            segment(audio), sample_rate, merge_gap_s=cfg.merge_gap_s, max_window_s=cfg.max_window_s
        )
        if w.seconds(sample_rate) >= cfg.min_segment_s
    ]
    speech_s = sum(w.seconds(sample_rate) for w in windows)
    reason = validate_enrollment(
        speech_s=speech_s, n_chunks=len(windows), min_speech_s=min_speech_s, min_chunks=min_chunks
    )
    if reason:
        return None, reason
    embs = [embed(audio[w.start:w.end]) for w in windows]
    return build_print(embs, label=label, created=created, base=base), None


class ConfirmTwice:
    """A destructive action needs a second press within ``window_s`` of the first."""

    def __init__(self, window_s: float, clock: Callable[[], float] = time.monotonic) -> None:
        self._window_s = window_s
        self._clock = clock
        self._armed_at: float | None = None

    def press(self) -> bool:
        now = self._clock()
        if self._armed_at is not None and now - self._armed_at <= self._window_s:
            self._armed_at = None
            return True
        self._armed_at = now
        return False
