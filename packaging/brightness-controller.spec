# PyInstaller spec, used by build.sh. Environment:
#   BC_MODE  = onefile (one portable file, default) | onedir (folder, for packages)
#   BC_STRIP = 1 (strip debug symbols, default) | 0
#   BC_ROOT  = project root
#   BC_QT    = qt6 (default) | qt5: which Qt this build is for (the build venv
#              has only that one)
# Unused parts of Qt are left out: the app only needs the X11 (xcb) platform.
# This also removes the Wayland/EGLFS/VNC/WebGL plugins' extra system deps.
import os

root = os.environ["BC_ROOT"]
mode = os.environ.get("BC_MODE", "onefile")
strip = os.environ.get("BC_STRIP", "1") == "1"
name = "brightness-controller"

qt = os.environ.get("BC_QT", "qt6")
if qt == "qt6":
    P = "PyQt6/Qt6/plugins/"
    DROP = (
        P + "wayland-", P + "egldeviceintegrations/", P + "generic/",
        P + "networkinformation/", P + "tls/",
        # GTK3 theme plugin: would pull this machine's whole GTK3 into the bundle
        P + "platformthemes/libqgtk3",
        P + "platforms/libqeglfs", P + "platforms/libqlinuxfb",
        P + "platforms/libqminimal", P + "platforms/libqoffscreen",
        P + "platforms/libqvnc", P + "platforms/libqwayland",
        P + "platforms/libqvkkhrdisplay",
        # Qt libraries only those plugins (or unused modules) use:
        "libQt6WaylandClient.so", "libQt6WaylandEglClientHwIntegration.so",
        "libQt6EglFSDeviceIntegration.so", "libQt6EglFsKmsSupport.so",
        "libQt6EglFsKmsGbmSupport.so", "libQt6WlShellIntegration.so",
        "libQt6Qml", "libQt6Quick", "libQt6WebSockets.so", "libQt6Pdf",
        "libQt6OpenGL.so", "libQt6OpenGLWidgets.so",
        # (libQt6Svg stays: the app's icon is an SVG)
    )
    EXCLUDES = ["PyQt6.QtQml", "PyQt6.QtQuick", "PyQt6.QtWebSockets",
                "PyQt6.QtOpenGL", "PyQt6.QtOpenGLWidgets", "PyQt6.QtPdf"]
else:
    P = "PyQt5/Qt5/plugins/"
    DROP = (
        P + "wayland-", P + "bearer/", P + "generic/",
        P + "platformthemes/libqgtk3",
        P + "platforms/libqeglfs", P + "platforms/libqlinuxfb",
        P + "platforms/libqminimal", P + "platforms/libqoffscreen",
        P + "platforms/libqvnc", P + "platforms/libqwayland",
        P + "platforms/libqwebgl",
        # Qt libraries only those plugins use:
        "libQt5WaylandClient.so", "libQt5EglFSDeviceIntegration.so",
        "libQt5Qml.so", "libQt5QmlModels.so", "libQt5Quick.so",
        "libQt5WebSockets.so",
    )
    # "sip": the old top-level module PyInstaller's PyQt5 hook still asks for;
    # PyQt5 now uses PyQt5.sip (bundled), so excluding it only silences a warning.
    EXCLUDES = ["sip", "PyQt5.QtQml", "PyQt5.QtQuick", "PyQt5.QtWebSockets"]
# The other binding is never part of this build.
EXCLUDES += ["PyQt5"] if qt == "qt6" else ["PyQt6"]
EXCLUDES += ["PySide2", "PySide6", "tkinter"]


def keep(entry):
    dest = entry[0].replace(os.sep, "/")
    return not any(d in dest for d in DROP)


a = Analysis(
    [os.path.join(root, "packaging", "entry.py")],
    pathex=[root],
    datas=[(os.path.join(root, "brightness_controller_linux", "icons"),
            "brightness_controller_linux/icons")],
    excludes=EXCLUDES,
    noarchive=False,
)
a.binaries = [b for b in a.binaries if keep(b)]
a.datas = [d for d in a.datas if keep(d)]

# Which system libraries does the bundle still need? PyInstaller can only bundle
# libraries present on this machine; anything Qt needs that wasn't installed
# here would be missing on the user's system at runtime. Record the list for
# `brightness-controller --check`, and stop if it's more than expected.
import subprocess
import sys
sys.path.insert(0, root)
from brightness_controller_linux import deps  # noqa: E402

def _needed(path):
    r = subprocess.run(["readelf", "-d", path], capture_output=True, text=True)
    if r.returncode != 0:      # a broken readelf would make every library look unused
        sys.exit(f"[build] readelf failed on {path}:\n{r.stderr.strip()}\n"
                 "[build] reinstall binutils (and elfutils) and build again.")
    out = r.stdout
    return [l.split("[", 1)[1].rstrip("]") for l in out.splitlines()
            if "(NEEDED)" in l]

# Libraries PyInstaller pulled in only for parts dropped above (e.g. GTK for
# the GTK3 theme plugin) are now unused: drop them too, repeatedly, so their
# own dependencies go as well. Only libraries at the bundle's top level (those
# collected as dependencies), never Python itself.
_cache = {}
def _needs(src):
    if src not in _cache:
        _cache[src] = _needed(src)
    return _cache[src]

while True:
    wanted = set()
    for dest, src, typecode in a.binaries:
        wanted.update(_needs(src))
    unused = [b for b in a.binaries
              if "/" not in b[0].replace(os.sep, "/") and
              not os.path.basename(b[0]).startswith("libpython") and
              os.path.basename(b[0]) not in wanted]
    if not unused:
        break
    print("[build] leaving out unused:", ", ".join(sorted(b[0] for b in unused)))
    a.binaries = [b for b in a.binaries if b not in unused]

bundled = {os.path.basename(b[0]) for b in a.binaries}
system, needed_by = set(), {}
for dest, src, typecode in a.binaries:
    for n in _needs(src):
        if n not in bundled:
            system.add(n)
            needed_by.setdefault(n, []).append(dest)
system -= deps.LIBC
unexpected = sorted(system - set(deps.BUNDLE_LIBS))
if unexpected:
    sys.exit("\n[build] these libraries weren't installed on this machine, so "
             "they couldn't be bundled:\n  " +
             "\n  ".join(f"{n}  (needed by {', '.join(sorted(needed_by[n])[:3])})"
                         for n in unexpected) +
             "\n[build] install them (./install.sh does this for you) and "
             "build again.")
_list = os.path.join(workpath, deps.SYSTEM_LIBS_FILE)
with open(_list, "w") as f:
    f.write("\n".join(sorted(system)) + "\n")
a.datas.append((deps.SYSTEM_LIBS_FILE, _list, "DATA"))
pyz = PYZ(a.pure)

if mode == "onefile":
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, name=name, strip=strip,
              upx=False, console=True)
else:
    exe = EXE(pyz, a.scripts, exclude_binaries=True, name=name, strip=strip,
              upx=False, console=True)
    coll = COLLECT(exe, a.binaries, a.datas, strip=strip, upx=False, name=name)
