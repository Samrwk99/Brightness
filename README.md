# Brightness Controller (X11)

Package `brightness-controller-x11` 3.0.0, maintained by [Samrwk99](https://github.com/Samrwk99).
Fork of [LordAmit/Brightness](https://github.com/LordAmit/Brightness) 2.4 by Amit,
rebuilt on Python 3.15.3. X11 only: it changes each monitor's software brightness
and colour (gamma), and optionally its hardware brightness over DDC/CI.

## What it does
- One panel per monitor in use, with brightness, red/green/blue and a colour
  temperature preset. Each panel is titled with the monitor's connector, plus
  **Primary** for the primary and **Secondary** for the other one when there
  are exactly two: **DP-0 (Primary)**, **HDMI-2 (Secondary)**, **DP-1**. The
  monitor's model (e.g. **Dell U2720Q**) is shown under the temperature menu.
  Both names can be selected and copied.
- A colour temperature menu for **all monitors** at once (shows **Mixed** when
  they differ).
- **Appearance → Theme**: Light (default), Dark, or System, which follows the
  desktop (dark when its colour scheme or theme name says dark; checked each
  time the window opens). Only colours change; the window frame keeps your
  window manager's theme.
- The window can be resized, and its contents scale with it: text, sliders,
  spacing, from 80% up to 300%, keeping their proportions. Extra room in one
  direction makes the panels wider or the sliders longer. When monitors change,
  the window refits at the size you last chose.
- Below 80% the contents stop shrinking and a horizontal scrollbar appears under
  the panels (starting at the left). The same happens when there are more
  monitors than fit on the screen.
- Follows your display settings live: monitors switched on/off, plugged in/out,
  moved, or a new primary all update the panels straight away, and each
  monitor's settings stay with that monitor.
- Sliders always open at the values currently in effect. Clicking anywhere on a slider's bar
  moves it straight there, and you can keep dragging from that point.
- **Reset all** sets every monitor back to full brightness, normal colours and the
  Default temperature. **Reset to default on exit** (off by default) does the same
  when the program quits.
- **Start in the tray when I log in** (off by default) adds or removes a login
  entry in `~/.config/autostart`. At login it waits for the panel's tray to
  appear, and shows the window if there's no tray.
- **Direct Control (DDC)** changes the monitor's real backlight via `ddcutil`
  (1.2 or newer). It's disabled, with a tooltip saying what's missing, until
  ddcutil, the i2c-dev module and a DDC-capable monitor are all available.
- Closing the window keeps it in the tray; clicking the tray icon brings it back
  in front. Quitting (menu, tray, Ctrl+C, logout, SIGTERM) always removes the
  tray icon.
- Brightness changes go straight to the X server through libXrandr: no process
  per slider step, no lag, no CPU use when idle.

## Install
```bash
./install.sh                 # build if needed, then install with your package manager
./install.sh --uninstall     # remove it again (your settings are kept)
```
Run it as your normal user; it uses `sudo` (or `doas`) for the install itself
(on NixOS it needs neither: the package goes into your Nix profile). It:

1. Works out your distro family from `/etc/os-release` (ID and ID_LIKE, so
   derivatives are covered too), or else from the package manager it finds.
2. Stops if no X server (Xorg) is installed. Warns, but continues, if you're not
   in an X11 session right now (Wayland, console, SSH).
3. Installs any missing build tools, and builds Python 3.15.3 from python.org's
   source (checksum-verified, once).
4. Works out which Qt it can use, by trying them in order and taking the first
   that works:
   1. **Qt6** from PyQt's ready-made packages: used if one fits this system
      (checked against the files listed in `uv.lock`), Qt6's X11 libraries
      install from your distro and are all found (checked with `ldd`), and the
      build works.
   2. **Qt5** from PyQt's ready-made packages, the same way.
   3. **Qt6**, then **Qt5**, compiled against your distro's own Qt: for systems
      no ready-made package fits (e.g. musl-based ones). This takes a while the
      first time (often half an hour or more), and is reused afterwards.

   `--qt6` or `--qt5` tries only that one.
5. Builds the app (`build.sh --onedir`), or reuses the last build if nothing
   changed and it still runs. The build contains only that one Qt.
6. Builds a native package and installs it with your package manager, which
   also installs its dependencies. `ddcutil` is listed as optional where the
   format allows it.
7. Checks the installed app (`brightness-controller --check`).
8. Asks whether to set up Direct Control (DDC: installs ddcutil, enables the
   i2c-dev module and i2c access).

Starting in the tray when you log in is a checkbox in the app (**Start in the
tray when I log in**, off by default).

| Family (and derivatives) | Package | Installed with |
|---|---|---|
| Debian (Ubuntu, Mint, Pop!_OS, elementary, Zorin, Kali, MX, Devuan, ...) | `.deb` | apt |
| Arch (Manjaro, EndeavourOS, Garuda, Artix, CachyOS, ...) | pacman package | pacman |
| Fedora (RHEL, Rocky, AlmaLinux, Nobara, Ultramarine, ...) | `.rpm` | dnf |
| openSUSE (Tumbleweed, Leap, SLES, GeckoLinux, ...) | `.rpm` | zypper |
| Gentoo (Calculate, Funtoo, Redcore, ...) | ebuild in a local repository (`/var/db/repos/brightness-controller-x11`) | emerge |
| Slackware (Salix, Slackel, Porteus, ...) | `.txz` | upgradepkg / removepkg; dependencies via slackpkg |
| Alpine (postmarketOS) | `.apk` | apk |
| NixOS | Nix package (`packaging/nix/package.nix`) | nix-env, into your profile |
| Void (glibc and musl) | `.xbps` in a local repository (`dist/pkg/void`) | xbps |
| anything else | files in `/usr/local` | install.sh (dependencies checked and listed) |

The full list of recognised derivatives is in `scripts/distro.sh`.
Notes per family:
- **Alpine and Void musl** have no fitting ready-made PyQt, so PyQt is
  compiled against the distro's Qt (step 4.3). Alpine needs `bash` first:
  `doas apk add bash`.
- **Gentoo**: dependencies are built by emerge as usual (or fetched from your
  binary host). install.sh adds `x11-libs/libxkbcommon X` and `media-libs/libglvnd X`
  to `/etc/portage/package.use/brightness-controller-x11` (Qt's X11 support
  needs those parts).
- **Slackware** packages carry no dependencies: missing ones are installed with
  `slackpkg` if it's set up, otherwise listed. ddcutil comes from SlackBuilds.org.
- **NixOS**: the build runs inside `nix-shell packaging/nix/shell.nix` (entered
  automatically by `install.sh`, `run.sh` and `build.sh`). DDC is set up in
  `configuration.nix`; install.sh prints the lines to add.

Tested (install, check, window, clean exit, reinstall, uninstall) on Debian 13,
Arch, Fedora 43, openSUSE Tumbleweed, Gentoo, Void and NixOS with Qt6
(ready-made); Alpine 3.25 and Void musl with Qt6 built against the distro's Qt;
Slackware 15.0 with Qt5, picked by itself because its glibc (2.33) is too old
for the ready-made Qt6. Note: building Qt5 against a distro's Qt doesn't work
with Python 3.15 (PyQt5's source predates it); the ready-made Qt5 does.

Installed files: `/usr/lib/brightness-controller-x11/` (the app, with Python and Qt
inside), `/usr/bin/brightness-controller`, a menu entry and the icon. The package
replaces upstream's `brightness-controller` package. After installing, this
folder can be deleted: the installed app doesn't need it or a system Python.

Options: `--yes` (no questions; DDC stays off unless you add `--ddc`),
`--ddc` / `--no-ddc`, `--qt6` / `--qt5`, `--generic`.

Runtime dependencies of the installed app (handled by the package): an X11
session, `xrandr` 1.5+, libxcb, libGL/libEGL, fontconfig, a font and keyboard
data. Optional: `ddcutil` 1.2+ for DDC. Everything else, including Python and Qt,
is bundled.

## Run from source
```bash
./run.sh            # sets up anything missing, then starts the app
./run.sh --reset    # set every display back to default brightness and colours
./run.sh --setup    # only set up .venv (used by build.sh)
./run.sh --qt5      # use Qt5 / Qt6 from now on; --qt-auto chooses again
./run.sh --qt6
```
Everything lives in `.venv/` in this folder; nothing is installed elsewhere and no root
is needed (except, once, any missing build packages). `run.sh` sets up what's missing,
then reuses it after checking it:

1. **Python 3.15.3 in `.venv/python/`.** Downloaded over HTTPS from python.org, checked
   against a pinned SHA-256 (from the release python.org's Sigstore signature verifies),
   and built once by `scripts/install_python.sh` (a few minutes, without Python's own
   test suite). Reused only if it runs, has its key modules and was built with the
   current settings (recorded in `.venv/python/.build-info`); otherwise rebuilt.
2. **Qt6 or Qt5**, detected the same way as `install.sh` does (step 4 above):
   Qt6 if its ready-made package fits and finds all its libraries, else Qt5,
   else either one compiled against the distro's Qt. run.sh says which libraries
   are missing if it had to fall back. The venv keeps its Qt until you pass
   `--qt6`, `--qt5` or `--qt-auto`.
3. **The venv in `.venv/`.** Created around that Python, with the exact package
   versions in `requirements-qt6.lock` (or `requirements-qt5.lock`); every file is
   checked against its recorded hash. Uses uv if installed (faster), otherwise pip.
   Rebuilt automatically if it's broken, or the lock file, the Qt or the Python
   build changed.
4. **The app**, started from `.venv`.

`run.sh` works from any folder (or through a symlink). Delete `.venv/` to start
completely fresh. To change Python version, edit `.python-version` and add its
SHA-256 in `scripts/install_python.sh`.

The app checks its dependencies before starting and lists anything missing:
```
brightness-controller --check     # check only; exit 0 = all good
brightness-controller --tray      # start hidden in the tray
brightness-controller --version   # also shows the Qt in use
```

## Build a standalone program
```bash
./build.sh               # one portable file: dist/brightness-controller (~40 MB)
./build.sh --onedir      # a folder (used for packages, starts faster): dist/onedir/
./build.sh --clean       # throw away build/ and dist/ first
./build.sh --if-needed   # skip if the last build of this kind is up to date
```
Sets up anything missing first (Python via `run.sh --setup`, then a separate
build environment in `build/venv` with PyInstaller from `requirements-build.lock`,
hash-checked), then builds. Every build is a clean PyInstaller build with debug
symbols stripped (needs `strip` from binutils; otherwise it builds unstripped
with a warning), and leaves out the parts of Qt the app doesn't use. The result
contains Python, PyQt5/Qt and the app; you provide the runtime dependencies listed
above (`brightness-controller --check` lists anything missing). A fingerprint of
everything that went into it is kept next to it, so `install.sh` only rebuilds
when something changed.

## Develop
```bash
scripts/lock.sh            # after editing dependencies in pyproject.toml: updates
                           # uv.lock + requirements-qt6.lock + requirements-qt5.lock
                           # + requirements-build.lock
uv sync --extra qt6        # add dev tools (pytest, pyinstaller) to .venv
uv run pytest              # tests
scripts/compare_toolkits.sh [--qt5ct]
                           # Qt5 / Qt6 / GTK sample windows side by side, to
                           # compare themes, fonts and scaling
```
Dependency lists (sonames and package names per distro) live in
`brightness_controller_linux/deps.py`.

## License
GPL-3.0-or-later, same as upstream (see `LICENSE.md`, `gpl.txt`).
