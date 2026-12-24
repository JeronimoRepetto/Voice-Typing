#!/bin/sh
# voice-typing installer for Linux and macOS (per user; sudo only for system packages you approve).
#
#   curl -fsSL https://raw.githubusercontent.com/JeronimoRepetto/Voice-Typing/main/install.sh | sh
#   curl -fsSL https://raw.githubusercontent.com/JeronimoRepetto/Voice-Typing/main/install.sh | sh -s -- --autostart
#
# Steps: install uv if missing, get the code (this checkout, else git clone, else a tarball),
# Linux: offer the system packages from packaging/linux-deps.toml and the `input` group;
# macOS: check Apple Silicon + macOS 14, explain the permissions; `uv sync`; create the
# ~/.local/bin/voice-typing launcher, a desktop entry (Linux) and optional autostart
# (~/.config/autostart on Linux, a LaunchAgent on macOS); run `voice-typing --selftest`.
#
# Options: --dir DIR  --autostart  --yes  --dry-run  --help
# Piped installs also read VOICE_TYPING_DIR, VOICE_TYPING_AUTOSTART=1, VOICE_TYPING_YES=1
# and VOICE_TYPING_DRY_RUN=1. Prompts read the terminal (/dev/tty) even when piped; without
# a terminal, or with --yes, the safe defaults apply (no sudo, no autostart).

set -eu

REPO_URL="https://github.com/JeronimoRepetto/Voice-Typing"
TARBALL_URL="$REPO_URL/archive/refs/heads/main.tar.gz"
UV_INSTALLER="https://astral.sh/uv/install.sh"
CUDA_PACKAGES="nvidia-cublas-cu12 nvidia-cudnn-cu12 nvidia-cuda-nvrtc-cu12"
LAUNCHER_MARK="# voice-typing launcher (install.sh)"
AGENT_LABEL="io.github.voice-typing"

is_true() { case "${1:-}" in 1|true|yes|TRUE|YES|True|Yes) return 0 ;; *) return 1 ;; esac; }

DIR="${VOICE_TYPING_DIR:-}"
AUTOSTART=0; is_true "${VOICE_TYPING_AUTOSTART:-}" && AUTOSTART=1
YES=0; is_true "${VOICE_TYPING_YES:-}" && YES=1
DRY_RUN=0; is_true "${VOICE_TYPING_DRY_RUN:-}" && DRY_RUN=1

usage() {
    sed -n '2,17p' "$0" 2>/dev/null | sed 's/^# \{0,1\}//' || true
    echo "Options: --dir DIR  --autostart  --yes  --dry-run  --help"
}

while [ $# -gt 0 ]; do
    case "$1" in
        --dir) [ $# -ge 2 ] || { echo "error: --dir needs a folder" >&2; exit 2; }; DIR="$2"; shift ;;
        --dir=*) DIR="${1#--dir=}" ;;
        --autostart) AUTOSTART=1 ;;
        -y|--yes) YES=1 ;;
        --dry-run) DRY_RUN=1 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "error: unknown option $1 (try --help)" >&2; exit 2 ;;
    esac
    shift
done

say() { printf '==> %s\n' "$*"; }
note() { printf '    %s\n' "$*"; }
warn() { printf 'warning: %s\n' "$*" >&2; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }

# run DESCRIPTION CMD...: print, then run unless --dry-run.
run() {
    desc="$1"; shift
    if [ "$DRY_RUN" -eq 1 ]; then printf '    [dry-run] %s\n' "$desc"; return 0; fi
    note "$desc"
    "$@"
}

has_tty() { (exec </dev/tty) 2>/dev/null; }

