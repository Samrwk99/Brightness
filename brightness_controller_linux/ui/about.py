"""About window. The version comes from deps.py."""

from brightness_controller_linux import deps
from brightness_controller_linux.ui.textwindow import TextWindow, open_url  # noqa: F401

MAINTAINER = "Samrwk99"
MAINTAINER_URL = "https://github.com/Samrwk99"
UPSTREAM_URL = "https://github.com/LordAmit/Brightness"
UPSTREAM_CONTRIBUTORS = ("Archisman Panigrahi", "Jahan Addison",
                         "Zlatan Vasović", "Soggy-Pancake")


def _link(url):
    return f'<a href="{url}">{url}</a>'


def qt_version() -> str:
    """The Qt actually running (qVersion), not the one PyQt was compiled against."""
    from qtpy import API_NAME, QtCore
    return f"Qt {QtCore.qVersion()} ({API_NAME})"


def html():
    contributors = "".join(f"<li>{name}</li>" for name in UPSTREAM_CONTRIBUTORS)
    return f"""
<h2 align="center">Brightness Controller (X11)</h2>
<p align="center">Version {deps.VERSION} &middot; package <code>{deps.PACKAGE}</code><br>
{qt_version()}</p>
<p><b>Maintainer:</b> {MAINTAINER}<br>{_link(MAINTAINER_URL)}</p>
<p><b>Based on</b> Brightness Controller 2.4 by Amit Seal Ami (LordAmit)<br>
{_link(UPSTREAM_URL)}</p>
<p><b>Upstream contributors:</b></p>
<ul>{contributors}</ul>
<p>Licensed under the GNU GPL, version 3 or later (see Help &rarr; License).</p>
"""


class Ui_Form(TextWindow):
    TITLE = "About"
    SIZE = (440, 400)

    def html(self):
        return html()
