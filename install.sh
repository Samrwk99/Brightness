#!/usr/bin/env bash
# Install Brightness Controller (X11) as a native package of your distro.
#
#   ./install.sh                 build if needed, package it, install it
#   ./install.sh --uninstall     remove it (your settings are kept)
#
# Options:
#   --yes                  don't ask; DDC stays off unless --ddc is given
#   --ddc | --no-ddc       set up Direct Control (DDC): ddcutil + i2c access
#   --qt6 | --qt5          build with this Qt (default: Qt6, or Qt5 automatically
#                          where Qt6 can't be used)
#   --generic              skip the native package; copy into /usr/local instead
#
# Starting in the tray at login is a checkbox in the app itself.
#
# Run as your normal user: it uses sudo (or doas) for the steps that need root.
#
# Native packages, with dependencies, upgrades and removal handled by the
# package manager, for these families and their derivatives
# (full list in scripts/distro.sh):
#   debian     Debian, Ubuntu, Mint, Pop!_OS, ...       .deb  -> apt
#   arch       Arch, Manjaro, EndeavourOS, ...          pkg   -> pacman
#   fedora     Fedora, RHEL, Rocky, Alma, Nobara, ...   .rpm  -> dnf
#   opensuse   Tumbleweed, Leap, SLES, ...              .rpm  -> zypper
#   gentoo     Gentoo, Calculate, Funtoo, ...           ebuild in a local repo -> emerge
#   slackware  Slackware, Salix, ...                    .txz  -> upgradepkg/removepkg
#   alpine     Alpine, postmarketOS                     .apk  -> apk
#   nixos      NixOS                                    Nix package -> nix-env (your profile)
#   void       Void (glibc and musl)                    .xbps in a local repo -> xbps
# Anything else gets the generic install: files in /usr/local, dependencies
# checked and listed.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
# shellcheck source=scripts/distro.sh
source scripts/distro.sh

NAME=$(sed -n 's/^PACKAGE = "\(.*\)"/\1/p' brightness_controller_linux/deps.py)
VERSION=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' brightness_controller_linux/deps.py)
RELEASE=1
MAINTAINER="Samrwk99"
SUMMARY="Brightness and colour control for X11 monitors"
DESCRIPTION="Control the brightness, colour and colour temperature of every monitor
in use on X11, with optional hardware brightness over DDC/CI (ddcutil).
Based on Brightness Controller by Amit (LordAmit)."
URL="https://github.com/Samrwk99"
UPSTREAM_URL="https://github.com/LordAmit/Brightness"
CMD=brightness-controller
OLD=brightness-controller          # upstream package this one replaces
DDC_NOTE="hardware brightness for external monitors (DDC/CI), 1.2 or newer"
GENTOO_CAT=x11-misc

log() { echo "[install.sh] $*" >&2; }
warn() { echo "[install.sh] warning: $*" >&2; }
die() { echo "[install.sh] error: $*" >&2; exit 1; }

# ---------------------------------------------------------------- options
action=install yes=false ddc=ask force_generic=false qt_request=auto
for arg in "$@"; do
    case "$arg" in
        --uninstall) action=uninstall ;;
        --yes|-y) yes=true ;;
        --ddc) ddc=yes ;;
        --no-ddc) ddc=no ;;
        --qt6) qt_request=qt6 ;;
        --qt5) qt_request=qt5 ;;
        --generic) force_generic=true ;;
        -h|--help) sed -n '2,36p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) die "unknown option: $arg (see --help)" ;;
    esac
done
[[ -t 0 ]] || yes=true            # no terminal to answer questions
export PM_YES=$yes

ask() {   # ask "question" -> 0 for yes. Default no.
    $yes && return 1
    local a
    read -r -p "$1 [y/N] " a
    [[ "$a" =~ ^[Yy] ]]
}

[[ $EUID -ne 0 ]] || die "run this as your normal user; it uses sudo (or doas) when needed"

# ---------------------------------------------------------------- distro
family=$(detect_family)
detected=$family
if [[ $family != other ]] && ! family_tools_ok "$family"; then
    warn "$family: its package tools aren't all there; using the generic install"
    family=other
