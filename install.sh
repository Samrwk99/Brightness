#!/usr/bin/env bash
# Install Brightness Controller (X11) as a native package.
#
#   ./install.sh                 build if needed, package it, install it
#   ./install.sh --uninstall     remove it (your settings are kept)
#
# Options:
#   --yes                  don't ask; DDC and autostart stay off unless asked for
#   --ddc | --no-ddc       set up Direct Control (DDC): ddcutil + i2c access
#   --autostart | --no-autostart   start in the tray when you log in
#   --generic              skip the native package; copy into /usr/local instead
#
# Run as your normal user: it uses sudo for the steps that need root.
#
# Native packages (dependencies, upgrades and uninstall handled by the package
# manager) for these families and their derivatives:
#   debian (Debian, Ubuntu, Mint, Pop!_OS, ...)   .deb  -> apt
#   arch   (Arch, Manjaro, EndeavourOS, ...)      pkg   -> pacman
#   fedora (Fedora, Nobara, RHEL-likes, ...)      .rpm  -> dnf
#   opensuse (Tumbleweed, Leap, ...)              .rpm  -> zypper
# Anything else gets the generic install: files in /usr/local, dependencies
# checked and listed (native support for Gentoo, Slackware, Alpine, NixOS and
# Void is planned).
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

NAME=$(sed -n 's/^PACKAGE = "\(.*\)"/\1/p' brightness_controller_linux/deps.py)
VERSION=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' brightness_controller_linux/deps.py)
RELEASE=1
MAINTAINER="Samrwk99"
SUMMARY="Brightness and colour control for X11 monitors"
DESCRIPTION="Control the brightness, colour and colour temperature of every monitor
in use on X11, with optional hardware brightness over DDC/CI (ddcutil).
Based on Brightness Controller by Amit (LordAmit)."
URL="https://github.com/LordAmit/Brightness"
CMD=brightness-controller
OLD=brightness-controller          # upstream package this one replaces
DDC_NOTE="hardware brightness for external monitors (DDC/CI), 1.2 or newer"

log() { echo "[install.sh] $*" >&2; }
warn() { echo "[install.sh] warning: $*" >&2; }
die() { echo "[install.sh] error: $*" >&2; exit 1; }

# ---------------------------------------------------------------- options
action=install yes=false ddc=ask autostart=ask force_generic=false
for arg in "$@"; do
    case "$arg" in
        --uninstall) action=uninstall ;;
        --yes|-y) yes=true ;;
        --ddc) ddc=yes ;;
        --no-ddc) ddc=no ;;
        --autostart) autostart=yes ;;
        --no-autostart) autostart=no ;;
        --generic) force_generic=true ;;
        -h|--help) sed -n '2,26p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) die "unknown option: $arg (see --help)" ;;
    esac
done
[[ -t 0 ]] || yes=true            # no terminal to answer questions

ask() {   # ask "question" -> 0 for yes. Default no.
    $yes && return 1
    local a
    read -r -p "$1 [y/N] " a
    [[ "$a" =~ ^[Yy] ]]
}

[[ $EUID -ne 0 ]] || die "run this as your normal user; it uses sudo when needed"
command -v sudo >/dev/null || die "sudo is needed to install system packages"

# ---------------------------------------------------------------- distro
detect_family() {
    local ids=""
    if [[ -r /etc/os-release ]]; then
        ids=$(. /etc/os-release; echo "${ID:-} ${ID_LIKE:-}")
    fi
    [[ -f /etc/slackware-version ]] && ids="$ids slackware"
    for id in $ids; do
        case "$id" in
            debian|ubuntu) echo debian; return ;;
            arch|archlinux) echo arch; return ;;
            fedora|rhel|centos) echo fedora; return ;;
            opensuse*|suse|sles|sled) echo opensuse; return ;;
            gentoo|slackware|alpine|nixos|void) echo "planned:$id"; return ;;
        esac
    done
    echo other
}
family=$(detect_family)
case "$family" in
    debian) command -v apt-get >/dev/null && command -v dpkg-deb >/dev/null || family=other ;;
    arch) command -v pacman >/dev/null || family=other ;;
    fedora) command -v dnf >/dev/null || family=other ;;
    opensuse) command -v zypper >/dev/null || family=other ;;
esac
if [[ $family == planned:* ]]; then
    log "${family#planned:}: native packages are planned; using the generic install"
    family=other
fi
$force_generic && family=other
log "distro family: $family"

pm_yes=()
$yes && case "$family" in
    debian|fedora) pm_yes=(-y) ;;
    arch) pm_yes=(--noconfirm) ;;
    opensuse) pm_yes=(-n) ;;
