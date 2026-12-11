"""Runtime dependencies, in one place.

Used by the startup check (`brightness-controller --check`, and before every
start) and by install.sh (`python -m brightness_controller_linux.deps ...`).
Only stdlib imports here: this must work when Qt itself can't load.
"""
from __future__ import annotations

import ctypes
import os
import re
import shutil
import subprocess
import sys
from brightness_controller_linux.util.sysenv import system_env

PACKAGE = "brightness-controller-x11"
VERSION = "3.0.0"

XRANDR_MIN = (1, 5)
DDCUTIL_MIN = (1, 2)

# System libraries the *built* app loads; everything else is bundled.
# (Generated from the build with readelf; the C library is assumed.)
BUNDLE_LIBS = {
    "libxcb.so.1": "X11 client library (libxcb)",
    "libGL.so.1": "OpenGL library (libglvnd)",
    "libEGL.so.1": "EGL library (libglvnd)",
    # also from the GL library, when Qt is built against libglvnd's split parts
    "libGLX.so.0": "OpenGL GLX library (libglvnd)",
    "libOpenGL.so.0": "OpenGL library (libglvnd)",
}

# Qt binding: Qt6 by default, Qt5 where Qt6 can't run. Each venv and each
# build has exactly one of them.
QTS = ("qt6", "qt5")
DEFAULT_QT = "qt6"
QT_MODULE = {"qt6": "PyQt6", "qt5": "PyQt5"}
# Whether a Qt can be used here is detected, not assumed:
#  - qt_supported(): is one of PyQt's ready-made packages (wheels, listed in
#    uv.lock) made for this system? Checked against what this Python accepts.
#  - qt_missing_libs(): once installed, does Qt's X11 support find every
#    system library it links to? Checked with ldd.
# Systems with no fitting wheel can build PyQt against the distro's own Qt
# instead (scripts/install_qt.sh), where one is installed.

