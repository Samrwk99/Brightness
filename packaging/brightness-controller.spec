# PyInstaller spec, used by build.sh. Environment:
#   BC_MODE  = onefile (one portable file, default) | onedir (folder, for packages)
#   BC_STRIP = 1 (strip debug symbols, default) | 0
#   BC_ROOT  = project root
# Unused parts of Qt are left out: the app only needs the X11 (xcb) platform.
# This also removes the Wayland/EGLFS/VNC/WebGL plugins' extra system deps.
import os

root = os.environ["BC_ROOT"]
mode = os.environ.get("BC_MODE", "onefile")
strip = os.environ.get("BC_STRIP", "1") == "1"
name = "brightness-controller"

DROP = (
    "PyQt5/Qt5/plugins/wayland-",
    "PyQt5/Qt5/plugins/bearer/",
    "PyQt5/Qt5/plugins/generic/",
    "PyQt5/Qt5/plugins/platforms/libqeglfs",
    "PyQt5/Qt5/plugins/platforms/libqlinuxfb",
    "PyQt5/Qt5/plugins/platforms/libqminimal",
    "PyQt5/Qt5/plugins/platforms/libqoffscreen",
    "PyQt5/Qt5/plugins/platforms/libqvnc",
    "PyQt5/Qt5/plugins/platforms/libqwayland",
    "PyQt5/Qt5/plugins/platforms/libqwebgl",
    # Qt libraries only those plugins use:
    "libQt5WaylandClient.so", "libQt5EglFSDeviceIntegration.so",
    "libQt5Qml.so", "libQt5QmlModels.so", "libQt5Quick.so",
    "libQt5WebSockets.so",
)


def keep(entry):
    dest = entry[0].replace(os.sep, "/")
    return not any(d in dest for d in DROP)


a = Analysis(
    [os.path.join(root, "packaging", "entry.py")],
    pathex=[root],
    datas=[(os.path.join(root, "brightness_controller_linux", "icons"),
            "brightness_controller_linux/icons")],
    # "sip": the old top-level module PyInstaller's PyQt5 hook still asks for;
    # PyQt5 now uses PyQt5.sip (bundled), so excluding it only silences a warning.
    excludes=["tkinter", "sip", "PyQt5.QtQml", "PyQt5.QtQuick", "PyQt5.QtWebSockets"],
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
    out = subprocess.run(["readelf", "-d", path], capture_output=True,
                         text=True).stdout
    return [l.split("[", 1)[1].rstrip("]") for l in out.splitlines()
            if "(NEEDED)" in l]

bundled = {os.path.basename(b[0]) for b in a.binaries}
system = set()
for dest, src, typecode in a.binaries:
    system.update(n for n in _needed(src) if n not in bundled)
system -= deps.LIBC
unexpected = sorted(system - set(deps.BUNDLE_LIBS))
if unexpected:
    sys.exit("\n[build] these libraries weren't installed on this machine, so "
             "they couldn't be bundled:\n  " + "\n  ".join(unexpected) +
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