esac

# Install packages from the distro's repositories (only those missing).
pm_install() {
    local missing=() p
    case "$family" in
        debian)
            for p in "$@"; do
                dpkg-query -W -f='${Status}' "$p" 2>/dev/null | grep -q "ok installed" || missing+=("$p")
            done
            ((${#missing[@]})) || return 0
            sudo apt-get update -qq || true
            sudo apt-get install "${pm_yes[@]}" "${missing[@]}" ;;
        arch)
            mapfile -t missing < <(pacman -T "$@" || true)
            ((${#missing[@]})) || return 0
            sudo pacman -S --needed "${pm_yes[@]}" "${missing[@]}" ;;
        fedora)
            for p in "$@"; do rpm -q --whatprovides "$p" >/dev/null 2>&1 || missing+=("$p"); done
            ((${#missing[@]})) || return 0
            sudo dnf install "${pm_yes[@]}" "${missing[@]}" ;;
        opensuse)
            for p in "$@"; do rpm -q --whatprovides "$p" >/dev/null 2>&1 || missing+=("$p"); done
            ((${#missing[@]})) || return 0
            sudo zypper "${pm_yes[@]}" install "${missing[@]}" ;;
        *) return 1 ;;
    esac
}

pkg_installed() {
    case "$family" in
        debian) dpkg-query -W -f='${Status}' "$1" 2>/dev/null | grep -q "ok installed" ;;
        arch) pacman -Q "$1" >/dev/null 2>&1 ;;
        fedora|opensuse) rpm -q "$1" >/dev/null 2>&1 ;;
        *) return 1 ;;
    esac
}

# Package lists live in deps.py (one place); read them without needing Python.
deps_list() {   # deps_list RUNTIME_PACKAGES|SOURCE_PACKAGES <family>
    awk -v dict="$1 = {" -v key="\"$2\": [" '
        index($0, dict) == 1 { indict = 1; next }
        indict && /^}/ { exit }
        indict && index($0, key) { grab = 1; sub(/^[^[]*\[/, "") }
        grab {
            line = $0
            while (match(line, /"[^"]+"/)) {
                print substr(line, RSTART + 1, RLENGTH - 2)
                line = substr(line, RSTART + RLENGTH)
            }
            if (index($0, "]")) exit
        }' brightness_controller_linux/deps.py
}

GENERIC_PREFIX=/usr/local
GENERIC_MANIFEST=$GENERIC_PREFIX/lib/$NAME/.installed-files
AUTOSTART_FILE=${XDG_CONFIG_HOME:-$HOME/.config}/autostart/$CMD.desktop

# ---------------------------------------------------------------- uninstall
if [[ $action == uninstall ]]; then
    removed=false
    if pkg_installed "$NAME"; then
        log "removing the $NAME package"
        case "$family" in
            debian) sudo apt-get remove "${pm_yes[@]}" "$NAME" ;;
            arch) sudo pacman -R "${pm_yes[@]}" "$NAME" ;;
            fedora) sudo dnf remove "${pm_yes[@]}" "$NAME" ;;
            opensuse) sudo zypper "${pm_yes[@]}" remove "$NAME" ;;
        esac
        removed=true
    fi
    if [[ -f $GENERIC_MANIFEST ]]; then
        log "removing the generic install from $GENERIC_PREFIX"
        while read -r f; do sudo rm -f -- "$f"; done < "$GENERIC_MANIFEST"
        sudo rm -rf -- "$GENERIC_PREFIX/lib/$NAME"
        removed=true
    fi
    if [[ -f $AUTOSTART_FILE ]]; then
        rm -f "$AUTOSTART_FILE"
        log "removed autostart entry"
    fi
    $removed && log "uninstalled (settings in ~/.config/brightness_controller kept)" \
             || log "$NAME is not installed"
    exit 0
fi

# ---------------------------------------------------------------- X11
x_server=""
for c in Xorg X /usr/lib/xorg/Xorg /usr/libexec/Xorg /usr/lib/Xorg /usr/bin/Xorg; do
    if command -v "$c" >/dev/null 2>&1 || [[ -x $c ]]; then x_server=$c; break; fi
done
[[ -n $x_server ]] || die "no X server (Xorg) is installed. Brightness Controller \
only works with X11, so there is nothing to install it for."
if [[ ${XDG_SESSION_TYPE:-} == wayland || -n ${WAYLAND_DISPLAY:-} ]]; then
    warn "this is a Wayland session: the app only works when you log into an X11 session"
