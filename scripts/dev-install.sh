#!/usr/bin/env bash
# Install a climplicit-based project without build isolation.
#
# Required until climplicit is published to PyPI. Once published,
# plain `pip install -e .` works for any project using the hook.
#
# Usage:
#   scripts/dev-install.sh              # install climplicit itself
#   scripts/dev-install.sh /path/to/project   # install another project
set -euo pipefail

PROJECT="${1:-$(dirname "$0")/..}"
PROJECT="$(realpath "$PROJECT")"

# Resolve pip: prefer the venv of the target project, fall back to active venv
VENV_PIP="$PROJECT/.venv/bin/pip"
if [[ ! -f "$VENV_PIP" ]]; then
    VENV_PIP="${VIRTUAL_ENV:-}/bin/pip"
fi
if [[ ! -f "$VENV_PIP" ]]; then
    echo "No .venv found in $PROJECT and no active venv. Activate a venv first." >&2
    exit 1
fi

echo "Installing $PROJECT using $VENV_PIP (no build isolation)"
"$VENV_PIP" install --no-build-isolation -e "$PROJECT"