# ask QUESTION DEFAULT(y|n): with --yes the default; without a terminal "no".
ask() {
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

download() {  # download URL -> stdout
    if command -v curl >/dev/null 2>&1; then curl -fsSL "$1"
    elif command -v wget >/dev/null 2>&1; then wget -qO- "$1"
    else die "curl or wget is needed to download $1"; fi
}

find_uv() {
    if command -v uv >/dev/null 2>&1; then command -v uv; return; fi
    for c in "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv"; do
        if [ -x "$c" ]; then echo "$c"; return; fi
    done
}

# deps_get FAMILY KEY: one value of packaging/linux-deps.toml, lists flattened to words.
deps_get() {
    awk -v sec="$1" -v key="$2" '
        /^\[/ { s = $0; sub(/\].*/, "", s); sub(/^\[/, "", s); insec = (s == sec); next }
        insec {
            k = $0; sub(/[ \t]*=.*/, "", k)
            if (k == key) {
                v = $0; sub(/^[^=]*=[ \t]*/, "", v)
                gsub(/[]["]/, "", v); gsub(/,/, " ", v); gsub(/[ \t]+/, " ", v)
                sub(/^ /, "", v); sub(/ $/, "", v); print v; exit
            }
        }' "$3"
}

distro_family() {
    [ -r /etc/os-release ] || return 0
    # shellcheck source=/dev/null
    ids=$(. /etc/os-release && echo "${ID:-} ${ID_LIKE:-}")
    for id in $ids; do
        case "$id" in
            debian|ubuntu) echo debian; return ;;
            fedora|rhel|centos) echo fedora; return ;;
            arch|archlinux) echo arch; return ;;
        esac
    done
}

pkg_installed() {  # pkg_installed FAMILY PACKAGE
    case "$1" in
        debian) dpkg-query -W -f='${Status}' "$2" 2>/dev/null | grep -q "install ok installed" ;;
        fedora) rpm -q "$2" >/dev/null 2>&1 ;;
        arch) pacman -Q "$2" >/dev/null 2>&1 ;;
        *) return 1 ;;
    esac
}

session_type() {
    case "${XDG_SESSION_TYPE:-}" in
        x11|wayland) echo "$XDG_SESSION_TYPE"; return ;;
    esac
    if [ -n "${WAYLAND_DISPLAY:-}" ]; then echo wayland
    elif [ -n "${DISPLAY:-}" ]; then echo x11
    else echo unknown; fi
}

linux_system_setup() {  # linux_system_setup CODE_DIR
    deps="$1/packaging/linux-deps.toml"
    family=$(distro_family)
    session=$(session_type)
    say "system packages (session: $session)"
    if [ ! -f "$deps" ]; then
        note "package list not available yet (dry run without the code); the real run shows it"
    elif [ -z "$family" ]; then
        warn "unknown distribution: install PortAudio, plus xdotool + xclip (X11) or wl-clipboard + wtype/ydotool (Wayland) yourself"
    else
        groups="required"
        case "$session" in
            x11) groups="$groups x11" ;;
            wayland) groups="$groups wayland" ;;
            *) groups="$groups x11 wayland" ;;
        esac
        wanted=""
        for g in $groups; do wanted="$wanted $(deps_get "$family" "$g" "$deps")"; done
        missing=""
        for p in $wanted; do pkg_installed "$family" "$p" || missing="$missing $p"; done
        install_cmd=$(deps_get "$family" install "$deps")
        if [ "$(id -u)" -eq 0 ]; then install_cmd=${install_cmd#sudo }; fi
        if [ -z "$missing" ]; then
            note "all needed packages are installed:$wanted"
        else
            note "needed for $family ($groups):$wanted"
            note "missing:$missing"
            note "command: $install_cmd$missing"
            if [ "$YES" -eq 1 ]; then
                note "not installed (--yes never runs sudo); run the command above yourself"
            elif ask "Install the missing packages now (uses sudo)?" y; then
                # shellcheck disable=SC2086 # word splitting is intended (command + package list)
                run "$install_cmd$missing" $install_cmd $missing || warn "package installation failed; run the command above yourself"
            else
                note "skipped; run the command above before starting voice-typing"
            fi
        fi
        if [ "$session" = wayland ]; then
            note "Wayland: wtype works on Sway/Hyprland; GNOME/KDE need ydotool with its daemon (ydotoold) and access to /dev/uinput"
        fi
        note "optional full tray menu: $(deps_get "$family" tray "$deps") + 'uv pip install PyGObject' (see README, Linux)"
    fi

    say "keyboard access (input group)"
    if id -nG 2>/dev/null | tr ' ' '\n' | grep -qx input; then
        note "you are in the input group"
    else
        note "Global hotkeys read /dev/input, which needs the input group (any program you run can"
        note "then read keystrokes). Without it, X11 sessions fall back to the X RECORD extension."
        if [ "$YES" -eq 1 ]; then
            note "not changed (--yes never runs sudo): sudo usermod -aG input \"\$USER\""
        elif ask "Add $(id -un) to the input group now (uses sudo; log out and back in afterwards)?" n; then
            if run "sudo usermod -aG input $(id -un)" sudo usermod -aG input "$(id -un)"; then
                note "done: log out and back in for it to take effect"
            else
                warn "usermod failed"
            fi
        else
            note "skipped; later: sudo usermod -aG input \"\$USER\", then log out and back in"
        fi
    fi
}

