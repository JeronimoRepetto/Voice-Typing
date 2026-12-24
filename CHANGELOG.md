# Changelog

All notable changes to voice-typing are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-12-24

First public release.

### Added

- Push-to-talk dictation into the focused window (paste + Enter) with a live preview overlay
  and incremental transcription; clipboard saved and restored.
- Speech engines: faster-whisper on NVIDIA GPUs (CUDA runtime from pip wheels) with a CPU
  fallback model, and mlx-whisper on Apple Silicon (optional `mlx` extra).
- Windows adapters (low-level hooks, SendInput, clipboard, named mutex) — tested extensively.
- Linux adapters: evdev / X11 RECORD hotkeys, xdotool / wtype / ydotool typing, xclip /
  wl-clipboard, AppIndicator or X11 tray, `--settings` / `--quit` control socket.
- macOS adapters (Apple Silicon, macOS 14+): Quartz event taps, Cmd+V via CGEventPost,
  NSPasteboard, menu-bar icon, Accessibility permission flow.
- Settings window to rebind the push-to-talk key, mouse side button and hotkeys by pressing
  them; changes apply live and are saved without losing comments.
- "Only my voice" speaker verification (WeSpeaker) with guided enrollment in English or Spanish.
- Optional local LLM correction through LM Studio (loaded on demand, unloaded when idle).
- GPU sharing: Whisper unloads when idle and pauses while another local tool holds the GPU lock.
- Per-user config, state and logs (platformdirs); the example config ships inside the package
  and is copied on first run; one-time migration from older layouts.
- Installers: `install.ps1` / `uninstall.ps1` (Windows) and `install.sh` / `uninstall.sh`
  (Linux, macOS), usable as one-liners; CI on Windows, Linux and macOS.

### Notes

- Linux and macOS support is newer and has had lighter testing than Windows.
- Intel Macs are not supported by the current dependency set.

[0.1.0]: https://github.com/JeronimoRepetto/Voice-Typing/releases/tag/v0.1.0
