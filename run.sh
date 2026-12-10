#!/usr/bin/env bash
# Start Brightness Controller, setting up anything that's missing first.
# Everything lives in .venv/ inside this folder:
#   .venv/python/   Python (version from .python-version), downloaded from
#                   python.org, checksum-verified and built once
#   .venv/          the venv itself, with PyQt5, QtPy and this app installed
# The first run takes a few minutes (building Python); later runs start straight away.
# Delete .venv/ to start completely fresh.
#
#   ./run.sh            # start the app
#   ./run.sh --reset    # set all displays back to brightness 1 and exit
#   ./run.sh --setup    # only set up .venv (used by build.sh), don't start
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

cmd=brightness-controller
setup_only=false
if [[ "${1:-}" == "--reset" ]]; then cmd=brightness-reset; shift; fi
if [[ "${1:-}" == "--setup" ]]; then setup_only=true; shift; fi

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
# The venv must be rebuilt when its packages or the Python under it change.
stamp() { cat requirements.lock .python-version "$base/.build-info" 2>/dev/null | sha256sum | cut -d' ' -f1; }

venv_ok() {
    # Python under it: right version, built with the current settings, working.
    scripts/install_python.sh --check "$base" || return 1
    [[ -x "$venv/bin/python" ]] || return 1
    [[ "$(version_of "$venv/bin/python")" == "$want" ]] || return 1
    [[ -f "$stampfile" && "$(cat "$stampfile")" == "$(stamp)" ]] || return 1
    "$venv/bin/python" -c 'import importlib.util as u, PyQt5, qtpy, brightness_controller_linux; assert u.find_spec("PyQt5.QtWidgets")' 2>/dev/null
}

if ! venv_ok; then
    # 1. Python inside the venv folder: reused only if it passes the check
    #    (version, build settings, key modules), otherwise rebuilt.
    py="$base/bin/python3.15"
    if ! scripts/install_python.sh --check "$base"; then
        log "getting Python $want from python.org (one time, a few minutes)"
        scripts/install_python.sh "$base" >/dev/null
    fi

    # 2. The venv around it. Keep the built Python, replace everything else.
    log "setting up $venv"
    if [[ -d "$venv" ]]; then
        find "$venv" -mindepth 1 -maxdepth 1 ! -name python -exec rm -rf {} +
    fi
    "$py" -m venv "$venv"
    # Dependencies: the exact versions in requirements.lock, every file checked
    # against its recorded hash. uv if available (faster), otherwise pip.
    if command -v uv >/dev/null; then
        log "installing dependencies with uv"
        uv pip install --quiet --python "$venv/bin/python" --require-hashes -r requirements.lock
    else
        log "installing dependencies with pip (install uv for faster setup)"
        "$venv/bin/python" -m pip install --quiet --disable-pip-version-check \
            --require-hashes -r requirements.lock
    fi
    # The app itself: link this folder into the venv (what an editable install
    # does, without downloading a build backend).
    site=$("$venv/bin/python" -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
    echo "$PWD" > "$site/brightness_controller_linux_local.pth"
    stamp > "$stampfile"
    venv_ok || { log "venv setup failed"; exit 1; }
    log "ready"
fi

$setup_only && exit 0

# 3. Run.
if [[ "$cmd" == brightness-reset ]]; then
    exec "$venv/bin/python" -m brightness_controller_linux.reset "$@"
fi
exec "$venv/bin/python" -m brightness_controller_linux.init "$@"