macos_checks() {
    say "macOS"
    arm64=$(sysctl -n hw.optional.arm64 2>/dev/null || echo 0)
    if [ "$(uname -m)" != arm64 ] && [ "$arm64" != 1 ]; then
        die "voice-typing needs a Mac with Apple Silicon (M1 or newer); Intel Macs are not supported by its dependencies"
    fi
    version=$(sw_vers -productVersion 2>/dev/null || echo 0)
    major=${version%%.*}
    if [ "${major:-0}" -lt 14 ] 2>/dev/null; then
        die "voice-typing needs macOS 14 Sonoma or newer (this Mac runs $version)"
    fi
    note "Apple Silicon, macOS $version"
}

get_code() {  # get_code TARGET [LOCAL_CHECKOUT]
    target="$1"; local_src="${2:-}"
    if [ -d "$target/.git" ]; then
        if command -v git >/dev/null 2>&1; then
            run "update the existing clone: git -C $target pull --ff-only" git -C "$target" pull --ff-only
        else
            warn "git is missing; keeping the existing code in $target as it is"
        fi
        return
    fi
    if [ -d "$target" ] && [ -n "$(ls -A "$target" 2>/dev/null)" ] && ! is_checkout "$target"; then
        die "$target exists and is not a voice-typing folder; choose another --dir"
    fi
    if command -v git >/dev/null 2>&1; then
        src="${local_src:-$REPO_URL}"
        run "clone $src into $target" git clone --quiet "$src" "$target"
        if [ -n "$local_src" ]; then run "point origin at $REPO_URL" git -C "$target" remote set-url origin "$REPO_URL.git"; fi
        return
    fi
    [ -z "$local_src" ] || die "git is needed to copy a local checkout into $target"
    if [ "$DRY_RUN" -eq 1 ]; then note "[dry-run] download $TARBALL_URL into $target"; return; fi
    note "download $TARBALL_URL into $target"
    mkdir -p "$target"
    download "$TARBALL_URL" | tar -xz --strip-components=1 -C "$target"
}

write_file() {  # write_file PATH (content on stdin)
    if [ "$DRY_RUN" -eq 1 ]; then printf '    [dry-run] write %s\n' "$1"; cat >/dev/null; return; fi
    note "write $1"
    mkdir -p "$(dirname "$1")"
    cat >"$1"
}

