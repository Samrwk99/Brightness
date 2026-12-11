#!/usr/bin/env bash
# Start Brightness Controller, setting up anything that's missing first.
# Everything lives in .venv/ inside this folder:
#   .venv/python/   Python (version from .python-version), downloaded from
#                   python.org, checksum-verified and built once
#   .venv/          the venv itself, with PyQt6 (or PyQt5), QtPy and this app
# The first run takes a few minutes (building Python); later runs start straight away.
# Delete .venv/ to start completely fresh.
#
#   ./run.sh            # start the app
#   ./run.sh --reset    # set all displays back to brightness 1 and exit
#   ./run.sh --setup    # only set up .venv (used by build.sh), don't start
#   ./run.sh --qt6      # use Qt6 / Qt5 (remembered; --qt-auto chooses again)
#   ./run.sh --qt5
#
# Qt: Qt6 unless this system can't run it (glibc older than 2.34, or Qt6's X11
# libraries missing while Qt5's are there), then Qt5. The venv keeps its Qt
# until you ask for another.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

cmd=brightness-controller
setup_only=false
qt_request=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        --reset) cmd=brightness-reset; shift ;;
        --setup) setup_only=true; shift ;;
        --qt6) qt_request=qt6; shift ;;
        --qt5) qt_request=qt5; shift ;;
        --qt-auto) qt_request=auto; shift ;;
        *) break ;;
    esac
done

want=$(tr -d '[:space:]' < .python-version)
venv=.venv
base="$venv/python"
stampfile="$venv/.run-sh-stamp"
log() { echo "[run.sh] $*" >&2; }

if ! $setup_only && ! command -v xrandr >/dev/null; then
    log "xrandr not found: install x11-xserver-utils (Debian/Ubuntu)," \
        "xorg-xrandr (Arch) or xrandr (Fedora)."
    exit 1
fi

version_of() { "$1" -c 'import platform; print(platform.python_version())' 2>/dev/null || true; }
py="$base/bin/python3.15"
qtfile="$venv/.qt"
deps() { PYTHONPATH="$PWD" "$py" -m brightness_controller_linux.deps "$@"; }
module_of() { [[ $1 == qt6 ]] && echo PyQt6 || echo PyQt5; }
# The venv must be rebuilt when its packages, its Qt or the Python under it change.
stamp() { { echo "$1"; cat "requirements-$1.lock" .python-version "$base/.build-info"; } 2>/dev/null | sha256sum | cut -d' ' -f1; }

venv_ok() {   # $1 = qt
    # Python under it: right version, built with the current settings, working.
    scripts/install_python.sh --check "$base" || return 1
    [[ -x "$venv/bin/python" ]] || return 1
    [[ "$(version_of "$venv/bin/python")" == "$want" ]] || return 1
    [[ -f "$stampfile" && "$(cat "$stampfile")" == "$(stamp "$1")" ]] || return 1
    local mod; mod=$(module_of "$1")
    "$venv/bin/python" -c "import importlib.util as u, $mod, qtpy, brightness_controller_linux; assert u.find_spec('$mod.QtWidgets')" 2>/dev/null
}

# 1. Python inside the venv folder: reused only if it passes the check
#    (version, build settings, key modules), otherwise rebuilt.
if ! scripts/install_python.sh --check "$base"; then
    log "getting Python $want from python.org (one time, a few minutes)"
    scripts/install_python.sh "$base" >/dev/null
fi

# 2. Which Qt: asked for, else the venv's current one, else chosen for this system.
current=$(cat "$qtfile" 2>/dev/null || true)
if [[ $qt_request == qt6 || $qt_request == qt5 ]]; then
    qt=$qt_request
    if ! deps qt-supported "$qt"; then
        log "can't use $(module_of "$qt") here (see above)"; exit 1
    fi
elif [[ -z $qt_request && ( $current == qt6 || $current == qt5 ) ]]; then
    qt=$current
else
    if ! qt=$(deps choose-qt auto); then
        log "no Qt version can run on this system (see above)"; exit 1
    fi
    # Qt6 possible, but its X11 libraries are missing and Qt5's aren't: use Qt5.
    if [[ $qt == qt6 ]] && ! deps build-check qt6 >/dev/null &&
            deps qt-supported qt5 2>/dev/null && deps build-check qt5 >/dev/null; then
        log "Qt6 needs libraries this system doesn't have:"
        deps build-check qt6 >&2 || true
        log "using Qt5 instead (install those and run ./run.sh --qt6 to switch)"
        qt=qt5
    fi
fi

if ! venv_ok "$qt"; then

    # 3. The venv around it. Keep the built Python, replace everything else.
    log "setting up $venv with $(module_of "$qt")"
    if [[ -d "$venv" ]]; then
        find "$venv" -mindepth 1 -maxdepth 1 ! -name python -exec rm -rf {} +
    fi
    "$py" -m venv "$venv"
    # Dependencies: the exact versions in requirements-$qt.lock, every file checked
    # against its recorded hash. uv if available (faster), otherwise pip.
    if command -v uv >/dev/null; then
        log "installing dependencies with uv"
        uv pip install --quiet --python "$venv/bin/python" --require-hashes -r "requirements-$qt.lock"
    else
        log "installing dependencies with pip (install uv for faster setup)"
        "$venv/bin/python" -m pip install --quiet --disable-pip-version-check \
            --require-hashes -r "requirements-$qt.lock"
    fi
    # The app itself: link this folder into the venv (what an editable install
    # does, without downloading a build backend).
    site=$("$venv/bin/python" -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
    echo "$PWD" > "$site/brightness_controller_linux_local.pth"
    stamp "$qt" > "$stampfile"
    echo "$qt" > "$qtfile"
    venv_ok "$qt" || { log "venv setup failed"; exit 1; }
    log "ready"
fi

$setup_only && exit 0

# 4. Run.
if [[ "$cmd" == brightness-reset ]]; then
    exec "$venv/bin/python" -m brightness_controller_linux.reset "$@"
fi
exec "$venv/bin/python" -m brightness_controller_linux.init "$@"