fi
$force_generic && family=other
if [[ $family == other && $detected != other ]]; then
    log "distro family: $detected (generic install)"
else
    log "distro family: $family"
fi
[[ $family == nixos ]] || have_root_tool || die "sudo or doas is needed to install system packages"

# NixOS: everything runs inside a build shell with the tools and libraries
# (nothing is installed system-wide; the package goes into your Nix profile).
if [[ $family == nixos && -z ${BC_IN_NIX_SHELL:-} && $action == install ]]; then
    log "entering the Nix build shell (packaging/nix/shell.nix; first time downloads the tools)"
    exec env BC_IN_NIX_SHELL=1 nix-shell packaging/nix/shell.nix --run "$(printf '%q ' "$0" "$@")"
fi

GENERIC_PREFIX=/usr/local
GENERIC_MANIFEST=$GENERIC_PREFIX/lib/$NAME/.installed-files
AUTOSTART_FILE=${XDG_CONFIG_HOME:-$HOME/.config}/autostart/$CMD.desktop
GENTOO_REPO=/var/db/repos/$NAME
GENTOO_REPOS_CONF=/etc/portage/repos.conf/$NAME.conf
GENTOO_USE=/etc/portage/package.use/$NAME
VOID_REPO=$PWD/dist/pkg/void

our_pkg_installed() {
    case "$family" in
        debian) dpkg-query -W -f='${Status}' "$NAME" 2>/dev/null | grep -q "ok installed" ;;
        arch) pacman -Q "$NAME" >/dev/null 2>&1 ;;
        fedora|opensuse) rpm -q "$NAME" >/dev/null 2>&1 ;;
        gentoo) compgen -G "/var/db/pkg/$GENTOO_CAT/$NAME-[0-9]*" >/dev/null ;;
        slackware) ls /var/log/packages/ 2>/dev/null | grep -qE "^$NAME-[^-]+-[^-]+-[^-]+$" ;;
        alpine) apk info -e "$NAME" >/dev/null 2>&1 ;;
        void) xbps-query "$NAME" >/dev/null 2>&1 ;;
        nixos) nix-env -q "$NAME" >/dev/null 2>&1 ;;
        *) return 1 ;;
    esac
}

# ---------------------------------------------------------------- uninstall
if [[ $action == uninstall ]]; then
    removed=false
    if our_pkg_installed; then
        log "removing the $NAME package"
        case "$family" in
            debian) as_root apt-get remove $($yes && echo -y) "$NAME" ;;
            arch) as_root pacman -R $($yes && echo --noconfirm) "$NAME" ;;
            fedora) as_root dnf remove $($yes && echo -y) "$NAME" ;;
            opensuse) as_root zypper $($yes && printf %s -n) remove "$NAME" ;;
            gentoo) as_root emerge --unmerge $($yes && echo --ask=n || echo --ask) "$GENTOO_CAT/$NAME"
                    as_root emerge --deselect "$GENTOO_CAT/$NAME" >/dev/null 2>&1 || true ;;
            slackware) as_root removepkg "$NAME" >/dev/null ;;
            alpine) as_root apk del "$NAME" ;;
            void) as_root xbps-remove $($yes && echo -y) "$NAME" ;;
            nixos) nix-env -e "$NAME" ;;
        esac
        removed=true
    fi
    if [[ $family == gentoo ]]; then   # the local repository that held the ebuild
        for f in "$GENTOO_REPO" "$GENTOO_REPOS_CONF" "$GENTOO_USE"; do
            [[ -e $f ]] && as_root rm -rf -- "$f"
        done
    fi
    if [[ -f $GENERIC_MANIFEST ]]; then
        log "removing the generic install from $GENERIC_PREFIX"
        while read -r f; do as_root rm -f -- "$f"; done < "$GENERIC_MANIFEST"
        as_root rm -rf -- "$GENERIC_PREFIX/lib/$NAME"
        removed=true
    fi
    if [[ -f $AUTOSTART_FILE ]]; then
        rm -f "$AUTOSTART_FILE"       # created by the app's "Start in the tray" checkbox
        log "removed the login start entry"
    fi
    $removed && log "uninstalled (settings in ~/.config/brightness_controller kept)" \
             || log "$NAME is not installed"
    exit 0