main() {
    os=$(uname -s)
    case "$os" in
        Linux|Darwin) ;;
        *) die "unsupported system $os (Windows: use install.ps1)" ;;
    esac
    echo "voice-typing installer"
    [ "$DRY_RUN" -eq 0 ] || note "dry run: nothing will be changed"
    [ "$os" = Darwin ] && macos_checks

    # Piped through sh, $0 is the shell: no local checkout then.
    checkout=""
    case "$0" in
        */install.sh|install.sh)
            d=$(cd "$(dirname "$0")" 2>/dev/null && pwd) || d=""
            if is_checkout "$d"; then checkout="$d"; fi ;;
    esac

    say "uv"
    uv=$(find_uv || true)
    if [ -n "$uv" ]; then
        note "found $uv"
    else
        if [ "$DRY_RUN" -eq 1 ]; then
            note "[dry-run] install uv for this user from $UV_INSTALLER"
            uv=uv
        else
            note "install uv for this user from $UV_INSTALLER"
            download "$UV_INSTALLER" | sh || die "the uv installer failed"
            uv=$(find_uv || true)
            [ -n "$uv" ] || die "uv was installed but cannot be found; open a new terminal and run this again"
        fi
    fi

    say "code"
    local_src=""
    if [ -n "$checkout" ] && { [ -z "$DIR" ] || [ "$(cd "$DIR" 2>/dev/null && pwd)" = "$checkout" ]; }; then
        DIR="$checkout"
        note "using this checkout: $DIR"
    else
        [ -n "$DIR" ] || DIR="${XDG_DATA_HOME:-$HOME/.local/share}/voice-typing/app"
        case "$DIR" in /*) ;; *) DIR="$(pwd)/$DIR" ;; esac
        local_src="$checkout"
        get_code "$DIR" "$local_src"
    fi
    # In a dry run without the code yet, read the package list from this checkout if any.
    code_for_deps="$DIR"; [ -f "$DIR/pyproject.toml" ] || code_for_deps="${checkout:-$DIR}"

    sync_extra=""
    if [ "$os" = Linux ]; then
        linux_system_setup "$code_for_deps"
    else
        note "Permissions (System Settings > Privacy & Security), granted to the app that starts"
        note "voice-typing (your terminal, or python when it starts at login):"
        note "  Accessibility (required: global keys and paste), Input Monitoring (may be asked),"
        note "  Microphone (macOS asks on the first dictation). The first start explains any missing step."
        if ask "Install the Apple GPU speech engine (mlx; downloads ~1 GB incl. PyTorch)? Without it speech runs on the CPU." y; then
            sync_extra="--extra mlx"
        fi
    fi

    say "dependencies"
    no_cuda=""
    if [ "$os" = Linux ]; then
        if command -v nvidia-smi >/dev/null 2>&1; then
            note "NVIDIA driver found: installing the CUDA runtime wheels (~1 GB)"
        else
            note "no NVIDIA driver found: skipping the CUDA wheels (speech runs on the CPU)"
            for p in $CUDA_PACKAGES; do no_cuda="$no_cuda --no-install-package $p"; done
        fi
    fi
    # shellcheck disable=SC2086 # optional flag lists are intentionally split
    run "$uv sync --no-dev --project $DIR $sync_extra$no_cuda" "$uv" sync --no-dev --project "$DIR" $sync_extra $no_cuda \
        || die "uv sync failed"

    python="$DIR/.venv/bin/python"
    bindir="$HOME/.local/bin"
    launcher="$bindir/voice-typing"
    say "launcher"
    if [ -e "$launcher" ] && ! grep -q "$LAUNCHER_MARK" "$launcher" 2>/dev/null; then
        warn "$launcher exists and was not created by this installer; leaving it alone"
    else
        write_file "$launcher" <<EOF
#!/bin/sh
$LAUNCHER_MARK
exec "$python" -m voice_typing "\$@"
EOF
        [ "$DRY_RUN" -eq 1 ] || chmod +x "$launcher"
    fi
    case ":$PATH:" in *":$bindir:"*) ;; *) note "add $bindir to your PATH to run 'voice-typing' from any terminal" ;; esac

    [ "$AUTOSTART" -eq 1 ] || { ask "Start voice-typing automatically when you log in?" n && AUTOSTART=1; } || true
    if [ "$os" = Linux ]; then
        apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
        entry=$(cat <<EOF
[Desktop Entry]
Type=Application
Name=voice-typing
Comment=Local push-to-talk dictation
Exec=$launcher
Icon=audio-input-microphone
Terminal=false
Categories=Utility;Accessibility;
X-Voice-Typing-Dir=$DIR
EOF
)
        printf '%s\n' "$entry" | write_file "$apps/voice-typing.desktop"
        if [ "$AUTOSTART" -eq 1 ]; then
            printf '%s\nX-GNOME-Autostart-enabled=true\n' "$entry" \
                | write_file "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/voice-typing.desktop"
        else
            note "autostart not enabled (run the installer again with --autostart to add it)"
        fi
    else
        if [ "$AUTOSTART" -eq 1 ]; then
            write_file "$HOME/Library/LaunchAgents/$AGENT_LABEL.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key><string>$AGENT_LABEL</string>
    <key>ProgramArguments</key>
    <array><string>$python</string><string>-m</string><string>voice_typing</string></array>
    <key>WorkingDirectory</key><string>$DIR</string>
    <key>RunAtLoad</key><true/>
</dict>
</plist>
EOF
            note "starts at your next login (grant Accessibility to python when macOS asks)"
        else
            note "autostart not enabled (run the installer again with --autostart to add it)"
        fi
    fi

    say "selftest (the first run downloads the speech model, ~0.5-1.6 GB)"
    if [ "$DRY_RUN" -eq 1 ]; then
        note "[dry-run] $python -m voice_typing --selftest"
    else
        code=0
        "$python" -m voice_typing --selftest || code=$?
        case "$code" in
            0) note "selftest finished" ;;
            2) warn "voice-typing is already running, so the selftest was skipped" ;;
            3) warn "voice-typing cannot start yet (see the message above: missing package or permission)" ;;
            *) warn "selftest exited with code $code; see the log (Linux: ~/.local/state/voice-typing/log, macOS: ~/Library/Logs/voice-typing)" ;;
        esac
    fi

    echo
    if [ "$DRY_RUN" -eq 1 ]; then echo "Dry run finished: voice-typing would be installed in $DIR"
    else echo "voice-typing is installed in $DIR"; fi
    echo "Next steps:"
    if [ "$os" = Linux ]; then
        echo "  1. Start it from your app menu (voice-typing) or run: $launcher"
        echo "  2. Press Ctrl+Alt+Shift+1 to arm, hold Right Ctrl, speak, release."
        echo "  Settings: tray menu > Settings..., or: $launcher --settings"
    else
        echo "  1. Run: $launcher   (grant the permissions it asks for, then run it again)"
        echo "  2. Press Ctrl+Option+Shift+1 to arm, hold Right Command, speak, release."
        echo "  Settings: menu bar icon > Settings..."
    fi
    echo "  Uninstall: sh \"$DIR/uninstall.sh\" --dir \"$DIR\""
}

main
