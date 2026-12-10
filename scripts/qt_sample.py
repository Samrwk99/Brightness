#!/usr/bin/env python3
"""Open a sample Qt window and show what Qt is using (theme, style, font,
DPI, scaling) - for comparing how different Qt setups look.

  .venv/bin/python scripts/qt_sample.py          Qt5: the app's bundled Qt
  .venv/bin/python scripts/qt_sample.py --qt5ct  Qt5: bundled Qt + only your
                                                 system's qt5ct plugins
  python3 scripts/qt_sample.py                   Qt5: your system's Qt
                                                 (needs python-pyqt5)
  python3 scripts/qt_sample.py --qt6             Qt6: your system's Qt6
                                                 (needs python-pyqt6)
  --slot N                                       place it in column N of 3
                                                 (used by compare_toolkits.sh)
"""
import os
import sys
import tempfile

args = sys.argv[1:]
use_qt6 = "--qt6" in args
use_qt5ct = "--qt5ct" in args
slot = int(args[args.index("--slot") + 1]) if "--slot" in args else None

if use_qt6:
    from PyQt6 import QtCore, QtGui, QtWidgets
else:
    from PyQt5 import QtCore, QtGui, QtWidgets


def enum(owner, scope, name):
    """Qt6 needs scoped enums (Qt.Orientation.Vertical); Qt5 accepts flat ones."""
    scoped = getattr(owner, scope, None)
    if scoped is not None and hasattr(scoped, name):
        return getattr(scoped, name)
    return getattr(owner, name)


Qt = QtCore.Qt
VERTICAL = enum(Qt, "Orientation", "Vertical")
HCENTER = enum(Qt, "AlignmentFlag", "AlignHCenter")
ALIGN_TOP = enum(Qt, "AlignmentFlag", "AlignTop")
SELECTABLE = enum(Qt, "TextInteractionFlag", "TextSelectableByMouse")
WINDOW_ROLE = enum(QtGui.QPalette, "ColorRole", "Window")
OPEN_ICON = enum(QtWidgets.QStyle, "StandardPixmap", "SP_DialogOpenButton")

# Where distros keep Qt5 plugins (for --qt5ct).
SYSTEM_PLUGIN_DIRS = ["/usr/lib/qt/plugins",                      # Arch, Manjaro
                      "/usr/lib/x86_64-linux-gnu/qt5/plugins",    # Debian, Ubuntu
                      "/usr/lib/aarch64-linux-gnu/qt5/plugins",
                      "/usr/lib64/qt5/plugins",                   # Fedora, openSUSE
                      "/usr/lib/qt5/plugins"]


def qt5ct_only_dir():
    """A private folder exposing just qt5ct + system styles to Qt."""
    for base in SYSTEM_PLUGIN_DIRS:
        theme = os.path.join(base, "platformthemes", "libqt5ct.so")
        if os.path.exists(theme):
            d = tempfile.mkdtemp(prefix="qt5ct-only-")
            os.makedirs(os.path.join(d, "platformthemes"))
            os.symlink(theme, os.path.join(d, "platformthemes", "libqt5ct.so"))
            styles = os.path.join(base, "styles")
            if os.path.isdir(styles):
                os.symlink(styles, os.path.join(d, "styles"))
            return d, base
    return None, None


extra = found_in = None
if use_qt5ct and not use_qt6:
    extra, found_in = qt5ct_only_dir()
    if extra:
        os.environ.setdefault("QT_QPA_PLATFORMTHEME", "qt5ct")
        QtCore.QCoreApplication.addLibraryPath(extra)
    else:
        print("qt5ct plugin not found in", ", ".join(SYSTEM_PLUGIN_DIRS))

app = QtWidgets.QApplication([sys.argv[0]])
qt_major = 6 if use_qt6 else 5
win = QtWidgets.QMainWindow()
win.setWindowTitle(f"Qt{qt_major} sample")

