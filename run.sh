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
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

cmd=brightness-controller
if [[ "${1:-}" == "--reset" ]]; then cmd=brightness-reset; shift; fi

want=$(tr -d '[:space:]' < .python-version)
venv=.venv
base="$venv/python"
stampfile="$venv/.run-sh-stamp"
log() { echo "[run.sh] $*" >&2; }

if ! command -v xrandr >/dev/null; then
    log "xrandr not found: install x11-xserver-utils (Debian/Ubuntu)," \
        "xorg-xrandr (Arch) or xrandr (Fedora)."
    exit 1
fi

version_of() { "$1" -c 'import platform; print(platform.python_version())' 2>/dev/null || true; }
stamp() { cat pyproject.toml uv.lock .python-version 2>/dev/null | sha256sum | cut -d' ' -f1; }

venv_ok() {
    [[ -x "$venv/bin/python" && -x "$venv/bin/$cmd" ]] || return 1
    [[ "$(version_of "$venv/bin/python")" == "$want" ]] || return 1
    [[ -f "$stampfile" && "$(cat "$stampfile")" == "$(stamp)" ]] || return 1
    "$venv/bin/python" -c 'import PyQt5.QtWidgets, qtpy, brightness_controller_linux' 2>/dev/null
}

if ! venv_ok; then
    # 1. Python inside the venv folder (built only if missing or the wrong version).
    py="$base/bin/python3.15"
    if [[ "$(version_of "$py")" != "$want" ]]; then
        log "getting Python $want from python.org (one time, a few minutes)"
        rm -rf "$base"
        scripts/install_python.sh "$base" >/dev/null
    fi

    # 2. The venv around it. Keep the built Python, replace everything else.
    log "setting up $venv"
    if [[ -d "$venv" ]]; then
        find "$venv" -mindepth 1 -maxdepth 1 ! -name python -exec rm -rf {} +
    fi
    "$py" -m venv "$venv"
    if command -v uv >/dev/null; then
        # Install the exact versions recorded in uv.lock.
        reqs=$(mktemp)
        trap 'rm -f "$reqs"' EXIT
        uv export --quiet --frozen --no-dev --no-emit-project --no-hashes -o "$reqs"
        uv pip install --quiet --python "$venv/bin/python" -r "$reqs" -e .
    else
        "$venv/bin/python" -m pip install --quiet --upgrade pip
        "$venv/bin/python" -m pip install --quiet -e .
    fi
    stamp > "$stampfile"
    venv_ok || { log "venv setup failed"; exit 1; }
    log "ready"
fi

# 3. Run.
exec "$venv/bin/$cmd" "$@"
