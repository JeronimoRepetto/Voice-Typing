# Development

```powershell
uv run pytest          # pure logic: config, paths and migration, prompt, filters, paste sequencing,
                       # hotkey state machine, LLM correction, GPU lock validity, whisper lifecycle,
                       # speaker-filter decisions
```

The whole suite runs on any OS; tests of Windows-only behavior are skipped elsewhere.

## Architecture / platform adapters

- `src/voice_typing/core/` is pure, OS-independent logic (unit-tested). Keys are names
  (`right_ctrl`, `esc`, `f13`, `a`), never OS key codes.
- `adapters/` wraps cross-platform libraries: audio, whisper, speaker embeddings, LLM client,
  GPU lock watcher, the pystray tray icon, the Tk overlay and the Tk Settings window (which
  shares the overlay's Tk root and thread).
- `platform/` holds everything OS-specific. `platform/ports.py` defines the ports (global
  keyboard and mouse hooks with binding capture (`set_capture`), clipboard, key injection, single-instance lock, process liveness,
  GPU runtime preparation, GPU lock path, tray, overlay); `platform.get()` picks the adapters
  for `sys.platform`.
  - `platform/windows/`: the Win32 adapters (low-level hooks, SendInput, clipboard, named
    mutexes, `OpenProcess`, CUDA DLL search path, overlay window styles, VK keymap). Only this
    folder may use `ctypes.WinDLL`.
  - `platform/linux/`: evdev reader (pure Python ioctl) and X11 RECORD hooks sharing one
    event router, the injection guard, the tool decision tables (`inject_plan.py`) and their
    subprocess adapters, flock single instance, signal-0 liveness, NVIDIA library preloading,
    tray degradation and overlay hints. Linux-only imports (`fcntl`, python-xlib) happen
    inside functions, so the pure parts are tested on every OS.
  - `platform/darwin/`: Quartz event taps (with suppression and an Accessibility watchdog),
    NSPasteboard + CGEventPost injection, the NSStatusItem menu driven from the Tk loop, the
    accessory-app overlay, the permission check and the kVK keymap; single instance, liveness
    and the control socket are shared with Linux. PyObjC is imported inside functions.
- `adapters/stt.py` picks the speech engine (`adapters/whisper.py` faster-whisper,
  `adapters/mlx_whisper.py` mlx-whisper; selection rules in `core/stt_engine.py`).
- `adapters/control_socket.py`: the local Unix socket behind `--settings` / `--quit` (Linux, macOS).
- `app.py` wires the ports to the core.


## Setup

```sh
git clone https://github.com/JeronimoRepetto/Voice-Typing.git && cd Voice-Typing
uv sync            # add --extra mlx on Apple Silicon
uv run pytest
uv run voice-typing --selftest
```

Use `--config <file>` and `--data-dir <folder>` (or `VOICE_TYPING_CONFIG` /
`VOICE_TYPING_DATA_DIR`) to run a development copy without touching your real settings.

## Installers and CI

- `install.ps1` / `uninstall.ps1` (Windows PowerShell 5.1+, ASCII-only so they parse without
  a BOM) and `install.sh` / `uninstall.sh` (POSIX sh). All support a dry run (`-DryRun`,
  `--dry-run`) that prints every step and changes nothing. Run from a clone with `-Dir` /
  `--dir`, they clone that local checkout into the folder, which is how they are tested
  without touching the network. Lint the shell scripts with `shellcheck -s sh install.sh
  uninstall.sh`.
- The installers skip the NVIDIA wheels (`nvidia-cublas-cu12`, `nvidia-cudnn-cu12`,
  `nvidia-cuda-nvrtc-cu12`) when no NVIDIA driver is found, and never install dev deps.
- The example config ships inside the package (`src/voice_typing/data/config.example.toml`);
  a test keeps it equal to the code defaults.
- CI (`.github/workflows/ci.yml`) runs `uv lock --check` and `uv run pytest` on Windows,
  Ubuntu and macOS 14 (Apple Silicon) without the NVIDIA wheels and without model downloads.
