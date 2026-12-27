#!/bin/bash
# Checks the packages for this Mac in dist/macos. The application opens only a new, temporary data
# folder, never the folder of the user, and nothing is installed.
# Usage: scripts/macos/test_package.command [--lookup DOMAIN] [--evidence FOLDER]
#   --lookup     also sends one DNS query for DOMAIN to the system DNS server
#   --evidence   keeps the log, a screenshot and the bundle information in FOLDER
. "$(dirname "$0")/common.sh"
require_macos
cd "$PROJECT"

LOOKUP=""
EVIDENCE=""
while [ $# -gt 0 ]; do
    case "$1" in
        --lookup) LOOKUP="$2"; shift 2 ;;
        --evidence) EVIDENCE="$2"; shift 2 ;;
        *) fail "Unknown option: $1" ;;
    esac
done
ok() { echo "ok  $1"; }

MACHINE="$(uname -m)"
case "$MACHINE" in arm64) ARCH=arm64 ;; *) ARCH=x64 ;; esac
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' src/dns_inspector/__init__.py)"
BASE="dist/macos/DNS-Inspector-$VERSION-macOS-$ARCH"
[ -f "$BASE.dmg" ] && [ -f "$BASE.zip" ] || fail "The packages for $ARCH were not found in dist/macos."

