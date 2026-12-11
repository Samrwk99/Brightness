#!/usr/bin/env bash
# Install the app's Python packages for one Qt into a venv (used by run.sh and
# build.sh). Every file is checked against the hashes in the lock files.
#
#   scripts/install_qt.sh VENV_PYTHON qt6|qt5 [EXTRA_LOCK_FILE...]
#   scripts/install_qt.sh --kind qt6|qt5     # prints wheel or system
#
# Two ways, detected for this system (BC_QT_KIND=wheel|system forces one):
#   wheel   PyQt's ready-made packages, which include Qt: used when one fits
#           this system (deps.py checks the wheels in uv.lock against what
#           this Python accepts).
#   system  no ready-made package fits (e.g. musl systems: Alpine, Void musl),
#           but the distro's own Qt is installed: PyQt is compiled once from
#           the hash-checked source against it (only the modules the app
#           uses). Takes a while the first time; the compiled packages are
#           kept in .venv/qt-wheels/ and reused (build.sh uses them too).
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
# shellcheck source=distro.sh
source scripts/distro.sh
log() { echo "[install_qt] $*" >&2; }

find_qmake() {   # find_qmake qt6|qt5 -> path of the distro's qmake for that Qt
    local c v q=$1
    if [[ $q == qt6 ]]; then
        set -- qmake6 /usr/lib/qt6/bin/qmake /usr/lib64/qt6/bin/qmake qmake
    else
        set -- qmake-qt5 /usr/lib/qt5/bin/qmake /usr/lib64/qt5/bin/qmake qmake
    fi
    for c in "$@"; do
        command -v "$c" >/dev/null 2>&1 || [[ -x $c ]] || continue
        v=$("$c" -query QT_VERSION 2>/dev/null) || continue
        [[ $v == "${q#qt}".* ]] && { command -v "$c" || echo "$c"; return 0; }
    done
    return 1
}

kind_of() {   # kind_of qt -> wheel | system; reason on stderr if neither
    local why
    case "${BC_QT_KIND:-}" in
        wheel) qt_wheels_ok "$1" >&2 && echo wheel; return ;;
        system) find_qmake "$1" >/dev/null && echo system ||
                    { echo "the distro's ${1^^} (qmake) isn't installed" >&2; return 1; }
                return ;;
    esac
    if why=$(qt_wheels_ok "$1"); then echo wheel
    elif find_qmake "$1" >/dev/null; then echo system
    else echo "$why; the distro's ${1^^} (for building PyQt against it) isn't installed either" >&2
         return 1
    fi
}
if [[ ${1:-} == --kind ]]; then
    kind_of "$2"
    exit
fi

py=$1 qt=$2
shift 2
extra=("$@")
lock="requirements-$qt.lock"
mod=$([[ $qt == qt6 ]] && echo PyQt6 || echo PyQt5)
lc=${mod,,}

if ! kind=$(kind_of "$qt" 2> >(sed 's/^/[install_qt] /' >&2)); then
    exit 1
fi

if [[ $kind == wheel ]]; then
    args=(--require-hashes -r "$lock")
    for f in "${extra[@]}"; do args+=(-r "$f"); done
    if command -v uv >/dev/null; then
        uv pip install --quiet --python "$py" "${args[@]}"
    else
        "$py" -m pip install --quiet --disable-pip-version-check "${args[@]}"
    fi
    exit 0
fi

# ---- PyQt built against the distro's Qt ----
# Lines of the lock file for the given packages (or all others with -v).
pick() {   # pick [-v] name... < lockfile
    local invert=0
    [[ $1 == -v ]] && { invert=1; shift; }
    awk -v names=" $* " -v invert=$invert '
        /^[A-Za-z0-9]/ { n = tolower($0); sub(/[=<>; \\].*/, "", n);
                         want = (index(names, " " n " ") > 0) != invert }
        /^#/ { next }
        want { print }'
}

qmake=$(find_qmake "$qt")
qtver=$("$qmake" -query QT_VERSION)
key=$( { cat "$lock"; echo "$qtver"; cat .venv/python/.build-info 2>/dev/null || true; } |
       sha256sum | cut -c1-16)
wheels=.venv/qt-wheels/$qt-$key
have_wheels() {
    ls "$wheels" 2>/dev/null | grep -qi "^${lc}-.*\.whl$" &&
        ls "$wheels" 2>/dev/null | grep -qi "^${lc}_sip-.*\.whl$"
}
if ! have_wheels; then
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    pick "${lc}-sip" < "$lock" > "$tmp/sip.txt"
    pick "$lc" < "$lock" > "$tmp/pyqt.txt"
    rm -rf "$wheels" && mkdir -p "$wheels"
    jobs=$(nproc 2>/dev/null || echo 2)
    disable=$(PYTHONPATH="$PWD" "$py" -m brightness_controller_linux.deps pyqt-disable "$qt")
    # PyQt's build options, on the requirement's own line (pip applies them per
    # requirement); its build looks for "qmake" on PATH.
    opts="--config-settings=--confirm-license= --config-settings=--jobs=$jobs"
    for m in $disable; do opts+=" --config-settings=--disable=$m"; done
    sed -i "1s|^\($lc==[^ ]*\)|\1 $opts|" "$tmp/pyqt.txt"
    mkdir -p "$tmp/bin" && ln -s "$qmake" "$tmp/bin/qmake"
    log "compiling $mod against your ${qt^^} $qtver: one time, can take half an hour"
    log "or more (only QtCore, QtGui, QtWidgets and QtNetwork; $jobs CPU cores)"
    "$py" -m pip wheel --quiet --disable-pip-version-check --require-hashes --no-deps \
        --no-binary :all: -w "$wheels" -r "$tmp/sip.txt"
    PATH="$tmp/bin:$PATH" "$py" -m pip wheel --disable-pip-version-check \
        --require-hashes --no-deps --no-binary :all: -w "$wheels" -r "$tmp/pyqt.txt" \
        > "$tmp/build.log" 2>&1 || { tail -30 "$tmp/build.log" >&2; rm -rf "$wheels"; exit 1; }
    log "compiled; kept in $wheels"
fi
# PyQt's build names its package for the systems its ready-made ones are for
# (e.g. manylinux_2_34), which pip then refuses here: name it for this system.
"$py" - "$wheels" <<'PY'
import os, sys
try:
    from packaging.tags import sys_tags
    from packaging.utils import parse_wheel_filename
except ImportError:
    from pip._vendor.packaging.tags import sys_tags
    from pip._vendor.packaging.utils import parse_wheel_filename
tags = list(sys_tags())
folder = sys.argv[1]
for f in os.listdir(folder):
    if f.endswith(".whl") and not set(parse_wheel_filename(f)[3]) & set(tags):
        dist, version = f.split("-")[:2]
        os.rename(os.path.join(folder, f), os.path.join(folder, f"{dist}-{version}-{tags[0]}.whl"))
PY
# The compiled packages, then everything else from the lock files (hash-checked).
"$py" -m pip install --quiet --disable-pip-version-check --no-deps "$wheels"/*.whl
rest=$(mktemp)
pick -v "$lc" "${lc}-sip" "${lc}-qt${qt#qt}" < "$lock" > "$rest"
args=(--require-hashes --no-deps -r "$rest")
for f in "${extra[@]}"; do args+=(-r "$f"); done
"$py" -m pip install --quiet --disable-pip-version-check "${args[@]}"
rm -f "$rest"
