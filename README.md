# Brightness Controller (Python 3.15 fork)

Fork of [LordAmit/Brightness](https://github.com/LordAmit/Brightness) 2.4, ported to a
single project venv on Python 3.15.3. X11 only; changes software brightness and
gamma through `xrandr`.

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
