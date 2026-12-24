"""Speech-to-text engine factory (``engine`` in the config; see ``core.stt_engine``)."""

from __future__ import annotations

import importlib.util
import logging
import platform as host
import sys

from voice_typing.core.config import Config
from voice_typing.core.stt_engine import Transcriber, choose_engine

log = logging.getLogger(__name__)


def _mlx_installed() -> bool:
    return importlib.util.find_spec("mlx_whisper") is not None


def make_transcriber(
    cfg: Config,
    *,
    sys_platform: str = sys.platform,
    machine: str | None = None,
    mlx_installed: bool | None = None,
) -> Transcriber:
    machine = host.machine() if machine is None else machine
    installed = _mlx_installed() if mlx_installed is None else mlx_installed
    choice = choose_engine(cfg.engine, cfg.model, sys_platform, machine, mlx_installed=installed)
    if choice.note:
        log.warning("%s", choice.note)
    if choice.engine == "mlx":
        from voice_typing.adapters.mlx_whisper import MlxTranscriber

        log.info("speech engine: mlx-whisper (%s)", choice.mlx_repo)
        return MlxTranscriber(cfg, choice.mlx_repo)
    from voice_typing.adapters.whisper import Transcriber as FasterWhisper

    log.info("speech engine: faster-whisper%s", "" if choice.cuda_possible else " (CPU)")
    return FasterWhisper(cfg, cuda_possible=choice.cuda_possible)