elif [[ -z ${DISPLAY:-} ]]; then
    warn "not in a graphical X11 session right now; the app will work once you log into one"
fi

# ---------------------------------------------------------------- build
case "$family" in
    debian) build_deps=(build-essential pkg-config libssl-dev zlib1g-dev liblzma-dev
                        libbz2-dev libffi-dev libsqlite3-dev libreadline-dev uuid-dev
                        binutils curl) ;;
    arch) build_deps=(base-devel openssl zlib xz bzip2 libffi sqlite readline binutils curl) ;;
    fedora) build_deps=(gcc make pkgconf-pkg-config openssl-devel zlib-devel xz-devel
                        bzip2-devel libffi-devel sqlite-devel readline-devel libuuid-devel
                        binutils curl rpm-build) ;;
    opensuse) build_deps=(gcc make pkg-config libopenssl-devel zlib-devel xz-devel
                          libbz2-devel libffi-devel sqlite3-devel readline-devel
                          libuuid-devel binutils curl rpm-build) ;;
    *) build_deps=() ;;
esac
# Qt's X11 libraries are needed to build: the build bundles them into the app.
mapfile -t qt_deps < <(deps_list SOURCE_PACKAGES "$family")
if ((${#build_deps[@]})); then
    log "checking build tools and Qt's X11 libraries"
    pm_install "${build_deps[@]}" "${qt_deps[@]}" || die "couldn't install the build tools"
fi

log "building (reuses the last build if nothing changed)"
./build.sh --onedir --if-needed
app_dir=dist/onedir/brightness-controller
[[ -x $app_dir/brightness-controller ]] || die "build output missing"

# ---------------------------------------------------------------- staging
stage=build/pkgroot
rm -rf "$stage"
mkdir -p "$stage/usr/lib/$NAME" "$stage/usr/bin" "$stage/usr/share/applications" \
         "$stage/usr/share/icons/hicolor/scalable/apps" "$stage/usr/share/licenses/$NAME" \
         "$stage/usr/share/doc/$NAME"
cp -a "$app_dir/." "$stage/usr/lib/$NAME/"
ln -s "../lib/$NAME/brightness-controller" "$stage/usr/bin/$CMD"
cp brightness_controller_linux/icons/brightness-controller.svg \
   "$stage/usr/share/icons/hicolor/scalable/apps/$CMD.svg"
cp LICENSE.md gpl.txt "$stage/usr/share/licenses/$NAME/"
cp README.md "$stage/usr/share/doc/$NAME/"
cat > "$stage/usr/share/applications/$CMD.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Brightness Controller
GenericName=Display Brightness
Comment=Control brightness and colour of your monitors (X11)
Exec=$CMD
Icon=$CMD
Terminal=false
Categories=Settings;HardwareSettings;Utility;
Keywords=brightness;gamma;monitor;display;xrandr;ddc;night;
StartupNotify=true
EOF
chmod -R u+rwX,go+rX,go-w "$stage"

# Runtime dependencies for this family (single list in deps.py).
mapfile -t runtime_deps < <(deps_list RUNTIME_PACKAGES "$family")

arch=$(uname -m)
pkgdir=dist/pkg
mkdir -p "$pkgdir"

# ---------------------------------------------------------------- packages
build_deb() {
    local debarch root=build/deb/$NAME out
    debarch=$(dpkg --print-architecture)
    rm -rf build/deb && mkdir -p "$root"
    cp -a "$stage/." "$root/"
    mkdir -p "$root/usr/share/doc/$NAME"
    printf 'Brightness Controller (X11) %s\nLicense: GPL-3.0-or-later (see /usr/share/licenses/%s)\n' \
        "$VERSION" "$NAME" > "$root/usr/share/doc/$NAME/copyright"
    mkdir -p "$root/DEBIAN"
    local depends
    depends=$(IFS=,; echo "${runtime_deps[*]}" | sed 's/,/, /g')
    cat > "$root/DEBIAN/control" <<EOF
Package: $NAME
Version: $VERSION-$RELEASE
Architecture: $debarch
Maintainer: $MAINTAINER
Installed-Size: $(du -sk "$root/usr" | cut -f1)
Depends: $depends
Suggests: ddcutil (>= 1.2)
Conflicts: $OLD
Replaces: $OLD
Section: utils
Priority: optional
Homepage: $URL
Description: $SUMMARY
$(echo "$DESCRIPTION" | sed 's/^/ /')
EOF
    out="$pkgdir/${NAME}_${VERSION}-${RELEASE}_${debarch}.deb"
    dpkg-deb --root-owner-group --build "$root" "$out" >/dev/null
    echo "$out"
}

build_arch() {
    local dir=build/arch
    rm -rf "$dir" && mkdir -p "$dir"
    local deps_q
    deps_q=$(printf "'%s' " "${runtime_deps[@]}")
    cat > "$dir/PKGBUILD" <<EOF
pkgname=$NAME
pkgver=$VERSION
pkgrel=$RELEASE
pkgdesc="$SUMMARY"
arch=('$arch')
url="$URL"
license=('GPL-3.0-or-later')
depends=($deps_q)
optdepends=('ddcutil: $DDC_NOTE')
conflicts=('$OLD')
replaces=('$OLD')
options=('!strip' '!debug' '!lto' '!emptydirs')
package() {
    cp -a "$PWD/$stage/." "\$pkgdir/"
}
EOF
    ( cd "$dir" && PKGDEST="$PWD/../../$pkgdir" BUILDDIR="$PWD/work" \
        makepkg --force --nodeps --noconfirm >/dev/null 2>"$PWD/makepkg.log" ) ||
        { cat "$dir/makepkg.log" >&2; die "makepkg failed"; }
    ls -t "$pkgdir"/"$NAME-$VERSION-$RELEASE-$arch".pkg.tar.* | head -1
}

build_rpm() {
    local top=$PWD/build/rpm
    rm -rf "$top" && mkdir -p "$top"/{SPECS,RPMS,BUILD,BUILDROOT}
    local requires="" d
    for d in "${runtime_deps[@]}"; do requires+="Requires: $d"$'\n'; done
    cat > "$top/SPECS/$NAME.spec" <<EOF
%global debug_package %{nil}
%global __os_install_post %{nil}
%global __brp_check_rpaths %{nil}
%define _build_id_links none
Name:           $NAME
Version:        $VERSION
Release:        $RELEASE
Summary:        $SUMMARY
License:        GPL-3.0-or-later
URL:            $URL
AutoReqProv:    no
${requires}Suggests:       ddcutil >= 1.2
Conflicts:      $OLD
Obsoletes:      $OLD < 3

%description
$DESCRIPTION

%install
cp -a $PWD/$stage/. %{buildroot}/

%files
/usr/lib/$NAME
/usr/bin/$CMD
/usr/share/applications/$CMD.desktop
/usr/share/icons/hicolor/scalable/apps/$CMD.svg
/usr/share/licenses/$NAME
/usr/share/doc/$NAME
EOF
    rpmbuild -bb --quiet --define "_topdir $top" "$top/SPECS/$NAME.spec" \
        >"$top/rpmbuild.log" 2>&1 || { cat "$top/rpmbuild.log" >&2; die "rpmbuild failed"; }
    local rpm
    rpm=$(find "$top/RPMS" -name "$NAME-$VERSION-$RELEASE*.rpm" | head -1)
    cp "$rpm" "$pkgdir/"
    echo "$pkgdir/$(basename "$rpm")"
}

# ---------------------------------------------------------------- install
installed_cmd=/usr/bin/$CMD
case "$family" in
    debian)
        pkg=$(build_deb); log "built $pkg"
        sudo apt-get install --reinstall "${pm_yes[@]}" "./$pkg" ;;
    arch)
        pkg=$(build_arch); log "built $pkg"
        sudo pacman -U "${pm_yes[@]}" "$pkg" ;;
    fedora)
        pkg=$(build_rpm); log "built $pkg"
        if rpm -q "$NAME-$VERSION-$RELEASE" >/dev/null 2>&1; then
            sudo dnf reinstall "${pm_yes[@]}" "./$pkg"
        else
            sudo dnf install "${pm_yes[@]}" "./$pkg"
        fi
        log "optional: ddcutil ($DDC_NOTE)" ;;
    opensuse)
        pkg=$(build_rpm); log "built $pkg"
        if rpm -q "$NAME-$VERSION-$RELEASE" >/dev/null 2>&1; then
            sudo zypper "${pm_yes[@]}" install --force --allow-unsigned-rpm "./$pkg"
        else
            sudo zypper "${pm_yes[@]}" install --allow-unsigned-rpm "./$pkg"
        fi
        log "optional: ddcutil ($DDC_NOTE)" ;;
    other)
        installed_cmd=$GENERIC_PREFIX/bin/$CMD
        log "installing into $GENERIC_PREFIX"
        sudo rm -rf "$GENERIC_PREFIX/lib/$NAME"
        sudo mkdir -p "$GENERIC_PREFIX"
        sudo cp -R --preserve=mode,timestamps,links "$stage/usr/." "$GENERIC_PREFIX/"
        sudo chown -R root:root "$GENERIC_PREFIX/lib/$NAME" "$GENERIC_PREFIX/bin/$CMD" \
            "$GENERIC_PREFIX/share/applications/$CMD.desktop" \
            "$GENERIC_PREFIX/share/icons/hicolor/scalable/apps/$CMD.svg" \
            "$GENERIC_PREFIX/share/licenses/$NAME" "$GENERIC_PREFIX/share/doc/$NAME"
        (cd "$stage/usr" && find . ! -type d | sed "s|^\.|$GENERIC_PREFIX|") |
            grep -v "^$GENERIC_PREFIX/lib/$NAME/" | sudo tee "$GENERIC_MANIFEST" >/dev/null
        log "optional: ddcutil ($DDC_NOTE)"
        command -v update-desktop-database >/dev/null &&
            sudo update-desktop-database -q "$GENERIC_PREFIX/share/applications" || true ;;
