"""Incremental transcription while speaking: pure planning and bookkeeping.

While push-to-talk is held the audio is cut at natural pauses into *committed chunks*, each
transcribed (and optionally LLM-corrected) once in the background. On release only the
uncommitted tail is left to transcribe, so the release-to-paste wait stays roughly constant
however long the dictation was. Everything that decides *where* to cut, how chunk texts are
joined, what prompt carries the context across a seam and when to fall back to the
whole-recording pass lives here and is unit-tested; ``app.py`` only wires threads to it.

* ``plan_cut``: latest pause >= ``min_pause_s`` whose midpoint sits >= ``commit_lag_s`` behind
  the live edge and gives a chunk between ``min_chunk_s`` and ``max_chunk_s``. Trailing silence
  counts once it is long enough. When the settled audio already exceeds ``max_chunk_s`` with no
  such pause, the cut is forced at the longest shorter pause, or hard at ``max_chunk_s``.
* ``continuation_prompt``: vocabulary prompt + the tail of the previously committed text,
  within a character cap (Whisper keeps only the last ~223 prompt tokens and would otherwise
  drop the vocabulary first).
* ``join_texts``: chunk texts joined with clean seams.
* ``Ledger``: thread-safe commit state machine (advancing cuts, sealed on release, cancelled).
* ``final_path``: incremental result or the whole-recording fallback, with the reason.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from voice_typing.core.speaker import Span

MIN_CHUNK_S = 2.0  # shorter chunks lose too much context for Whisper
PROMPT_TAIL_CHARS = 200  # previous text carried into the next chunk's initial_prompt
PROMPT_MAX_CHARS = 600  # vocabulary prompt (<= ~400) + tail, well under Whisper's token cap


@dataclass(frozen=True)
class Cut:
    at: int  # absolute sample position (inside silence unless forced without a pause)
    forced: bool  # max chunk length reached without a pause >= min_pause_s


def _clip(spans: Sequence[Span], start: int, end: int) -> list[Span]:
    clipped = sorted(
        (Span(max(sp.start, start), min(sp.end, end)) for sp in spans if sp.end > start and sp.start < end),
        key=lambda sp: sp.start,
    )
    merged: list[Span] = []
    for sp in clipped:
        if merged and sp.start <= merged[-1].end:
            merged[-1] = Span(merged[-1].start, max(merged[-1].end, sp.end))
        else:
            merged.append(sp)
    return merged


def plan_cut(
    spans: Sequence[Span], *, start: int, end: int, sample_rate: int, min_pause_s: float,
    max_chunk_s: float, commit_lag_s: float, min_chunk_s: float = MIN_CHUNK_S,
) -> Cut | None:
    """Where to commit the next chunk of ``[start, end)``, or ``None`` to wait.

    ``spans`` are VAD speech spans in absolute samples (spans outside the range are ignored).
    """
    limit = end - round(commit_lag_s * sample_rate)
    if limit <= start:
        return None
    min_pause = round(min_pause_s * sample_rate)
    max_len = round(max_chunk_s * sample_rate)
    min_len = round(min_chunk_s * sample_rate)
    region = _clip(spans, start, end)
    gaps = [(a.end, b.start) for a, b in zip(region, region[1:]) if b.start > a.end]
    natural = [(g0 + g1) // 2 for g0, g1 in gaps if g1 - g0 >= min_pause]
    if region and end - region[-1].end >= min_pause:  # speech stopped: trailing silence
        natural.append(region[-1].end + min_pause // 2)
    valid = [c for c in natural if start + min_len <= c <= min(limit, start + max_len)]
    if valid:
        return Cut(max(valid), forced=False)
    if limit - start <= max_len:
        return None
    shorter = [
        (g1 - g0, (g0 + g1) // 2) for g0, g1 in gaps
        if start + min_len < (g0 + g1) // 2 <= start + max_len
    ]
    if shorter:
        return Cut(max(shorter)[1], forced=True)
    return Cut(start + max_len, forced=True)


_WS = re.compile(r"\s+")


def continuation_prompt(
    base: str | None, previous: str | None, *, max_tail_chars: int = PROMPT_TAIL_CHARS,
    max_total_chars: int = PROMPT_MAX_CHARS,
) -> str | None:
    """``base`` plus the last words of ``previous`` (cut at a word boundary), within the caps."""
    base = (base or "").strip()
    prev = _WS.sub(" ", previous or "").strip()
    budget = max_tail_chars
    if base:
        budget = min(budget, max_total_chars - len(base) - 1)
    tail = ""
    if prev and budget > 0:
        if len(prev) <= budget:
            tail = prev
        else:
            tail = prev[-budget:]
            if prev[-budget - 1] != " ":  # started mid-word: drop the partial word
                space = tail.find(" ")
                tail = tail[space + 1:] if space >= 0 else tail
            tail = tail.strip()
    return " ".join(p for p in (base, tail) if p) or None


_ELLIPSIS_END = re.compile(r"\s*(?:\.\.\.|…)$")
_ELLIPSIS_START = re.compile(r"^(?:\.\.\.|…)\s*")
_FIRST_WORD = re.compile(r"(\w+)(.*)", re.DOTALL)
_SEAM_PUNCT = ".,;:"


def _lower_first_word(text: str, keep: set[str]) -> str:
    m = _FIRST_WORD.match(text)
    if not m:
        return text
    word = m.group(1)
    capitalized = word[0].isupper() and (len(word) == 1 or word[1:].islower())
    if not capitalized or word.lower() in keep:
        return text  # acronyms (PR) and known terms (Claude) keep their case
    return word[0].lower() + word[1:] + m.group(2)


def join_texts(parts: Iterable[str | None], keep_case: Iterable[str] = ()) -> str:
    """Join chunk texts. At each seam: Whisper's "..." for cut speech is dropped, a duplicated
    leading punctuation mark is removed, and a sentence-case capital that continues a sentence
    (after a comma or a bare word) is lowercased unless it is a known term (``keep_case``)."""
    keep = {w.lower() for term in keep_case for w in term.split()}
    out = ""
    for part in parts:
        text = _WS.sub(" ", part or "").strip()
        if not text:
            continue
        if not out:
            out = text
            continue
        out = _ELLIPSIS_END.sub("", out)
        text = _ELLIPSIS_START.sub("", text)
        if text and text[0] in _SEAM_PUNCT:
            if out and out[-1] not in _SEAM_PUNCT + "!?":
                out += text[0]
            text = text[1:].lstrip()
        if not text:
            continue
        if out and (out[-1] == "," or out[-1].isalnum()):
            text = _lower_first_word(text, keep)
        out = f"{out} {text}" if out else text
    return out


class Ledger:
    """Commit state machine of one dictation; thread-safe.

    Cuts must advance. ``seal`` (release) and ``cancel`` (Esc, pause, disarm) stop commits, so
    a preview tick racing the release can never add a chunk after the final pass read them.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._ranges: list[tuple[int, int]] = []
        self.sealed = False
        self.cancelled = False

    @property
    def committed_end(self) -> int:
        with self._lock:
            return self._ranges[-1][1] if self._ranges else 0

    @property
    def count(self) -> int:
        with self._lock:
            return len(self._ranges)

    def commit(self, end: int) -> tuple[int, int, int] | None:
        """``(index, start, end)`` of the new chunk, or ``None`` when refused."""
        with self._lock:
            if self.sealed or self.cancelled:
                return None
            start = self._ranges[-1][1] if self._ranges else 0
            if end <= start:
                return None
            self._ranges.append((start, end))
            return len(self._ranges) - 1, start, end

    def seal(self) -> list[tuple[int, int]]:
        with self._lock:
            self.sealed = True
            return list(self._ranges)

    def cancel(self) -> None:
        with self._lock:
            self.cancelled = True


def final_path(
    *, enabled: bool, resampled: bool, failed_chunks: int, prefix_matches: bool, final_len: int,
    committed_end: int,
) -> tuple[str, str]:
    """``("incremental", "ok")`` or ``("whole", reason)``: correctness first, any doubt falls back."""
    if not enabled:
        return "whole", "disabled"
    if resampled:  # the resampled prefix shifts as the buffer grows: chunks would not line up
        return "whole", "resampled capture"
    if committed_end == 0:
        return "whole", "no chunks"
    if committed_end > final_len:
        return "whole", "audio mismatch"
    if failed_chunks:
        return "whole", "chunk failed"
    if not prefix_matches:
        return "whole", "audio mismatch"
    return "incremental", "ok"
