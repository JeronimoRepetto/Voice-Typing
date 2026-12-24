#!/bin/sh
# voice-typing uninstaller for Linux and macOS.
#
# Quits a running voice-typing, removes the launcher (~/.local/bin/voice-typing), the desktop
# entry and autostart entry (Linux) or LaunchAgent (macOS) that point to this install, and
# deletes the install folder. Your settings and data (config, state, voiceprint, logs) are
# kept unless you agree to delete them or pass --purge. The speech models in the Hugging Face
# cache (~/.cache/huggingface) are shared and never touched; uv stays installed.
#
# Options: --dir DIR  --yes (no questions: remove the app, keep your data)  --purge  --dry-run

set -eu

LAUNCHER_MARK="# voice-typing launcher (install.sh)"
AGENT_LABEL="io.github.voice-typing"
DIR=""; YES=0; PURGE=0; DRY_RUN=0

while [ $# -gt 0 ]; do
    case "$1" in
        --dir) [ $# -ge 2 ] || { echo "error: --dir needs a folder" >&2; exit 2; }; DIR="$2"; shift ;;
        --dir=*) DIR="${1#--dir=}" ;;
        -y|--yes) YES=1 ;;
        --purge) PURGE=1 ;;
        --dry-run) DRY_RUN=1 ;;
        -h|--help) sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "error: unknown option $1 (try --help)" >&2; exit 2 ;;
    esac
    shift
done

say() { printf '==> %s\n' "$*"; }
note() { printf '    %s\n' "$*"; }
warn() { printf 'warning: %s\n' "$*" >&2; }

run() {
    desc="$1"; shift
    if [ "$DRY_RUN" -eq 1 ]; then printf '    [dry-run] %s\n' "$desc"; return 0; fi
    note "$desc"
    "$@"
}

has_tty() { (exec </dev/tty) 2>/dev/null; }

ask() {  # ask QUESTION DEFAULT(y|n): with --yes the default; without a terminal "no"
    if [ "$YES" -eq 1 ]; then [ "$2" = y ]; return; fi
    if ! has_tty; then return 1; fi
    if [ "$2" = y ]; then hint="[Y/n]"; else hint="[y/N]"; fi
    printf '%s %s ' "$1" "$hint" >/dev/tty
    read -r answer </dev/tty || answer=""
    case "$answer" in
        "") [ "$2" = y ] ;;
        [Yy]*) return 0 ;;
        *) return 1 ;;
    esac
}

is_checkout() { [ -n "$1" ] && [ -f "$1/pyproject.toml" ] && grep -q '^name = "voice-typing"' "$1/pyproject.toml"; }

# remove_if_ours FILE: delete FILE when it mentions this install folder.
remove_if_ours() {
    [ -e "$1" ] || return 0
    if grep -qF "$DIR" "$1" 2>/dev/null; then
        run "remove $1" rm -f "$1"
    else
        note "kept $1 (it does not point to $DIR)"
    fi
}

os=$(uname -s)
data_home="${XDG_DATA_HOME:-$HOME/.local/share}"
standard="$data_home/voice-typing/app"
delete_default=y
if [ -z "$DIR" ]; then
    script_dir=""
    case "$0" in */uninstall.sh|uninstall.sh) script_dir=$(cd "$(dirname "$0")" 2>/dev/null && pwd) || script_dir="" ;; esac
    if is_checkout "$script_dir"; then
        DIR="$script_dir"
        # A checkout found next to this script is only deleted by default when it is the
        # standard install location.
        [ "$DIR" = "$standard" ] || delete_default=n
    else
        DIR="$standard"
    fi
fi
case "$DIR" in /*) ;; *) DIR="$(pwd)/$DIR" ;; esac
DIR="${DIR%/}"
case "$DIR" in ""|/|"$HOME") echo "error: refusing to use $DIR as the install folder" >&2; exit 1 ;; esac

echo "voice-typing uninstaller"
[ "$DRY_RUN" -eq 0 ] || note "dry run: nothing will be changed"
note "install folder: $DIR"

say "running instance"
python="$DIR/.venv/bin/python"
if [ -x "$python" ]; then
    if [ "$DRY_RUN" -eq 1 ]; then
        note "[dry-run] $python -m voice_typing --quit"
    else
        # A throwaway --data-dir keeps --quit from recreating the log/state folders.
        scratch=$(mktemp -d)
        if "$python" -m voice_typing --quit --data-dir "$scratch" >/dev/null 2>&1; then
            note "asked the running voice-typing to quit"
        else
            note "none running"
        fi
        rm -rf "$scratch"
    fi
else
    note "no virtual environment in $DIR"
fi

say "launcher and autostart"
launcher="$HOME/.local/bin/voice-typing"
if [ -e "$launcher" ] && ! grep -q "$LAUNCHER_MARK" "$launcher" 2>/dev/null; then
    note "kept $launcher (not created by install.sh)"
else
    remove_if_ours "$launcher"
fi
if [ "$os" = Darwin ]; then
    plist="$HOME/Library/LaunchAgents/$AGENT_LABEL.plist"
    if [ -e "$plist" ] && grep -qF "$DIR" "$plist"; then
        [ "$DRY_RUN" -eq 1 ] || launchctl bootout "gui/$(id -u)/$AGENT_LABEL" 2>/dev/null || true
    fi
    remove_if_ours "$plist"
else
    remove_if_ours "$data_home/applications/voice-typing.desktop"
    remove_if_ours "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/voice-typing.desktop"
fi

say "install folder"
if [ ! -d "$DIR" ]; then
    note "$DIR does not exist"
elif ! is_checkout "$DIR"; then
    note "$DIR does not look like a voice-typing install; not deleting it"
elif ask "Delete $DIR (the app and its virtual environment)?" "$delete_default"; then
    run "delete $DIR" rm -rf "$DIR"
    parent=$(dirname "$DIR")
    [ "$DRY_RUN" -eq 1 ] || rmdir "$parent" 2>/dev/null || true  # only when empty
else
    note "kept $DIR"
fi

say "your settings and data"
if [ "$os" = Darwin ]; then
    user_dirs="$HOME/Library/Application Support/voice-typing
$HOME/Library/Logs/voice-typing"
else
    user_dirs="${XDG_CONFIG_HOME:-$HOME/.config}/voice-typing
$data_home/voice-typing
${XDG_STATE_HOME:-$HOME/.local/state}/voice-typing"
fi
found=""
old_ifs=$IFS
IFS='
'
for d in $user_dirs; do
    if [ -d "$d" ]; then note "found $d"; found="$found$d
"; fi
done
IFS=$old_ifs
if [ -z "$found" ]; then
    note "none found"
elif [ "$PURGE" -eq 1 ] || ask "Also delete your settings, voiceprint and logs (listed above)?" n; then
    IFS='
'
    for d in $found; do
        case "$DIR/" in
            "$d"/*) [ -d "$DIR" ] && { note "kept $d (it still holds the install folder)"; continue; } ;;
        esac
        run "delete $d" rm -rf "$d"
    done
    IFS=$old_ifs
else
    note "kept (a reinstall picks them up again)"
fi
echo "Done. uv and the speech models in the Hugging Face cache were left in place."
