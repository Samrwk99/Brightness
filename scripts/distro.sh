# shellcheck shell=bash
# Distro detection and package handling, shared by install.sh, run.sh and
# scripts/install_python.sh (source it; bash only).
#
# Families (each covers its derivatives, found through ID/ID_LIKE in
# /etc/os-release, or else by the package manager present):
#   debian     Debian, Ubuntu, Mint, Pop!_OS, elementary, Zorin, Kali, MX,
#              Devuan, Raspberry Pi OS, deepin, PureOS, ...        apt / dpkg
#   arch       Arch, Manjaro, EndeavourOS, Garuda, Artix, CachyOS, ... pacman
#   fedora     Fedora, Nobara, Ultramarine, RHEL, CentOS Stream, Rocky,
#              AlmaLinux, Oracle Linux, Amazon Linux, ...            dnf / rpm
#   opensuse   Tumbleweed, Leap, Slowroll, SLES, GeckoLinux, ...  zypper / rpm
#   gentoo     Gentoo, Calculate, Funtoo, Redcore, ...                 portage
#   slackware  Slackware, Salix, Slackel, Porteus, ...                 pkgtools
#   alpine     Alpine, postmarketOS, ...                                   apk
#   nixos      NixOS                                                       nix
#   void       Void (glibc and musl)                                      xbps
#   other      anything else: generic install into /usr/local

detect_family() {
    local ids="" id f
    for f in ${BC_OS_RELEASE:-/etc/os-release /usr/lib/os-release}; do
        if [[ -r $f ]]; then
            ids=$(. "$f"; echo "${ID:-} ${ID_LIKE:-}")
            break
        fi
    done
    ids=${ids,,}
    for id in $ids; do
        case "$id" in
            debian|ubuntu|linuxmint|pop|elementary|zorin|kali|raspbian|devuan|\
            mx|deepin|pureos|neon|parrot|tails|peppermint|bodhi|lmde)
                echo debian; return ;;
            arch|archlinux|archarm|manjaro|manjaro-arm|endeavouros|garuda|artix|\
            cachyos|arcolinux|archcraft|rebornos|blendos|steamos)
                echo arch; return ;;
            fedora|rhel|centos|rocky|almalinux|ol|nobara|ultramarine|amzn|\
            fedora-asahi-remix|qubes|risios|eurolinux|navy|circle)
                echo fedora; return ;;
            opensuse|opensuse-*|suse|sles|sled|sle-micro|geckolinux)
                echo opensuse; return ;;
            gentoo|calculate|funtoo|redcore|pentoo|chromeos)
                echo gentoo; return ;;
            slackware|salix|slackel|porteus|absolutelinux|zenwalk)
                echo slackware; return ;;
            alpine|postmarketos)
                echo alpine; return ;;
            nixos)
                echo nixos; return ;;
            void)
                echo void; return ;;
        esac
    done
    # Unknown name: go by the package manager.
    [[ -f /etc/slackware-version ]] && { echo slackware; return; }
    [[ -f /etc/alpine-release ]] && { echo alpine; return; }
    [[ -d /etc/nixos || -e /run/current-system/nixos-version ]] && { echo nixos; return; }
    command -v apt-get >/dev/null && command -v dpkg >/dev/null && { echo debian; return; }
    command -v pacman >/dev/null && { echo arch; return; }
    command -v zypper >/dev/null && { echo opensuse; return; }
    command -v dnf >/dev/null && { echo fedora; return; }
    command -v emerge >/dev/null && { echo gentoo; return; }
    command -v installpkg >/dev/null && { echo slackware; return; }
    command -v apk >/dev/null && { echo alpine; return; }
    command -v xbps-install >/dev/null && { echo void; return; }
    echo other
}

