# Brightness Controller (Python 3.15 fork)

Fork of [LordAmit/Brightness](https://github.com/LordAmit/Brightness) 2.4, ported to a
single project venv on Python 3.15.3. X11 only; changes software brightness and
gamma through `xrandr`.

## Fixes in this version (original interface unchanged)
- The Primary panel controls the monitor your display settings mark as primary;
  Secondary controls the next one (both can still be changed in the menus).
- Monitors switched on/off, plugged in/out, moved or made primary are picked up
  live.
- Sliders open at the brightness and colours currently in effect.
- Brightness changes go straight to the X server through libXrandr (installed
  with xrandr): no xrandr process per slider step, so no lag, and no connector
  re-probing (the likely cause of brief black screens).
- Direct Control (DDC) can no longer crash the app. It's checked in the
  background and only enabled when ddcutil 1.2+, i2c access and a DDC monitor
  are available; the label under it says what's missing.
- Clicking the tray icon shows the window in front, focused. Starting the app
  again does the same.
- Quitting in any way (File > Exit, tray Quit, Ctrl+C, SIGTERM, logout) always
  removes the tray icon. Closing the window keeps it in the tray.
- Nothing runs while idle.

## Requirements
- An X11 session
- `xrandr` (`x11-xserver-utils` on Debian/Ubuntu, `xorg-xrandr` on Arch, `xrandr` on Fedora)
- `curl` or `wget`, a C compiler and the usual Python build libraries (checked for you)
- [uv](https://docs.astral.sh/uv/) is optional (faster installs; needed only to change dependencies)

## Run
```bash
./run.sh            # sets up anything missing, then starts the app
./run.sh --reset    # set every display back to brightness 1
```
Everything lives in `.venv/` in this folder; nothing is installed elsewhere and no root
is needed (except, once, any missing build packages). `run.sh` sets up what's missing,
then reuses it:

1. **Python 3.15.3 in `.venv/python/`.** Downloaded over HTTPS from python.org, checked
   against a pinned SHA-256 (from the release python.org's Sigstore signature verifies),
   and built once by `scripts/install_python.sh` (a few minutes). If build packages are
   missing it shows the command for your distro and offers to run it.
2. **The venv in `.venv/`.** Created around that Python, with the exact package
   versions in `requirements.lock`; every file is checked against its recorded hash.
   Uses uv if installed (faster), otherwise pip. Rebuilt automatically if it's broken
   or `requirements.lock` changed; the built Python is kept.
3. **The app**, started from `.venv`.

`run.sh` works from any folder (`~/apps/brightness-controller/run.sh`, or a symlink to it).
Delete `.venv/` to start completely fresh. To change Python version, edit
`.python-version` and add its SHA-256 in `scripts/install_python.sh`.

## Develop
```bash
scripts/lock.sh            # after editing dependencies in pyproject.toml: updates
                           # uv.lock + requirements.lock (commit both)
uv sync                    # add dev tools (pytest, pyinstaller) to .venv
uv run pytest              # tests
scripts/build_ui.sh        # regenerate ui/*.py after editing the .ui files
```

## License
GPL-3.0-or-later, same as upstream (see `LICENSE.md`, `gpl.txt`).
