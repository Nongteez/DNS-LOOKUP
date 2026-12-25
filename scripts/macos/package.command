#!/bin/bash
# Builds the application and packs it as a disk image and a ZIP in dist/macos.
# Usage: scripts/macos/package.command [--force]     --force replaces existing packages
#
# Optional signing, with credentials from the keychain only:
#   DNS_INSPECTOR_SIGN_IDENTITY   "Developer ID Application: NAME (TEAM)"
#   DNS_INSPECTOR_NOTARY_PROFILE  profile made with: xcrun notarytool store-credentials
. "$(dirname "$0")/common.sh"
require_macos
require_environment
cd "$PROJECT"

IDENTITY="${DNS_INSPECTOR_SIGN_IDENTITY:-}"
PROFILE="${DNS_INSPECTOR_NOTARY_PROFILE:-}"
[ -z "$PROFILE" ] || [ -n "$IDENTITY" ] || fail "Notarisation needs DNS_INSPECTOR_SIGN_IDENTITY too."
"$VENV/bin/python" -c 'import dmgbuild' 2>/dev/null || fail "dmgbuild is missing. Run: scripts/macos/setup.command --dev"

VERSION="$("$VENV/bin/python" packaging/release_info.py version)"
REVISION="$("$VENV/bin/python" packaging/release_info.py revision)"
case "$("$VENV/bin/python" -c 'import platform; print(platform.machine())')" in
    arm64) ARCH=arm64 ;;
    x86_64) ARCH=x64 ;;
    *) fail "This processor is not supported." ;;
esac
BASE="dist/macos/DNS-Inspector-$VERSION-macOS-$ARCH"
for file in "$BASE.dmg" "$BASE.zip"; do
    if [ -e "$file" ] && [ "${1:-}" != "--force" ]; then
        fail "This file exists: $file. Use --force to replace it."
    fi
done

bash scripts/macos/build_app.command
mkdir -p dist/macos
rm -f "$BASE.dmg" "$BASE.zip"

if [ -n "$PROFILE" ]; then
    # The ticket is attached to the application, so it also opens without a network connection.
    ditto -c -k --keepParent "$APP" "$BASE.zip"
    xcrun notarytool submit "$BASE.zip" --keychain-profile "$PROFILE" --wait
    xcrun stapler staple "$APP"
    rm -f "$BASE.zip"
fi
ditto -c -k --keepParent "$APP" "$BASE.zip"
"$VENV/bin/python" -m dmgbuild -s packaging/macos/dmg_settings.py \
    -D app="$APP" -D here=packaging/macos "DNS Inspector" "$BASE.dmg"
STATE="UNSIGNED TEST BUILD (ad hoc signature, not notarised). Gatekeeper blocks it on other Macs."
if [ -n "$IDENTITY" ]; then
    codesign --sign "$IDENTITY" --timestamp "$BASE.dmg"
    STATE="Signed, not notarised. Gatekeeper blocks it on other Macs."
fi
if [ -n "$PROFILE" ]; then
    xcrun notarytool submit "$BASE.dmg" --keychain-profile "$PROFILE" --wait
    xcrun stapler staple "$BASE.dmg"
    xcrun stapler validate "$BASE.dmg"
    spctl --assess --type execute --verbose "$APP"
    STATE="Signed and notarised."
fi
hdiutil verify -quiet "$BASE.dmg"
printf '%s\n' "DNS Inspector $VERSION for macOS $ARCH" "Source revision: $REVISION" "$STATE" \
    > "dist/macos/BUILD-INFO-$ARCH.txt"
"$VENV/bin/python" packaging/release_info.py checksums dist
ls -lh "$BASE.dmg" "$BASE.zip"
echo "$STATE"