fi

# ---------------------------------------------------------------- X11
x_server=""
for c in Xorg X /usr/lib/xorg/Xorg /usr/libexec/Xorg /usr/lib/Xorg /usr/bin/Xorg \
         /run/current-system/sw/bin/Xorg /run/current-system/sw/bin/X; do
    if command -v "$c" >/dev/null 2>&1 || [[ -x $c ]]; then x_server=$c; break; fi
done
# NixOS keeps Xorg in the store; services.xserver.enable writes this file.
[[ -z $x_server && $family == nixos && -e /etc/X11/xorg.conf ]] && x_server=/etc/X11/xorg.conf
[[ -n $x_server ]] || die "no X server (Xorg) is installed. Brightness Controller \
only works with X11, so there is nothing to install it for."
if [[ ${XDG_SESSION_TYPE:-} == wayland || -n ${WAYLAND_DISPLAY:-} ]]; then
    warn "this is a Wayland session: the app only works when you log into an X11 session"
elif [[ -z ${DISPLAY:-} ]]; then
    warn "not in a graphical X11 session right now; the app will work once you log into one"
fi

# ---------------------------------------------------------------- build tools
# Python 3.15.3 is built from python.org's source (checksum-verified); these
# are the compiler and libraries for that, and the packaging tools.
if [[ $family != other && $family != nixos ]]; then
    log "checking build tools"
    # shellcheck disable=SC2046
    pm_install "$family" $(build_packages "$family") || die "couldn't install the build tools"
fi
if ! scripts/install_python.sh --check .venv/python; then
    log "building Python $(tr -d '[:space:]' < .python-version) (one time, a few minutes)"
    scripts/install_python.sh .venv/python >/dev/null
fi
deps_py() { PYTHONPATH="$PWD" .venv/python/bin/python3.15 -m brightness_controller_linux.deps "$@"; }

# ---------------------------------------------------------------- Qt + build
# Which Qt is detected by trying, in this order: Qt6, then Qt5, from PyQt's
# ready-made packages (when one fits this system, its X11 libraries install
# from your distro and the build works); then Qt6, then Qt5 built against your
# distro's own Qt (systems no ready-made package fits, e.g. musl ones).
if [[ $qt_request == auto ]]; then candidates=(qt6 qt5); else candidates=("$qt_request"); fi
if [[ $family == gentoo ]]; then
    # Qt's X11 support needs the X11 parts of libxkbcommon and libglvnd (libGL).
    printf 'x11-libs/libxkbcommon X\nmedia-libs/libglvnd X\n' | as_root tee "$GENTOO_USE" >/dev/null
fi
try_build() {   # try_build qt kind
    local q=$1 kind=$2 why pkgs
    if [[ $kind == wheel ]]; then
        if ! why=$(qt_wheels_ok "$q"); then log "$why"; return 1; fi
        pkgs=$(deps_py source-packages "$family" "$q")
    else
        pkgs=$(deps_py system-qt-packages "$family" "$q")
        [[ -n $pkgs ]] || return 1        # no known distro Qt packages here
        log "no ready-made ${q^^} fits; trying a build against your distro's ${q^^}"
    fi
    if [[ $family != other && $family != nixos && -n $pkgs ]]; then
        log "checking the libraries ${q^^} needs (the build bundles them into the app)"
        # shellcheck disable=SC2086
        pm_install "$family" $pkgs || { warn "couldn't install ${q^^}'s libraries"; return 1; }
    fi
    log "building with ${q^^} (reuses the last build if nothing changed)"
    BC_QT_KIND=$kind ./build.sh --onedir --if-needed "--$q" ||
        { warn "the ${q^^} build didn't work (see above)"; return 1; }
}
qt=""
for kind in wheel system; do
    for q in "${candidates[@]}"; do
        if try_build "$q" "$kind"; then qt=$q; break 2; fi
    done
