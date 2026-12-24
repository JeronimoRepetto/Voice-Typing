"""T16: IncrementalRun orchestration with fake Whisper/VAD/filter/LLM (real worker threads)."""

import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest

from voice_typing.core.correction import CorrectionResult
from voice_typing.core.speaker import Span
from voice_typing.dictation import ChunkParams, IncrementalRun

SR = 16000
PARAMS = ChunkParams(sample_rate=SR, min_pause_s=0.5, max_chunk_s=25.0, commit_lag_s=1.5)


def clip(*parts: tuple[float, float]) -> np.ndarray:
    """``(value, seconds)`` pieces; 0.0 is silence, any other value is one "word"."""
    return np.concatenate([np.full(round(sec * SR), v, dtype=np.float32) for v, sec in parts])


def runs(audio: np.ndarray) -> list[Span]:
    nz = np.concatenate([[0], (audio != 0).astype(np.int8), [0]])
    edges = np.flatnonzero(np.diff(nz))
    return [Span(int(a), int(b)) for a, b in zip(edges[::2], edges[1::2])]


class FakeWhisper:
    """Each speech run becomes the word named by its sample value."""

    WORDS = {1: "uno", 2: "dos", 3: "tres", 4: "cuatro", 5: "cinco"}

    def __init__(self) -> None:
        self.calls: list[tuple[float, str | None]] = []
        self.fail = False

    def __call__(self, audio: np.ndarray, fast: bool, prompt: str | None) -> str:
        self.calls.append((audio.size / SR, prompt))
        if self.fail:
            raise RuntimeError("boom")
        return " ".join(self.WORDS[round(float(audio[sp.start]))] for sp in runs(audio))


@pytest.fixture
def pools():
    stt = ThreadPoolExecutor(max_workers=1)
    llm = ThreadPoolExecutor(max_workers=1)
    yield stt, llm
    stt.shutdown(wait=True)
    llm.shutdown(wait=True)


def make(pools, whisper, *, filter_audio=None, correct=None):
    stt, llm = pools
    return IncrementalRun(
        params=PARAMS, stt=stt, llm=llm, transcribe=whisper, segment=runs,
        filter_audio=filter_audio or (lambda a, _label: a),
        correct=correct or (lambda _t, _l: None),
        clean=lambda raw: raw.strip() or None,
        base_prompt="Hola.",
    )


SPEECH = clip((1, 3.0), (0, 1.0), (2, 3.0), (0, 1.0), (3, 2.0), (0, 0.2))  # 10.2 s


def test_chunks_commit_at_pauses_and_the_tail_completes_the_text(pools) -> None:
    whisper = FakeWhisper()
    run = make(pools, whisper)
    assert run.advance(SPEECH[: round(4.5 * SR)]) == 0  # pause midpoint 3.5 s is < 1.5 s behind
    assert run.advance(SPEECH[: round(6.0 * SR)]) == 1  # now it is: chunk 0-3.5 s
    out = run.finish(SPEECH, resampled=False)
    assert out is not None
    assert out.committed == 1
    assert out.text == "uno dos tres"
    # The tail's prompt carries the committed chunk's text after the vocabulary prompt.
    assert whisper.calls[-1][1] == "Hola. uno"


def test_preview_base_reports_done_chunks(pools) -> None:
    run = make(pools, FakeWhisper())
    run.advance(SPEECH[: round(9.5 * SR)])
    run._chunks[-1].stt_future.result()  # wait for the worker
    start, text = run.preview_base()
    assert start == run._chunks[-1].end
    assert text == "uno dos"


def test_corrections_run_per_chunk_and_on_the_tail(pools) -> None:
    def correct(text, _label):
        return CorrectionResult(text.upper(), True, "ok")

    run = make(pools, FakeWhisper(), correct=correct)
    run.advance(SPEECH[: round(9.5 * SR)])
    out = run.finish(SPEECH, resampled=False)
    assert out.text == "UNO DOS TRES"


def test_cancel_makes_queued_chunk_jobs_no_ops(pools) -> None:
    gate = threading.Event()
    pools[0].submit(gate.wait)  # block the whisper worker
    whisper = FakeWhisper()
    run = make(pools, whisper)
    run.advance(SPEECH[: round(9.5 * SR)])
    run.cancel()
    gate.set()
    pools[0].submit(lambda: None).result()
    assert whisper.calls == []
    assert run.advance(SPEECH) == 0


def test_failed_chunk_falls_back_to_the_whole_recording(pools) -> None:
    whisper = FakeWhisper()
    whisper.fail = True
    run = make(pools, whisper)
    run.advance(SPEECH[: round(9.5 * SR)])
    assert run.finish(SPEECH, resampled=False) is None


def test_changed_audio_prefix_falls_back(pools) -> None:
    run = make(pools, FakeWhisper())
    run.advance(SPEECH[: round(9.5 * SR)])
    other = SPEECH.copy()
    other[10] = 5.0
    assert run.finish(other, resampled=False) is None


def test_no_chunks_means_whole_recording(pools) -> None:
    run = make(pools, FakeWhisper())
    assert run.finish(SPEECH[: SR], resampled=False) is None


def test_speaker_filter_dropping_everything_is_reported(pools) -> None:
    run = make(pools, FakeWhisper(), filter_audio=lambda _a, _l: None)
    run.advance(SPEECH[: round(9.5 * SR)])
    out = run.finish(SPEECH, resampled=False)
    assert out.text is None
    assert out.all_dropped


def test_speaker_filter_dropping_one_chunk_keeps_the_rest(pools) -> None:
    def only_not_two(audio, _label):
        return None if float(audio.max()) == 2.0 else audio

    run = make(pools, FakeWhisper(), filter_audio=only_not_two)
    run.advance(SPEECH[: round(5.5 * SR)])  # chunk "uno" (cut 3.5 s)
    run.advance(SPEECH[: round(9.5 * SR)])  # chunk "dos" (cut 7.5 s)
    out = run.finish(SPEECH, resampled=False)
    assert out.committed == 2
    assert out.text == "uno tres"
    assert not out.all_dropped