esac

# ---------------------------------------------------------------- verify
log "checking the installed app"
set +e
"$installed_cmd" --check
rc=$?
set -e
case $rc in
    0) ;;
    2) log "installed; start it from an X11 session" ;;
    *) if [[ $family == other ]]; then
           die "installed, but some dependencies above are missing: install them with your package manager"
       else
           die "installed, but dependencies are missing (see above)"
       fi ;;
esac

# ---------------------------------------------------------------- DDC
setup_ddc() {
    if [[ $family == other ]]; then
        log "install ddcutil (1.2 or newer) with your package manager, then:"
        log "  sudo modprobe i2c-dev; echo i2c-dev | sudo tee /etc/modules-load.d/i2c-dev.conf"
        return
    fi
    pm_install ddcutil || { warn "couldn't install ddcutil"; return; }
    local v
    v=$(ddcutil --version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+' | head -1)
    if [[ -n $v ]] && [[ "$(printf '%s\n1.2\n' "$v" | sort -V | head -1)" != 1.2 ]]; then
        warn "ddcutil $v is older than 1.2: Direct Control stays disabled until it's updated"
    fi
    echo i2c-dev | sudo tee /etc/modules-load.d/i2c-dev.conf >/dev/null
    sudo modprobe i2c-dev 2>/dev/null || warn "couldn't load i2c-dev now; it loads on next boot"
    local devs=(/dev/i2c-*) ok=false d
    for d in "${devs[@]}"; do [[ -r $d && -w $d ]] && ok=true && break; done
    if ! $ok && [[ -e ${devs[0]} ]]; then
        getent group i2c >/dev/null || sudo groupadd --system i2c
        if [[ ! -e /etc/udev/rules.d/45-ddc-i2c.rules ]] &&
           ! grep -rqs 'i2c' /usr/lib/udev/rules.d/*ddcutil* /lib/udev/rules.d/*ddcutil*; then
            echo 'KERNEL=="i2c-[0-9]*", GROUP="i2c", MODE="0660"' |
                sudo tee /etc/udev/rules.d/45-ddc-i2c.rules >/dev/null
            sudo udevadm control --reload-rules 2>/dev/null || true
            sudo udevadm trigger --subsystem-match=i2c-dev 2>/dev/null || true
        fi
        sudo usermod -aG i2c "$USER"
        log "added you to the 'i2c' group: log out and back in for DDC to work"
    fi
    log "DDC set up"
}
case "$ddc" in
    yes) setup_ddc ;;
    ask) if ask "Set up Direct Control (DDC) for external monitors? (installs ddcutil, enables i2c access)"; then
             setup_ddc
         fi ;;
esac

# ---------------------------------------------------------------- autostart
want_autostart=false
case "$autostart" in
    yes) want_autostart=true ;;
    ask) ask "Start Brightness Controller in the tray when you log in?" && want_autostart=true ;;
esac
if $want_autostart; then
    mkdir -p "$(dirname "$AUTOSTART_FILE")"
    cat > "$AUTOSTART_FILE" <<EOF
[Desktop Entry]
Type=Application
Name=Brightness Controller
Comment=Start Brightness Controller in the system tray
Exec=$installed_cmd --tray
Icon=$CMD
Terminal=false
X-GNOME-Autostart-enabled=true
EOF
    log "autostart enabled ($AUTOSTART_FILE)"
elif [[ $autostart == no && -f $AUTOSTART_FILE ]]; then
    rm -f "$AUTOSTART_FILE"
    log "autostart disabled"
fi

log "done: $NAME $VERSION installed. Start it from your menu or run: $CMD"