# Packages with the system libraries the ready-made Qt links to, per Qt and
# family. Needed to run from source and to build; the built app doesn't need
# them (they're bundled). After installing them, qt_missing_libs() confirms.
_SOURCE_COMMON = {
    "debian": ["libx11-6", "libx11-xcb1", "libxcb1", "libxcb-icccm4",
               "libxcb-image0", "libxcb-keysyms1", "libxcb-randr0",
               "libxcb-render-util0", "libxcb-render0", "libxcb-shape0",
               "libxcb-shm0", "libxcb-sync1", "libxcb-xfixes0", "libxcb-xkb1",
               "libxkbcommon0", "libxkbcommon-x11-0", "libfontconfig1",
               "libfreetype6", "libgl1", "libegl1", "libdbus-1-3",
               "libglib2.0-0", "libgssapi-krb5-2"],
    "arch": ["libx11", "libxcb", "xcb-util-wm", "xcb-util-image",
             "xcb-util-keysyms", "xcb-util-renderutil", "libxkbcommon",
             "libxkbcommon-x11", "fontconfig", "freetype2", "libglvnd", "dbus",
             "glib2", "krb5"],
    "fedora": ["libX11", "libX11-xcb", "libxcb", "xcb-util-wm",
               "xcb-util-image", "xcb-util-keysyms", "xcb-util-renderutil",
               "libxkbcommon", "libxkbcommon-x11", "fontconfig", "freetype",
               "libglvnd-glx", "libglvnd-egl", "dbus-libs", "glib2", "krb5-libs"],
    "opensuse": ["libX11-6", "libX11-xcb1", "libxcb1", "libxcb-icccm4",
                 "libxcb-image0", "libxcb-keysyms1", "libxcb-randr0",
                 "libxcb-render-util0", "libxcb-render0", "libxcb-shape0",
                 "libxcb-shm0", "libxcb-sync1", "libxcb-xfixes0", "libxcb-xkb1",
                 "libxkbcommon0", "libxkbcommon-x11-0", "libfontconfig1",
                 "libfreetype6", "libglvnd", "libdbus-1-3", "libglib-2_0-0",
                 "libgthread-2_0-0", "krb5"],
    "gentoo": ["x11-libs/libX11", "x11-libs/libxcb", "x11-libs/xcb-util-wm",
               "x11-libs/xcb-util-image", "x11-libs/xcb-util-keysyms",
               "x11-libs/xcb-util-renderutil", "x11-libs/libxkbcommon",
               "media-libs/fontconfig", "media-libs/freetype",
               "media-libs/libglvnd", "sys-apps/dbus", "dev-libs/glib",
               "app-crypt/mit-krb5", "sys-libs/zlib"],
    "slackware": ["libX11", "libxcb", "xcb-util-wm", "xcb-util-image",
                  "xcb-util-keysyms", "xcb-util-renderutil", "libxkbcommon",
                  "fontconfig", "freetype", "libglvnd", "dbus", "glib2", "krb5",
                  "zlib"],
    "void": ["libX11", "libxcb", "xcb-util-wm", "xcb-util-image",
             "xcb-util-keysyms", "xcb-util-renderutil", "libxkbcommon",
             "libxkbcommon-x11", "fontconfig", "freetype", "libglvnd",
             "dbus-libs", "glib", "mit-krb5-libs", "zlib"],
    # NixOS: nixpkgs attribute names for the build shell (packaging/nix);
    # "a|b": the first that exists (nixpkgs renamed the X11 packages).
    "nixos": ["libx11|xorg.libX11", "libxcb|xorg.libxcb",
              "xcb-util-wm|xcbutilwm|xorg.xcbutilwm",
              "xcb-util-image|xcbutilimage|xorg.xcbutilimage",
              "xcb-util-keysyms|xcbutilkeysyms|xorg.xcbutilkeysyms",
              "xcb-util-renderutil|xcbutilrenderutil|xorg.xcbutilrenderutil",
              "libxkbcommon", "fontconfig", "freetype", "libglvnd", "dbus",
              "glib", "libkrb5|krb5", "zlib"],
}
_SOURCE_EXTRA = {
    "qt6": {"debian": ["libxcb-cursor0", "libxcb-util1", "libzstd1", "libbrotli1"],
            "arch": ["xcb-util-cursor", "xcb-util", "zstd", "brotli"],
            "fedora": ["xcb-util-cursor", "xcb-util", "libzstd", "libbrotli"],
            "opensuse": ["libxcb-cursor0", "libxcb-util1", "libzstd1",
                         "libbrotlidec1"],
            "gentoo": ["x11-libs/xcb-util-cursor", "x11-libs/xcb-util",
                       "app-arch/zstd", "app-arch/brotli"],
            "slackware": ["xcb-util-cursor", "xcb-util", "zstd", "brotli"],
            "void": ["xcb-util-cursor", "xcb-util", "libzstd", "brotli"],
            "nixos": ["xcb-util-cursor|xcbutilcursor|xorg.xcbutilcursor",
                      "xcb-util|xcbutil|xorg.xcbutil", "zstd", "brotli"]},
    "qt5": {"debian": ["libxext6", "libxcb-xinerama0"],
            "arch": ["libxext"],
            "fedora": ["libXext"],
            "opensuse": ["libXext6", "libxcb-xinerama0"],
            "gentoo": ["x11-libs/libXext"],
            "slackware": ["libXext"],
            "void": ["libXext"],
            "nixos": ["libxext|xorg.libXext"]},
}
SOURCE_PACKAGES = {qt: {fam: pkgs + _SOURCE_EXTRA[qt].get(fam, [])
                        for fam, pkgs in _SOURCE_COMMON.items()}
                   for qt in QTS}

# Systems with the musl C library (Alpine, Void's musl edition) can't use the
# ready-made PyQt packages: the bindings are compiled once against the
# distro's own Qt instead ("system Qt" build). These provide that Qt, its
# X11 platform plugin and SVG support (the app's icon), with headers.
SYSTEM_QT_PACKAGES = {
    "qt6": {"alpine": ["qt6-qtbase-dev", "qt6-qtbase-x11", "qt6-qtsvg-dev"],
            "void": ["qt6-base-devel", "qt6-svg-devel"]},
    "qt5": {"alpine": ["qt5-qtbase-dev", "qt5-qtbase-x11", "qt5-qtsvg-dev"],
            "void": ["qt5-devel", "qt5-svg-devel"]},
}
# A system Qt build compiles only what the app uses (QtCore, QtGui, QtWidgets,
# QtNetwork): these other PyQt modules are switched off, by their names in
# PyQt's build (the pinned versions in the lock files).
PYQT_DISABLE = {
    "qt6": ["QAxContainer", "QtBluetooth", "QtDBus", "QtDesigner", "QtHelp",
            "QtMultimedia", "QtMultimediaWidgets", "QtNfc",
            "QtOpenGL", "QtOpenGLWidgets", "QtPdf", "QtPdfWidgets",
            "QtPositioning", "QtPrintSupport", "QtQml", "QtQuick", "QtQuick3D",
            "QtQuickControls2", "QtQuickWidgets", "QtRemoteObjects", "QtSensors",
            "QtSerialPort", "QtSpatialAudio", "QtSql", "QtStateMachine", "QtSvg",
            "QtSvgWidgets", "QtTest", "QtTextToSpeech", "QtWebChannel",
            "QtWebSockets", "QtXml"],
    "qt5": ["QAxContainer", "QtAndroidExtras", "QtBluetooth", "QtDBus",
            "QtDesigner", "QtHelp", "QtLocation", "QtMacExtras", "QtMultimedia",
            "QtMultimediaWidgets", "QtNfc", "QtOpenGL", "QtPositioning",
            "QtPrintSupport", "QtQml", "QtQuick", "QtQuick3D", "QtQuickWidgets",
            "QtRemoteObjects", "QtSensors", "QtSerialPort", "QtSql", "QtSvg",
            "QtTest", "QtTextToSpeech", "QtWebChannel", "QtWebKit",
            "QtWebKitWidgets", "QtWebSockets", "QtWinExtras", "QtX11Extras",
            "QtXml", "QtXmlPatterns", "Enginio", "Qt", "_QOpenGLFunctions_2_0",
            "_QOpenGLFunctions_2_1", "_QOpenGLFunctions_4_1_Core",
            "_QOpenGLFunctions_ES2", "pylupdate", "pyrcc"],
}


