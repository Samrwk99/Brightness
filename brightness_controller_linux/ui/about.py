"""About dialog. Written by hand (not generated from a .ui file) so the version
comes from deps.py and links open with the user's normal environment."""

import subprocess

from qtpy import QtCore, QtWidgets

from brightness_controller_linux import deps
from brightness_controller_linux.util.sysenv import system_env

MAINTAINER = "Samrwk99"
MAINTAINER_URL = "https://github.com/Samrwk99"
UPSTREAM_URL = "https://github.com/LordAmit/Brightness"
UPSTREAM_CONTRIBUTORS = ("Archisman Panigrahi", "Jahan Addison",
                         "Zlatan Vasović", "Soggy-Pancake")


def _link(url):
    return f'<a href="{url}">{url}</a>'


def html():
    contributors = "".join(f"<li>{name}</li>" for name in UPSTREAM_CONTRIBUTORS)
    return f"""
<h2 align="center">Brightness Controller (X11)</h2>
<p align="center">Version {deps.VERSION} &middot; package <code>{deps.PACKAGE}</code></p>
<p><b>Maintainer:</b> {MAINTAINER}<br>{_link(MAINTAINER_URL)}</p>
<p><b>Based on</b> Brightness Controller 2.4 by Amit Seal Ami (LordAmit)<br>
{_link(UPSTREAM_URL)}</p>
<p><b>Upstream contributors:</b></p>
<ul>{contributors}</ul>
<p>Licensed under the GNU GPL, version 3 or later (see Help &rarr; License).</p>
"""


def open_url(url):
    """Open a link in the user's browser. Not QDesktopServices: in the built app
    that would pass the bundle's LD_LIBRARY_PATH on to xdg-open and the browser."""
    try:
        subprocess.Popen(["xdg-open", url.toString()], env=system_env(),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        pass


class Ui_Form:
    def setupUi(self, Form):
        Form.setWindowTitle("About")
        Form.resize(440, 380)
        layout = QtWidgets.QVBoxLayout(Form)
        layout.setContentsMargins(0, 0, 0, 0)
        self.textBrowser = QtWidgets.QTextBrowser(Form)
        self.textBrowser.setOpenLinks(False)
        self.textBrowser.anchorClicked.connect(open_url)
        self.textBrowser.setHtml(html())
        layout.addWidget(self.textBrowser)
