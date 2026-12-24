<#
.SYNOPSIS
    Uninstall voice-typing on Windows.

.DESCRIPTION
    Stops voice-typing processes that run from the install folder, removes the Start Menu
    and Startup shortcuts that point into it, and deletes the install folder. Your settings
    (%APPDATA%\voice-typing) and data (%LOCALAPPDATA%\voice-typing: state, voiceprint, logs)
    are kept unless you agree to delete them (or pass -PurgeUserData). The speech models in
    the Hugging Face cache (%USERPROFILE%\.cache\huggingface) are shared and never touched.

.PARAMETER Dir
    Install folder (default: the folder this script is in when it holds voice-typing, else
    %LOCALAPPDATA%\Programs\voice-typing).
.PARAMETER Yes
    Do not ask questions: remove the app, keep the user data.
.PARAMETER PurgeUserData
    Also delete the settings and data folders.
.PARAMETER DryRun
    Print what would be done and change nothing.
#>
param(
    [string]$Dir = "",
    [switch]$Yes,
    [switch]$PurgeUserData,
    [switch]$DryRun
)

# ASCII-only on purpose (Windows PowerShell 5.1 without a BOM).
$ErrorActionPreference = "Stop"
$ShortcutName = "voice-typing.lnk"

function Write-Step([string]$Text) { Write-Host "==> $Text" -ForegroundColor Cyan }
function Write-Note([string]$Text) { Write-Host "    $Text" }

function Invoke-Action([string]$Description, [scriptblock]$Action) {
    if ($DryRun) {
        Write-Host "    [dry-run] $Description" -ForegroundColor DarkGray
        return
    }
    Write-Note $Description
    & $Action
}

function Confirm-Choice([string]$Question, [bool]$Default) {
    if ($Yes) { return $Default }
    $hint = "[y/N]"
    if ($Default) { $hint = "[Y/n]" }
    try { $answer = Read-Host "$Question $hint" } catch { return $Default }
    if (-not $answer) { return $Default }
    return $answer.Trim().ToLowerInvariant().StartsWith("y")
}

function Test-VoiceTypingCheckout([string]$Path) {
    if (-not $Path) { return $false }
    $pyproject = Join-Path $Path "pyproject.toml"
    if (-not (Test-Path -LiteralPath $pyproject)) { return $false }
    return [bool](Select-String -LiteralPath $pyproject -Pattern '^name = "voice-typing"' -Quiet)
}

function Test-Inside([string]$Path, [string]$Root) {
    if (-not $Path) { return $false }
    $full = [IO.Path]::GetFullPath($Path).TrimEnd("\") + "\"
    return $full.StartsWith($Root.TrimEnd("\") + "\", [StringComparison]::OrdinalIgnoreCase)
}

function Uninstall-VoiceTyping {
    # Deleting the folder is the default for an explicit -Dir and for the standard install
    # location; a checkout found next to this script is only deleted when you say so.
    $deleteByDefault = $true
    if (-not $Dir) {
        $standard = Join-Path $env:LOCALAPPDATA "Programs\voice-typing"
        if ($PSScriptRoot -and (Test-VoiceTypingCheckout $PSScriptRoot)) {
            $Dir = $PSScriptRoot
            $deleteByDefault = ([IO.Path]::GetFullPath($Dir).TrimEnd("\") -eq $standard.TrimEnd("\"))
        } else {
            $Dir = $standard
        }
    }
    $root = [IO.Path]::GetFullPath($Dir)
    Write-Host "voice-typing uninstaller" -ForegroundColor Green
    if ($DryRun) { Write-Note "dry run: nothing will be changed" }
    Write-Note "install folder: $root"

    Write-Step "running instances"
    # The venv's pythonw.exe is a launcher that starts the base interpreter as a child, so
    # stop the launchers found by path and their direct children (by PID, never by name).
    $all = @(Get-CimInstance -ClassName Win32_Process -ErrorAction SilentlyContinue)
    $launchers = @($all | Where-Object { Test-Inside $_.ExecutablePath (Join-Path $root ".venv") })
    $launcherIds = @($launchers | ForEach-Object { $_.ProcessId })
    $children = @($all | Where-Object { $launcherIds -contains $_.ParentProcessId })
    $running = @($children + $launchers)
    if ($running.Count -eq 0) {
        Write-Note "none running from this folder"
    } elseif (Confirm-Choice "Stop $($running.Count) voice-typing process(es) running from $root?" $true) {
        foreach ($proc in $running) {
            Invoke-Action "stop PID $($proc.ProcessId) ($($proc.ExecutablePath))" {
                Stop-Process -Id $proc.ProcessId -Force
            }
        }
    }

    Write-Step "shortcuts"
    $shell = New-Object -ComObject WScript.Shell
    $found = $false
    foreach ($folder in @([Environment]::GetFolderPath("Programs"), [Environment]::GetFolderPath("Startup"))) {
        $link = Join-Path $folder $ShortcutName
        if (-not (Test-Path -LiteralPath $link)) { continue }
        # Only shortcuts that start this install: never someone else's voice-typing.lnk.
        $target = $shell.CreateShortcut($link).TargetPath
        if (Test-Inside $target $root) {
            $found = $true
            Invoke-Action "remove $link" { Remove-Item -LiteralPath $link -Force }
        } else {
            Write-Note "kept $link (it points to $target, not to this install)"
        }
    }
    if (-not $found) { Write-Note "no shortcut points to this install" }

    Write-Step "install folder"
    if (-not (Test-Path -LiteralPath $root)) {
        Write-Note "$root does not exist"
    } elseif (-not (Test-VoiceTypingCheckout $root)) {
        Write-Note "$root does not look like a voice-typing install; not deleting it"
    } elseif (Confirm-Choice "Delete $root (the app and its virtual environment)?" $deleteByDefault) {
        Invoke-Action "delete $root" { Remove-Item -LiteralPath $root -Recurse -Force }
    }

    Write-Step "your settings and data"
    $userDirs = @((Join-Path $env:APPDATA "voice-typing"), (Join-Path $env:LOCALAPPDATA "voice-typing")) |
        Where-Object { Test-Path -LiteralPath $_ }
    if ($userDirs.Count -eq 0) {
        Write-Note "none found"
    } else {
        foreach ($d in $userDirs) { Write-Note "found $d" }
        $purge = $PurgeUserData
        if (-not $purge) {
            $purge = Confirm-Choice "Also delete your settings, voiceprint and logs (listed above)?" $false
        }
        if ($purge) {
            foreach ($d in $userDirs) {
                Invoke-Action "delete $d" { Remove-Item -LiteralPath $d -Recurse -Force }
            }
        } else {
            Write-Note "kept (a reinstall picks them up again)"
        }
    }
    Write-Host "Done. uv and the speech models in the Hugging Face cache were left in place." -ForegroundColor Green
}

try {
    Uninstall-VoiceTyping
} catch {
    Write-Host "error: $($_.Exception.Message)" -ForegroundColor Red
    if ($PSCommandPath) { exit 1 }
}