def _lock_file() -> str:
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "uv.lock")


def _lock_wheels(names) -> dict[str, list[str]]:
    """Wheel file names per package (lower-case names), from uv.lock."""
    wheels = {n: [] for n in names}
    current = None
    with open(_lock_file()) as f:
        for line in f:
            m = re.match(r'name = "([^"]+)"', line)
            if m:
                current = m.group(1).lower()
                continue
            if current in wheels:
                wheels[current] += re.findall(r'/([^/"]+\.whl)"', line)
    return wheels


def _tags():
    """Wheel tags this Python accepts, best first (pip's own logic)."""
    try:
        from packaging.tags import sys_tags
        from packaging.utils import parse_wheel_filename
    except ImportError:
        from pip._vendor.packaging.tags import sys_tags
        from pip._vendor.packaging.utils import parse_wheel_filename
    return list(sys_tags()), parse_wheel_filename


def qt_supported(qt: str) -> tuple[bool, str]:
    """Is there a ready-made PyQt package for this Qt that fits this system?
    (ok, reason). Detected from the wheels in uv.lock and this Python's tags."""
    mod = QT_MODULE[qt].lower()
    names = [mod, f"{mod}-{qt}", f"{mod}-sip"]
    try:
        tags, parse = _tags()
        wheels = _lock_wheels(names)
    except (ImportError, OSError) as e:
        return False, f"can't check for ready-made {QT_MODULE[qt]} packages: {e}"
    accepted = set(tags)
    for name in names:
        fits = [w for w in wheels[name] if set(parse(w)[3]) & accepted]
        if not fits:
            platforms = sorted({t.platform for w in wheels[name] for t in parse(w)[3]
                                if "linux" in t.platform})
            return False, (f"{QT_MODULE[qt]}'s ready-made packages don't fit this system "
                           f"(this Python takes {tags[0].platform}; they're made for "
                           f"{', '.join(platforms) or 'other systems'})")
    return True, ""


def qt_missing_libs(qt: str | None = None) -> list[str]:
    """System libraries the installed ready-made Qt links to but can't find
    (by ldd), for its X11 support, icons and the PyQt modules the app uses.
    Empty for a PyQt built against the distro's Qt (the distro handles that)."""
    import glob
    import importlib.util
    qt = qt or current_qt()
    spec = importlib.util.find_spec(QT_MODULE[qt])
    if spec is None or not spec.submodule_search_locations:
        return []
    base = list(spec.submodule_search_locations)[0]
    qtdir = os.path.join(base, "Qt6" if qt == "qt6" else "Qt5")
    if not os.path.isdir(qtdir):
        return []
    files = [os.path.join(qtdir, "plugins", "platforms", "libqxcb.so")]
    for pattern in ("plugins/xcbglintegrations/*.so", "plugins/imageformats/libqsvg.so",
                    "plugins/iconengines/*.so"):
        files += glob.glob(os.path.join(qtdir, pattern))
    for m in ("QtCore", "QtGui", "QtWidgets", "QtNetwork"):
        files += glob.glob(os.path.join(base, m + ".*so"))
    missing = set()
    for f in files:
        if not os.path.exists(f):
            continue
        try:
            out = subprocess.run(["ldd", f], capture_output=True, text=True,
                                 timeout=30, env=system_env()).stdout
        except (OSError, subprocess.SubprocessError):
            continue
        missing.update(m.group(1) for m in re.finditer(r"^\s*(\S+) => not found", out, re.M))
    return sorted(missing)


