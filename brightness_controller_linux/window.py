"""Main window: one control panel per monitor in use."""
from __future__ import annotations

import shutil
import threading

from qtpy import QtCore, QtGui, QtWidgets
from qtpy.QtCore import Qt, Signal

from brightness_controller_linux import autostart, settings, theme
from brightness_controller_linux.backend import ddc
from brightness_controller_linux.backend.x11 import open_backend
from brightness_controller_linux.ui.about import Ui_Form as About_Ui_Form
from brightness_controller_linux.ui.help import Ui_Form as Help_Ui_Form
from brightness_controller_linux.ui.license import Ui_Form as License_Ui_Form
from brightness_controller_linux.util import resource_provider as rp

# Colour temperature presets (RGB 0-255), as in the original app.
TEMPERATURES = {
    "Default": (255, 255, 255),
    "1900K Candle": (255, 147, 41),
    "2600K 40W Tungsten": (255, 197, 143),
    "2850K 100W Tungsten": (255, 214, 170),
    "3200K Halogen": (255, 241, 224),
    "5200K Carbon Arc": (255, 250, 244),
    "5400K High Noon": (255, 255, 251),
    "6000K Direct Sun": (255, 255, 255),
    "7000K Overcast Sky": (201, 226, 255),
    "20000K Clear Blue Sky": (64, 156, 255),
}
CUSTOM = "Custom"
MIXED = "Mixed"
BRIGHTNESS_MIN = 5   # % - lower than this the screen is effectively black
COLOUR_MIN = 1
DEFAULT_VALUES = (100, 100, 100, 100)
# Window contents grow and shrink with the window, within these limits. Below
# MIN_SCALE they stop shrinking and a scrollbar appears under the panels.
MIN_SCALE = 0.8
MAX_SCALE = 3.0
SCALE_STEP = 0.05          # scale changes in steps: fewer relayouts, no jitter
SLIDER_HEIGHT = 170        # slider height at scale 1


def preset_percent(rgb) -> tuple[int, int, int]:
    """Slider values for a preset (same mapping as the original app)."""
    return tuple(min(100, int(c * 100 / 255) + 1) for c in rgb)


def temperature_for(rgb_percent) -> str:
    for name, rgb in TEMPERATURES.items():
        if preset_percent(rgb) == tuple(rgb_percent):
            return name
    return CUSTOM


class JumpClickStyle(QtWidgets.QProxyStyle):
    """Left-click on a slider's bar moves the handle straight to that spot and
    keeps hold of it, so dragging continues smoothly from there (instead of
    stepping by a page per click).

    Also scales slider handles and check box ticks with the window (scale).
    """

    _SCALED = (QtWidgets.QStyle.PM_SliderThickness,
               QtWidgets.QStyle.PM_SliderLength,
               QtWidgets.QStyle.PM_SliderControlThickness,
               QtWidgets.QStyle.PM_IndicatorWidth,
               QtWidgets.QStyle.PM_IndicatorHeight)

    def __init__(self, *args):
        super().__init__(*args)
        self.scale = 1.0

    def styleHint(self, hint, option=None, widget=None, returnData=None):
        if hint == QtWidgets.QStyle.SH_Slider_AbsoluteSetButtons:
            button = Qt.LeftButton
            return int(getattr(button, "value", button))   # Qt6 enums aren't ints
        return super().styleHint(hint, option, widget, returnData)

    def pixelMetric(self, metric, option=None, widget=None):
        value = super().pixelMetric(metric, option, widget)
        if self.scale != 1.0 and metric in self._SCALED:
            return max(1, round(value * self.scale))
        return value


_jump_style = None


def jump_click_style() -> QtWidgets.QProxyStyle:
    global _jump_style
    if _jump_style is None:
        _jump_style = JumpClickStyle()            # wraps the app's style
        _jump_style.setParent(QtWidgets.QApplication.instance())
    return _jump_style


def selectable_label(text: str = "") -> QtWidgets.QLabel:
    """A label whose text can be selected with the mouse and copied."""
    label = QtWidgets.QLabel(text)
    label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return label


