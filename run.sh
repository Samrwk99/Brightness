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
# shellcheck source=scripts/distro.sh
source scripts/distro.sh

# NixOS: build tools and Qt's X11 libraries come from a Nix shell.
if [[ -z ${BC_IN_NIX_SHELL:-} && $(detect_family) == nixos ]]; then
    exec env BC_IN_NIX_SHELL=1 nix-shell packaging/nix/shell.nix --run "$(printf '%q ' "$0" "$@")"
fi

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
    fam=$(detect_family)
    pkg=$(sed -n "/^XRANDR_PACKAGE/,/}/p" brightness_controller_linux/deps.py |
          grep -o "\"$fam\": \"[^\"]*\"" | cut -d'"' -f4 | cut -d'|' -f1)
    log "xrandr not found: $(install_command "$fam" "${pkg:-xrandr}")"
    exit 1
fi

version_of() { "$1" -c 'import platform; print(platform.python_version())' 2>/dev/null || true; }
py="$base/bin/python3.15"
qtfile="$venv/.qt"
deps() { PYTHONPATH="$PWD" "$py" -m brightness_controller_linux.deps "$@"; }
module_of() { [[ $1 == qt6 ]] && echo PyQt6 || echo PyQt5; }
# The venv must be rebuilt when its packages, its Qt or the Python under it change.
stamp() { { echo "$1 $(scripts/install_qt.sh --kind "$1" 2>/dev/null)"; cat "requirements-$1.lock" .python-version "$base/.build-info"; } 2>/dev/null | sha256sum | cut -d' ' -f1; }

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

# 2. Which Qt. Asked for (--qt6/--qt5), else the venv's current one, else
#    detected: the first that this system can use, in this order:
#      Qt6, Qt5 from PyQt's ready-made packages (if one fits this system and
#      Qt's X11 libraries are all there), then Qt6, Qt5 built against the
#      distro's own Qt (systems without fitting ready-made packages).
qt_libs_ok() {   # does the venv's Qt find all its system libraries?
    PYTHONPATH="$PWD" "$venv/bin/python" -m brightness_controller_linux.deps qt-missing-libs "$1"
}
setup_venv() {   # setup_venv qt: rebuild the venv with that Qt
    local q=$1
    log "setting up $venv with $(module_of "$q") ($(scripts/install_qt.sh --kind "$q" 2>/dev/null || echo '?'))"
    if [[ -d "$venv" ]]; then
        find "$venv" -mindepth 1 -maxdepth 1 ! -name python ! -name qt-wheels -exec rm -rf {} +
    fi
    "$py" -m venv "$venv"
    # Dependencies: the exact versions in requirements-$q.lock, every file
    # checked against its recorded hash; uv if available (faster), else pip.
    scripts/install_qt.sh "$venv/bin/python" "$q" || return 1
    # The app itself: link this folder into the venv (what an editable install
    # does, without downloading a build backend).
    local site
    site=$("$venv/bin/python" -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
    echo "$PWD" > "$site/brightness_controller_linux_local.pth"
    stamp "$q" > "$stampfile"
    echo "$q ${BC_QT_KIND:-$(scripts/install_qt.sh --kind "$q")}" > "$qtfile"
    venv_ok "$q"
}

current="" current_kind=""
[[ -f $qtfile ]] && read -r current current_kind < "$qtfile"
if [[ $qt_request == qt6 || $qt_request == qt5 ]]; then
    qt=$qt_request
    if ! scripts/install_qt.sh --kind "$qt" >/dev/null; then
        log "can't use $(module_of "$qt") here (see above)"; exit 1
    fi
    venv_ok "$qt" || setup_venv "$qt" || { log "couldn't set up $(module_of "$qt")"; exit 1; }
elif [[ -z $qt_request && ( $current == qt6 || $current == qt5 ) ]]; then
    qt=$current
    [[ -n ${current_kind:-} ]] && export BC_QT_KIND=$current_kind
    venv_ok "$qt" || setup_venv "$qt" || { log "couldn't set up $(module_of "$qt")"; exit 1; }
else
    qt="" fallback=""
    for kind in wheel system; do
        for q in qt6 qt5; do
            export BC_QT_KIND=$kind
            if ! why=$(scripts/install_qt.sh --kind "$q" 2>&1 >/dev/null); then
                [[ $kind == wheel ]] && log "${why}"
                continue
            fi
            if ! { venv_ok "$q" || setup_venv "$q"; }; then
                log "couldn't set up $(module_of "$q") ($kind); trying the next"
                continue
            fi
            if missing=$(qt_libs_ok "$q"); then
                qt=$q; break 2
            fi
            log "${q^^} needs system libraries that aren't installed:"
            echo "$missing" >&2
            fallback=${fallback:-$q $kind}
        done
    done
    if [[ -z $qt ]]; then
        [[ -n $fallback ]] || { log "no Qt can be used on this system (see above)"; exit 1; }
        read -r qt BC_QT_KIND <<< "$fallback"
        export BC_QT_KIND
        venv_ok "$qt" || setup_venv "$qt" || exit 1
        log "using ${qt^^} anyway: install the libraries above"
    elif [[ $qt == qt5 ]]; then
        log "using Qt5 (Qt6 can't be used here, see above)"
    fi
fi
[[ $setup_only == true ]] && log "ready (${qt^^})"

$setup_only && exit 0

# 4. Run.
if [[ "$cmd" == brightness-reset ]]; then
    exec "$venv/bin/python" -m brightness_controller_linux.reset "$@"
fi
exec "$venv/bin/python" -m brightness_controller_linux.init "$@"