# The real path: macOS reports a started application with it, not with the link /var.
WORK="$(cd "$(mktemp -d "${TMPDIR:-/tmp}/dns-inspector-test.XXXXXX")" && pwd -P)"
IMAGE="$WORK/image"
PID=""
finish() {
    [ -z "$PID" ] || kill "$PID" 2>/dev/null || true
    [ ! -d "$IMAGE" ] || hdiutil detach -quiet "$IMAGE" 2>/dev/null || true
    if [ -n "$EVIDENCE" ]; then
        mkdir -p "$EVIDENCE"
        find "$WORK" -maxdepth 4 -name 'app.log' -exec cp {} "$EVIDENCE/" \; 2>/dev/null || true
        cp "$WORK"/*.png "$WORK"/*.txt "$EVIDENCE/" 2>/dev/null || true
    fi
    rm -rf "$WORK"
}
trap finish EXIT

# -- disk image and ZIP
hdiutil verify -quiet "$BASE.dmg" || fail "The disk image is damaged."
hdiutil attach -quiet -nobrowse -readonly -mountpoint "$IMAGE" "$BASE.dmg"
[ "$(readlink "$IMAGE/Applications")" = "/Applications" ] || fail "The link to Applications is missing."
[ -f "$IMAGE/.DS_Store" ] || fail "The layout of the disk image is missing."
[ -f "$IMAGE/.VolumeIcon.icns" ] || fail "The icon of the disk image is missing."
ok "Disk image with layout, icon and link to Applications"
mkdir "$WORK/Applications" "$WORK/zip"
ditto "$IMAGE/DNS Inspector.app" "$WORK/Applications/DNS Inspector.app"
hdiutil detach -quiet "$IMAGE" || { sleep 5; hdiutil detach -quiet -force "$IMAGE"; }
ditto -x -k "$BASE.zip" "$WORK/zip"
diff -r "$WORK/zip/DNS Inspector.app" "$WORK/Applications/DNS Inspector.app" >/dev/null ||
    fail "The ZIP and the disk image hold different applications."
ok "The ZIP holds the same application"
APP="$WORK/Applications/DNS Inspector.app"
EXE="$APP/Contents/MacOS/DNS Inspector"

# -- bundle
plist() { /usr/libexec/PlistBuddy -c "Print :$1" "$APP/Contents/Info.plist"; }
[ "$(plist CFBundleShortVersionString)" = "$VERSION" ] || fail "Wrong version in the bundle."
[ "$(plist CFBundleIdentifier)" = "local.dns-inspector" ] || fail "Wrong bundle identifier."
[ "$(plist CFBundleDisplayName)" = "DNS Inspector" ] || fail "Wrong name in the bundle."
[ -n "$(plist NSDesktopFolderUsageDescription)" ] || fail "The reason for the Desktop access is missing."
cmp -s "$APP/Contents/Resources/$(plist CFBundleIconFile)" packaging/icon/app.icns || fail "Wrong icon."
MINIMUM="$(plist LSMinimumSystemVersion)"
ok "Name, version $VERSION, identifier, icon and macOS $MINIMUM as minimum"
codesign --verify --deep --strict "$APP" || fail "The signature is damaged."
codesign -dv "$APP" 2>&1 | grep -E '^(Signature|Authority|TeamIdentifier|flags)' | tee "$WORK/signature.txt" || true
ok "The seal of the bundle is intact"

COUNT=0
NEWEST="$MINIMUM"
while IFS= read -r file; do
    case "$(file -b "$file")" in *Mach-O*) ;; *) continue ;; esac
    COUNT=$((COUNT + 1))
    lipo "$file" -verify_arch "$MACHINE" || fail "Not for $MACHINE: $file"
    # Everything comes from the bundle or from macOS itself. The first line repeats the file name.
    if otool -L "$file" | tail -n +2 | grep -vE '^[^[:space:]].*:$' |
        grep -vE '^[[:space:]]+(@rpath|@loader_path|@executable_path|/usr/lib/|/System/Library/)'; then
        fail "It needs a library from outside: $file"
    fi
    needs="$(otool -l "$file" | awk '/minos/ && !found {print $2; found = 1}')"
    [ -n "$needs" ] || continue
    LATER="$(printf '%s\n%s\n' "$NEWEST" "$needs" | sort -t. -k1,1n -k2,2n | tail -1)"
    [ "$LATER" = "$NEWEST" ] || { NEWEST="$LATER"; echo "    ${file#"$APP/"} needs macOS $needs"; }
done < <(find "$APP" -type f)
[ "$COUNT" -gt 20 ] || fail "Only $COUNT program files were found."
[ "$NEWEST" = "$MINIMUM" ] || fail "A part needs macOS $NEWEST, but the bundle says $MINIMUM."
ok "$COUNT program files for $MACHINE, none needs another library or a newer macOS"

# -- application, without the Python and the tools of this computer
DATA="$WORK/data ข้อมูล"
if ! env -i HOME="$HOME" TMPDIR="${TMPDIR:-/tmp}" PATH=/usr/bin:/bin \
    "$EXE" --self-check ${LOOKUP:+"$LOOKUP"} --storage-dir "$DATA"; then
    cat "$DATA/logs/app.log" 2>/dev/null || true
    fail "The application did not pass its self-check."
fi
[ -f "$DATA/data/inspector.db" ] || fail "The database was not created."
grep -q "Self-check passed" "$DATA/logs/app.log" || fail "The log is incomplete."
ok "Window, themes, storage, reports and log${LOOKUP:+, and one real lookup}"

# As Finder does it. The first start above has created the data, so this one must open it again.
open -n "$APP" --args --storage-dir "$DATA"
for _ in $(seq 1 30); do
    sleep 1
    PID="$(pgrep -f "$EXE" | head -1 || true)"
    [ "$(grep -c "Log opened by" "$DATA/logs/app.log")" -ge 2 ] && [ -n "$PID" ] && break
done
[ -n "$PID" ] && [ "$(grep -c "Log opened by" "$DATA/logs/app.log")" -ge 2 ] ||
    fail "The application did not start through macOS."
sleep 4
kill -0 "$PID" 2>/dev/null || fail "The application stopped by itself."
screencapture -x "$WORK/window.png" 2>/dev/null || echo "    (no screenshot: the system does not allow it)"
kill "$PID"
PID=""
grep -E " (ERROR|CRITICAL) " "$DATA/logs/app.log" && fail "The log holds errors."
ok "Started like from Finder with the same data, and stayed open"
cat "$DATA/logs/app.log"
echo "All package checks passed."