# The package tools a family needs; if they're missing it's treated as "other".
family_tools_ok() {
    case "$1" in
        debian) command -v apt-get >/dev/null && command -v dpkg-deb >/dev/null ;;
        arch) command -v pacman >/dev/null && command -v makepkg >/dev/null ;;
        fedora) command -v dnf >/dev/null && command -v rpm >/dev/null ;;
        opensuse) command -v zypper >/dev/null && command -v rpm >/dev/null ;;
        gentoo) command -v emerge >/dev/null && command -v ebuild >/dev/null ;;
        slackware) command -v installpkg >/dev/null && command -v makepkg >/dev/null ;;
        alpine) command -v apk >/dev/null ;;
        nixos) command -v nix-env >/dev/null && command -v nix-shell >/dev/null ;;
        void) command -v xbps-install >/dev/null && command -v xbps-create >/dev/null ;;
        *) return 1 ;;
    esac
}

is_musl() {
    if command -v getconf >/dev/null && getconf GNU_LIBC_VERSION >/dev/null 2>&1; then
        return 1
    fi
    compgen -G '/lib/ld-musl-*' >/dev/null || compgen -G '/usr/lib/ld-musl-*' >/dev/null
}

version_ge() {   # version_ge 2.39 2.34
    [[ "$(printf '%s\n%s\n' "$2" "$1" | sort -V | head -1)" == "$2" ]]
}

# Is there a ready-made PyQt package (wheel) for this Qt that fits this system?
# Detected by deps.py from uv.lock and what this Python accepts (needs the
# project's Python in .venv/python). Prints the reason if not.
qt_wheels_ok() {   # qt_wheels_ok qt6|qt5
    local root
    root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
    PYTHONPATH="$root" "$root/.venv/python/bin/python3.15" \
        -m brightness_controller_linux.deps qt-supported "$1"
}

# Run a command as root: sudo, or doas (Alpine, some Void/Gentoo setups).
as_root() {
    if [[ $EUID -eq 0 ]]; then "$@"
    elif command -v sudo >/dev/null; then sudo "$@"
    elif command -v doas >/dev/null; then doas "$@"
    else echo "need sudo or doas to run: $*" >&2; return 127
    fi
}
have_root_tool() { [[ $EUID -eq 0 ]] || command -v sudo >/dev/null || command -v doas >/dev/null; }

# Packages needed to build Python (scripts/install_python.sh) and package the app.
build_packages() {
    case "$1" in
        debian) echo build-essential pkg-config libssl-dev zlib1g-dev liblzma-dev \
                     libbz2-dev libffi-dev libsqlite3-dev libreadline-dev uuid-dev \
                     binutils curl ;;
        arch) echo base-devel openssl zlib xz bzip2 libffi sqlite readline binutils curl ;;
        fedora) echo gcc make pkgconf-pkg-config openssl-devel zlib-devel xz-devel \
                     bzip2-devel libffi-devel sqlite-devel readline-devel libuuid-devel \
                     binutils curl rpm-build ;;
        opensuse) echo gcc make pkg-config libopenssl-devel zlib-devel xz-devel \
                       libbz2-devel libffi-devel sqlite3-devel readline-devel \
                       libuuid-devel binutils curl rpm-build ;;
        gentoo) echo sys-devel/gcc dev-build/make virtual/pkgconfig dev-libs/openssl \
                     sys-libs/zlib app-arch/xz-utils app-arch/bzip2 dev-libs/libffi \
                     dev-db/sqlite sys-libs/readline sys-apps/util-linux \
                     sys-devel/binutils net-misc/curl ;;
        slackware) echo gcc make pkg-config openssl zlib xz bzip2 libffi sqlite \
                        readline util-linux binutils elfutils curl ;;
        alpine) echo build-base pkgconf openssl-dev zlib-dev xz-dev bzip2-dev \
                     libffi-dev sqlite-dev readline-dev util-linux-dev linux-headers \
                     binutils curl abuild ;;
        void) echo base-devel pkg-config openssl-devel zlib-devel liblzma-devel \
                   bzip2-devel libffi-devel sqlite-devel readline-devel \
                   libuuid-devel binutils curl ;;
        nixos) echo gcc gnumake pkg-config openssl zlib xz bzip2 libffi sqlite \
                    readline libuuid binutils curl patchelf getconf glibc.bin ;;
    esac
}

