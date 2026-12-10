#!/usr/bin/env bash
# Re-lock dependencies after editing them in pyproject.toml (needs uv).
# Updates uv.lock (for developers) and requirements.lock (what run.sh installs,
# with hashes). Commit both. run.sh rebuilds .venv on its next start.
#
#   scripts/lock.sh             # keep current versions where possible
#   scripts/lock.sh --upgrade   # move everything to the newest allowed versions
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
uv lock "$@"
uv export --quiet --frozen --no-dev --no-emit-project --format requirements-txt -o requirements.lock
echo "Updated uv.lock and requirements.lock"
