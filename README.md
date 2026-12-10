# Brightness Controller (Python 3.15 fork)

Fork of [LordAmit/Brightness](https://github.com/LordAmit/Brightness) 2.4, ported to a
single project venv on Python 3.15.3. X11 only; changes software brightness and
gamma through `xrandr`.

## What it does
- One panel per monitor in use, with brightness, red/green/blue and a colour
  temperature preset. Titles: **Primary**/**Secondary** for a primary + one other
  monitor; with more monitors the others (or all, if none is primary) use their
  model and connector name.
- Follows your display settings live: monitors switched on/off, plugged in/out,
  moved, or a new primary all update the panels straight away, and each
  monitor's settings stay with that monitor.
- Sliders always open at the values currently in effect.
- **Reset all** sets every monitor back to full brightness, normal colours and the
  Default temperature. **Reset to default on exit** (off by default) does the same
  when the program quits.
- **Direct Control (DDC)** changes the monitor's real backlight via `ddcutil`
  (1.2 or newer). It's disabled, with a tooltip saying what's missing, until
  ddcutil, the i2c-dev module and a DDC-capable monitor are all available.
- Closing the window keeps it in the tray; clicking the tray icon brings it back
  in front. Quitting (menu, tray, Ctrl+C, logout, SIGTERM) always removes the
  tray icon.
- Brightness changes go straight to the X server through libXrandr (installed
  with xrandr): no process per slider step, no lag, no CPU use when idle.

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

## Build a standalone executable
```bash
./build.sh            # -> dist/brightness-controller (one file, ~65 MB)
./build.sh --clean    # start the build from scratch
```
Sets up anything missing first (Python 3.15.3 via `run.sh --setup`, then a
separate build environment in `build/venv` with PyInstaller from
`requirements-build.lock`, hash-checked), then builds. Every build is a clean
PyInstaller build, with debug symbols stripped from the bundled libraries
(smaller file, faster start; needs `strip` from binutils, otherwise it builds
unstripped with a warning). Python itself is built without its own test suite. The file contains
Python, PyQt5/Qt and the app; at runtime it still needs an X11 session,
`xrandr` (with libX11/libXrandr) and, for DDC, `ddcutil`.

## Develop
```bash
scripts/lock.sh            # after editing dependencies in pyproject.toml: updates
                           # uv.lock + requirements.lock + requirements-build.lock
uv sync                    # add dev tools (pytest, pyinstaller) to .venv
uv run pytest              # tests
scripts/build_ui.sh        # regenerate ui/*.py after editing the .ui files
```

## License
GPL-3.0-or-later, same as upstream (see `LICENSE.md`, `gpl.txt`).
