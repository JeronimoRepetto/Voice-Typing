<#
.SYNOPSIS
    Install voice-typing on Windows (per user, no admin rights needed).

.DESCRIPTION
    1. Installs uv (https://docs.astral.sh/uv/) for the current user if it is missing.
    2. Gets the code: uses the checkout this script runs from, otherwise clones the public
       repository (or downloads its zip when git is missing) into -Dir.
    3. Runs `uv sync` (the NVIDIA CUDA wheels, ~1 GB, only when an NVIDIA GPU is detected).
    4. Creates a Start Menu shortcut (no console window) and, if asked, a Startup shortcut.
    5. Runs `voice-typing --selftest` and prints the next steps.

    One-line install (PowerShell):
        irm https://raw.githubusercontent.com/JeronimoRepetto/Voice-Typing/main/install.ps1 | iex
    With flags:
        & ([scriptblock]::Create((irm https://raw.githubusercontent.com/JeronimoRepetto/Voice-Typing/main/install.ps1))) -Autostart -Yes
    Piped installs also read VOICE_TYPING_DIR, VOICE_TYPING_AUTOSTART=1, VOICE_TYPING_YES=1,
    VOICE_TYPING_NO_SHORTCUT=1 and VOICE_TYPING_DRY_RUN=1 from the environment.

.PARAMETER Dir
    Install folder (default: the checkout this script is in, else
    %LOCALAPPDATA%\Programs\voice-typing). From a checkout, -Dir clones that checkout there.
.PARAMETER Autostart
    Start voice-typing at login (Startup folder shortcut) without asking.
.PARAMETER NoShortcut
    Do not create the Start Menu shortcut.
.PARAMETER Yes
    Do not ask questions; use the safe defaults (no autostart unless -Autostart).
.PARAMETER DryRun
    Print what would be done and change nothing.
#>
param(
    [string]$Dir = "",
    [switch]$Autostart,
    [switch]$NoShortcut,
    [switch]$Yes,
    [switch]$DryRun
)

# This file stays ASCII-only so Windows PowerShell 5.1 reads it correctly without a BOM.
$ErrorActionPreference = "Stop"
$RepoUrl = "https://github.com/JeronimoRepetto/Voice-Typing"
$ZipUrl = "$RepoUrl/archive/refs/heads/main.zip"
$UvInstaller = "https://astral.sh/uv/install.ps1"
$CudaPackages = @("nvidia-cublas-cu12", "nvidia-cudnn-cu12", "nvidia-cuda-nvrtc-cu12")
$ShortcutName = "voice-typing.lnk"

function Test-EnvFlag([string]$Name) {
    $value = [Environment]::GetEnvironmentVariable($Name)
    return ($value -and @("1", "true", "yes") -contains $value.ToLowerInvariant())
}

function Write-Step([string]$Text) { Write-Host "==> $Text" -ForegroundColor Cyan }
function Write-Note([string]$Text) { Write-Host "    $Text" }
function Write-Warn([string]$Text) { Write-Host "warning: $Text" -ForegroundColor Yellow }

function Invoke-Action([string]$Description, [scriptblock]$Action) {
    if ($script:DryRunMode) {
        Write-Host "    [dry-run] $Description" -ForegroundColor DarkGray
        return
    }
    Write-Note $Description
    & $Action
}

function Confirm-Choice([string]$Question, [bool]$Default) {
    if ($script:AssumeYes) { return $Default }
    $hint = "[y/N]"
    if ($Default) { $hint = "[Y/n]" }
    try {
        $answer = Read-Host "$Question $hint"
    } catch {
        return $Default  # no console to ask (non-interactive host)
    }
    if (-not $answer) { return $Default }
    return $answer.Trim().ToLowerInvariant().StartsWith("y")
}

function Test-VoiceTypingCheckout([string]$Path) {
    if (-not $Path) { return $false }
    $pyproject = Join-Path $Path "pyproject.toml"
    if (-not (Test-Path -LiteralPath $pyproject)) { return $false }
    return [bool](Select-String -LiteralPath $pyproject -Pattern '^name = "voice-typing"' -Quiet)
}

function Find-Uv {
    $cmd = Get-Command uv -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    foreach ($candidate in @(
            (Join-Path $env:USERPROFILE ".local\bin\uv.exe"),
            (Join-Path $env:USERPROFILE ".cargo\bin\uv.exe"))) {
        if (Test-Path -LiteralPath $candidate) { return $candidate }
    }
    return $null
}

function Test-NvidiaGpu {
    # Passive detection only: ask the driver tool or WMI, never run GPU work.
    $smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
    if ($smi) {
        try {
            $out = & $smi.Source -L 2>$null
            if ($LASTEXITCODE -eq 0 -and ($out -match "GPU")) { return $true }
        } catch { }
    }
    try {
        $gpus = Get-CimInstance -ClassName Win32_VideoController -ErrorAction Stop
        return [bool]($gpus | Where-Object { $_.Name -match "NVIDIA" })
    } catch {
        return $false
    }
}

function New-Shortcut([string]$Path, [string]$Target, [string]$Arguments, [string]$WorkDir) {
    $shell = New-Object -ComObject WScript.Shell
    $link = $shell.CreateShortcut($Path)
    $link.TargetPath = $Target
    $link.Arguments = $Arguments
    $link.WorkingDirectory = $WorkDir
    $link.Description = "voice-typing: local push-to-talk dictation"
    $link.Save()
}

function Get-Code([string]$Target, [string]$LocalCheckout) {
    $git = Get-Command git -ErrorAction SilentlyContinue
    if (Test-Path -LiteralPath (Join-Path $Target ".git")) {
        if ($git) {
            Invoke-Action "update the existing clone: git -C `"$Target`" pull --ff-only" {
                & $git.Source -C $Target pull --ff-only
                if ($LASTEXITCODE -ne 0) { throw "git pull failed in $Target" }
            }
        } else {
            Write-Warn "git is missing; keeping the existing code in $Target as it is"
        }
        return
    }
    if ((Test-Path -LiteralPath $Target) -and (Get-ChildItem -LiteralPath $Target -Force | Select-Object -First 1)) {
        if (-not (Test-VoiceTypingCheckout $Target)) {
            throw "$Target exists and is not a voice-typing folder; choose another -Dir"
        }
    }
    $source = $RepoUrl
    if ($LocalCheckout) { $source = $LocalCheckout }
    if ($git) {
        Invoke-Action "clone $source into $Target" {
            & $git.Source clone --quiet $source $Target
            if ($LASTEXITCODE -ne 0) { throw "git clone failed" }
            if ($LocalCheckout) { & $git.Source -C $Target remote set-url origin "$RepoUrl.git" }
        }
        return
    }
    if ($LocalCheckout) { throw "git is needed to copy a local checkout into $Target" }
    Invoke-Action "download $ZipUrl and unpack it into $Target" {
        $tmp = Join-Path ([IO.Path]::GetTempPath()) ("voice-typing-" + [Guid]::NewGuid().ToString("N"))
        New-Item -ItemType Directory -Path $tmp | Out-Null
        try {
            $zip = Join-Path $tmp "main.zip"
            [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
            Invoke-WebRequest -Uri $ZipUrl -OutFile $zip -UseBasicParsing
            Expand-Archive -LiteralPath $zip -DestinationPath $tmp
            $unpacked = Get-ChildItem -LiteralPath $tmp -Directory | Select-Object -First 1
            New-Item -ItemType Directory -Path $Target -Force | Out-Null
            Copy-Item -Path (Join-Path $unpacked.FullName "*") -Destination $Target -Recurse -Force
        } finally {
            Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}

function Install-VoiceTyping {
    $script:DryRunMode = $DryRun -or (Test-EnvFlag "VOICE_TYPING_DRY_RUN")
    $script:AssumeYes = $Yes -or (Test-EnvFlag "VOICE_TYPING_YES")
    $wantAutostart = $Autostart -or (Test-EnvFlag "VOICE_TYPING_AUTOSTART")
    $skipShortcut = $NoShortcut -or (Test-EnvFlag "VOICE_TYPING_NO_SHORTCUT")
    $targetDir = $Dir
    if (-not $targetDir) { $targetDir = [Environment]::GetEnvironmentVariable("VOICE_TYPING_DIR") }

    Write-Host "voice-typing installer" -ForegroundColor Green
    if ($script:DryRunMode) { Write-Note "dry run: nothing will be changed" }

    # Piped through `iex` there is no script path, so no local checkout.
    $checkout = $null
    if ($PSScriptRoot -and (Test-VoiceTypingCheckout $PSScriptRoot)) { $checkout = $PSScriptRoot }

    Write-Step "uv"
    $uv = Find-Uv
    if ($uv) {
        Write-Note "found $uv"
    } else {
        Invoke-Action "install uv for this user from $UvInstaller" {
            powershell -NoProfile -ExecutionPolicy ByPass -Command "irm $UvInstaller | iex"
            if ($LASTEXITCODE -ne 0) { throw "the uv installer failed" }
        }
        $uv = Find-Uv
        if (-not $uv) {
            if (-not $script:DryRunMode) { throw "uv was installed but cannot be found; open a new terminal and run this again" }
            $uv = "uv"
        }
    }
    $uvDir = Split-Path -Parent $uv
    if ($uvDir -and ($env:PATH -split ";") -notcontains $uvDir) { $env:PATH = "$uvDir;$env:PATH" }

    Write-Step "code"
    $localSource = $null
    if ($checkout -and (-not $targetDir -or ((Resolve-Path -LiteralPath $checkout).Path -eq [IO.Path]::GetFullPath($targetDir)))) {
        $targetDir = $checkout
        Write-Note "using this checkout: $targetDir"
    } else {
        if (-not $targetDir) { $targetDir = Join-Path $env:LOCALAPPDATA "Programs\voice-typing" }
        $targetDir = [IO.Path]::GetFullPath($targetDir)
        if ($checkout) { $localSource = $checkout }
        Get-Code $targetDir $localSource
    }

    Write-Step "dependencies"
    $syncArgs = @("sync", "--no-dev", "--project", $targetDir)
    if (Test-NvidiaGpu) {
        Write-Note "NVIDIA GPU detected: installing the CUDA runtime wheels (~1 GB)"
    } else {
        Write-Note "no NVIDIA GPU detected: skipping the CUDA wheels (speech runs on the CPU)"
        foreach ($pkg in $CudaPackages) { $syncArgs += @("--no-install-package", $pkg) }
    }
    Invoke-Action ("uv " + ($syncArgs -join " ")) {
        & $uv @syncArgs
        if ($LASTEXITCODE -ne 0) { throw "uv sync failed" }
    }

    $pythonw = Join-Path $targetDir ".venv\Scripts\pythonw.exe"
    $python = Join-Path $targetDir ".venv\Scripts\python.exe"

    Write-Step "shortcuts"
    if ($skipShortcut) {
        Write-Note "Start Menu shortcut skipped (-NoShortcut)"
    } else {
        $menuLink = Join-Path ([Environment]::GetFolderPath("Programs")) $ShortcutName
        Invoke-Action "create the Start Menu shortcut $menuLink" {
            New-Shortcut $menuLink $pythonw "-m voice_typing" $targetDir
        }
    }
    if (-not $wantAutostart) {
        $wantAutostart = Confirm-Choice "Start voice-typing automatically when you log in?" $false
    }
    if ($wantAutostart) {
        $startupLink = Join-Path ([Environment]::GetFolderPath("Startup")) $ShortcutName
        Invoke-Action "create the Startup shortcut $startupLink" {
            New-Shortcut $startupLink $pythonw "-m voice_typing" $targetDir
        }
    } else {
        Write-Note "autostart not enabled (run the installer again with -Autostart to add it)"
    }

    Write-Step "selftest (the first run downloads the speech model, ~0.5-1.6 GB)"
    $selftestCode = 0
    Invoke-Action "$python -m voice_typing --selftest" {
        & $python -m voice_typing --selftest
        $script:SelftestExit = $LASTEXITCODE
    }
    if (-not $script:DryRunMode) { $selftestCode = $script:SelftestExit }
    if ($script:DryRunMode) { $selftestCode = -1 }
    switch ($selftestCode) {
        -1 { Write-Note "selftest not run (dry run)" }
        0 { Write-Note "selftest finished" }
        2 { Write-Warn "voice-typing is already running, so the selftest was skipped (quit it from the tray to run one)" }
        default { Write-Warn "selftest exited with code $selftestCode; see the log in %LOCALAPPDATA%\voice-typing\Logs" }
    }

    Write-Host ""
    if ($script:DryRunMode) {
        Write-Host "Dry run finished: voice-typing would be installed in $targetDir" -ForegroundColor Green
    } else {
        Write-Host "voice-typing is installed in $targetDir" -ForegroundColor Green
    }
    Write-Host "Next steps:"
    Write-Host "  1. Start it from the Start Menu (voice-typing) or run: `"$pythonw`" -m voice_typing"
    Write-Host "  2. Press Ctrl+Alt+Shift+1 to arm (tray icon turns green)."
    Write-Host "  3. Hold Right Ctrl, speak, release: the text is pasted into the focused window."
    Write-Host "  Settings: right-click the tray icon > Settings..."
    Write-Host "  Uninstall: powershell -ExecutionPolicy Bypass -File `"$targetDir\uninstall.ps1`" -Dir `"$targetDir`""
}

try {
    Install-VoiceTyping
} catch {
    Write-Host "error: $($_.Exception.Message)" -ForegroundColor Red
    # Piped through `iex` there is no script file: `exit` would close the user's window.
    if ($PSCommandPath) { exit 1 }
}
