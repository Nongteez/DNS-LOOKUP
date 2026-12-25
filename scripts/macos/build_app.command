#!/bin/bash
# Builds dist/WAF DNS Inspector.app for the processor of this Mac.
. "$(dirname "$0")/common.sh"
require_macos
require_environment
check_architecture "$VENV/bin/python"

cd "$PROJECT"
"$VENV/bin/python" -m PyInstaller --version >/dev/null 2>&1 || fail "PyInstaller is missing. Run: scripts/macos/setup.command --dev"
"$VENV/bin/python" -m PyInstaller packaging/waf_dns_inspector.spec --noconfirm \
    --workpath "${TMPDIR:-/tmp}/waf-dns-inspector-build" --distpath dist

APP="dist/WAF DNS Inspector.app"
file "$APP/Contents/MacOS/WAF DNS Inspector"
codesign --verify --deep --strict "$APP"
echo "Built $PROJECT/$APP. Drag it to Applications."
echo "It has only a local signature. See docs/BUILD_GUIDE.md before you give it to others."
