#!/usr/bin/env bash
# Build Brightness Controller as a standalone program.
#
#   ./build.sh               # one portable file:  dist/brightness-controller
#   ./build.sh --onedir      # a folder (used for packages, starts faster):
#                            #   dist/onedir/brightness-controller/
#   ./build.sh --clean       # also throw away build/ and dist/ first
#   ./build.sh --if-needed   # skip if the last build of this kind is up to date
#
# Contains Python 3.15.3, PyQt5/Qt and the app. At runtime it needs an X11
# session, xrandr, libxcb and libGL/libEGL from the system (and ddcutil for
# DDC); `brightness-controller --check` lists anything missing. No system
# dependency checks here: install.sh handles those per distro.
#
# Steps, each skipped when already done and verified:
#   1. Python 3.15.3 + the app's venv in .venv/      (via ./run.sh --setup)
#   2. Build environment in build/venv/ with PyInstaller, exact versions and
#      hashes from requirements.lock + requirements-build.lock
#   3. PyInstaller (packaging/brightness-controller.spec): always a clean build,
#      debug symbols stripped, unused parts of Qt left out
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

log() { echo "[build.sh] $*" >&2; }
want=$(tr -d '[:space:]' < .python-version)
bvenv=build/venv
envstamp="$bvenv/.build-sh-stamp"

mode=onefile clean=false if_needed=false
for arg in "$@"; do
    case "$arg" in
        --onedir) mode=onedir ;;
        --clean) clean=true ;;
        --if-needed) if_needed=true ;;
        -h|--help) sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) log "unknown option: $arg"; exit 2 ;;
    esac
done
if [[ $mode == onefile ]]; then
    distpath=dist; out=dist/brightness-controller
else
    distpath=dist/onedir; out=dist/onedir/brightness-controller/brightness-controller
fi
buildstamp="$distpath/.$mode.stamp"

# Fingerprint of everything that goes into the program.
fingerprint() {
    {
        find brightness_controller_linux packaging -type f \
            ! -path '*/__pycache__/*' ! -name '*.pyc' -print0 | sort -z |
            xargs -0 sha256sum
        sha256sum requirements.lock requirements-build.lock .python-version \
            pyproject.toml build.sh
        cat .venv/python/.build-info 2>/dev/null || true
        echo "strip=$(command -v strip >/dev/null && echo 1 || echo 0)"
    } | sha256sum | cut -d' ' -f1
}
up_to_date() {
    [[ -f "$buildstamp" && -x "$out" && -f .venv/python/.build-info ]] &&
        [[ "$(cat "$buildstamp")" == "$(fingerprint)" ]] &&
        "$out" --version >/dev/null 2>&1
}

if $clean; then
    log "removing build/ and dist/"
    rm -rf build dist
fi
if $if_needed && up_to_date; then
    log "$out is up to date"
    exit 0
fi

# 1. Python (built once by run.sh into .venv/python, checked every time).
./run.sh --setup
py=.venv/python/bin/python3.15
[[ -x "$py" ]] || { log "Python $want missing after setup"; exit 1; }

# 2. Build environment (kept separate so .venv stays exactly the app's packages).
envhash() { cat requirements.lock requirements-build.lock .venv/python/.build-info | sha256sum | cut -d' ' -f1; }
build_env_ok() {
    [[ -x "$bvenv/bin/python" && -f "$envstamp" && "$(cat "$envstamp")" == "$(envhash)" ]] &&
        "$bvenv/bin/python" -c 'import importlib.util as u, PyInstaller, PyQt5, qtpy; assert u.find_spec("PyQt5.QtWidgets")' 2>/dev/null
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
    envhash > "$envstamp"
fi

# Qt's system libraries must be installed here: the build loads Qt and bundles them.
if ! missing=$(PYTHONPATH="$PWD" "$bvenv/bin/python" -m brightness_controller_linux.deps build-check); then
    log "these libraries Qt needs are missing on this machine:"
    echo "$missing" >&2
    log "install them with your package manager (./install.sh does this for you)"
    exit 1
fi

# 3. Build: always clean; stripped unless `strip` (binutils) is missing.
strip=1
if ! command -v strip >/dev/null; then
    log "warning: 'strip' (binutils) not found, building without stripping"
    strip=0
fi
log "building $out (takes a minute or two)"
rm -f "$buildstamp"
if [[ $mode == onedir ]]; then
    rm -rf dist/onedir/brightness-controller
else
    rm -f "$out"
fi
BC_ROOT="$PWD" BC_MODE="$mode" BC_STRIP="$strip" \
    "$bvenv/bin/python" -m PyInstaller --noconfirm --clean --log-level WARN \
    --distpath "$distpath" --workpath "build/pyinstaller-$mode" \
    packaging/brightness-controller.spec
if [[ ! -x "$out" ]] || ! "$out" --version >/dev/null 2>&1; then
    log "build failed: $out missing or doesn't run"
    exit 1
fi
fingerprint > "$buildstamp"
if [[ $mode == onefile ]]; then
    log "done: $out ($(du -h "$out" | cut -f1))"
else
    log "done: ${out%/*}/ ($(du -sh "${out%/*}" | cut -f1))"
fi
