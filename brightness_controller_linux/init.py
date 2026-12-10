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
"""Brightness Controller: original two-panel window, fixed underneath.

Same UI as upstream 2.4. Changes are behaviour only:
- Primary panel controls the monitor marked primary in your display settings.
- Monitor changes (on/off, plug, move, new primary) are picked up live.
- Sliders open at the values currently in effect.
- Changes go straight to the X server (libXrandr): no xrandr process per step,
  no output re-probing (likely cause of brief black screens), no GUI freezes.
- DDC can't crash the app; the checkbox is only enabled when it can work, and
  the label under it says what's missing.
- Tray click shows, raises and focuses the window; quitting in any way
  (menu, tray, Ctrl+C, SIGTERM, logout) removes the tray icon.
- Nothing runs while idle.
"""

import shutil
import signal
import socket
import sys
import threading
import traceback
from os import path, remove, makedirs

from qtpy import QtCore, QtGui, QtWidgets
from qtpy.QtCore import QSize, Qt, Signal
from qtpy.QtGui import QIcon

from brightness_controller_linux.backend import ddc
from brightness_controller_linux.backend.x11 import open_backend
from brightness_controller_linux.ui.about import Ui_Form as About_Ui_Form
from brightness_controller_linux.ui.help import Ui_Form as Help_Ui_Form
from brightness_controller_linux.ui.license import Ui_Form as License_Ui_Form
from brightness_controller_linux.ui.mainwindow import Ui_MainWindow
from brightness_controller_linux.util import read_config as ReadConfig
from brightness_controller_linux.util import resource_provider as rp
from brightness_controller_linux.util import write_config as WriteConfig
from brightness_controller_linux.util.QtSingleApplication import QtSingleApplication

APP_ID = 'PHIR-HWOH-MEIZ-AHTA'
CONFIG_DIR = path.join(path.expanduser('~'), '.config', 'brightness_controller')

# Short texts for the existing label under the DDC checkbox.
DDC_LABELS = {
    "missing": "Install ddcutil 1.2+ for DDC",
    "old": "Update ddcutil to 1.2+ for DDC",
    "noi2c": "Load i2c-dev module for DDC",
    "noperm": "Join the 'i2c' group for DDC",
    "nomon": "Laptop Displays Not Supported",
}


def to_slider(value: float) -> int:
    """0.01..1.00 -> slider 0..99 (the original app's mapping)."""
    return max(0, min(99, round(value * 100) - 1))


def from_slider(position: int) -> float:
    return (position + 1) / 100


class _Bridge(QtCore.QObject):
    """Carries results from worker threads back to the GUI thread."""
    ddc_probed = Signal(object)
    message = Signal(str)


