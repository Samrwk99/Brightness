#!/usr/bin/env bash
# Build a standalone executable: dist/brightness-controller
#
# One file containing Python 3.15.3, PyQt5/Qt and the app; copy it anywhere and
# run it. It still uses the system's X11 libraries and xrandr at runtime (and
# ddcutil for DDC), which the per-distro install handles.
#
#   ./build.sh          # build (sets up anything missing first)
#   ./build.sh --clean  # also throw away the build environment and start fresh
#
# Steps, each skipped when already done:
#   1. Python 3.15.3 + the app's venv in .venv/      (via ./run.sh --setup)
#   2. Build environment in build/venv/ with PyInstaller, exact versions and
#      hashes from requirements.lock + requirements-build.lock
#   3. PyInstaller -> dist/brightness-controller
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

log() { echo "[build.sh] $*" >&2; }
want=$(tr -d '[:space:]' < .python-version)
bvenv=build/venv
stampfile="$bvenv/.build-sh-stamp"
out=dist/brightness-controller

if [[ "${1:-}" == "--clean" ]]; then
    log "removing build/ and dist/"
    rm -rf build dist
fi

# 1. Python (built once by run.sh into .venv/python).
./run.sh --setup
py=.venv/python/bin/python3.15
[[ -x "$py" ]] || { log "Python $want missing after setup"; exit 1; }

# 2. Build environment (kept separate so .venv stays exactly the app's packages).
stamp() { cat requirements.lock requirements-build.lock .python-version | sha256sum | cut -d' ' -f1; }
build_env_ok() {
    [[ -x "$bvenv/bin/python" && -f "$stampfile" && "$(cat "$stampfile")" == "$(stamp)" ]] &&
        "$bvenv/bin/python" -c 'import PyInstaller, PyQt5.QtWidgets, qtpy' 2>/dev/null
}
if ! build_env_ok; then
    log "setting up the build environment"
    rm -rf "$bvenv"
    mkdir -p build
    "$py" -m venv "$bvenv"
    if command -v uv >/dev/null; then
        uv pip install --quiet --python "$bvenv/bin/python" --require-hashes \
            -r requirements.lock -r requirements-build.lock
    else
        "$bvenv/bin/python" -m pip install --quiet --disable-pip-version-check \
            --require-hashes -r requirements.lock -r requirements-build.lock
    fi
    stamp > "$stampfile"
fi

# 3. Build. --clean: fresh analysis every time. --strip: remove debug symbols
# from the bundled libraries (smaller file, faster start; Python tracebacks
# are unaffected).
strip_opt=(--strip)
if ! command -v strip >/dev/null; then
    log "warning: 'strip' (binutils) not found, building without --strip"
    strip_opt=()
fi
log "building $out (takes a minute or two)"
rm -f "$out"
"$bvenv/bin/python" -m PyInstaller --noconfirm --clean --log-level WARN \
    "${strip_opt[@]}" --onefile --name brightness-controller \
    --paths "$PWD" \
    --add-data "$PWD/brightness_controller_linux/icons:brightness_controller_linux/icons" \
    --distpath dist --workpath build/pyinstaller --specpath build \
    packaging/entry.py
[[ -x "$out" ]] || { log "build failed: $out not created"; exit 1; }
log "done: $out ($(du -h "$out" | cut -f1))"
