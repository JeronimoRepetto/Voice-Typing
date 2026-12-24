@echo off
rem Launch voice-typing without a console window.
rem `uv sync` keeps dependencies current; the app itself runs under the venv's
rem pythonw.exe so no console stays open (uv.exe is a console program).
rem Without an NVIDIA driver (no nvidia-smi) the ~1 GB CUDA wheels are skipped, as install.ps1 does.
cd /d "%~dp0"
set "VT_SYNC_ARGS="
where nvidia-smi >nul 2>nul || set "VT_SYNC_ARGS=--no-install-package nvidia-cublas-cu12 --no-install-package nvidia-cudnn-cu12 --no-install-package nvidia-cuda-nvrtc-cu12"
uv sync --quiet %VT_SYNC_ARGS% || (echo uv sync failed & pause & exit /b 1)
start "" ".venv\Scripts\pythonw.exe" -m voice_typing %*