class MyApplication(QtWidgets.QMainWindow):

    def __init__(self, app, parent=None):
        QtWidgets.QMainWindow.__init__(self, parent)
        self.app = app
        self.ui = Ui_MainWindow()
        self.ui.setupUi(self)
        self.ui_icon = QIcon()
        self.ui_icon.addFile(rp.icon_path(), QSize(), QIcon.Normal, QIcon.Off)
        self.setWindowIcon(self.ui_icon)

        self.backend = open_backend()
        self.outputs = []
        self.display1 = None
        self.display2 = None
        self.temperature = 'Default'
        self.default_config = path.join(CONFIG_DIR, 'settings')
        self.tray_icon = None
        self.tray_menu = None
        self._quitting = False
        self._shut_down = False
        self._pending = set()

        self.ddc_status = None
        self.ddc_map = {}
        self._probing = False
        self.bridge = _Bridge()
        self.bridge.ddc_probed.connect(self._on_ddc_probed)
        self.bridge.message.connect(lambda m: self.statusBar().showMessage(m, 6000))
        self.ddc_writer = ddc.DdcWriter(on_error=self.bridge.message.emit)

        self.sliders = {
            'p': [self.ui.primary_brightness, self.ui.primary_red,
                  self.ui.primary_green, self.ui.primary_blue],
            's': [self.ui.secondary_brightness, self.ui.secondary_red,
                  self.ui.secondary_green, self.ui.secondary_blue],
        }

        # Apply slider changes once per event-loop pass (newest value wins).
        self._apply_timer = QtCore.QTimer(self, singleShot=True, interval=0)
        self._apply_timer.timeout.connect(self._apply_pending)
        # Re-apply once after a slider is let go, so the final value sticks.
        self._settle_timer = QtCore.QTimer(self, singleShot=True, interval=150)
        self._settle_timer.timeout.connect(self._apply_all)
        # Monitor changes arrive in bursts: handle them once.
        self._rescan_timer = QtCore.QTimer(self, singleShot=True, interval=300)
        self._rescan_timer.timeout.connect(self.rescan)

        self.setup_default_directory()
        self.setup_widgets()
        self.connect_handlers()

        # Monitor change notifications: RandR events from the X server (exact,
        # free while idle) plus Qt's screen signals as a backup.
        fd = self.backend.watch()
        self._x_notifier = None
        if fd is not None:
            self._x_notifier = QtCore.QSocketNotifier(
                fd, QtCore.QSocketNotifier.Read, self)
            self._x_notifier.activated.connect(self._on_x_events)
        for sig in (app.screenAdded, app.screenRemoved, app.primaryScreenChanged):
            sig.connect(lambda *_: self._rescan_timer.start())

        self.rescan()
        if path.exists(self.default_config):
            self.load_settings(self.default_config)

        if QtWidgets.QSystemTrayIcon.isSystemTrayAvailable():
            self.setup_tray(parent)
        self._start_ddc_probe()

    # --------------------------------------------------------------- setup
    def setup_default_directory(self):
        """ Create default settings directory if it doesnt exist """
        if not path.exists(CONFIG_DIR):
            try:
                makedirs(CONFIG_DIR)
            except OSError as e:
                self._show_error(str(e))

    def setup_widgets(self):
        """creates the help/about/license windows"""
        self.license_widget = LicenseForm()
        self.license_widget.hide()
        self.about_widget = AboutForm()
        self.about_widget.hide()
        self.help_widget = HelpForm()
        self.help_widget.hide()

    def connect_handlers(self):
        """Connects the handlers of GUI widgets"""
        for side, sliders in self.sliders.items():
            for s in sliders:
                s.setTracking(True)
                s.valueChanged.connect(lambda _v, sd=side: self._queue(sd))
                s.sliderReleased.connect(self._settle_timer.start)
        self.ui.directControlBox.toggled.connect(self.directControlUpdate)

        if path.exists(self.default_config):
            self.ui.actionClearDefault.setVisible(True)
        self.ui.actionClearDefault.triggered.connect(self.delete_default_settings)
        self.ui.actionDefault.triggered.connect(lambda: self.save_settings(True))

        self.ui.comboBox.activated[str].connect(self.combo_activated)
        self.ui.primary_combobox.activated[int].connect(
            lambda i: self._source_changed('p', i))
        self.ui.secondary_combo.activated[int].connect(
            lambda i: self._source_changed('s', i))
        self.ui.actionAbout.triggered.connect(self.show_about)
        self.ui.actionExit.triggered.connect(self.confirm_quit)
        self.ui.actionHelp.triggered.connect(self.show_help)
        self.ui.actionLicense.triggered.connect(self.show_license)
        self.ui.actionSave.triggered.connect(lambda: self.save_settings())
        self.ui.actionLoad.triggered.connect(lambda: self.load_settings())

    # ------------------------------------------------------------ monitors
    def _on_x_events(self, *_):
        if self.backend.drain_events():
            self._rescan_timer.start()

    def rescan(self):
        """Re-detect monitors. Primary panel = the primary monitor, secondary
        panel = the next one; sliders show what's currently in effect."""
        self.backend.forget_crtcs()
        before = [o.name for o in self.outputs]
        self.outputs = self.backend.outputs()      # primary first
        names = [o.name for o in self.outputs]
        self.display1 = names[0] if names else None
        self.display2 = names[1] if len(names) > 1 else None

        for combo in (self.ui.primary_combobox, self.ui.secondary_combo):
            combo.blockSignals(True)
            combo.clear()
            if len(names) < 2:
                combo.addItem("Disabled")
                combo.setEnabled(False)
            else:
                combo.addItems(names)
                combo.setEnabled(True)
            combo.blockSignals(False)
        if len(names) >= 2:
            self.ui.primary_combobox.setCurrentIndex(0)
            self.ui.secondary_combo.setCurrentIndex(1)
        self.enable_secondary_widgets(self.display2 is not None)

        self._update_ddc()
        self.load_sliders('p')
        self.load_sliders('s')
        if self.backend.drain_events():   # events queued during our queries
            self._rescan_timer.start()
        if before and set(names) != set(before) and shutil.which("ddcutil"):
            self._start_ddc_probe()

    def _display(self, side):
        return self.display1 if side == 'p' else self.display2

    def load_sliders(self, side):
        """Show the values currently in effect, without re-applying them."""
        name = self._display(side)
        if name is None:
            return
        b, r, g, bl = self.backend.get(name)
        mon = self._ddc_monitor(side)
        values = [mon.percent if mon else to_slider(b),
                  to_slider(r), to_slider(g), to_slider(bl)]
        for s, v in zip(self.sliders[side], values):
            s.blockSignals(True)
            s.setValue(v)
            s.blockSignals(False)

    def _source_changed(self, side, index):
        if index < 0 or index >= len(self.outputs):
            return
        if side == 'p':
            self.display1 = self.outputs[index].name
        else:
            self.display2 = self.outputs[index].name
        self._update_ddc()
        self.load_sliders(side)

    def enable_secondary_widgets(self, boolean):
        for s in self.sliders['s']:
            s.setEnabled(boolean)

    # ------------------------------------------------------------ applying
    def _queue(self, side):
        self._pending.add(side)
        if not self._apply_timer.isActive():
            self._apply_timer.start()

    def _apply_pending(self):
        pending, self._pending = self._pending, set()
        for side in pending:
            self._apply(side)
        self._on_x_events()

    def _apply_all(self):
        self._apply('p')
        self._apply('s')

    def _apply(self, side):
        name = self._display(side)
        if name is None:
            return
        v = [s.value() for s in self.sliders[side]]
        mon = self._ddc_monitor(side)
        if mon is not None:
            if v[0] != mon.percent:
                self.ddc_writer.set(mon, v[0])
            brightness = 1.0          # the monitor dims itself
        else:
            brightness = from_slider(v[0])
        self.backend.set(name, brightness, from_slider(v[1]),
                         from_slider(v[2]), from_slider(v[3]))

    # ------------------------------------------------------------------ DDC
    def _ddc_monitor(self, side):
        if not self.ui.directControlBox.isChecked():
            return None
        return self.ddc_map.get(self._display(side))

    def _start_ddc_probe(self):
        if self._probing:
            return
        if shutil.which("ddcutil") is None:
            self._on_ddc_probed(ddc.probe())     # instant
            return
        self._probing = True
        self.ui.ddcutilsNotInstalled.setText("Checking DDC support…")
        self.ui.ddcutilsNotInstalled.setVisible(True)

        def work():
            try:
                status = ddc.probe()
            except Exception:
                status = ddc.DdcStatus(False, "DDC check failed", [], "nomon")
            self.bridge.ddc_probed.emit(status)
        threading.Thread(target=work, daemon=True).start()

    def _on_ddc_probed(self, status):
        self._probing = False
        self.ddc_status = status
        self._update_ddc()

    def _update_ddc(self):
        status = self.ddc_status
        if status is None:
            return
        self.ddc_map = ddc.match(status.monitors, self.outputs) \
            if status.available else {}
        box, label = self.ui.directControlBox, self.ui.ddcutilsNotInstalled
        if self.ddc_map:
            box.setEnabled(True)
            label.setVisible(False)
        else:
            if box.isChecked():
                box.setChecked(False)
            box.setEnabled(False)
            label.setText(DDC_LABELS.get(status.code, DDC_LABELS["nomon"]))
            label.setVisible(True)
        self._ddc_slider_state()

    def _ddc_slider_state(self):
        on = self.ui.directControlBox.isChecked()
        for side in ('p', 's'):
            s = self.sliders[side][0]
            has = self._display(side) in self.ddc_map
            s.setMaximum(100 if on and has else 99)
            if side == 's' and self.display2 is None:
                continue
            # As before: in DDC mode a monitor without DDC can't be dimmed here.
            s.setEnabled(not on or has)

    def directControlUpdate(self, on):
        self._ddc_slider_state()
        for side in ('p', 's'):
            name = self._display(side)
            if name is None:
                continue
            if not on and name in self.ddc_map:
                # Back to software brightness, which DDC mode kept at 100%.
                s = self.sliders[side][0]
                s.blockSignals(True)
                s.setValue(99)
                s.blockSignals(False)
            self.load_sliders(side)
            self._apply(side)

    # --------------------------------------------------------- temperature
    def combo_activated(self, text):
        """ Designates values to display and to sliders """
        presets = {
            'Default': [255, 255, 255],
            '1900K Candle': [255, 147, 41],
            '2600K 40W Tungsten': [255, 197, 143],
            '2850K 100W Tungsten': [255, 214, 170],
            '3200K Halogen': [255, 241, 224],
            '5200K Carbon Arc': [255, 250, 244],
            '5400K High Noon': [255, 255, 251],
            '6000K Direct Sun': [255, 255, 255],
            '7000K Overcast Sky': [201, 226, 255],
            '20000K Clear Blue Sky': [64, 156, 255],
        }
        if text not in presets:
            return
        self.temperature = text
        self.change_primary_sliders(presets[text])
        if self.display2 is not None:
            self.change_secondary_sliders(presets[text])

    def change_primary_sliders(self, rgb):
        slider_r, slider_g, slider_b = (int((c * 100) / 255) for c in rgb)
        self.ui.primary_red.setValue(slider_r)
        self.ui.primary_green.setValue(slider_g)
        self.ui.primary_blue.setValue(slider_b)

    def change_secondary_sliders(self, rgb):
        slider_r, slider_g, slider_b = (int((c * 100) / 255) for c in rgb)
        self.ui.secondary_red.setValue(slider_r)
        self.ui.secondary_green.setValue(slider_g)
        self.ui.secondary_blue.setValue(slider_b)

    def primary_sliders_in_rgb_0_99(self, br_rgb):
        for s, v in zip(self.sliders['p'], br_rgb):
            s.setValue(v)

    def secondary_sliders_in_rgb_0_99(self, br_rgb):
        for s, v in zip(self.sliders['s'], br_rgb):
            s.setValue(v)

    # -------------------------------------------------------------- dialogs
    def show_about(self):
        self.about_widget.show()

    def show_license(self):
        self.license_widget.show()

    def show_help(self):
        self.help_widget.show()

    def _show_error(self, message):
        QtWidgets.QMessageBox.critical(self, 'Error', message)

    # ------------------------------------------------------------- profiles
    def save_settings(self, default=False):
        """ save current primary and secondary display settings"""
        file_path = self.default_config if default else \
            QtWidgets.QFileDialog.getSaveFileName()[0]
        if not file_path:
            return
        if default:
            self.ui.actionClearDefault.setVisible(True)
        try:
            if self.display2 is None:
                WriteConfig.write_primary_display(
                    self.return_current_primary_settings(), file_path)
            else:
                WriteConfig.write_both_display(
                    self.return_current_primary_settings(),
                    self.return_current_secondary_settings(), file_path)
        except OSError:
            self._show_error(
                "Does not have permission to write file at " + file_path)

    def delete_default_settings(self):
        if path.exists(self.default_config):
            try:
                remove(self.default_config)
                self.ui.actionClearDefault.setVisible(False)
            except OSError as e:
                self._show_error(str(e))

    def _load_temperature(self, text='Default'):
        self.temperature = text
        index = self.ui.comboBox.findText(text, QtCore.Qt.MatchFixedString)
        if index >= 0:
            self.ui.comboBox.setCurrentIndex(index)

    def load_settings(self, location=None):
        """ Load current primary and secondary display settings """
        file_path = location or QtWidgets.QFileDialog.getOpenFileName()[0]
        if not file_path or not path.exists(file_path):
            return
        try:
            loaded = ReadConfig.read_configuration(file_path)
        except Exception as e:
            self._show_error(f"Can't read {file_path}:\n{e}")
            return
        if len(loaded) == 5:
            self._load_temperature(loaded[4])
            self.primary_sliders_in_rgb_0_99(loaded[:4])
        elif len(loaded) == 11:
            if self.display2 is None:
                self.primary_sliders_in_rgb_0_99(loaded[:4])
                return
            self._load_temperature(loaded[5])
            for combo, side, source in ((self.ui.primary_combobox, 'p', loaded[4]),
                                        (self.ui.secondary_combo, 's', loaded[10])):
                index = combo.findText(source, QtCore.Qt.MatchFixedString)
                if index >= 0:
                    combo.setCurrentIndex(index)
                    self._source_changed(side, index)
            self.primary_sliders_in_rgb_0_99(loaded[:4])
            self.secondary_sliders_in_rgb_0_99(loaded[6:10])

    def return_current_primary_settings(self):
        return [*(s.value() for s in self.sliders['p']), self.display1,
                self.temperature]

    def return_current_secondary_settings(self):
        return [*(s.value() for s in self.sliders['s']), self.display2,
                self.temperature]

    # -------------------------------------------------------- tray / window
    def setup_tray(self, parent):
        self.tray_menu = QtWidgets.QMenu(parent)
        self.tray_menu.addAction("Show", self.show_and_focus)
        self.tray_menu.addAction("Quit", self.confirm_quit)
        icon = QtGui.QIcon()
        icon.addPixmap(QtGui.QPixmap(rp.icon_path()), QtGui.QIcon.Normal,
                       QtGui.QIcon.Off)
        self.tray_icon = QtWidgets.QSystemTrayIcon(icon, self)
        self.tray_icon.activated.connect(self._icon_activated)
        self.tray_icon.setContextMenu(self.tray_menu)
        self.tray_icon.show()

    def _icon_activated(self, reason):
        if reason in (QtWidgets.QSystemTrayIcon.Trigger,
                      QtWidgets.QSystemTrayIcon.DoubleClick,
                      QtWidgets.QSystemTrayIcon.MiddleClick):
            self.show_and_focus()

    def show_and_focus(self):
        self.show()
        self.setWindowState((self.windowState() & ~Qt.WindowMinimized)
                            | Qt.WindowActive)
        self.raise_()
        self.activateWindow()
        handle = self.windowHandle()
        if handle is not None:
            handle.requestActivate()

    def confirm_quit(self):
        reply = QtWidgets.QMessageBox.question(
            self, 'Message', "Are you sure to quit?",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
            QtWidgets.QMessageBox.No)
        if reply == QtWidgets.QMessageBox.Yes:
            self.quit_app()

    def quit_app(self):
        self._quitting = True
        self.app.quit()

    def closeEvent(self, event):
        """Closing the window keeps the app in the tray (if there is one)."""
        if self._quitting or self.tray_icon is None:
            event.accept()
            self.quit_app()
        else:
            event.ignore()
            self.hide()

    def shutdown(self):
        """Runs once on every way out (Quit, Ctrl+C, SIGTERM, logout)."""
        if self._shut_down:
            return
        self._shut_down = True
        try:
            self._apply_pending()
            self.backend.flush()
        finally:
            if self.tray_icon is not None:
                self.tray_icon.hide()
                self.tray_icon.setContextMenu(None)
                self.tray_icon.deleteLater()
                self.tray_icon = None
            for w in (self.license_widget, self.about_widget, self.help_widget):
                w.close()
            self.hide()
            if self._x_notifier is not None:
                self._x_notifier.setEnabled(False)
            self.backend.close()


