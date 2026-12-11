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
"""Entry point: starts the app (or shows the already running one).

Qt is imported only after the dependency check, so a missing system library
produces a clear message instead of Qt's "could not load the platform plugin".
"""

import argparse
import os
import signal
import socket
import sys
import traceback

from brightness_controller_linux import deps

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
    from qtpy import QtCore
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


def _parse_args(argv):
    p = argparse.ArgumentParser(
        prog="brightness-controller",
        description="Control brightness and colour of your monitors (X11).")
    p.add_argument("--check", action="store_true",
                   help="check dependencies and the session, then exit")
    p.add_argument("--tray", action="store_true",
                   help="start hidden in the system tray (used for autostart)")
    p.add_argument("--version", action="store_true",
                   help="show the version and the Qt in use, then exit")
    # Qt options (e.g. -platform) pass through untouched.
    return p.parse_known_args(argv)


def main():
    args, qt_args = _parse_args(sys.argv[1:])
    if args.version:
        print(f"{deps.PACKAGE} {deps.VERSION}")
        print(deps.qt_description())
        return 0
    if args.check:
        return deps.report(verbose=True)
    status = deps.report(verbose=False)
    if status:                       # missing libraries / no X11 session
        return status

    # qtpy must use the binding this program was set up with (see deps.QTS).
    os.environ.setdefault("QT_API", deps.QT_MODULE[deps.current_qt()].lower())
    from brightness_controller_linux.util.QtSingleApplication import QtSingleApplication
    app = QtSingleApplication(APP_ID, [sys.argv[0], *qt_args])
    if app.isRunning():
        app.sendMessage("show")          # bring the running window forward
        return 0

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

    if args.tray:
        window.start_in_tray()           # hidden; waits for the tray if needed
    else:
        window.show()
    code = app.exec()
    window.shutdown()
    return code


if __name__ == "__main__":
    sys.exit(main())
