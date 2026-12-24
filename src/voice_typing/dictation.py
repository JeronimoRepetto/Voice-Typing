"""One dictation's incremental transcription (rules in ``core/incremental.py``).

While push-to-talk is held the preview thread calls ``advance`` with the growing buffer:
committed chunks go to the single Whisper worker (``stt``), and each transcribed chunk's text
goes to the single LLM worker (``llm``) for correction. On release the finisher calls
``finish``: it seals the ledger, waits for in-flight chunks, transcribes (and corrects) only
the uncommitted tail and joins everything. ``None`` from ``finish`` means "use the
whole-recording pass" (any failure, a capture mismatch, or nothing was committed).

``cancel`` (Esc, pause, disarm, too short) makes every queued job a no-op; a job already
running finishes and its result is ignored.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Iterable
from concurrent.futures import Executor, Future
from dataclasses import dataclass, field

import numpy as np

from voice_typing.core.correction import CorrectionResult
from voice_typing.core.incremental import Ledger, continuation_prompt, final_path, join_texts, plan_cut
from voice_typing.core.speaker import Span

log = logging.getLogger(__name__)

Transcribe = Callable[[np.ndarray, bool, "str | None"], str]  # (audio, fast, prompt) -> text
Segment = Callable[[np.ndarray], list[Span]]
FilterAudio = Callable[[np.ndarray, str], "np.ndarray | None"]  # None = nobody to keep
Correct = Callable[[str, str], "CorrectionResult | None"]  # None = LLM skipped (off/closed/paused)
Clean = Callable[[str], "str | None"]


@dataclass(frozen=True)
class ChunkParams:
    sample_rate: int
    min_pause_s: float
    max_chunk_s: float
    commit_lag_s: float


@dataclass
class Chunk:
    index: int
    start: int
    end: int
    audio: np.ndarray
    forced: bool = False
    tail: bool = False
    raw: str = ""  # Whisper output
    text: str | None = None  # cleaned (None = nothing usable)
    dropped: bool = False  # speaker filter kept nothing
    failed: bool = False
    seconds: float = 0.0  # whisper time
    llm: CorrectionResult | None = None
    stt_future: Future | None = field(default=None, repr=False)
    llm_future: Future | None = field(default=None, repr=False)

    @property
    def final(self) -> str | None:
        return self.llm.text if self.llm is not None else self.text


@dataclass(frozen=True)
class Outcome:
    text: str | None  # joined final text; None = nothing to paste
    chunks: list[Chunk]  # committed chunks, then the tail
    committed: int  # chunks committed while recording
    all_dropped: bool  # the speaker filter kept nothing anywhere
    wait_s: float  # waiting for chunks still in flight at release
    tail_whisper_s: float
    llm_s: float  # tail correction + waiting for chunk corrections


def _wait(future: Future | None) -> None:
    if future is None:
        return
    try:
        future.result()
    except BaseException:  # noqa: BLE001 - cancelled at shutdown; the job flags its own errors
        pass


class IncrementalRun:
    def __init__(
        self, *, params: ChunkParams, stt: Executor, llm: Executor, transcribe: Transcribe,
        segment: Segment, filter_audio: FilterAudio, correct: Correct, clean: Clean,
        base_prompt: str | None, keep_case: Iterable[str] = (),
    ) -> None:
        self._p = params
        self._stt = stt
        self._llm = llm
        self._transcribe = transcribe
        self._segment = segment
        self._filter = filter_audio
        self._correct = correct
        self._clean = clean
        self._base_prompt = base_prompt
        self._keep_case = tuple(keep_case)
        self._ledger = Ledger()
        self._lock = threading.Lock()
        self._chunks: list[Chunk] = []

    @property
    def cancelled(self) -> bool:
        return self._ledger.cancelled

    @property
    def closed(self) -> bool:
        return self._ledger.cancelled or self._ledger.sealed

    def cancel(self) -> None:
        self._ledger.cancel()

    # --- while recording (preview thread) -----------------------------------------------
    def advance(self, audio: np.ndarray) -> int:
        """Commit every chunk the planner allows in ``audio``; returns how many."""
        if self.closed:
            return 0
        start = self._ledger.committed_end
        if audio.size <= start:
            return 0
        spans = [Span(sp.start + start, sp.end + start) for sp in self._segment(audio[start:])]
        added = 0
        while True:
            cut = plan_cut(
                spans, start=start, end=audio.size, sample_rate=self._p.sample_rate,
                min_pause_s=self._p.min_pause_s, max_chunk_s=self._p.max_chunk_s,
                commit_lag_s=self._p.commit_lag_s,
            )
            rec = None if cut is None else self._ledger.commit(cut.at)
            if rec is None:
                return added
            index, a, b = rec
            chunk = Chunk(index, a, b, audio[a:b].copy(), forced=cut.forced)
            with self._lock:
                self._chunks.append(chunk)
            chunk.stt_future = self._stt.submit(self._chunk_job, chunk)
            log.debug("chunk %d committed: %.2f-%.2fs%s", index + 1, a / self._p.sample_rate,
                      b / self._p.sample_rate, " (forced)" if cut.forced else "")
            start = b
            added += 1

    def preview_base(self) -> tuple[int, str]:
        """Sample where the preview's tail starts and the text of the chunks before it (done
        chunks in order, corrected text once available)."""
        with self._lock:
            chunks = list(self._chunks)
        start, texts = 0, []
        for c in chunks:
            if c.stt_future is None or not c.stt_future.done() or c.failed:
                break
            texts.append(c.final)
            start = c.end
        return start, join_texts(texts, self._keep_case)

    def preview_prompt(self, committed_text: str) -> str | None:
        return continuation_prompt(self._base_prompt, committed_text)

    def _previous_text(self, index: int) -> str:
        with self._lock:
            before = self._chunks[:index]
        return next((c.text for c in reversed(before) if c.text), "")

    def _whisper(self, chunk: Chunk) -> None:
        label = "tail" if chunk.tail else f"chunk {chunk.index + 1}"
        started = time.perf_counter()
        try:
            audio = self._filter(chunk.audio, label)
            if audio is None:
                chunk.dropped = True
                return
            prompt = continuation_prompt(self._base_prompt, self._previous_text(chunk.index))
            chunk.raw = self._transcribe(audio, False, prompt)
            chunk.text = self._clean(chunk.raw)
        except Exception:
            log.exception("incremental %s failed", label)
            chunk.failed = True
        finally:
            chunk.seconds = time.perf_counter() - started

    def _chunk_job(self, chunk: Chunk) -> None:
        if self.cancelled:
            return
        self._whisper(chunk)
        if chunk.text and not self.cancelled:
            chunk.llm_future = self._llm.submit(self._llm_job, chunk)

    def _llm_job(self, chunk: Chunk) -> None:
        if self.cancelled or not chunk.text:
            return
        label = "tail" if chunk.tail else f"chunk {chunk.index + 1}"
        try:
            chunk.llm = self._correct(chunk.text, label)
        except Exception:  # noqa: BLE001 - the correction must never lose the text
            log.exception("incremental %s correction failed", label)

    # --- on release (finisher thread) -----------------------------------------------------
    def finish(self, audio: np.ndarray, *, resampled: bool) -> Outcome | None:
        ranges = self._ledger.seal()
        with self._lock:
            chunks = list(self._chunks)
        committed_end = ranges[-1][1] if ranges else 0
        started = time.perf_counter()
        for c in chunks:
            _wait(c.stt_future)
        wait_s = time.perf_counter() - started
        prefix_ok = committed_end <= audio.size and all(
            np.array_equal(audio[c.start:c.end], c.audio) for c in chunks
        )
        path, reason = final_path(
            enabled=True, resampled=resampled, failed_chunks=sum(c.failed for c in chunks),
            prefix_matches=prefix_ok, final_len=audio.size, committed_end=committed_end,
        )
        if path != "incremental":
            if reason != "no chunks":
                log.warning("incremental: using the whole recording instead (%s)", reason)
            return None
        tail = Chunk(len(chunks), committed_end, audio.size, audio[committed_end:], tail=True)
        started = time.perf_counter()
        _wait(self._stt.submit(self._whisper, tail))
        tail_s = time.perf_counter() - started
        if tail.failed:
            log.warning("incremental: using the whole recording instead (tail failed)")
            return None
        started = time.perf_counter()
        if tail.text:
            tail.llm_future = self._llm.submit(self._llm_job, tail)
        for c in chunks:
            _wait(c.llm_future)
            if c.text and c.llm is None:  # skipped earlier (LLM off, closed or paused): retry now
                c.llm_future = self._llm.submit(self._llm_job, c)
        for c in (*chunks, tail):
            _wait(c.llm_future)
        llm_s = time.perf_counter() - started
        parts = [*chunks, tail]
        text = join_texts((c.final for c in parts), self._keep_case) or None
        all_dropped = all(c.dropped or not c.text for c in parts) and any(c.dropped for c in parts)
        return Outcome(text, parts, len(chunks), all_dropped, wait_s, tail_s, llm_s)
