"""Help window."""

from brightness_controller_linux.ui.textwindow import TextWindow

HTML = """
<h3>Brightness Controller</h3>
<p>Each monitor in use has its own panel. Its title is the monitor's connector
(for example <i>DP-0</i>), with <i>Primary</i> or <i>Secondary</i> where that
applies; the monitor's model is shown under the colour temperature menu.</p>

<p><b>Brightness, R, G, B</b><br>
Software brightness and the strength of red, green and blue. Click anywhere on
a slider to jump there, then drag.</p>

<p><b>Colour temperature</b><br>
Presets from candle light to clear blue sky. Moving a colour slider by hand
shows <i>Custom</i>.</p>

<p><b>Advanced</b><br>
<i>Colour temperature (all monitors)</i> sets every monitor at once; it shows
<i>Mixed</i> when they differ.<br>
<i>Direct Control (DDC)</i> changes the monitor's own (hardware) brightness
instead, for monitors that support DDC/CI. Needs ddcutil; hover over it to see
what's missing.<br>
<i>Reset all</i> puts every monitor back to full brightness and normal colours.</p>

<p><b>Appearance</b><br>
<i>Theme</i>: Light, Dark, or System (follows your desktop's theme).</p>

<p><b>File menu</b><br>
<i>Save profile / Load profile</i> store and restore every monitor's settings.
<i>Save as default</i> loads them automatically at start;
<i>Clear default</i> stops that.</p>

<p><b>Window</b><br>
Closing the window keeps the app running in the system tray; click the tray
icon to bring it back, or use Quit. Everything in the window scales when you
resize it.<br>
<i>Reset to default on exit</i> resets the monitors when the app quits.<br>
<i>Start in the tray when I log in</i> starts it hidden at login.</p>
"""


class Ui_Form(TextWindow):
    TITLE = "Help"
    SIZE = (480, 460)

    def html(self):
        return HTML
