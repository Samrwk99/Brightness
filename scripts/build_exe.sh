#!/usr/bin/env bash
# Build a standalone single-file executable at dist/brightness-controller
# (Python 3.15.3 + Qt bundled inside; xrandr must still be installed on the system).
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
uv sync --quiet
uv run --quiet pyinstaller -y --onefile --name brightness-controller \
    --add-data "$PWD/brightness_controller_linux/icons:brightness_controller_linux/icons" \
    --distpath dist --workpath build/pyinstaller --specpath build \
    packaging/entry.py
echo "Built: dist/brightness-controller"
