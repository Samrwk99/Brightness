"""Environment for running system programs (xrandr, ddcutil) from the app.

The built app (PyInstaller) puts its bundle folder on LD_LIBRARY_PATH so its
own bundled libraries are found. Programs it starts would inherit that and
load the app's copies instead of their own, which can break them (e.g. after
a system update makes the bundled copy older). Give them the environment the
app was started with instead. Everything else (your QT_*, DISPLAY, ...) is
passed through unchanged.
"""
import os
import sys


def system_env() -> dict:
    env = dict(os.environ)
    if getattr(sys, "frozen", False):
        orig = env.pop("LD_LIBRARY_PATH_ORIG", None)
        if orig is not None:
            env["LD_LIBRARY_PATH"] = orig        # what the user had set
        else:
            env.pop("LD_LIBRARY_PATH", None)     # the user had none
    return env
