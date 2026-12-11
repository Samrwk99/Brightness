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
}

# Qt binding: Qt6 by default, Qt5 where Qt6 can't run. Each venv and each
# build has exactly one of them.
QTS = ("qt6", "qt5")
DEFAULT_QT = "qt6"
QT_MODULE = {"qt6": "PyQt6", "qt5": "PyQt5"}
# Oldest glibc the PyQt wheels run on, per CPU (none listed: no wheels).
QT_GLIBC = {
    "qt6": {"x86_64": (2, 34), "aarch64": (2, 39)},
    "qt5": {"x86_64": (2, 17)},
}

# When running from source (run.sh), Qt's X11 support uses these from the
# system; a build bundles them (so they must be installed to build).
_COMMON_LIBS = {
    "libX11.so.6": "X11 library (libX11)",
    "libX11-xcb.so.1": "X11/xcb bridge (libX11-xcb)",
    "libxcb.so.1": "X11 client library (libxcb)",
    "libxcb-icccm.so.4": "xcb-util-wm (icccm)",
    "libxcb-image.so.0": "xcb-util-image",
    "libxcb-keysyms.so.1": "xcb-util-keysyms",
    "libxcb-randr.so.0": "xcb RandR",
    "libxcb-render-util.so.0": "xcb-util-renderutil",
    "libxcb-render.so.0": "xcb render",
    "libxcb-shape.so.0": "xcb shape",
    "libxcb-shm.so.0": "xcb shm",
    "libxcb-sync.so.1": "xcb sync",
    "libxcb-xfixes.so.0": "xcb xfixes",
    "libxcb-xkb.so.1": "xcb xkb",
    "libxkbcommon.so.0": "xkbcommon",
    "libxkbcommon-x11.so.0": "xkbcommon-x11",
    "libfontconfig.so.1": "fontconfig",
    "libfreetype.so.6": "freetype",
    "libGL.so.1": "OpenGL library (libglvnd)",
    "libEGL.so.1": "EGL library (libglvnd)",
    "libdbus-1.so.3": "D-Bus library",
    "libglib-2.0.so.0": "GLib",
    "libgthread-2.0.so.0": "GLib threads",
    "libgssapi_krb5.so.2": "Kerberos GSSAPI (krb5, used by Qt's network module)",
    "libz.so.1": "zlib",
}
SOURCE_LIBS = {
    "qt6": {**_COMMON_LIBS,
            "libxcb-cursor.so.0": "xcb-util-cursor",
            "libxcb-util.so.1": "xcb-util",
            "libzstd.so.1": "zstd",
            "libbrotlidec.so.1": "brotli"},
    "qt5": {**_COMMON_LIBS,
            "libXext.so.6": "X11 extensions (libXext)",
            "libxcb-xinerama.so.0": "xcb xinerama"},
}

# Packages providing SOURCE_LIBS, per Qt and family. Needed to run from source
# and to build; the built app doesn't need them (they're bundled).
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
}
_SOURCE_EXTRA = {
    "qt6": {"debian": ["libxcb-cursor0", "libxcb-util1", "libzstd1", "libbrotli1"],
            "arch": ["xcb-util-cursor", "xcb-util", "zstd", "brotli"],
            "fedora": ["xcb-util-cursor", "xcb-util", "libzstd", "libbrotli"],
            "opensuse": ["libxcb-cursor0", "libxcb-util1", "libzstd1",
                         "libbrotlidec1"]},
    "qt5": {"debian": ["libxext6", "libxcb-xinerama0"],
            "arch": ["libxext"],
            "fedora": ["libXext"],
            "opensuse": ["libXext6", "libxcb-xinerama0"]},
}
SOURCE_PACKAGES = {qt: {fam: pkgs + _SOURCE_EXTRA[qt].get(fam, [])
                        for fam, pkgs in _SOURCE_COMMON.items()}
                   for qt in QTS}


def glibc_version() -> tuple[int, ...] | None:
    """glibc version, or None (musl or another C library)."""
    try:
        v = os.confstr("CS_GNU_LIBC_VERSION") or ""
    except (ValueError, OSError):
        return None
    m = re.search(r"glibc (\d+)\.(\d+)", v)
    return (int(m.group(1)), int(m.group(2))) if m else None


def qt_supported(qt: str) -> tuple[bool, str]:
    """Can this Qt's prebuilt packages (wheels) run here? (ok, reason)"""
    machine = os.uname().machine
    need = QT_GLIBC[qt].get(machine)
    name = "Qt6" if qt == "qt6" else "Qt5"
    if need is None:
        return False, f"{name} has no ready-made packages for {machine}"
    have = glibc_version()
    if have is None:
        return False, f"{name}'s ready-made packages need glibc (this system uses another C library)"
    if have < need:
        return False, (f"{name} needs glibc {_fmt(need)} or newer, "
                       f"this system has {_fmt(have)}")
    return True, ""


def choose_qt(requested: str = "auto") -> tuple[str | None, str]:
    """(qt, message). requested: auto, qt6 or qt5. qt is None if impossible."""
    if requested in QTS:
        ok, why = qt_supported(requested)
        return (requested, "") if ok else (None, why)
    ok6, why6 = qt_supported("qt6")
    if ok6:
        return "qt6", ""
    ok5, why5 = qt_supported("qt5")
    if ok5:
        return "qt5", f"{why6}: using Qt5"
    return None, f"{why6}; {why5}"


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
        "ld-linux-x86-64.so.2", "ld-linux-aarch64.so.1", "ld-linux.so.2"}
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
}
OPTIONAL = {
    "ddcutil": "hardware brightness for external monitors (DDC/CI), "
               "version 1.2 or newer",
}
# Package that provides the xrandr command, for messages.
XRANDR_PACKAGE = {"debian": "x11-xserver-utils", "arch": "xorg-xrandr",
                  "fedora": "xrandr", "opensuse": "xrandr"}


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
    known = {**SOURCE_LIBS["qt5"], **SOURCE_LIBS["qt6"]}
    return {n: BUNDLE_LIBS.get(n, known.get(n, "system library")) for n in names}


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
    libs = _built_app_libs() if getattr(sys, "frozen", False) \
        else SOURCE_LIBS[current_qt()]
    for soname in missing_libs(libs):
        missing.append(f"{soname:24} {libs[soname]}")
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
    elif cmd == "build-check" and len(args) <= 1:
        # Libraries Qt needs at build time (to load and to be bundled).
        qt = args[0] if args else current_qt()
        miss = missing_libs(SOURCE_LIBS[qt])
        for m in miss:
            print(f"  - {m:24} {SOURCE_LIBS[qt][m]}")
        return 1 if miss else 0
    elif cmd == "choose-qt" and len(args) <= 1:
        # prints the Qt to use; reason (if any) on stderr; exit 1 if none
        qt, why = choose_qt(args[0] if args else "auto")
        if why:
            print(why, file=sys.stderr)
        if qt is None:
            return 1
        print(qt)
    elif cmd == "qt-supported" and len(args) == 1 and args[0] in QTS:
        ok, why = qt_supported(args[0])
        if not ok:
            print(why, file=sys.stderr)
        return 0 if ok else 1
    elif cmd == "version" and not args:
        print(VERSION)
    elif cmd == "name" and not args:
        print(PACKAGE)
    else:
        print("usage: deps.py packages <family> | source-packages <family> <qt> |\n"
              "       build-check [qt] | choose-qt [auto|qt6|qt5] | qt-supported <qt> |\n"
              "       version | name", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
