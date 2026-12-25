#!/bin/bash
# Creates the Python environment and installs the application from this folder.
# Usage: scripts/macos/setup.command [--dev]     --dev adds the test and build tools
. "$(dirname "$0")/common.sh"
require_macos

PYTHON="$(find_python)" || fail "Python 3.12 or newer was not found. Install it from https://www.python.org/downloads/macos/"
check_architecture "$PYTHON"
echo "Using $PYTHON"

[ -x "$VENV/bin/python" ] || "$PYTHON" -m venv "$VENV"
"$VENV/bin/python" -m pip install --upgrade pip

TARGET="$PROJECT"
if [ "${1:-}" = "--dev" ]; then
    TARGET="$PROJECT[dev]"
fi
"$VENV/bin/python" -m pip install -c "$PROJECT/packaging/constraints.txt" -e "$TARGET"
echo "Ready. Start the application with scripts/macos/launch.command"
