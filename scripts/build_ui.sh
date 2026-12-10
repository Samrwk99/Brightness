#!/usr/bin/env bash
# Regenerate ui/*.py from the Qt Designer .ui files. Edit the .ui files, not the .py ones.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/../brightness_controller_linux/ui"
PYUIC=${PYUIC:-../../.venv/bin/pyuic5}
"$PYUIC" mainwindow.ui -o mainwindow.py
"$PYUIC" about.ui      -o about.py
"$PYUIC" help.ui       -o help.py
"$PYUIC" License.ui    -o license.py
echo "UI files regenerated."
