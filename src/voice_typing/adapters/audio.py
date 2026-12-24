"""Microphone capture with sounddevice: float32 mono at the target sample rate."""

from __future__ import annotations

import logging
import threading

import numpy as np
import sounddevice as sd

log = logging.getLogger(__name__)


class Recorder:
    def __init__(self, sample_rate: int = 16000) -> None:
        self._target_rate = sample_rate
        self._rate = sample_rate
        self._chunks: list[np.ndarray] = []
        self._lock = threading.Lock()
        self._stream: sd.InputStream | None = None

    @property
    def recording(self) -> bool:
        return self._stream is not None

    @property
    def resampling(self) -> bool:
        """Capturing at the device rate: every snapshot is resampled as a whole, so earlier
        samples shift as the buffer grows (incremental chunks would not line up)."""
        return self._rate != self._target_rate

    def start(self) -> None:
        if self._stream is not None:
            return
        with self._lock:
            self._chunks = []
        try:
            stream = self._open(self._target_rate)
        except sd.PortAudioError:
            # Some drivers reject 16 kHz; record natively and resample on read.
            native = int(sd.query_devices(kind="input")["default_samplerate"])
            log.info("16 kHz capture unsupported, recording at %d Hz", native)
            stream = self._open(native)
        stream.start()
        self._stream = stream

    def _open(self, rate: int) -> sd.InputStream:
        self._rate = rate
        return sd.InputStream(
            samplerate=rate, channels=1, dtype="float32", callback=self._on_audio
        )

    def _on_audio(self, indata, frames, time_info, status) -> None:  # PortAudio thread
        if status:
            log.debug("audio status: %s", status)
        with self._lock:
            self._chunks.append(indata[:, 0].copy())

    def snapshot(self) -> np.ndarray:
        """Audio captured so far (copy), at the target rate."""
        with self._lock:
            data = np.concatenate(self._chunks) if self._chunks else np.zeros(0, np.float32)
        return self._resample(data)

    def stop(self) -> np.ndarray:
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except sd.PortAudioError:
                log.exception("error closing input stream")
        return self.snapshot()

    def _resample(self, data: np.ndarray) -> np.ndarray:
        if self._rate == self._target_rate or data.size == 0:
            return data
        n_out = int(data.size * self._target_rate / self._rate)
        x_old = np.linspace(0.0, 1.0, data.size, endpoint=False)
        x_new = np.linspace(0.0, 1.0, n_out, endpoint=False)
        return np.interp(x_new, x_old, data).astype(np.float32)
