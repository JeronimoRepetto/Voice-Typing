# voice-typing

Hold a key, speak, let go: your words are typed into whatever window has focus. voice-typing is
a local push-to-talk dictation tool for Windows, Linux and macOS. Speech-to-text runs on your
own machine with [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (NVIDIA GPU or
CPU) or [mlx-whisper](https://github.com/ml-explore/mlx-examples/tree/main/whisper) (Apple
Silicon GPU), so your voice never leaves your computer.

> **Platform status:** voice-typing has been tested extensively on Windows. Linux and macOS
> support is newer and has had lighter testing — reports welcome.

<!-- Screenshot / GIF placeholder: a short clip of the overlay while dictating goes here. -->

## Features

- **Push-to-talk anywhere:** hold **Right Ctrl** (macOS: **Right ⌘ Command**) or a mouse side
  button, speak, release. The text is pasted into the focused app and Enter is pressed.
- **Live preview** in a small overlay while you speak; long dictations are transcribed in
  chunks, so the text is ready almost as soon as you let go.
- **Any language** Whisper knows, auto-detected or fixed, with your own vocabulary and
  replacements.
- **Only my voice (optional):** enroll your voice once and other people's speech is ignored.
- **LLM correction (optional):** a local model in [LM Studio](https://lmstudio.ai/) fixes
  punctuation and dictated symbols ("at", "dot com").
- **Tray / menu-bar icon and Settings window:** arm/disarm, rebind keys by pressing them.
- **Your clipboard is kept:** it is restored after every paste.
- **Plays nice with other GPU tools:** frees VRAM when idle and pauses for local tools that
  announce they need the GPU.

## Quick start

### Windows 10 / 11

In PowerShell:

```powershell
irm https://raw.githubusercontent.com/JeronimoRepetto/Voice-Typing/main/install.ps1 | iex
```

It installs [uv](https://docs.astral.sh/uv/) if needed, puts voice-typing in
`%LOCALAPPDATA%\Programs\voice-typing`, adds a Start Menu shortcut, asks whether to start at
login, and runs a self-test. No admin rights needed. To pass options, use:

```powershell
& ([scriptblock]::Create((irm https://raw.githubusercontent.com/JeronimoRepetto/Voice-Typing/main/install.ps1))) -Autostart
```

Options: `-Dir <folder>`, `-Autostart`, `-NoShortcut`, `-Yes` (no questions), `-DryRun`.

### Linux and macOS

```sh
curl -fsSL https://raw.githubusercontent.com/JeronimoRepetto/Voice-Typing/main/install.sh | sh
```

On Linux it lists the system packages your distribution needs (apt, dnf or pacman) and offers
to install them with `sudo`, and offers to add you to the `input` group (needed for global
hotkeys; log out and back in afterwards). On macOS it checks for Apple Silicon and macOS 14+,
offers the Apple GPU engine, and explains the permissions to grant. It installs into
`~/.local/share/voice-typing/app`, creates the `~/.local/bin/voice-typing` command (plus an app
menu entry on Linux) and runs a self-test. Options go after `sh -s --`:

```sh
curl -fsSL https://raw.githubusercontent.com/JeronimoRepetto/Voice-Typing/main/install.sh | sh -s -- --autostart
```

Options: `--dir <folder>`, `--autostart`, `--yes` (no questions; never runs `sudo`), `--dry-run`.

### Manual install (any OS)

```sh
git clone https://github.com/JeronimoRepetto/Voice-Typing.git voice-typing
cd voice-typing
uv sync                 # macOS: uv sync --extra mlx
uv run voice-typing --selftest
uv run voice-typing
```

On Windows you can also double-click `start.bat`. Running `install.ps1` / `install.sh` from a
clone uses that clone instead of downloading a new copy.

### Uninstall

- Windows: `powershell -ExecutionPolicy Bypass -File "%LOCALAPPDATA%\Programs\voice-typing\uninstall.ps1"`
- Linux / macOS: `sh ~/.local/share/voice-typing/app/uninstall.sh`

They remove the app, its shortcuts and autostart entry, and ask before deleting your settings
and voiceprint (`-PurgeUserData` / `--purge` to delete them without asking).

## Requirements

| | Windows | Linux | macOS |
|---|---|---|---|
| System | Windows 10 or 11, 64-bit | X11 or Wayland desktop (x86_64 or aarch64) | macOS 14 Sonoma or newer, Apple Silicon (M1+); Intel Macs are not supported |
| Extra packages | none | PortAudio, plus `xdotool xclip` (X11) or `wl-clipboard wtype` / `ydotool` (Wayland); the installer lists them | none |
| GPU (optional) | NVIDIA with a current driver (CUDA runtime is installed automatically, ~1 GB) | NVIDIA with a current driver | Apple GPU via the `mlx` engine (~1 GB extra download incl. PyTorch) |
| Without a GPU | CPU with the `small` model | CPU with the `small` model | CPU with the `small` model |

Disk and memory:

| Item | Download | Notes |
|---|---|---|
| App + Python environment | a few hundred MB (+ ~1 GB CUDA wheels with an NVIDIA GPU) | uv downloads Python 3.13 itself |
| `large-v3-turbo` speech model (GPU default) | ~1.6 GB | ~1.6 GB of VRAM while loaded; freed after 15 idle minutes |
| `small` model (CPU fallback) | ~0.5 GB | runs in system RAM; slower than a GPU but usable |
| Speaker model (Only my voice) | ~27 MB | CPU |
| LM Studio model (optional correction) | ~3.3 GB | ~3.5 GB of VRAM while loaded |

Models are downloaded on first use into the Hugging Face cache (`~/.cache/huggingface`).

## First use

1. **Start it** from the Start Menu / app menu, or run `voice-typing`. The tray (menu-bar)
   icon turns from amber (loading) to green (armed, ready).
2. **Arm / disarm** with `Ctrl+Alt+Shift+1` (macOS: `Ctrl+Option+Shift+1`). Grey = disarmed.
3. **Dictate:** focus any text field, hold **Right Ctrl** (macOS: **Right ⌘**), speak,
   release. `Esc` while holding cancels.
4. **Settings…** (tray / menu-bar icon) changes the push-to-talk key, mouse button and hotkeys
   by pressing them, and the enrollment language.
5. **Only my voice:** tray → **Enroll my voice…**, read three short texts, then toggle it with
   `Ctrl+Alt+Shift+2`.
6. **LLM correction (optional):** install [LM Studio](https://lmstudio.ai/), download the
   model once (`lms get qwen/qwen3-4b-2507@q6_k`), then tick **Correct with local LLM** in the
   tray menu. voice-typing loads the model when needed and unloads it when idle.

Linux and macOS have a few differences (hotkeys observed instead of swallowed on Linux,
permissions on macOS); see the [user guide](docs/guide.md#linux).

## Configuration

Your settings live in a per-user `config.toml`, created from a fully commented example on the
first start:

| Windows | Linux | macOS |
|---|---|---|
| `%APPDATA%\voice-typing\config.toml` | `~/.config/voice-typing/config.toml` | `~/Library/Application Support/voice-typing/config.toml` |

Every key (model, language, vocabulary, replacements, preview, LLM, speaker filter, GPU
sharing) is described in the [user guide](docs/guide.md#configuration).

## Privacy

- Speech recognition, speaker verification and the optional LLM correction all run on your
  machine. Audio and text are never sent anywhere.
- The only network traffic is downloading models (Hugging Face) and, if you use it, LM Studio
  talking to its own local server on `127.0.0.1`.
- Transcripts are written to the local log by default so you can see where a wrong word came
  from; set `log_transcripts = false` to log only lengths and timings.

## Troubleshooting

Start with `voice-typing --selftest` (from a clone: `uv run voice-typing --selftest`); it loads
everything, reports, and exits. Exit code 2 means another instance is already running. Logs:

| Windows | Linux | macOS |
|---|---|---|
| `%LOCALAPPDATA%\voice-typing\Logs\voice-typing.log` | `~/.local/state/voice-typing/log/voice-typing.log` | `~/Library/Logs/voice-typing/voice-typing.log` |

- **Windows:** text does not appear in an app run as administrator → run voice-typing elevated
  too. "running on CPU fallback" in the log → update the NVIDIA driver.
- **Linux:** "needs the PortAudio library" → install the packages the installer listed. Hotkeys
  do nothing → join the `input` group and log out/in. Wayland on GNOME/KDE → install `ydotool`
  and start `ydotoold`. No tray icon → use `voice-typing --settings` and `voice-typing --quit`.
  The log's `linux: session=... hotkeys=... typing=...` line shows what was picked.
- **macOS:** the app stops asking for Accessibility → grant it to the app that started
  voice-typing (your terminal, or python for the login item) in System Settings → Privacy &
  Security, then start it again.

More in the [user guide](docs/guide.md#troubleshooting). When reporting a bug, include your OS,
desktop session (X11/Wayland), GPU and the relevant log lines.

## Contributing

Bug reports and pull requests are welcome; Linux and macOS reports are especially useful.

```sh
git clone https://github.com/JeronimoRepetto/Voice-Typing.git && cd Voice-Typing
uv sync
uv run pytest
```

The test suite is pure logic and runs on every OS (platform-specific tests are skipped
elsewhere). See [docs/development.md](docs/development.md) for the architecture and the
platform adapters, and [CHANGELOG.md](CHANGELOG.md) for releases.

## License

MIT, see [LICENSE](LICENSE). Third-party models and libraries keep their own licenses; see
[NOTICE](NOTICE) (including the CC BY 4.0 attribution for the WeSpeaker speaker model).