def current_qt() -> str:
    """The Qt binding of this program (installed in this venv, or bundled).
    Found without importing Qt, so it works when Qt can't load."""
    import importlib.util
    api = os.environ.get("QT_API", "").lower()
    found = [qt for qt in QTS if importlib.util.find_spec(QT_MODULE[qt]) is not None]
    for qt in found:
        if api == QT_MODULE[qt].lower():
            return qt
    return found[0] if found else DEFAULT_QT


def qt_description() -> str:
    """e.g. 'Qt 6.12.1 (PyQt6)'; works even if Qt can't load."""
    qt = current_qt()
    os.environ.setdefault("QT_API", QT_MODULE[qt].lower())
    try:
        from qtpy import API_NAME, QtCore
        return f"Qt {QtCore.qVersion()} ({API_NAME})"
    except Exception as e:                    # noqa: BLE001 - report, don't crash
        return f"{QT_MODULE[qt]} (can't load: {e})"


# C library parts: always present, never listed.
LIBC = {"libc.so.6", "libm.so.6", "libdl.so.2", "libpthread.so.0", "librt.so.1",
        "libresolv.so.2", "libutil.so.1", "libanl.so.1",
        "ld-linux-x86-64.so.2", "ld-linux-aarch64.so.1", "ld-linux.so.2",
        # musl
        "libc.so", "libc.musl-x86_64.so.1", "ld-musl-x86_64.so.1",
        "libc.musl-aarch64.so.1", "ld-musl-aarch64.so.1"}
# Name of the file inside the built app listing the system libraries it needs.
SYSTEM_LIBS_FILE = "system-libs.txt"

# What the native package depends on, per distro family. Includes a font:
# minimal Arch and openSUSE installs have none, and Qt then shows no text
# (Debian's and Fedora's fontconfig already pull one in).
RUNTIME_PACKAGES = {
    "debian": ["x11-xserver-utils", "libxcb1", "libgl1", "libegl1",
               "fontconfig", "xkb-data"],
    "arch": ["xorg-xrandr", "libxcb", "libglvnd", "fontconfig",
             "xkeyboard-config", "ttf-font"],
    "fedora": ["xrandr", "libxcb", "libglvnd-glx", "libglvnd-egl",
               "fontconfig", "xkeyboard-config"],
    "opensuse": ["xrandr", "libxcb1", "libglvnd", "fontconfig",
                 "xkeyboard-config", "dejavu-fonts"],
    "gentoo": ["x11-apps/xrandr", "x11-libs/libxcb", "media-libs/libglvnd",
               "media-libs/fontconfig", "x11-misc/xkeyboard-config",
               "media-fonts/dejavu"],
    "slackware": ["xrandr", "libxcb", "libglvnd", "fontconfig",
                  "xkeyboard-config", "dejavu-fonts-ttf"],
    "alpine": ["xrandr", "libxcb", "mesa-gl", "mesa-egl", "fontconfig",
               "xkeyboard-config", "font-dejavu"],
    "void": ["xrandr", "libxcb", "libglvnd", "fontconfig", "xkeyboard-config",
             "dejavu-fonts-ttf"],
    # NixOS: nixpkgs attribute names for the package (packaging/nix)
    "nixos": ["xrandr|xorg.xrandr", "libxcb|xorg.libxcb", "libglvnd",
              "fontconfig", "xkeyboard-config|xkeyboard_config|xorg.xkeyboardconfig",
              "dejavu_fonts"],
}
OPTIONAL = {
    "ddcutil": "hardware brightness for external monitors (DDC/CI), "
               "version 1.2 or newer",
}
# Package that provides the xrandr command, for messages.
XRANDR_PACKAGE = {"debian": "x11-xserver-utils", "arch": "xorg-xrandr",
                  "fedora": "xrandr", "opensuse": "xrandr",
                  "gentoo": "x11-apps/xrandr", "slackware": "xrandr",
                  "alpine": "xrandr", "void": "xrandr", "nixos": "xrandr|xorg.xrandr"}


