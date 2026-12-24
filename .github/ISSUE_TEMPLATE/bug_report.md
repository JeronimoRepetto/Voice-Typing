---
name: Bug report
about: Something does not work as described
title: ""
labels: bug
---

**What happened**
<!-- What you did, what you expected, what happened instead. -->

**System**
- OS and version: <!-- e.g. Windows 11 23H2, Ubuntu 24.04, macOS 14.5 -->
- Linux desktop session: <!-- X11 or Wayland, and the desktop (GNOME, KDE, Sway, ...); `echo $XDG_SESSION_TYPE` -->
- GPU: <!-- e.g. NVIDIA RTX 3060 (driver 560), Apple M2, none -->
- voice-typing version / commit: <!-- `git -C <install dir> log --oneline -1` -->
- How you installed: <!-- install.ps1 / install.sh / manual clone -->

**Self-test output**
<!-- Output of `voice-typing --selftest` (from a clone: `uv run voice-typing --selftest`). -->

```
paste here
```

**Log excerpt**
<!--
The log is at:
- Windows: %LOCALAPPDATA%\voice-typing\Logs\voice-typing.log
- Linux:   ~/.local/state/voice-typing/log/voice-typing.log
- macOS:   ~/Library/Logs/voice-typing/voice-typing.log
The first lines show the config file and the backends picked (Linux: the `linux: session=...` line).
Transcripts are logged by default: remove any text you do not want to share.
-->

```
paste here
```
