"""Start in the tray at login: an XDG autostart entry in ~/.config/autostart.

The checkbox in the window reflects whether the entry exists, so it can never
disagree with what will happen at the next login.
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

CMD = "brightness-controller"


def path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "autostart" / f"{CMD}.desktop"


def command() -> str:
    """How to start this copy of the app."""
    if getattr(sys, "frozen", False):            # installed or built program
        exe = os.path.realpath(sys.executable)
        on_path = shutil.which(CMD)
        if on_path and os.path.realpath(on_path) == exe:
            return CMD
        return _quote(exe)
    run_sh = Path(__file__).resolve().parent.parent / "run.sh"
    if run_sh.is_file():                         # running from source
        return _quote(str(run_sh))
    return f"{_quote(sys.executable)} -m brightness_controller_linux.init"


def _quote(arg: str) -> str:
    """Quote for a desktop entry's Exec line."""
    if not any(c in arg for c in ' \t\n"\'\\><~|&;$*?#()`'):
        return arg
    escaped = arg.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`") \
        .replace("$", "\\$")
    return f'"{escaped}"'


def is_enabled() -> bool:
    try:
        text = path().read_text()
    except OSError:
        return False
    lowered = text.lower()
    return "hidden=true" not in lowered and \
        "x-gnome-autostart-enabled=false" not in lowered


def enable() -> None:
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Brightness Controller\n"
        "Comment=Start Brightness Controller in the system tray\n"
        f"Exec={command()} --tray\n"
        f"Icon={CMD}\n"
        "Terminal=false\n"
        "X-GNOME-Autostart-enabled=true\n")
    tmp.replace(p)


def disable() -> None:
    try:
        path().unlink()
    except FileNotFoundError:
        pass
