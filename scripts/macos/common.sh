# Shared by the macOS scripts. Works with the bash 3.2 that macOS includes.
set -euo pipefail

PROJECT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
APP="build/macos/DNS Inspector.app"
VENV="${DNS_INSPECTOR_VENV:-$HOME/.venvs/dns-inspector}"
# An environment made before the application was renamed still works.
if [ -z "${DNS_INSPECTOR_VENV:-}" ] && [ ! -d "$VENV" ] && [ -d "$HOME/.venvs/waf-dns-inspector" ]; then
    VENV="$HOME/.venvs/waf-dns-inspector"
fi

fail() {
    echo "Error: $1" >&2
    exit 1
}

require_macos() {
    [ "$(uname -s)" = "Darwin" ] || fail "This script is for macOS."
}

# On Apple Silicon, warn when Terminal or Python runs translated by Rosetta.
check_architecture() {
    if [ "$(sysctl -n hw.optional.arm64 2>/dev/null || echo 0)" = "1" ]; then
        local machine
        machine="$("$1" -c 'import platform; print(platform.machine())')"
        [ "$machine" = "arm64" ] || fail "This Mac has Apple Silicon, but $1 is an Intel build ($machine). Install a universal or arm64 Python from python.org or Homebrew."
    fi
}

find_python() {
    local candidate
    for candidate in python3.13 python3.12 python3 \
        /opt/homebrew/bin/python3 /usr/local/bin/python3; do
        if command -v "$candidate" >/dev/null 2>&1 &&
            "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 12))' 2>/dev/null; then
            command -v "$candidate"
            return 0
        fi
    done
    return 1
}

require_environment() {
    [ -x "$VENV/bin/python" ] || fail "The environment is missing. Run setup.command first."
}
