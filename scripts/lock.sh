#!/usr/bin/env bash
# Re-lock dependencies after editing them in pyproject.toml (needs uv).
# Updates uv.lock (for developers) and the hashed lock files the scripts install:
#   requirements-qt6.lock / requirements-qt5.lock   the app with Qt6 / Qt5
#   requirements-build.lock                         what build.sh adds (PyInstaller)
# Commit them all. run.sh and build.sh rebuild their venvs on the next start.
#
#   scripts/lock.sh             # keep current versions where possible
#   scripts/lock.sh --upgrade   # move everything to the newest allowed versions
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
uv lock "$@"
for qt in qt6 qt5; do
    uv export --quiet --frozen --no-dev --extra "$qt" --no-emit-project \
        --format requirements-txt -o "requirements-$qt.lock"
done
uv export --quiet --frozen --no-dev --only-group build --no-emit-project \
    --format requirements-txt -o requirements-build.lock
rm -f requirements.lock
echo "Updated uv.lock, requirements-qt6.lock, requirements-qt5.lock and requirements-build.lock"
