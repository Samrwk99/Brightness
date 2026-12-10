#!/usr/bin/python3
# -*- coding: utf-8 -*-

# This file is part of Brightness Controller.
#
# Brightness Controller is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# Brightness Controller is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with Brightness Controller.  If not, see
# <http://www.gnu.org/licenses/>.
"""Entry point: starts the app (or shows the already running one)."""

import shutil
import signal
import socket
import sys
import traceback

from qtpy import QtCore, QtWidgets

from brightness_controller_linux.util.QtSingleApplication import QtSingleApplication

APP_ID = 'PHIR-HWOH-MEIZ-AHTA'


def _install_signal_handlers(app, quit_app):
    """Quit cleanly (tray icon removed, reset-on-exit honoured) on Ctrl+C,
    SIGTERM (kill, shutdown) and SIGHUP (terminal closed). Python only sees a
    signal when it runs code, so a socket wakes the Qt event loop."""
    rsock, wsock = socket.socketpair()
    rsock.setblocking(False)
    wsock.setblocking(False)
    signal.set_wakeup_fd(wsock.fileno())
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: None)
    notifier = QtCore.QSocketNotifier(rsock.fileno(), QtCore.QSocketNotifier.Read)

    def on_signal():
        try:
            rsock.recv(64)
        except OSError:
            pass
        quit_app()
    notifier.activated.connect(on_signal)
    app._signal_keepalive = (rsock, wsock, notifier)


def _install_excepthook(window):
    """An error in a slot must not abort the process (PyQt's default), which
    would leave a dead tray icon behind. Log it and keep running."""
    def hook(exc_type, exc, tb):
        traceback.print_exception(exc_type, exc, tb)
        try:
            window.statusBar().showMessage(f"Error: {exc}", 8000)
        except Exception:
            pass
    sys.excepthook = hook


def main():
    app = QtSingleApplication(APP_ID, sys.argv)
    if app.isRunning():
        app.sendMessage("show")          # bring the running window forward
        return 0
    if shutil.which("xrandr") is None:
        QtWidgets.QMessageBox.critical(
            None, "Brightness Controller",
            "xrandr was not found.\n\nInstall it (for example the "
            "'x11-xserver-utils' package on Debian/Ubuntu, 'xorg-xrandr' "
            "on Arch or 'xrandr' on Fedora) and try again.")
        return 1

    from brightness_controller_linux.window import MainWindow
    app.setApplicationName("Brightness Controller")
    app.setDesktopFileName("brightness-controller")
    app.setQuitOnLastWindowClosed(False)   # closing the window keeps the tray

    window = MainWindow(app)
    app.setActivationWindow(window, activateOnMessage=False)
    app.messageReceived.connect(lambda _msg: window.show_and_focus())
    app.aboutToQuit.connect(window.shutdown)
    _install_signal_handlers(app, window.quit_app)
    _install_excepthook(window)

    window.show()
    code = app.exec_()
    window.shutdown()
    return code


if __name__ == "__main__":
    sys.exit(main())