class MonitorPanel(QtWidgets.QWidget):
    """Brightness + R/G/B sliders and a temperature menu for one monitor:
    its title (connector and role) above a frame, the model under the menu.
    Both names can be selected and copied."""

    changed = Signal(str)          # output name
    released = Signal(str)         # slider let go
    brightness_changed = Signal(str)

    def __init__(self, name: str, parent=None):
        super().__init__(parent)
        self.name = name
        self.ddc_monitor: ddc.DdcMonitor | None = None
        self.ddc_active = False
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(2)
        self.title_label = selectable_label()
        outer.addWidget(self.title_label)
        self.box = QtWidgets.QGroupBox()
        outer.addWidget(self.box, 1)
        grid = QtWidgets.QGridLayout(self.box)
        grid.setHorizontalSpacing(14)
        self.sliders: list[QtWidgets.QSlider] = []
        self.value_labels: list[QtWidgets.QLabel] = []
        for col, (text, minimum) in enumerate((("Brightness", BRIGHTNESS_MIN),
                                               ("R", COLOUR_MIN),
                                               ("G", COLOUR_MIN),
                                               ("B", COLOUR_MIN))):
            s = QtWidgets.QSlider(Qt.Vertical)
            s.setStyle(jump_click_style())
            s.setRange(minimum, 100)
            s.setSingleStep(1)
            s.setPageStep(5)
            s.setTracking(True)
            s.setMinimumHeight(SLIDER_HEIGHT)
            s.valueChanged.connect(lambda _v, c=col: self._on_slider(c))
            s.sliderReleased.connect(lambda: self.released.emit(self.name))
            value = QtWidgets.QLabel("100%")
            value.setAlignment(Qt.AlignCenter)
            label = QtWidgets.QLabel(text)
            label.setAlignment(Qt.AlignCenter)
            grid.addWidget(s, 0, col, Qt.AlignHCenter)
            grid.addWidget(value, 1, col)
            grid.addWidget(label, 2, col)
            self.sliders.append(s)
            self.value_labels.append(value)
        self.brightness_label = grid.itemAtPosition(2, 0).widget()
        self.temperature = QtWidgets.QComboBox()
        self.temperature.addItems([*TEMPERATURES, CUSTOM])
        self.temperature.setToolTip("Colour temperature")
        self.temperature.activated.connect(self._on_temperature)
        grid.addWidget(self.temperature, 3, 0, 1, 4)
        self.model_label = selectable_label()
        self.model_label.setAlignment(Qt.AlignCenter)
        grid.addWidget(self.model_label, 4, 0, 1, 4)
        self._set_custom_visible(False)

    # ---- names
    def setTitle(self, text: str):
        self.title_label.setText(text)

    def title(self) -> str:
        return self.title_label.text()

    def set_model(self, model: str, show_line: bool):
        """Model name under the menu. show_line keeps the (empty) line when
        another panel has a model, so all panels stay the same height."""
        # An empty label has no height: a space keeps the line's height.
        self.model_label.setText(model or " ")
        self.model_label.setTextInteractionFlags(
            Qt.TextSelectableByMouse if model else Qt.NoTextInteraction)
        self.model_label.setVisible(show_line)

    # ---- values (percent)
    def values(self) -> tuple[int, int, int, int]:
        return tuple(s.value() for s in self.sliders)

    def set_values(self, values, temperature: str | None = None):
        """Show values without applying them."""
        for s, label, v in zip(self.sliders, self.value_labels, values):
            s.blockSignals(True)
            s.setValue(int(round(v)))
            s.blockSignals(False)
            label.setText(f"{s.value()}%")
        self._sync_temperature(temperature)

    def set_ddc(self, monitor: ddc.DdcMonitor | None, active: bool):
        self.ddc_monitor = monitor
        self.ddc_active = bool(monitor and active)
        self.brightness_label.setText("Brightness\n(DDC)" if self.ddc_active
                                      else "Brightness")
        self.sliders[0].setToolTip(
            "Monitor hardware brightness (DDC/CI)" if self.ddc_active else "")

    def _on_slider(self, col: int):
        self.value_labels[col].setText(f"{self.sliders[col].value()}%")
        if col == 0:
            self.brightness_changed.emit(self.name)
        else:
            self._sync_temperature()
        self.changed.emit(self.name)

    def _on_temperature(self, index: int):
        self.apply_preset(self.temperature.itemText(index))

    def apply_preset(self, name: str):
        """Set this monitor's colours to a temperature preset (brightness kept)."""
        if name not in TEMPERATURES:
            return
        r, g, b = preset_percent(TEMPERATURES[name])
        self.set_values((self.sliders[0].value(), r, g, b), name)
        self.changed.emit(self.name)

    def _sync_temperature(self, name: str | None = None):
        name = name or temperature_for(self.values()[1:])
        self._set_custom_visible(name == CUSTOM)
        self.temperature.setCurrentText(name)

    def _set_custom_visible(self, visible: bool):
        view = self.temperature.view()
        view.setRowHidden(self.temperature.count() - 1, not visible)


class _Bridge(QtCore.QObject):
    """Carries results from worker threads back to the GUI thread."""
    ddc_probed = Signal(object)
    message = Signal(str)


class PanelScroll(QtWidgets.QScrollArea):
    """Scroll area that asks for its content's full size (a plain one caps
    its size hint), so the window's natural size fits all panels."""

    def sizeHint(self):
        w = self.widget()
        return w.sizeHint() if w is not None else super().sizeHint()

    measuring = False      # True while the window measures its natural size

    def minimumSizeHint(self):
        # Any width (it scrolls), but tall enough for the panels + scrollbar.
        w = self.widget()
        if w is None:
            return QtCore.QSize(0, 0)
        bar = self.horizontalScrollBar()
        height = w.minimumSizeHint().height()
        if bar.isVisible() and not self.measuring:
            height += bar.sizeHint().height()
        return QtCore.QSize(0, height)