# Is a package installed? (by its name in that family's repositories)
pkg_installed() {   # pkg_installed family name
    local fam=$1 p=$2
    case "$fam" in
        debian) dpkg-query -W -f='${Status}' "$p" 2>/dev/null | grep -q "ok installed" ;;
        arch) pacman -T "$p" >/dev/null 2>&1 ;;
        fedora|opensuse) rpm -q --whatprovides "$p" >/dev/null 2>&1 ;;
        gentoo) compgen -G "/var/db/pkg/${p}-[0-9]*" >/dev/null ;;
        slackware) ls /var/log/packages/ 2>/dev/null | grep -qE "^${p//+/\\+}-[^-]+-[^-]+-[^-]+$" ;;
        alpine) apk info -e "$p" >/dev/null 2>&1 ;;
        void) xbps-query "$p" >/dev/null 2>&1 ;;
        nixos) return 0 ;;       # provided by the build shell, nothing to install
        *) return 1 ;;
    esac
}

# The command a user would run to install packages (for messages).
install_command() {   # install_command family pkg...
    local fam=$1; shift
    case "$fam" in
        debian) echo "sudo apt-get install $*" ;;
        arch) echo "sudo pacman -S --needed $*" ;;
        fedora) echo "sudo dnf install $*" ;;
        opensuse) echo "sudo zypper install $*" ;;
        gentoo) echo "sudo emerge --noreplace $*" ;;
        slackware) echo "sudo slackpkg install $*" ;;
        alpine) echo "doas apk add $*" ;;
        void) echo "sudo xbps-install -S $*" ;;
        nixos) echo "nix-shell -p $*" ;;
        *) echo "install with your package manager: $*" ;;
    esac
}

# Install the packages that aren't installed yet. PM_YES=true: don't ask.
# Gentoo: --oneshot (build tools aren't added to your world set).
pm_install() {   # pm_install family pkg...
    local fam=$1; shift
    local missing=() p yes=${PM_YES:-false}
    if [[ $fam == gentoo ]]; then
        missing=("$@")      # emerge decides: --noreplace, but --newuse rebuilds for USE changes
    else
        for p in "$@"; do pkg_installed "$fam" "$p" || missing+=("$p"); done
    fi
    ((${#missing[@]})) || return 0
    case "$fam" in
        debian)
            as_root apt-get update -qq || true
            as_root apt-get install $($yes && echo -y) "${missing[@]}" ;;
        arch) as_root pacman -S --needed $($yes && echo --noconfirm) "${missing[@]}" ;;
        fedora) as_root dnf install $($yes && echo -y) "${missing[@]}" ;;
        opensuse) as_root zypper $($yes && printf %s -n) install "${missing[@]}" ;;
        gentoo) as_root emerge --oneshot --noreplace --newuse --quiet-build=y \
                    $($yes && echo --ask=n || echo --ask) "${missing[@]}" ;;
        slackware)
            if command -v slackpkg >/dev/null; then
                as_root slackpkg -batch=on -default_answer=y update >/dev/null || true
                as_root slackpkg -batch=on -default_answer=y install "${missing[@]}"
                # slackpkg exits 0 even when it found nothing: check again
                for p in "${missing[@]}"; do pkg_installed "$fam" "$p" || return 1; done
            else
                echo "missing packages (install them, e.g. with slackpkg): ${missing[*]}" >&2
                return 1
            fi ;;
        alpine) as_root apk add "${missing[@]}" ;;
        void) as_root xbps-install -S $($yes && echo -y) "${missing[@]}" ;;
        *) return 1 ;;
    esac
}
