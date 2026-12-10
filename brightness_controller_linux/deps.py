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

# When running from source (run.sh), Qt's X11 support uses these from the system.
SOURCE_LIBS = {
    "libX11.so.6": "X11 library (libX11)",
    "libX11-xcb.so.1": "X11/xcb bridge (libX11-xcb)",
    "libXext.so.6": "X11 extensions (libXext)",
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
    "libxcb-xinerama.so.0": "xcb xinerama",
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
}

# Packages providing SOURCE_LIBS, per family. Needed to run from source and
# to build: the build bundles these, so the built app doesn't need them.
SOURCE_PACKAGES = {
    "debian": ["libx11-6", "libx11-xcb1", "libxext6", "libxcb1", "libxcb-icccm4",
               "libxcb-image0", "libxcb-keysyms1", "libxcb-randr0",
               "libxcb-render-util0", "libxcb-render0", "libxcb-shape0",
               "libxcb-shm0", "libxcb-sync1", "libxcb-xfixes0",
               "libxcb-xinerama0", "libxcb-xkb1", "libxkbcommon0",
               "libxkbcommon-x11-0", "libfontconfig1", "libfreetype6", "libgl1",
               "libegl1", "libdbus-1-3", "libglib2.0-0", "libgssapi-krb5-2"],
    "arch": ["libx11", "libxext", "libxcb", "xcb-util-wm", "xcb-util-image",
             "xcb-util-keysyms", "xcb-util-renderutil", "libxkbcommon",
             "libxkbcommon-x11", "fontconfig", "freetype2", "libglvnd", "dbus",
             "glib2", "krb5"],
    "fedora": ["libX11", "libX11-xcb", "libXext", "libxcb", "xcb-util-wm",
               "xcb-util-image", "xcb-util-keysyms", "xcb-util-renderutil",
               "libxkbcommon", "libxkbcommon-x11", "fontconfig", "freetype",
               "libglvnd-glx", "libglvnd-egl", "dbus-libs", "glib2", "krb5-libs"],
    "opensuse": ["libX11-6", "libX11-xcb1", "libXext6", "libxcb1", "libxcb-icccm4",
                 "libxcb-image0", "libxcb-keysyms1", "libxcb-randr0",
                 "libxcb-render-util0", "libxcb-render0", "libxcb-shape0",
                 "libxcb-shm0", "libxcb-sync1", "libxcb-xfixes0",
                 "libxcb-xinerama0", "libxcb-xkb1", "libxkbcommon0",
                 "libxkbcommon-x11-0", "libfontconfig1", "libfreetype6", "libglvnd",
                 "libdbus-1-3", "libglib-2_0-0", "libgthread-2_0-0", "krb5"],
}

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
    return {n: BUNDLE_LIBS.get(n, SOURCE_LIBS.get(n, "system library"))
            for n in names}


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
    libs = _built_app_libs() if getattr(sys, "frozen", False) else SOURCE_LIBS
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
    """install.sh helper: python -m brightness_controller_linux.deps <query> <family>"""
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) == 2 and argv[0] == "packages":
        print(" ".join(RUNTIME_PACKAGES.get(argv[1], [])))
    elif len(argv) == 2 and argv[0] == "source-packages":
        print(" ".join(SOURCE_PACKAGES.get(argv[1], [])))
    elif argv == ["build-check"]:
        # Libraries Qt needs at build time (to load and to be bundled).
        miss = missing_libs(SOURCE_LIBS)
        for m in miss:
            print(f"  - {m:24} {SOURCE_LIBS[m]}")
        return 1 if miss else 0
    elif argv == ["version"]:
        print(VERSION)
    elif argv == ["name"]:
        print(PACKAGE)
    else:
        print("usage: deps.py packages|source-packages <family> | build-check "
              "| version | name", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