def _version(cmd: list[str]) -> tuple[int, ...] | None:
    try:
        out = subprocess.run(env=system_env(), args=cmd, capture_output=True, text=True,
                             timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", out)
    return tuple(int(p or 0) for p in m.groups()) if m else None


def _fmt(v) -> str:
    return ".".join(map(str, v))


def _built_app_libs() -> dict[str, str]:
    """System libraries the built app needs, as recorded by build.sh."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    try:
        with open(os.path.join(base, SYSTEM_LIBS_FILE)) as f:
            names = [l.strip() for l in f if l.strip()]
    except OSError:
        return dict(BUNDLE_LIBS)
    return {n: BUNDLE_LIBS.get(n, "system library") for n in names}


def missing_libs(libs) -> list[str]:
    out = []
    for soname in libs:
        try:
            ctypes.CDLL(soname)
        except OSError:
            out.append(soname)
    return out


def check() -> tuple[list[str], list[str], list[str]]:
    """Returns (missing, session_problems, notes)."""
    missing, session, notes = [], [], []
    if getattr(sys, "frozen", False):
        libs = _built_app_libs()
        for soname in missing_libs(libs):
            missing.append(f"{soname:24} {libs[soname]}")
    else:                       # from source: what the installed Qt links to
        for soname in qt_missing_libs():
            missing.append(f"{soname:24} needed by Qt")
    if not shutil.which("xrandr"):
        missing.append(f"{'xrandr':24} command (version {_fmt(XRANDR_MIN)} or newer)")
    else:
        v = _version(["xrandr", "--version"])
        if v is not None and v < XRANDR_MIN:
            missing.append(f"{'xrandr':24} version {_fmt(v)} is too old, "
                           f"{_fmt(XRANDR_MIN)} or newer needed")
    if not os.environ.get("DISPLAY"):
        session.append("not in an X11 session (DISPLAY is not set)")
    elif os.environ.get("XDG_SESSION_TYPE") == "wayland" or \
            os.environ.get("WAYLAND_DISPLAY"):
        session.append("this is a Wayland session: Brightness Controller "
                       "only works in an X11 session")
    if shutil.which("ddcutil"):
        v = _version(["ddcutil", "--version"])
        if v is not None and v < DDCUTIL_MIN:
            notes.append(f"optional: ddcutil {_fmt(v)} is too old for Direct "
                         f"Control (DDC), {_fmt(DDCUTIL_MIN)}+ needed")
    else:
        notes.append(f"optional: ddcutil {_fmt(DDCUTIL_MIN)}+ for Direct "
                     "Control (DDC) is not installed")
    return missing, session, notes


def report(verbose: bool) -> int:
    """Print problems. Exit code: 0 ok, 1 missing dependencies, 2 session only."""
    missing, session, notes = check()
    prog = "brightness-controller"
    if missing:
        print(f"{prog}: missing dependencies:", file=sys.stderr)
        for m in missing:
            print(f"  - {m}", file=sys.stderr)
        print("Install them with your package manager, then run it again.",
              file=sys.stderr)
    for s in session:
        print(f"{prog}: {s}", file=sys.stderr)
    if verbose:
        for n in notes:
            print(f"{prog}: {n}")
        if not missing and not session:
            print(f"{prog}: all dependencies found")
    return 1 if missing else 2 if session else 0


def main(argv=None) -> int:
    """Helper for the scripts: python -m brightness_controller_linux.deps <query> ..."""
    argv = argv if argv is not None else sys.argv[1:]
    cmd, args = (argv[0], argv[1:]) if argv else ("", [])
    if cmd == "packages" and len(args) == 1:
        print(" ".join(RUNTIME_PACKAGES.get(args[0], [])))
    elif cmd == "source-packages" and len(args) == 2 and args[1] in QTS:
        print(" ".join(SOURCE_PACKAGES[args[1]].get(args[0], [])))
    elif cmd == "system-qt-packages" and len(args) == 2 and args[1] in QTS:
        print(" ".join(SYSTEM_QT_PACKAGES[args[1]].get(args[0], [])))
    elif cmd == "pyqt-disable" and len(args) == 1 and args[0] in QTS:
        print(" ".join(PYQT_DISABLE[args[0]]))
    elif cmd == "qt-missing-libs" and len(args) <= 1:
        # Libraries the installed Qt can't find (to run, and for a build to bundle).
        miss = qt_missing_libs(args[0] if args else None)
        for m in miss:
            print(f"  - {m}")
        return 1 if miss else 0
    elif cmd == "qt-supported" and len(args) == 1 and args[0] in QTS:
        # Is there a ready-made package that fits? Reason on stdout if not.
        ok, why = qt_supported(args[0])
        if not ok:
            print(why)
        return 0 if ok else 1
    elif cmd == "version" and not args:
        print(VERSION)
    elif cmd == "name" and not args:
        print(PACKAGE)
    else:
        print("usage: deps.py packages <family> | source-packages <family> <qt> |\n"
              "       system-qt-packages <family> <qt> | pyqt-disable <qt> |\n"
              "       qt-missing-libs [qt] | qt-supported <qt> |\n"
              "       version | name", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
