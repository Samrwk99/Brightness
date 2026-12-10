#!/usr/bin/env bash
# Regenerate ui/help.py and ui/license.py from their Qt Designer .ui files (edit the
# .ui files, not the .py ones). ui/about.py is written by hand.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/../brightness_controller_linux/ui"
PYUIC=${PYUIC:-../../.venv/bin/pyuic5}
"$PYUIC" help.ui       -o help.py
"$PYUIC" License.ui    -o license.py
echo "UI files regenerated."