class MainWindow(QtWidgets.QMainWindow):

    def __init__(self, app: QtWidgets.QApplication):
        super().__init__()
        self.app = app
        self.backend = open_backend()
        self.prefs = settings.load_prefs()
        self.panels: dict[str, MonitorPanel] = {}
        self.outputs = []
        self._pending: set[str] = set()
        self._quitting = False
        self._shut_down = False
        self.ddc_status: ddc.DdcStatus | None = None
        self.ddc_map: dict[str, ddc.DdcMonitor] = {}
        self._probing = False

        self.bridge = _Bridge()
        self.bridge.ddc_probed.connect(self._on_ddc_probed)
        self.bridge.message.connect(lambda m: self.statusBar().showMessage(m, 6000))
        self.ddc_writer = ddc.DdcWriter(on_error=self.bridge.message.emit)

        self.setWindowTitle("Brightness Controller")
        self._scale = 1.0
        self._base_font = QtGui.QFont(self.font())
        self._base = QtCore.QSize()          # content size at scale 1
        self._sizes: dict[float, QtCore.QSize] = {}   # measured, per scale
        self._min = QtCore.QSize()
        self._preferred = 1.0                # scale the user chose by resizing
        self._auto_fit = False
        self._scale_timer = QtCore.QTimer(self, singleShot=True, interval=30)
        self._scale_timer.timeout.connect(self._rescale)
        self.icon = QtGui.QIcon(rp.icon_path())
        self.setWindowIcon(self.icon)
        self._build_ui()
        self._build_menu()
        self._apply_theme()

        # Apply slider changes at most once per event-loop pass (newest wins).
        self._apply_timer = QtCore.QTimer(self, singleShot=True, interval=0)
        self._apply_timer.timeout.connect(self._apply_pending)
        # Re-apply once after a slider is let go, so the final value always sticks.
        self._settle_timer = QtCore.QTimer(self, singleShot=True, interval=150)
        self._settle_timer.timeout.connect(self._apply_all)
        # Monitor changes arrive as bursts of events: handle them once.
        self._rescan_timer = QtCore.QTimer(self, singleShot=True, interval=300)
        self._rescan_timer.timeout.connect(self.rescan)
        for sig in (app.screenAdded, app.screenRemoved, app.primaryScreenChanged):
            sig.connect(self._screens_changed)
        for screen in app.screens():
            self._watch_screen(screen)
        # RandR events straight from the X server: catches every change,
        # including ones Qt ignores. Idle cost: none (just a watched socket).
        fd = self.backend.watch()
        self._x_notifier = None
        if fd is not None:
            self._x_notifier = QtCore.QSocketNotifier(fd, QtCore.QSocketNotifier.Read, self)
            self._x_notifier.activated.connect(self._on_x_events)

        self.rescan()
        if settings.DEFAULT_PROFILE.exists():
            self._load_profile(settings.DEFAULT_PROFILE, quiet=True)
        self._setup_tray()
        self._start_ddc_probe()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        central = QtWidgets.QWidget()
        grid = QtWidgets.QGridLayout(central)
        grid.setColumnStretch(0, 1)     # extra room goes to the panels
        grid.setRowStretch(0, 1)
        # Everything in the window scales with its size (see _rescale). The
        # panels sit in a horizontal scroll area: when they don't fit even at
        # the smallest scale, a scrollbar appears under them.
        self.panels_widget = QtWidgets.QWidget()
        self.panels_row = QtWidgets.QHBoxLayout(self.panels_widget)
        self.panels_row.setContentsMargins(0, 0, 0, 0)
        self.scroll = PanelScroll()
        self.scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.panels_widget)
        grid.addWidget(self.scroll, 0, 0)
        self._side_layout_grid = grid

        self.no_monitors = QtWidgets.QLabel(
            "No adjustable monitors found.\nIs this an X11 session?")
        self.no_monitors.setAlignment(Qt.AlignCenter)
        self.no_monitors.setMinimumSize(260, 200)
        self.panels_row.addWidget(self.no_monitors)

        side = QtWidgets.QVBoxLayout()
        title = QtWidgets.QLabel("Advanced")
        font = QtGui.QFont()          # only bold: size follows the window's scale
        font.setBold(True)
        title.setFont(font)
        side.addWidget(title)
        # One preset for every monitor. Shows "Mixed" (only then) when the
        # monitors differ, "Custom" (only then) when all share hand-set colours.
        self.all_temp_label = QtWidgets.QLabel("Colour temperature\n(all monitors)")
        side.addWidget(self.all_temp_label)
        self.all_temp = QtWidgets.QComboBox()
        self.all_temp.addItems([MIXED, *TEMPERATURES, CUSTOM])
        self.all_temp.setToolTip("Set the colour temperature of every monitor")
        self.all_temp.activated.connect(self._on_all_temperature)
        side.addWidget(self.all_temp)
        side.addSpacing(8)
        self.ddc_box = QtWidgets.QCheckBox("Direct Control (DDC)")
        self.ddc_box.setEnabled(False)
        self.ddc_box.setStyle(jump_click_style())
        self.ddc_box.toggled.connect(self._on_ddc_toggled)
        # A disabled checkbox shows no tooltip in some styles; this wrapper does.
        self.ddc_box_holder = QtWidgets.QWidget()
        self.ddc_box_holder.setLayout(QtWidgets.QVBoxLayout())
        self.ddc_box_holder.layout().setContentsMargins(0, 0, 0, 0)
        self.ddc_box_holder.layout().addWidget(self.ddc_box)
        side.addWidget(self.ddc_box_holder)
        self.reset_button = QtWidgets.QPushButton("Reset all")
        self.reset_button.setToolTip(
            "Set every monitor back to full brightness, normal colours and "
            "the Default temperature")
        self.reset_button.clicked.connect(self.reset_all)
        side.addWidget(self.reset_button)

        side.addSpacing(16)
        appearance = QtWidgets.QLabel("Appearance")
        appearance.setFont(font)
        side.addWidget(appearance)
        theme_row = QtWidgets.QHBoxLayout()
        theme_row.addWidget(QtWidgets.QLabel("Theme"))
        self.theme_box = QtWidgets.QComboBox()
        self.theme_box.addItems(theme.THEMES)
        self.theme_box.setItemData(
            theme.THEMES.index(theme.SYSTEM),
            "Follow the desktop: dark if its theme is dark", Qt.ToolTipRole)
        saved = self.prefs.get("theme", theme.DEFAULT)
        self.theme_box.setCurrentText(saved if saved in theme.THEMES else theme.DEFAULT)
        self.theme_box.setToolTip("Colours of this window")
        self.theme_box.activated.connect(self._on_theme)
        theme_row.addWidget(self.theme_box, 1)
        side.addLayout(theme_row)
        side.addStretch(1)
        grid.addLayout(side, 0, 1)

        self.reset_on_exit = QtWidgets.QCheckBox("Reset to default on exit")
        self.reset_on_exit.setToolTip(
            "When Brightness Controller quits (not when the window is closed "
            "to the tray), set all monitors back to default")
        self.reset_on_exit.setStyle(jump_click_style())
        self.reset_on_exit.setChecked(bool(self.prefs.get("reset_on_exit", False)))
        self.reset_on_exit.toggled.connect(self._on_reset_on_exit)
        grid.addWidget(self.reset_on_exit, 1, 0, Qt.AlignLeft)

        self.autostart_box = QtWidgets.QCheckBox("Start in the tray when I log in")
        self.autostart_box.setToolTip(
            "Start Brightness Controller hidden in the system tray when you "
            "log in")
        self.autostart_box.setStyle(jump_click_style())
        self.autostart_box.setChecked(autostart.is_enabled())
        self.autostart_box.toggled.connect(self._on_autostart)
        grid.addWidget(self.autostart_box, 2, 0, Qt.AlignLeft)
        self.setCentralWidget(central)
        self.statusBar()

    def _build_menu(self):
        bar = self.menuBar()
        file_menu = bar.addMenu("&File")
        file_menu.addAction("&Save profile…", self.save_profile_dialog)
        file_menu.addAction("&Load profile…", self.load_profile_dialog)
        file_menu.addSeparator()
        file_menu.addAction("Save as &default", self.save_default_profile)
        self.clear_default_action = file_menu.addAction(
            "&Clear default", self.clear_default_profile)
        self.clear_default_action.setVisible(settings.DEFAULT_PROFILE.exists())
        file_menu.addSeparator()
        quit_action = file_menu.addAction("&Quit", self.quit_app)
        quit_action.setShortcut(QtGui.QKeySequence(QtGui.QKeySequence.StandardKey.Quit))
        help_menu = bar.addMenu("&Help")
        self._dialogs = {}
        for text, ui_cls in (("&Help", Help_Ui_Form), ("&About", About_Ui_Form),
                             ("&License", License_Ui_Form)):
            help_menu.addAction(text, lambda c=ui_cls: self._show_dialog(c))

    def _show_dialog(self, ui_cls):
        w = self._dialogs.get(ui_cls)
        if w is None:
            w = QtWidgets.QWidget()
            w.ui = ui_cls()
            w.ui.setupUi(w)
            w.setWindowIcon(self.icon)
            self._dialogs[ui_cls] = w
        w.show()
        w.raise_()
        w.activateWindow()

    # ------------------------------------------------------------ monitors
    def _on_x_events(self, *_):
        if self.backend.drain_events():
            self._rescan_timer.start()

    def _watch_screen(self, screen):
        screen.geometryChanged.connect(self._screens_changed)

    def _screens_changed(self, *args):
        if args and isinstance(args[0], QtGui.QScreen):
            self._watch_screen(args[0])
        self._rescan_timer.start()

    def rescan(self):
        """Rebuild panels from the monitors currently in use. Values shown are
        always read back from the X server, so they follow each monitor."""
        self.backend.forget_crtcs()
        before = [o.name for o in self.outputs]
        self.outputs = self.backend.outputs()
        names = [o.name for o in self.outputs]
        titles = self._titles(self.outputs)

        while self.panels_row.count():
            self.panels_row.takeAt(0)
        for gone in set(self.panels) - set(names):
            self.panels.pop(gone).deleteLater()
        for out, title in zip(self.outputs, titles):
            panel = self.panels.get(out.name)
            if panel is None:
                panel = MonitorPanel(out.name)
                panel.changed.connect(self._queue)
                panel.changed.connect(self._update_all_temperature)
                panel.released.connect(lambda _n: self._settle_timer.start())
                self.panels[out.name] = panel
            panel.setTitle(title)
            panel.set_model(out.model, any(o.model for o in self.outputs))
            panel.setToolTip(out.label + ("  (primary)" if out.primary else ""))
            panel.setEnabled(out.gamma_ok)
            b, r, g, bl = self.backend.get(out.name)
            panel.set_values((b * 100, r * 100, g * 100, bl * 100))
            self.panels_row.addWidget(panel)
            panel.show()        # now, not later: new panels count when measuring
        self.no_monitors.setVisible(not self.outputs)
        if not self.outputs:
            self.panels_row.addWidget(self.no_monitors)
        self._update_all_temperature()
        # Size the window to the panels at the current scale (capped to the
        # screen) once the layout settles, starting scrolled to the left.
        self._measure_base()
        QtCore.QTimer.singleShot(0, lambda: self.fit_to_screen(scroll_left=True))
        self._apply_ddc_mapping()
        # Events that arrived while we were querying sit in Xlib's queue
        # without waking the socket notifier: handle them now.
        if self.backend.drain_events():
            self._rescan_timer.start()
        if before and set(names) != set(before) and shutil.which("ddcutil"):
            self._start_ddc_probe()   # monitors came or went: re-check DDC

    @staticmethod
    def _titles(outputs) -> list[str]:
        """Connector name, plus the role where it applies: "DP-0 (Primary)",
        "HDMI-2 (Secondary)" (Secondary only with a primary and exactly one
        other), otherwise just "DP-1". The model is shown under the menu."""
        has_primary = any(o.primary for o in outputs)
        secondary = has_primary and len(outputs) == 2

        def titled(o):
            role = "Primary" if o.primary else "Secondary" if secondary else None
            return f"{o.name} ({role})" if role else o.name

        return [titled(o) for o in outputs]

    # ------------------------------------------------------------ applying
    def _queue(self, name: str):
        self._pending.add(name)
        if not self._apply_timer.isActive():
            self._apply_timer.start()

    def _apply_pending(self):
        pending, self._pending = self._pending, set()
        for name in pending:
            self._apply(name)
        self._on_x_events()

    def _apply_all(self):
        for name in self.panels:
            self._apply(name)

    def _apply(self, name: str):
        panel = self.panels.get(name)
        if panel is None:
            return
        b, r, g, bl = panel.values()
        if panel.ddc_active:
            if b != panel.ddc_monitor.percent:
                self.ddc_writer.set(panel.ddc_monitor, b)
            b = 100       # hardware does the dimming; keep software at 100%
        self.backend.set(name, b / 100, r / 100, g / 100, bl / 100)

    def reset_all(self):
        for name, panel in self.panels.items():
            if panel.ddc_active:
                panel.set_values((panel.values()[0], *DEFAULT_VALUES[1:]), "Default")
            else:
                panel.set_values(DEFAULT_VALUES, "Default")
            self._apply(name)
        self.backend.flush()
        self._update_all_temperature()

    # ------------------------------------------------------------------ DDC
    def _start_ddc_probe(self):
        if self._probing:
            return
        if shutil.which("ddcutil") is None:
            self._on_ddc_probed(ddc.probe())   # instant: just the tooltip text
            return
        self._probing = True
        self._set_ddc_ui(False, "Checking your monitors for DDC/CI support…")

        def work():
            try:
                status = ddc.probe()
            except Exception as e:  # never let DDC problems reach the GUI
                status = ddc.DdcStatus(False, f"DDC check failed: {e}", [])
            self.bridge.ddc_probed.emit(status)
        threading.Thread(target=work, daemon=True).start()

    def _on_ddc_probed(self, status: ddc.DdcStatus):
        self._probing = False
        self.ddc_status = status
        self._apply_ddc_mapping()

    def _apply_ddc_mapping(self):
        status = self.ddc_status
        if status is None:
            return
        self.ddc_map = ddc.match(status.monitors, self.outputs) \
            if status.available else {}
        if not self.ddc_map:
            reason = status.reason or ("None of the monitors in use answer "
                                       "DDC/CI brightness requests.")
            self._set_ddc_ui(False, reason)
        else:
            names = ", ".join(self.panels[n].title() for n in self.ddc_map
                              if n in self.panels)
            self._set_ddc_ui(True, f"Control the hardware brightness of: {names}")
        active = self.ddc_box.isChecked()
        for name, panel in self.panels.items():
            mon = self.ddc_map.get(name)
            was = panel.ddc_active
            panel.set_ddc(mon, active)
            if panel.ddc_active and not was:
                panel.set_values((mon.percent, *panel.values()[1:]))

    def _set_ddc_ui(self, enabled: bool, tooltip: str):
        if not enabled and self.ddc_box.isChecked():
            self.ddc_box.setChecked(False)
        self.ddc_box.setEnabled(enabled)
        self.ddc_box.setToolTip(tooltip)
        self.ddc_box_holder.setToolTip(tooltip)

    def _on_ddc_toggled(self, on: bool):
        for name, panel in self.panels.items():
            mon = self.ddc_map.get(name)
            if not mon:
                continue
            panel.set_ddc(mon, on)
            if on:
                # Slider now shows hardware brightness; software dimming off.
                panel.set_values((mon.percent, *panel.values()[1:]))
            else:
                panel.set_values((100, *panel.values()[1:]))
            self._apply(name)

    # ------------------------------------------------------------- profiles
    def _current_profile(self) -> settings.Profile:
        return {name: dict(zip(("brightness", "red", "green", "blue"),
                               p.values()), temperature=p.temperature.currentText())
                for name, p in self.panels.items()}

    # ------------------------------------------------- all-monitors preset
    def _on_all_temperature(self, index: int):
        name = self.all_temp.itemText(index)
        if name not in TEMPERATURES:
            self._update_all_temperature()   # Mixed/Custom: nothing to apply
            return
        for panel in self._adjustable_panels():
            panel.apply_preset(name)
        self._update_all_temperature()

    def _adjustable_panels(self) -> list[MonitorPanel]:
        return [p for p in self.panels.values() if p.isEnabled()]

    def _update_all_temperature(self, *_):
        panels = self._adjustable_panels()
        show = len(panels) > 1
        self.all_temp_label.setVisible(show)
        self.all_temp.setVisible(show)
        if not panels:
            return
        colours = {p.values()[1:] for p in panels}
        names = {p.temperature.currentText() for p in panels}
        if len(colours) > 1:
            state = MIXED
        elif len(names) == 1:
            state = names.pop()
        else:   # same colours, different names (e.g. Default vs 6000K)
            state = temperature_for(colours.pop())
        view = self.all_temp.view()
        view.setRowHidden(0, state != MIXED)
        view.setRowHidden(self.all_temp.count() - 1, state != CUSTOM)
        if self.all_temp.currentText() != state:
            self.all_temp.blockSignals(True)
            self.all_temp.setCurrentText(state)
            self.all_temp.blockSignals(False)

    def _load_profile(self, path, quiet=False):
        try:
            profile = settings.load_profile(path, [o.name for o in self.outputs])
        except (OSError, ValueError) as e:
            if not quiet:
                QtWidgets.QMessageBox.critical(self, "Error", f"Can't read {path}:\n{e}")
            return
        for name, vals in profile.items():
            panel = self.panels.get(name)
            if not panel:
                continue
            try:
                values = [int(vals[k]) for k in ("brightness", "red", "green", "blue")]
            except (KeyError, TypeError, ValueError):
                continue
            if panel.ddc_active:
                values[0] = panel.values()[0]
            panel.set_values(values, vals.get("temperature")
                             if vals.get("temperature") in TEMPERATURES and
                             preset_percent(TEMPERATURES[vals["temperature"]])
                             == tuple(values[1:]) else None)
            self._apply(name)
        self._update_all_temperature()

    def save_profile_dialog(self):
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save profile")
        if path:
            self._save(path)

    def save_default_profile(self):
        if self._save(settings.DEFAULT_PROFILE):
            self.clear_default_action.setVisible(True)

    def _save(self, path) -> bool:
        try:
            settings.save_profile(path, self._current_profile())
            return True
        except OSError as e:
            QtWidgets.QMessageBox.critical(self, "Error", f"Can't write {path}:\n{e}")
            return False

    def load_profile_dialog(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Load profile")
        if path:
            self._load_profile(path)

    def clear_default_profile(self):
        try:
            settings.DEFAULT_PROFILE.unlink(missing_ok=True)
        except OSError as e:
            QtWidgets.QMessageBox.critical(self, "Error", str(e))
            return
        self.clear_default_action.setVisible(False)

    def _apply_theme(self):
        theme.apply(self.app, self.theme_box.currentText())

    def _on_theme(self, _index: int):
        self._apply_theme()
        self.prefs["theme"] = self.theme_box.currentText()
        try:
            settings.save_prefs(self.prefs)
        except OSError as e:
            self.statusBar().showMessage(f"Couldn't save preference: {e}", 6000)

    def _on_reset_on_exit(self, on: bool):
        self.prefs["reset_on_exit"] = on
        try:
            settings.save_prefs(self.prefs)
        except OSError as e:
            self.statusBar().showMessage(f"Couldn't save preference: {e}", 6000)

    def _on_autostart(self, on: bool):
        try:
            autostart.enable() if on else autostart.disable()
        except OSError as e:
            self.statusBar().showMessage(f"Couldn't change login start: {e}", 8000)
            self.autostart_box.blockSignals(True)
            self.autostart_box.setChecked(autostart.is_enabled())
            self.autostart_box.blockSignals(False)

    # ------------------------------------------------------- tray / window
    def start_in_tray(self, wait_seconds: int = 15):
        """Start hidden in the tray. At login the panel's tray can appear a
        little after us: wait for it, and show the window if it never does."""
        if self.tray is not None:
            return
        self._tray_wait = 0

        def poll():
            self._tray_wait += 1
            if QtWidgets.QSystemTrayIcon.isSystemTrayAvailable():
                self._tray_timer.stop()
                self._setup_tray()
                if self.tray is None:
                    self.show()
            elif self._tray_wait >= wait_seconds:
                self._tray_timer.stop()
                self.show()        # no tray: don't leave the app invisible
        self._tray_timer = QtCore.QTimer(self, interval=1000)
        self._tray_timer.timeout.connect(poll)
        self._tray_timer.start()

    def _setup_tray(self):
        self.tray = None
        if not QtWidgets.QSystemTrayIcon.isSystemTrayAvailable():
            return
        menu = QtWidgets.QMenu(self)
        menu.addAction("Show", self.show_and_focus)
        menu.addAction("Reset all", self.reset_all)
        menu.addSeparator()
        menu.addAction("Quit", self.confirm_quit)
        self.tray = QtWidgets.QSystemTrayIcon(self.icon, self)
        self.tray.setToolTip("Brightness Controller")
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray)
        self.tray.show()

    def _on_tray(self, reason):
        if reason in (QtWidgets.QSystemTrayIcon.Trigger,
                      QtWidgets.QSystemTrayIcon.DoubleClick,
                      QtWidgets.QSystemTrayIcon.MiddleClick):
            self.show_and_focus()

    # ------------------------------------------------------------- scaling
    def _apply_scale(self, scale: float):
        """Scale fonts, spacing and sliders of everything in the window."""
        central = self.centralWidget()
        jump_click_style().scale = scale
        font = QtGui.QFont(self._base_font)
        if font.pointSizeF() > 0:
            font.setPointSizeF(font.pointSizeF() * scale)
        else:
            font.setPixelSize(max(1, round(font.pixelSize() * scale)))
        central.setFont(font)
        for lay in [central.layout(), *central.findChildren(QtWidgets.QLayout)]:
            base = lay.property("bc_base")
            if base is None:          # first time: remember its scale-1 spacing
                m = lay.contentsMargins()
                if isinstance(lay, QtWidgets.QGridLayout):
                    sp = (lay.horizontalSpacing(), lay.verticalSpacing())
                else:
                    sp = (lay.spacing(),)
                base = ((m.left(), m.top(), m.right(), m.bottom()), sp)
                lay.setProperty("bc_base", base)
            margins, sp = base
            lay.setContentsMargins(*(round(v * scale) for v in margins))
            if len(sp) == 2:
                lay.setHorizontalSpacing(round(max(sp[0], 0) * scale))
                lay.setVerticalSpacing(round(max(sp[1], 0) * scale))
            else:
                lay.setSpacing(round(max(sp[0], 0) * scale))
        for panel in self.panels.values():
            for slider in panel.sliders:
                slider.setMinimumHeight(round(SLIDER_HEIGHT * scale))
                slider.updateGeometry()
                slider.update()
        for box in (self.ddc_box, self.reset_on_exit, self.autostart_box):
            box.updateGeometry()
            box.update()
        self.no_monitors.setMinimumSize(round(260 * scale), round(200 * scale))
        self._scale = scale
        self._relayout()

    def _relayout(self):
        """Recompute sizes now (layouts otherwise update later, and cache
        old size hints), so measuring right after a change is accurate."""
        for panel in self.panels.values():
            panel.layout().invalidate()
            panel.layout().activate()
        self.panels_row.invalidate()
        self.panels_row.activate()
        self.panels_widget.updateGeometry()
        self.scroll.updateGeometry()
        layout = self.centralWidget().layout()
        layout.invalidate()
        layout.activate()

    def _natural(self, scale: float) -> QtCore.QSize:
        """Size the content needs at a scale, measured (fonts don't grow
        exactly in proportion) and cached until the monitors change."""
        size = self._sizes.get(scale)
        if size is None:
            central = self.centralWidget()
            old = self._scale
            central.setUpdatesEnabled(False)
            self.scroll.measuring = True
            try:
                self._apply_scale(scale)
                size = central.sizeHint()
                self._sizes[scale] = size
                if scale == MIN_SCALE:
                    first = self.panels_row.itemAt(0)
                    panels = self.scroll.sizeHint().width()
                    one = (first.widget().sizeHint().width()
                           if first and first.widget() else panels)
                    bar = self.scroll.horizontalScrollBar().sizeHint().height()
                    # Smallest the window goes: everything at MIN_SCALE, but
                    # only one panel's width (the rest scrolls).
                    self._min = QtCore.QSize(size.width() - panels + min(one, panels),
                                             size.height() + bar)
                if old != scale:
                    self._apply_scale(old)
            finally:
                self.scroll.measuring = False
                central.setUpdatesEnabled(True)
        return size

    def _measure_base(self):
        """Forget old measurements (the panels changed) and set the window's
        smallest size."""
        self._sizes = {}
        central = self.centralWidget()
        central.setMinimumSize(0, 0)
        self._base = self._natural(1.0)
        self._natural(MIN_SCALE)
        central.setMinimumSize(self._min)
        self._relayout()

    def _scale_for(self, size: QtCore.QSize) -> float:
        """Largest scale step at which everything fits in size."""
        if self._base.isEmpty():
            return 1.0

        def fits(scale):
            n = self._natural(scale)
            return n.width() <= size.width() and n.height() <= size.height()

        ratio = min(size.width() / self._base.width(),
                    size.height() / self._base.height())
        steps = lambda v: round(v / SCALE_STEP)
        lo, hi = steps(MIN_SCALE), steps(MAX_SCALE)
        step = max(lo, min(hi, int(round(ratio, 3) / SCALE_STEP)))
        # The estimate is close; measuring settles the last step either way.
        while step > lo and not fits(step * SCALE_STEP):
            step -= 1
        while step < hi and fits((step + 1) * SCALE_STEP):
            step += 1
        return round(step * SCALE_STEP, 2)

    def _rescale(self):
        central = self.centralWidget()
        if central is None or self._base.isEmpty():
            return
        scale = self._scale_for(central.size())
        if scale != self._scale:
            self._apply_scale(scale)
        if self._auto_fit:
            self._auto_fit = False       # our own resize: not the user's choice
        else:
            self._preferred = scale

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._scale_timer.start()

    def _avail(self) -> QtCore.QRect:
        handle = self.windowHandle()
        screen = handle.screen() if handle else None
        screen = screen or QtWidgets.QApplication.primaryScreen()
        return screen.availableGeometry() if screen else QtCore.QRect(0, 0, 10**6, 10**6)

    def fit_to_screen(self, scroll_left: bool = False):
        """Size the window to its content at the scale the user last chose,
        capped to the screen. Left alone when maximised or full screen."""
        if not (self.windowState() & (Qt.WindowMaximized | Qt.WindowFullScreen)):
            if self._base.isEmpty():
                self._measure_base()
            central = self.centralWidget()
            want = self._natural(self._preferred)
            # Room taken by the menu and status bar.
            if self.isVisible() and not central.size().isEmpty():
                chrome = self.size() - central.size()
            else:
                chrome = self.sizeHint() - central.sizeHint()
            avail = self._avail()
            frame_w = max(self.frameGeometry().width() - self.geometry().width(), 16)
            frame_h = max(self.frameGeometry().height() - self.geometry().height(), 40)
            self._auto_fit = True
            self.resize(min(want.width() + chrome.width(), avail.width() - frame_w),
                        min(want.height() + chrome.height(), avail.height() - frame_h))
        if scroll_left:
            self.scroll.horizontalScrollBar().setValue(0)
        self._scale_timer.start()

    def showEvent(self, event):
        super().showEvent(event)
        handle = self.windowHandle()
        if handle is not None and not getattr(self, "_screen_hooked", False):
            self._screen_hooked = True
            # Moved to a screen of another size: fit again.
            handle.screenChanged.connect(lambda *_: self.fit_to_screen())
            QtCore.QTimer.singleShot(0, self.fit_to_screen)

    def show_and_focus(self):
        if self.theme_box.currentText() == theme.SYSTEM:
            self._apply_theme()        # the desktop may have switched since
        self.show()
        self.setWindowState((self.windowState() & ~Qt.WindowMinimized)
                            | Qt.WindowActive)
        self.raise_()
        self.activateWindow()
        handle = self.windowHandle()
        if handle is not None:
            handle.requestActivate()

    def confirm_quit(self):
        box = QtWidgets.QMessageBox(
            QtWidgets.QMessageBox.Question, "Brightness Controller",
            "Quit Brightness Controller?",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No)
        box.setDefaultButton(QtWidgets.QMessageBox.No)
        box.setWindowIcon(self.icon)
        if box.exec() == QtWidgets.QMessageBox.Yes:
            self.quit_app()

    def quit_app(self):
        self._quitting = True
        self.app.quit()

    def closeEvent(self, event):
        if self._quitting or self.tray is None:
            event.accept()
            self.quit_app()
        else:
            event.ignore()
            self.hide()          # keep running in the tray

    def shutdown(self):
        """Runs once on every way out (Quit, Ctrl+C, SIGTERM, logout)."""
        if self._shut_down:
            return
        self._shut_down = True
        try:
            if self.reset_on_exit.isChecked():
                self.reset_all()
            self._apply_pending()
            self.backend.flush()
        finally:
            if self.tray is not None:
                self.tray.hide()
                self.tray.setContextMenu(None)
                self.tray.deleteLater()
                self.tray = None
            for w in self._dialogs.values():
                w.close()
            self.hide()
            if self._x_notifier is not None:
                self._x_notifier.setEnabled(False)
            self.backend.close()
