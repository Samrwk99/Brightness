#!/usr/bin/env bash
# Build Brightness Controller as a standalone program.
#
#   ./build.sh               # one portable file:  dist/brightness-controller
#   ./build.sh --onedir      # a folder (used for packages, starts faster):
#                            #   dist/onedir/brightness-controller/
#   ./build.sh --clean       # also throw away build/ and dist/ first
#   ./build.sh --if-needed   # skip if the last build of this kind is up to date
#   ./build.sh --qt6 | --qt5 # build with this Qt (default: the one ./run.sh uses,
#                            #   chosen for this system: Qt6, or Qt5 where Qt6 can't run)
#
# Contains Python 3.15.3, one Qt (PyQt6/Qt6 or PyQt5/Qt5) and the app. At runtime it needs an X11
# session, xrandr, libxcb and libGL/libEGL from the system (and ddcutil for
# DDC); `brightness-controller --check` lists anything missing. No system
# dependency checks here: install.sh handles those per distro.
#
# Steps, each skipped when already done and verified:
#   1. Python 3.15.3 + the app's venv in .venv/      (via ./run.sh --setup)
#   2. Build environment in build/venv-<qt>/ with PyInstaller, exact versions
#      and hashes from requirements-<qt>.lock + requirements-build.lock
#   3. PyInstaller (packaging/brightness-controller.spec): always a clean build,
#      debug symbols stripped, unused parts of Qt left out
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
# shellcheck source=scripts/distro.sh
source scripts/distro.sh

# NixOS: build tools and Qt's X11 libraries come from a Nix shell.
if [[ -z ${BC_IN_NIX_SHELL:-} && $(detect_family) == nixos ]]; then
    exec env BC_IN_NIX_SHELL=1 nix-shell packaging/nix/shell.nix --run "$(printf '%q ' "$0" "$@")"
fi

log() { echo "[build.sh] $*" >&2; }
want=$(tr -d '[:space:]' < .python-version)

mode=onefile clean=false if_needed=false qt_flag=""
for arg in "$@"; do
    case "$arg" in
        --onedir) mode=onedir ;;
        --clean) clean=true ;;
        --if-needed) if_needed=true ;;
        --qt6|--qt5) qt_flag=$arg ;;
        -h|--help) sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) log "unknown option: $arg"; exit 2 ;;
    esac
done
if [[ $mode == onefile ]]; then
    distpath=dist; out=dist/brightness-controller
else
    distpath=dist/onedir; out=dist/onedir/brightness-controller/brightness-controller
fi
buildstamp="$distpath/.$mode.stamp"

# Which Qt: asked for, else what run.sh uses / would choose (resolved after
# Python exists, below). For --if-needed before that: the last build's Qt.
qt=${qt_flag#--}

# Fingerprint of everything that goes into the program.
fingerprint() {
    {
        echo "qt=$qt kind=${BC_QT_KIND:-}"
        find brightness_controller_linux packaging -type f \
            ! -path '*/__pycache__/*' ! -name '*.pyc' -print0 | sort -z |
            xargs -0 sha256sum
        sha256sum "requirements-$qt.lock" requirements-build.lock .python-version \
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
if $if_needed && [[ -n $qt ]] && up_to_date; then
    log "$out is up to date (${qt^^})"
    exit 0
fi

# 1. Python (built once by run.sh into .venv/python, checked every time), and
#    the Qt: run.sh resolves it (asked for, or chosen for this system).
./run.sh --setup $qt_flag
py=.venv/python/bin/python3.15
[[ -x "$py" ]] || { log "Python $want missing after setup"; exit 1; }
read -r qt kind < .venv/.qt
export BC_QT_KIND=${kind:-}      # same kind of PyQt as .venv (ready-made or built)
mod=$([[ $qt == qt6 ]] && echo PyQt6 || echo PyQt5)
if $if_needed && up_to_date; then
    log "$out is up to date (${qt^^})"
    exit 0
fi

# 2. Build environment, one per Qt (kept separate so .venv stays exactly the
#    app's packages, and a build only ever sees one Qt).
bvenv=build/venv-$qt
envstamp="$bvenv/.build-sh-stamp"
envhash() { { scripts/install_qt.sh --kind "$qt"; cat "requirements-$qt.lock" requirements-build.lock .venv/python/.build-info; } | sha256sum | cut -d' ' -f1; }
build_env_ok() {
    [[ -x "$bvenv/bin/python" && -f "$envstamp" && "$(cat "$envstamp")" == "$(envhash)" ]] &&
        "$bvenv/bin/python" -c "import importlib.util as u, PyInstaller, $mod, qtpy; assert u.find_spec('$mod.QtWidgets')" 2>/dev/null
}
if ! build_env_ok; then
    log "setting up the build environment ($mod)"
    rm -rf "$bvenv"
    mkdir -p build
    "$py" -m venv "$bvenv"
    scripts/install_qt.sh "$bvenv/bin/python" "$qt" requirements-build.lock
    envhash > "$envstamp"
fi

# Qt's system libraries must be installed here: the build loads Qt and bundles
# them. (System Qt builds on musl bundle the distro's Qt; nothing to check.)
if ! missing=$(PYTHONPATH="$PWD" "$bvenv/bin/python" -m brightness_controller_linux.deps qt-missing-libs "$qt"); then
    log "these libraries ${qt^^} needs are missing on this machine:"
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
log "building $out with $mod (takes a minute or two)"
rm -f "$buildstamp"
if [[ $mode == onedir ]]; then
    rm -rf dist/onedir/brightness-controller
else
    rm -f "$out"
fi
BC_ROOT="$PWD" BC_MODE="$mode" BC_STRIP="$strip" BC_QT="$qt" \
    "$bvenv/bin/python" -m PyInstaller --noconfirm --clean --log-level WARN \
    --distpath "$distpath" --workpath "build/pyinstaller-$mode" \
    packaging/brightness-controller.spec
# NixOS has no /lib64/ld-linux*: point the program at the store's loader so it
# runs here (the Nix package patches it properly). A one-file program can't be
# patched without breaking it, so it isn't checked there.
if [[ -n ${BC_INTERPRETER:-} ]]; then
    if [[ $mode == onedir ]]; then
        patchelf --set-interpreter "$BC_INTERPRETER" "$out"
    else
        log "note: on NixOS a one-file program needs nix-ld to run; use --onedir"
        fingerprint > "$buildstamp"
        log "done: $out ($(du -h "$out" | cut -f1), ${qt^^}, not checked)"
        exit 0
    fi
fi
if [[ ! -x "$out" ]] || ! "$out" --version >/dev/null 2>&1; then
    log "build failed: $out missing or doesn't run"
    exit 1
fi
fingerprint > "$buildstamp"
if [[ $mode == onefile ]]; then
    log "done: $out ($(du -h "$out" | cut -f1), ${qt^^})"
else
    log "done: ${out%/*}/ ($(du -sh "${out%/*}" | cut -f1), ${qt^^})"
fi
