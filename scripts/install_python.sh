#!/usr/bin/env bash
# Download the pinned Python (.python-version) from python.org, verify it, and
# build it into PREFIX. run.sh calls this with PREFIX=.venv/python when setting
# up the venv; nothing needs to be downloaded or installed by hand.
#
#   scripts/install_python.sh PREFIX           build into PREFIX (skipped if valid)
#   scripts/install_python.sh --check PREFIX   exit 0 if PREFIX holds a valid build
#   scripts/install_python.sh --info           print the build settings line
#
# Source:  https://www.python.org/ftp/python/<version>/Python-<version>.tar.xz (HTTPS)
# Check:   SHA-256 pinned below, taken from the release that python.org's Sigstore
#          signature verifies. Add a line when you change .python-version.
# Build:   --enable-shared (needed by PyInstaller) with a relative rpath, so the
#          folder still works if the project is moved; --disable-test-modules
#          (skips Python's own test suite: faster, smaller). No root needed.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."

want=$(tr -d '[:space:]' < .python-version)
declare -A SHA256=(
    [3.15.3]=56662f9aa410e0477977b21dcda5f81884e5e0083c915e7259d2f4ccde4fb1a8
)
url="https://www.python.org/ftp/python/$want/Python-$want.tar.xz"
log() { echo "[python $want] $*" >&2; }

CONFIGURE_OPTS=(--enable-shared --disable-test-modules --with-ensurepip=install)
# Written to PREFIX/.build-info; a build with different settings is rebuilt.
INFO="python=$want options=${CONFIGURE_OPTS[*]} rpath=\$ORIGIN/../lib"

valid() {   # $1 = prefix
    [[ -x "$1/bin/python3.15" && "$(cat "$1/.build-info" 2>/dev/null)" == "$INFO" ]] &&
        "$1/bin/python3.15" -c 'import ssl, zlib, ctypes' 2>/dev/null
}

case "${1:-}" in
    --info) echo "$INFO"; exit 0 ;;
    --check) [[ $# -eq 2 ]] && valid "$2"; exit ;;
esac
[[ $# -eq 1 ]] || { echo "usage: $0 PREFIX | --check PREFIX | --info" >&2; exit 2; }
prefix=$1
py="$prefix/bin/python3.15"
if valid "$prefix"; then
    echo "$(readlink -f "$py")"; exit 0
fi
case "$(readlink -f "$prefix" 2>/dev/null || echo "$prefix")" in
    /|"$HOME"|/usr|/usr/local) log "refusing to build into $prefix"; exit 1 ;;
esac
if [[ -e "$prefix" ]]; then
    log "existing build in $prefix is outdated or broken: rebuilding"
    rm -rf "$prefix"
fi
mkdir -p "$prefix"
prefix=$(readlink -f "$prefix")
py="$prefix/bin/python3.15"

expected=${SHA256[$want]:-}
if [[ -z "$expected" ]]; then
    log "no pinned SHA-256 for $want in $0; add it before building"
    exit 1
fi

# ---------- build dependencies ----------
distro_cmd() {
    local id=""
    [[ -r /etc/os-release ]] && id=$(. /etc/os-release; echo "${ID:-} ${ID_LIKE:-}")
    case " $id " in
        *" arch "*|*" manjaro "*|*" endeavouros "*)
            echo "sudo pacman -S --needed base-devel openssl zlib xz bzip2 libffi sqlite readline mpdecimal" ;;
        *" debian "*|*" ubuntu "*)
            echo "sudo apt install -y build-essential pkg-config libssl-dev zlib1g-dev liblzma-dev libbz2-dev libffi-dev libsqlite3-dev libreadline-dev uuid-dev" ;;
        *" fedora "*|*" rhel "*|*" centos "*)
            echo "sudo dnf install -y gcc make pkgconf-pkg-config openssl-devel zlib-devel xz-devel bzip2-devel libffi-devel sqlite-devel readline-devel libuuid-devel" ;;
        *" opensuse"*|*" suse "*)
            echo "sudo zypper install -y gcc make pkg-config libopenssl-devel zlib-devel xz-devel libbz2-devel libffi-devel sqlite3-devel readline-devel libuuid-devel" ;;
        *) echo "" ;;
    esac
}

missing_deps() {
    local m=() h ffi_cflags=""
    command -v cc >/dev/null || m+=("C compiler")
    command -v make >/dev/null || m+=("make")
    command -v curl >/dev/null || command -v wget >/dev/null || m+=("curl or wget")
    if command -v cc >/dev/null; then
        command -v pkg-config >/dev/null && ffi_cflags=$(pkg-config --cflags libffi 2>/dev/null || true)
        for h in openssl/ssl.h zlib.h ffi.h lzma.h bzlib.h; do
            # shellcheck disable=SC2086
            printf '#include <%s>\n' "$h" | cc $ffi_cflags -E -x c - >/dev/null 2>&1 || m+=("$h")
        done
    fi
    echo "${m[*]}"
}

need=$(missing_deps)
if [[ -n "$need" ]]; then
    install_cmd=$(distro_cmd)
    log "missing build dependencies: $need"
    if [[ -n "$install_cmd" && -t 0 ]]; then
        read -r -p "Install them now with: $install_cmd ? [Y/n] " ans
        if [[ "${ans:-y}" =~ ^[Yy]$ ]]; then
            $install_cmd >&2
            need=$(missing_deps)
        fi
    fi
    if [[ -n "$need" ]]; then
        log "still missing: $need"
        [[ -n "$install_cmd" ]] && log "install them with: $install_cmd"
        exit 1
    fi
fi

# ---------- download + verify ----------
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
tarball="$work/Python-$want.tar.xz"
log "downloading $url"
if command -v curl >/dev/null; then
    curl -fL --proto '=https' --tlsv1.2 --progress-bar -o "$tarball" "$url"
else
    wget -q --show-progress --https-only -O "$tarball" "$url"
fi
if [[ "$(sha256sum "$tarball" | cut -d' ' -f1)" != "$expected" ]]; then
    log "download does not match the official SHA-256; refusing to build it"
    exit 1
fi
log "checksum OK"

# ---------- build ----------
tar -xf "$tarball" -C "$work"
cd "$work/Python-$want"
log "configuring"
./configure --prefix="$prefix" "${CONFIGURE_OPTS[@]}" \
    LDFLAGS='-Wl,-rpath,\$$ORIGIN/../lib' > "$work/configure.log" 2>&1 \
    || { tail -20 "$work/configure.log" >&2; exit 1; }
log "compiling with $(nproc) jobs (one time, a few minutes)"
make -j"$(nproc)" > "$work/make.log" 2>&1 || { tail -30 "$work/make.log" >&2; exit 1; }
log "installing into $prefix"
make install > "$work/install.log" 2>&1 || { tail -20 "$work/install.log" >&2; exit 1; }

"$py" -c 'import ssl, zlib, ctypes' || { log "build is missing ssl/zlib/ctypes"; exit 1; }
echo "$INFO" > "$prefix/.build-info"
log "built $("$py" -V)"
echo "$py"
