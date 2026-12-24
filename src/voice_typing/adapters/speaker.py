"""Speaker embeddings on CPU (onnxruntime) + Silero VAD segments (shipped with faster-whisper).

Model: WeSpeaker ResNet34-LM trained on VoxCeleb2 (CC BY 4.0), 26.5 MB ONNX, 256-dim output,
downloaded once into the Hugging Face cache at a pinned revision. Feature pipeline exactly as
WeSpeaker's ``wespeaker/bin/infer_onnx.py``: 16 kHz mono scaled to int16 range, Kaldi fbank
(80 mel bins, 25 ms frames, 10 ms shift, dither 0, hamming window, no energy), then CMN
(per-utterance mean subtraction, no variance normalisation). Input ``feats`` [1, T, 80],
output ``embs`` [1, 256].
"""

from __future__ import annotations

import threading

import numpy as np

from voice_typing.core.speaker import Span

MODEL_REPO = "Wespeaker/wespeaker-voxceleb-resnet34-LM"
MODEL_FILE = "voxceleb_resnet34_LM.onnx"
MODEL_REVISION = "f0c48c298fd835726c27956a5d617bad7115627e"
MODEL_ID = f"{MODEL_REPO}/{MODEL_FILE}@{MODEL_REVISION[:7]}"
SAMPLE_RATE = 16000


def speech_spans(audio: np.ndarray) -> list[Span]:
    """Speech regions found by faster-whisper's Silero VAD (CPU onnxruntime)."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    opts = VadOptions(min_silence_duration_ms=300, speech_pad_ms=100, min_speech_duration_ms=150)
    return [Span(t["start"], t["end"]) for t in get_speech_timestamps(audio, opts, SAMPLE_RATE)]


class SpeakerEmbedder:
    """Lazily creates one CPU onnxruntime session; thread-safe (one inference at a time)."""

    def __init__(self) -> None:
        self._session = None
        self._lock = threading.Lock()

    def _ensure(self):
        if self._session is None:
            import onnxruntime as ort
            from huggingface_hub import hf_hub_download

            path = hf_hub_download(MODEL_REPO, MODEL_FILE, revision=MODEL_REVISION)
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 2  # small and short-lived; leave cores to everything else
            opts.inter_op_num_threads = 1
            self._session = ort.InferenceSession(path, opts, providers=["CPUExecutionProvider"])
        return self._session

    def embed(self, audio: np.ndarray) -> np.ndarray:
        """256-dim embedding of float32 mono 16 kHz ``audio``."""
        feats = _fbank(audio)
        with self._lock:
            session = self._ensure()
            (embs,) = session.run(["embs"], {"feats": feats[None, :, :]})
        return embs[0]


def _fbank(audio: np.ndarray) -> np.ndarray:
    import kaldi_native_fbank as knf

    opts = knf.FbankOptions()
    opts.frame_opts.samp_freq = SAMPLE_RATE
    opts.frame_opts.frame_length_ms = 25
    opts.frame_opts.frame_shift_ms = 10
    opts.frame_opts.dither = 0.0
    opts.frame_opts.window_type = "hamming"
    opts.mel_opts.num_bins = 80
    opts.use_energy = False
    fb = knf.OnlineFbank(opts)
    fb.accept_waveform(SAMPLE_RATE, (audio.astype(np.float32) * 32768.0).tolist())
    fb.input_finished()
    feats = np.stack([fb.get_frame(i) for i in range(fb.num_frames_ready)]).astype(np.float32)
    return feats - feats.mean(axis=0, keepdims=True)  # CMN