menu = win.menuBar()
for name in ("&File", "&Edit", "&View", "&Help"):
    m = menu.addMenu(name)
    m.addAction("Example action")
    m.addAction(app.style().standardIcon(OPEN_ICON), "With icon")

screen = app.primaryScreen()
pyqt_from = os.path.dirname(QtCore.__file__)
bundled = "site-packages" in pyqt_from and ".venv" in pyqt_from
window_colour = app.palette().color(WINDOW_ROLE)
info = {
    "toolkit": f"Qt{qt_major} {QtCore.qVersion()}",
    "Qt from": "bundled (the app's .venv)" if bundled else
               f"system ({os.path.dirname(pyqt_from)})",
}
if not use_qt6:
    info["qt5ct-only plugins"] = f"yes, from {found_in}" if extra else "no"
info.update({
    "QT_QPA_PLATFORMTHEME": os.environ.get("QT_QPA_PLATFORMTHEME", "(not set)"),
    "platform": app.platformName(),
    "widget style": app.style().objectName(),
    "font": f"{app.font().family()}, {app.font().pointSizeF():g} pt",
    "palette": f"window {window_colour.name()} "
               f"({'dark' if window_colour.lightness() < 128 else 'light'})",
    "screen": f"{screen.geometry().width()}x{screen.geometry().height()} (logical)",
    "logical DPI": f"{screen.logicalDotsPerInch():g}",
    "device pixel ratio": f"{screen.devicePixelRatio():g}",
})
for k in ("QT_SCALE_FACTOR", "QT_AUTO_SCREEN_SCALE_FACTOR", "QT_FONT_DPI",
          "QT_SCREEN_SCALE_FACTORS", "QT_ENABLE_HIGHDPI_SCALING", "QT_STYLE_OVERRIDE",
          "QT_PLUGIN_PATH"):
    if k in os.environ:
        info[k] = os.environ[k]

central = QtWidgets.QWidget()
grid = QtWidgets.QGridLayout(central)
box = QtWidgets.QGroupBox("Widgets")
form = QtWidgets.QGridLayout(box)
for col in range(4):
    s = QtWidgets.QSlider(VERTICAL)
    s.setRange(0, 100)
    s.setValue(100 - col * 20)
    s.setMinimumHeight(140)
    form.addWidget(s, 0, col, HCENTER)
    form.addWidget(QtWidgets.QLabel(["Brightness", "R", "G", "B"][col]), 1, col, HCENTER)
combo = QtWidgets.QComboBox()
combo.addItems(["Default", "3200K Halogen", "Mixed"])
form.addWidget(combo, 2, 0, 1, 4)
form.addWidget(QtWidgets.QCheckBox("A checkbox"), 3, 0, 1, 2)
form.addWidget(QtWidgets.QRadioButton("A radio button"), 3, 2, 1, 2)
form.addWidget(QtWidgets.QPushButton("A button"), 4, 0, 1, 2)
form.addWidget(QtWidgets.QSpinBox(), 4, 2, 1, 2)
form.addWidget(QtWidgets.QLineEdit("Text field"), 5, 0, 1, 4)
bar = QtWidgets.QProgressBar()
bar.setValue(60)
form.addWidget(bar, 6, 0, 1, 4)
grid.addWidget(box, 0, 0)

details = QtWidgets.QLabel("\n".join(f"{k}: {v}" for k, v in info.items()))
details.setTextInteractionFlags(SELECTABLE)
details.setAlignment(ALIGN_TOP)
grid.addWidget(details, 1, 0)
win.setCentralWidget(central)
win.statusBar().showMessage("Close this window to exit")
win.adjustSize()

if slot is not None:                     # one column of three across the screen
    area = screen.availableGeometry()
    col_w = area.width() // 3
    win.move(area.x() + slot * col_w, area.y())

print(f"--- Qt{qt_major} sample")
for k, v in info.items():
    print(f"{k:28} {v}")
win.show()
sys.exit(app.exec() if use_qt6 else app.exec_())
