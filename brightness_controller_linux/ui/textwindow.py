"""Small read-only text windows (Help, About, License), written by hand so they
work the same with Qt5 and Qt6. Links open in the user's browser."""

import subprocess

from qtpy import QtWidgets

from brightness_controller_linux.util.sysenv import system_env


def open_url(url):
    """Open a link in the user's browser. Not QDesktopServices: in the built app
    that would pass the bundle's LD_LIBRARY_PATH on to xdg-open and the browser."""
    try:
        subprocess.Popen(["xdg-open", url.toString()], env=system_env(),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        pass


class TextWindow:
    """Fill a plain QWidget with a text browser. Subclasses set TITLE, SIZE
    and html() (or text() for plain text)."""
    TITLE = ""
    SIZE = (440, 380)

    def html(self) -> str:
        return ""

    def text(self) -> str | None:
        return None

    def setupUi(self, form):
        form.setWindowTitle(self.TITLE)
        form.resize(*self.SIZE)
        layout = QtWidgets.QVBoxLayout(form)
        layout.setContentsMargins(0, 0, 0, 0)
        self.textBrowser = QtWidgets.QTextBrowser(form)
        self.textBrowser.setOpenLinks(False)
        self.textBrowser.anchorClicked.connect(open_url)
        plain = self.text()
        if plain is not None:
            self.textBrowser.setPlainText(plain)
        else:
            self.textBrowser.setHtml(self.html())
        layout.addWidget(self.textBrowser)
