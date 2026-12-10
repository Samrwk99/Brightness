"""Light, Dark and System themes. Only the colours change (Qt's palette), not
how widgets are drawn, so scaling and the style's look keep working."""
from __future__ import annotations

import configparser
import os
import shutil
import subprocess
from pathlib import Path

from qtpy import QtGui, QtWidgets

from brightness_controller_linux.util.sysenv import system_env

LIGHT = "Light"
DARK = "Dark"
SYSTEM = "System"
THEMES = (LIGHT, DARK, SYSTEM)
DEFAULT = LIGHT


def _dark_palette() -> QtGui.QPalette:
    C = QtGui.QColor
    P = QtGui.QPalette
    p = QtGui.QPalette()
    window, base, text = C(53, 53, 53), C(35, 35, 35), C(230, 230, 230)
    accent = C(42, 130, 218)
    for role, colour in (
            (P.Window, window), (P.WindowText, text),
            (P.Base, base), (P.AlternateBase, C(45, 45, 45)),
            (P.ToolTipBase, C(30, 30, 30)), (P.ToolTipText, text),
            (P.Text, text), (P.Button, window), (P.ButtonText, text),
            (P.BrightText, C(255, 80, 80)),
            (P.Light, C(80, 80, 80)), (P.Midlight, C(66, 66, 66)),
            (P.Mid, C(40, 40, 40)), (P.Dark, C(25, 25, 25)), (P.Shadow, C(10, 10, 10)),
            (P.Highlight, accent), (P.HighlightedText, C(255, 255, 255)),
            (P.Link, C(90, 160, 235)), (P.LinkVisited, C(160, 130, 230))):
        p.setColor(role, colour)
    if hasattr(P, "PlaceholderText"):
        p.setColor(P.PlaceholderText, C(140, 140, 140))
    grey = C(127, 127, 127)
    for role in (P.WindowText, P.Text, P.ButtonText):
        p.setColor(P.Disabled, role, grey)
    p.setColor(P.Disabled, P.Highlight, C(80, 80, 80))
    p.setColor(P.Disabled, P.HighlightedText, grey)
    p.setColor(P.Disabled, P.Light, C(53, 53, 53))
    return p


def _run(*args: str) -> str:
    if not shutil.which(args[0]):
        return ""
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=1,
                           env=system_env())
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def system_prefers_dark() -> bool:
    """Best guess at whether the desktop uses a dark theme: the colour-scheme
    setting where the desktop has one, otherwise a theme name with "dark" in
    it (Xfce, GTK settings). Light when nothing says otherwise."""
    gtk_theme = os.environ.get("GTK_THEME", "")
    if gtk_theme:
        return "dark" in gtk_theme.lower()
    scheme = _run("gsettings", "get", "org.gnome.desktop.interface", "color-scheme")
    if "prefer-dark" in scheme:
        return True
    if "prefer-light" in scheme:
        return False
    names = [_run("xfconf-query", "-c", "xsettings", "-p", "/Net/ThemeName")]
    ini = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") \
        / "gtk-3.0" / "settings.ini"
    try:
        cfg = configparser.ConfigParser(interpolation=None)
        cfg.read(ini)
        section = cfg["Settings"] if cfg.has_section("Settings") else {}
        if section.get("gtk-application-prefer-dark-theme", "").strip().lower() in ("1", "true"):
            return True
        names.append(section.get("gtk-theme-name", ""))
    except (OSError, configparser.Error):
        pass
    names.append(_run("gsettings", "get", "org.gnome.desktop.interface", "gtk-theme"))
    return any("dark" in n.lower() for n in names if n)


def resolve(name: str) -> str:
    """Light or Dark: what a theme name means right now."""
    if name == SYSTEM:
        return DARK if system_prefers_dark() else LIGHT
    return DARK if name == DARK else LIGHT


def apply(app: QtWidgets.QApplication, name: str) -> str:
    """Switch the app's colours. Returns what was applied (Light or Dark)."""
    effective = resolve(name)
    palette = _dark_palette() if effective == DARK else app.style().standardPalette()
    app.setPalette(palette)
    QtWidgets.QToolTip.setPalette(palette)
    return effective