class LicenseForm(QtWidgets.QWidget):
    """License Form widget initialization"""

    def __init__(self, parent=None):
        QtWidgets.QWidget.__init__(self, parent)
        self.ui = License_Ui_Form()
        self.ui.setupUi(self)
        self.main_window = None

    def set_main_window(self, main_win):
        self.main_window = main_win


class AboutForm(QtWidgets.QWidget):
    """About Form widget initialization"""

    def __init__(self, parent=None):
        QtWidgets.QWidget.__init__(self, parent)
        self.ui = About_Ui_Form()
        self.ui.setupUi(self)
        self.main_window = None

    def set_main_window(self, main_win):
        self.main_window = main_win


class HelpForm(QtWidgets.QWidget):
    """Help Form widget initialization"""

    def __init__(self, parent=None):
        QtWidgets.QWidget.__init__(self, parent)
        self.ui = Help_Ui_Form()
        self.ui.setupUi(self)
        self.main_window = None

    def set_main_window(self, main_win):
        self.main_window = main_win


def _install_signal_handlers(app, quit_app):
    """Quit cleanly on Ctrl+C, SIGTERM and SIGHUP (tray icon removed)."""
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
    """Log errors in slots instead of aborting (which left a dead tray icon)."""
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
        app.sendMessage("show")
        return 0
    if shutil.which("xrandr") is None:
        QtWidgets.QMessageBox.critical(
            None, "Brightness Controller",
            "xrandr was not found.\n\nInstall it (for example the "
            "'x11-xserver-utils' package on Debian/Ubuntu or 'xorg-xrandr' "
            "on Arch) and try again.")
        return 1
    app.setQuitOnLastWindowClosed(False)
    window = MyApplication(app)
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