done
[[ -n $qt ]] || die "no Qt version could be used on this system (see above)"
app_dir=dist/onedir/brightness-controller
[[ -x $app_dir/brightness-controller ]] || die "build output missing"
log "built with ${qt^^} ($("$app_dir/brightness-controller" --version | tail -1))"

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
mapfile -t runtime_deps < <(deps_py packages "$family" | tr ' ' '\n' | sed '/^$/d')

arch=$(uname -m)
pkgdir=dist/pkg
mkdir -p "$pkgdir"
copyright_text() {
    printf 'Brightness Controller (X11) %s\nMaintainer: %s (%s)\nBased on Brightness Controller by Amit Seal Ami (LordAmit): %s\nLicense: GPL-3.0-or-later (see /usr/share/licenses/%s)\n' \
        "$VERSION" "$MAINTAINER" "$URL" "$UPSTREAM_URL" "$NAME"
}

# ---------------------------------------------------------------- packages
build_deb() {
    local debarch root=build/deb/$NAME out
    debarch=$(dpkg --print-architecture)
    rm -rf build/deb && mkdir -p "$root"
    cp -a "$stage/." "$root/"
    mkdir -p "$root/usr/share/doc/$NAME"
    copyright_text > "$root/usr/share/doc/$NAME/copyright"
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

# Gentoo: an ebuild in a small local repository (/var/db/repos/$NAME), so
# emerge installs it, pulls in its dependencies and can remove it again.
install_gentoo() {
    local dir=build/gentoo keywords distdir tarball ebuild
    rm -rf "$dir" && mkdir -p "$dir/repo/metadata" "$dir/repo/profiles" \
        "$dir/repo/$GENTOO_CAT/$NAME"
    keywords=$(portageq envvar ARCH 2>/dev/null || echo amd64)
    distdir=$(portageq distdir 2>/dev/null || echo /var/cache/distfiles)
    tarball="$NAME-$VERSION.tar.gz"
    tar -C "$stage" --owner=0 --group=0 -czf "$dir/$tarball" usr
    printf 'masters = gentoo\nthin-manifests = true\nsign-manifests = false\n' \
        > "$dir/repo/metadata/layout.conf"
    echo "$NAME" > "$dir/repo/profiles/repo_name"
    ebuild="$dir/repo/$GENTOO_CAT/$NAME/$NAME-$VERSION.ebuild"
    cat > "$ebuild" <<EOF
# Generated by Brightness Controller's install.sh
EAPI=8

DESCRIPTION="$SUMMARY"
HOMEPAGE="$URL"
SRC_URI="$tarball"
S="\${WORKDIR}"

LICENSE="GPL-3+"
SLOT="0"
KEYWORDS="$keywords"
RESTRICT="fetch mirror strip bindist"
QA_PREBUILT="*"

RDEPEND="
$(printf '\t%s\n' "${runtime_deps[@]}")
	!!$GENTOO_CAT/$OLD
"

src_install() {
	cp -a "\${S}/usr" "\${D}/" || die
}

pkg_postinst() {
	elog "Optional: app-misc/ddcutil ($DDC_NOTE)"
}
EOF
    as_root install -d -m 755 "$distdir"
    as_root install -m 644 "$dir/$tarball" "$distdir/$tarball"
    as_root rm -rf "$GENTOO_REPO"
    as_root cp -r "$dir/repo" "$GENTOO_REPO"
    as_root chown -R root:root "$GENTOO_REPO"
    as_root install -d -m 755 /etc/portage/repos.conf
    printf '[%s]\nlocation = %s\nauto-sync = no\n' "$NAME" "$GENTOO_REPO" |
        as_root tee "$GENTOO_REPOS_CONF" >/dev/null
    as_root ebuild "$GENTOO_REPO/$GENTOO_CAT/$NAME/$NAME-$VERSION.ebuild" manifest >/dev/null
    log "built the ebuild $GENTOO_CAT/$NAME-$VERSION (repository $GENTOO_REPO)"
    as_root emerge $($yes && echo --ask=n || echo --ask) --quiet-build=y "$GENTOO_CAT/$NAME"
}

# Slackware: a .txz package; installpkg/upgradepkg/removepkg handle it.
# Slackware packages carry no dependencies: missing ones are installed
# with slackpkg (if set up) or listed.
build_slackware() {
    local dir=$PWD/build/slackware root out
    root=$dir/root
    as_root rm -rf "$dir"
    mkdir -p "$root/install" "$root/usr/doc"
    cp -a "$stage/." "$root/"
    mv "$root/usr/share/doc/$NAME" "$root/usr/doc/$NAME-$VERSION"
    copyright_text > "$root/usr/doc/$NAME-$VERSION/COPYRIGHT"
    local pad="${NAME//?/ }"
    {
        echo "$pad|-----handy-ruler------------------------------------------------------|"
        echo "$NAME: $NAME ($SUMMARY)"
        echo "$NAME:"
        echo "$DESCRIPTION" | fold -s -w 70 | sed "s/^/$NAME: /"
        echo "$NAME:"
        echo "$NAME: Needs: ${runtime_deps[*]}" | fold -s -w 77
        echo "$NAME: Optional: ddcutil 1.2+ (SlackBuilds.org) for DDC/CI."
        echo "$NAME:"
        echo "$NAME: Homepage: $URL"
    } | head -12 > "$root/install/slack-desc"
    printf '%s\n' "${runtime_deps[@]}" > "$root/install/slack-required"
    out="$PWD/$pkgdir/$NAME-$VERSION-$arch-${RELEASE}_bc.txz"
    rm -f "$out"
    as_root chown -R root:root "$root"
    ( cd "$root" && as_root /sbin/makepkg -l y -c n "$out" >/dev/null ) ||
        die "makepkg failed"
    as_root chown "$(id -u):$(id -g)" "$out"
    echo "$pkgdir/$(basename "$out")"
}

# Alpine: an .apk built with abuild, signed with a key made for this build
# only (in build/alpine), installed with --allow-untrusted.
build_alpine() {
    local dir=$PWD/build/alpine out
    rm -rf "$dir" && mkdir -p "$dir/apkbuild" "$dir/repo"
    openssl genrsa -out "$dir/build-key.rsa" 2048 2>/dev/null
    openssl rsa -in "$dir/build-key.rsa" -pubout -out "$dir/build-key.rsa.pub" 2>/dev/null
    cat > "$dir/apkbuild/APKBUILD" <<EOF
# Generated by Brightness Controller's install.sh
pkgname=$NAME
pkgver=$VERSION
pkgrel=$((RELEASE - 1))
pkgdesc="$SUMMARY"
url="$URL"
arch="$(apk --print-arch)"
license="GPL-3.0-or-later"
depends="${runtime_deps[*]}"
replaces="$OLD"
options="!check !strip !tracedeps !fhs"
source=""

package() {
	mkdir -p "\$pkgdir"
	cp -a "$PWD/$stage/." "\$pkgdir/"
}
EOF
    ( cd "$dir/apkbuild" && PACKAGER="$MAINTAINER" PACKAGER_PRIVKEY="$dir/build-key.rsa" \
        REPODEST="$dir/repo" SRCDEST="$dir/src" abuild -d -q -P "$dir/repo" rootpkg \
        >"$dir/abuild.log" 2>&1 ) || { cat "$dir/abuild.log" >&2; die "abuild failed"; }
    out=$(find "$dir/repo" -name "$NAME-$VERSION-r*.apk" | head -1)
    [[ -n $out ]] || { cat "$dir/abuild.log" >&2; die "abuild made no package"; }
    cp "$out" "$pkgdir/"
    echo "$pkgdir/$(basename "$out")"
}

# Void: an .xbps package in a local repository (dist/pkg/void).
build_void() {
    local dir=build/void root deps="" d xarch
    rm -rf "$dir" && mkdir -p "$dir/root" "$VOID_REPO"
    cp -a "$stage/." "$dir/root/"
    for d in "${runtime_deps[@]}"; do deps+="$d>=0 "; done
    xarch=$(xbps-uhelper arch)
    # A rebuilt package of the same version must replace the old one in the index.
    rm -f "$VOID_REPO/$NAME-"*.xbps "$VOID_REPO/"*-repodata
    ( cd "$VOID_REPO" && xbps-create -A "$xarch" -n "$NAME-${VERSION}_$RELEASE" \
        -s "$SUMMARY" -l "GPL-3.0-or-later" -H "$URL" -m "$MAINTAINER" \
        -D "${deps% }" -R "$OLD>=0" "$OLDPWD/$dir/root" >/dev/null ) || die "xbps-create failed"
    xbps-rindex -a "$VOID_REPO/$NAME-${VERSION}_$RELEASE.$xarch.xbps" >/dev/null
    echo "$VOID_REPO/$NAME-${VERSION}_$RELEASE.$xarch.xbps"
}

# NixOS: a Nix package (packaging/nix/package.nix) around the built app; Nix
# patches it for the store's libraries. Installed into your profile (nix-env).
install_nixos() {
    local dir=build/nix
    rm -rf "$dir" && mkdir -p "$dir"
    cp -a "$stage" "$dir/stage"
    cp packaging/nix/package.nix packaging/nix/common.nix packaging/nix/deps.json "$dir/"
    nix-env -f "$dir/package.nix" -i \
        --arg stage "$PWD/$dir/stage" --argstr version "$VERSION"
}

# ---------------------------------------------------------------- install
installed_cmd=/usr/bin/$CMD
case "$family" in
    debian)
        pkg=$(build_deb); log "built $pkg"
        as_root apt-get install --reinstall $($yes && echo -y) "./$pkg" ;;
    arch)
        pkg=$(build_arch); log "built $pkg"
        as_root pacman -U $($yes && echo --noconfirm) "$pkg" ;;
    fedora)
        pkg=$(build_rpm); log "built $pkg"
        if rpm -q "$NAME-$VERSION-$RELEASE" >/dev/null 2>&1; then
            as_root dnf reinstall $($yes && echo -y) "./$pkg"
        else
            as_root dnf install $($yes && echo -y) "./$pkg"
        fi
        log "optional: ddcutil ($DDC_NOTE)" ;;
    opensuse)
        pkg=$(build_rpm); log "built $pkg"
        if rpm -q "$NAME-$VERSION-$RELEASE" >/dev/null 2>&1; then
            as_root zypper $($yes && printf %s -n) install --force --allow-unsigned-rpm "./$pkg"
        else
            as_root zypper $($yes && printf %s -n) install --allow-unsigned-rpm "./$pkg"
        fi
        log "optional: ddcutil ($DDC_NOTE)" ;;
    gentoo)
        install_gentoo ;;
    slackware)
        pm_install slackware "${runtime_deps[@]}" ||
            warn "install these packages if they're missing: ${runtime_deps[*]}"
        pkg=$(build_slackware); log "built $pkg"
        as_root /sbin/upgradepkg --install-new --reinstall "$pkg" >/dev/null
        log "optional: ddcutil 1.2+ from SlackBuilds.org ($DDC_NOTE)" ;;
    alpine)
        pkg=$(build_alpine); log "built $pkg"
        as_root apk add --allow-untrusted "./$pkg" ;;
    void)
        pkg=$(build_void); log "built $pkg"
        as_root xbps-install $($yes && echo -y) -f --repository="$VOID_REPO" "$NAME"
        log "optional: ddcutil ($DDC_NOTE)" ;;
    nixos)
        install_nixos
        installed_cmd=$HOME/.nix-profile/bin/$CMD
        log "optional: ddcutil, with hardware.i2c.enable in configuration.nix ($DDC_NOTE)" ;;
    other)
        installed_cmd=$GENERIC_PREFIX/bin/$CMD
        log "installing into $GENERIC_PREFIX"
        as_root rm -rf "$GENERIC_PREFIX/lib/$NAME"
        as_root mkdir -p "$GENERIC_PREFIX"
        as_root cp -R --preserve=mode,timestamps,links "$stage/usr/." "$GENERIC_PREFIX/"
        as_root chown -R 0:0 "$GENERIC_PREFIX/lib/$NAME" "$GENERIC_PREFIX/bin/$CMD" \
            "$GENERIC_PREFIX/share/applications/$CMD.desktop" \
            "$GENERIC_PREFIX/share/icons/hicolor/scalable/apps/$CMD.svg" \
            "$GENERIC_PREFIX/share/licenses/$NAME" "$GENERIC_PREFIX/share/doc/$NAME"
        (cd "$stage/usr" && find . ! -type d | sed "s|^\.|$GENERIC_PREFIX|") |
            grep -v "^$GENERIC_PREFIX/lib/$NAME/" | as_root tee "$GENERIC_MANIFEST" >/dev/null
        log "optional: ddcutil ($DDC_NOTE)"
        command -v update-desktop-database >/dev/null &&
            as_root update-desktop-database -q "$GENERIC_PREFIX/share/applications" || true ;;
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
    case "$family" in
        other)
            log "install ddcutil (1.2 or newer) with your package manager, then:"
            log "  sudo modprobe i2c-dev; echo i2c-dev | sudo tee /etc/modules-load.d/i2c-dev.conf"
            return ;;
        nixos)
            log "on NixOS, add this to configuration.nix and run nixos-rebuild switch:"
            log "  hardware.i2c.enable = true;"
            log "  environment.systemPackages = [ pkgs.ddcutil ];"
            log "  users.users.$USER.extraGroups = [ \"i2c\" ];"
            return ;;
        slackware)
            if ! command -v ddcutil >/dev/null; then
                log "ddcutil isn't in Slackware itself: install it from SlackBuilds.org"
                log "(https://slackbuilds.org, search ddcutil), then run ./install.sh --ddc again"
                return
            fi ;;
        gentoo)
            as_root emerge --noreplace $($yes && echo --ask=n || echo --ask) app-misc/ddcutil ||
                { warn "couldn't install ddcutil"; return; } ;;
        *)
            pm_install "$family" ddcutil || { warn "couldn't install ddcutil"; return; } ;;
    esac
    local v
    v=$(ddcutil --version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+' | head -1)
    if [[ -n $v ]] && ! version_ge "$v" 1.2; then
        warn "ddcutil $v is older than 1.2: Direct Control stays disabled until it's updated"
    fi
    # Load i2c-dev now and at every boot.
    if [[ $family == slackware ]]; then
        as_root touch /etc/rc.d/rc.modules.local
        as_root grep -q 'modprobe i2c-dev' /etc/rc.d/rc.modules.local ||
            echo "/sbin/modprobe i2c-dev" | as_root tee -a /etc/rc.d/rc.modules.local >/dev/null
    else
        as_root mkdir -p /etc/modules-load.d
        echo i2c-dev | as_root tee /etc/modules-load.d/i2c-dev.conf >/dev/null
        if [[ $family == alpine ]] && ! grep -qs '^i2c-dev' /etc/modules; then
            echo i2c-dev | as_root tee -a /etc/modules >/dev/null
        fi
    fi
    as_root modprobe i2c-dev 2>/dev/null || warn "couldn't load i2c-dev now; it loads on next boot"
    local devs=(/dev/i2c-*) ok=false d
    for d in "${devs[@]}"; do [[ -r $d && -w $d ]] && ok=true && break; done
    if ! $ok && [[ -e ${devs[0]} ]]; then
        if ! getent group i2c >/dev/null; then
            if command -v groupadd >/dev/null; then as_root groupadd --system i2c
            else as_root addgroup -S i2c; fi
        fi
        if command -v udevadm >/dev/null && [[ ! -e /etc/udev/rules.d/45-ddc-i2c.rules ]] &&
           ! grep -rqs 'i2c' /usr/lib/udev/rules.d/*ddcutil* /lib/udev/rules.d/*ddcutil*; then
            echo 'KERNEL=="i2c-[0-9]*", GROUP="i2c", MODE="0660"' |
                as_root tee /etc/udev/rules.d/45-ddc-i2c.rules >/dev/null
            as_root udevadm control --reload-rules 2>/dev/null || true
            as_root udevadm trigger --subsystem-match=i2c-dev 2>/dev/null || true
        fi
        if command -v usermod >/dev/null; then as_root usermod -aG i2c "$USER"
        else as_root addgroup "$USER" i2c; fi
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

log "done: $NAME $VERSION installed (${qt^^}). Start it from your menu or run: $CMD"
