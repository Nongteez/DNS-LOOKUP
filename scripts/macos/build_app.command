#!/bin/bash
# Builds build/macos/DNS Inspector.app for the processor of this Mac and checks that it starts.
# Set DNS_INSPECTOR_SIGN_IDENTITY to a "Developer ID Application: ..." identity in the keychain to sign
# it with the hardened runtime. Without it the application has only a local (ad hoc) signature.
. "$(dirname "$0")/common.sh"
require_macos
require_environment
check_architecture "$VENV/bin/python"

cd "$PROJECT"
"$VENV/bin/python" -m PyInstaller --version >/dev/null 2>&1 || fail "PyInstaller is missing. Run: scripts/macos/setup.command --dev"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/dns-inspector-build.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT
"$VENV/bin/python" -m PyInstaller packaging/dns_inspector.spec --noconfirm --log-level WARN \
    --workpath "$WORK/work" --distpath build/macos

file "$APP/Contents/MacOS/DNS Inspector"
codesign --verify --deep --strict "$APP"

# The folder is new, so no user data is opened. No DNS query is sent.
if ! "$APP/Contents/MacOS/DNS Inspector" --self-check --storage-dir "$WORK/check"; then
    cat "$WORK/check/logs/app.log" 2>/dev/null || true
    fail "The application did not pass its start check."
fi
head -n 1 "$WORK/check/logs/app.log"
echo "Built $PROJECT/$APP. It passed its start check."
[ -n "${DNS_INSPECTOR_SIGN_IDENTITY:-}" ] ||
    echo "It has only a local signature. See docs/BUILD_GUIDE.md before you give it to others."
