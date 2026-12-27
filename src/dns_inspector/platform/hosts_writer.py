"""Write the Hosts file, with administrator rights for this one step when they are needed.

The application is never elevated. On Windows it starts itself as a short-lived helper
(`--write-hosts`) through UAC. On macOS the system's own dialog authorises a fixed shell script.
Both write only the Hosts file, only content with the announced checksum, and only when the file
is still the version that the user edited.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from enum import IntEnum
from pathlib import Path

from dns_inspector.platform import hosts_file

HELPER_FLAG = "--write-hosts"
_MAX_BYTES = 40 * 1024 * 1024  # a second look; the application has a stricter limit


class WriteResult(IntEnum):
    """Also the exit codes of the helper. 1 and 2 are left to Python."""

    WRITTEN = 0
    CHANGED = 3  # by another program, since it was read
    DENIED = 4
    FAILED = 5
    BAD_COPY = 6  # the prepared content is not what the user approved
    CANCELLED = 7


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_checked(path: Path, new: bytes, expected: str) -> WriteResult:
    """Replace the content in place, which keeps owner and permissions of the file."""
    old: bytes | None = None
    try:
        with path.open("r+b") as file:
            current = file.read()
            if digest(current) != expected:
                return WriteResult.CHANGED
            old = current
            file.seek(0)
            file.write(new)
            file.truncate()
            file.flush()
            os.fsync(file.fileno())
    except OSError as exc:
        if old is not None:
            with contextlib.suppress(OSError):  # half a file is worse than the old one
                path.write_bytes(old)
        return WriteResult.DENIED if isinstance(exc, PermissionError) else WriteResult.FAILED
    return WriteResult.WRITTEN


# -- the helper process -------------------------------------------------------------------


def run_helper(arguments: Sequence[str]) -> int:
    """`staged file, its checksum, checksum of the current Hosts file`.

    There is no argument for the target, so the helper cannot be used to write anything else.
    """
    if len(arguments) != 3:
        return WriteResult.FAILED
    staged, new_digest, old_digest = arguments
    try:
        with Path(staged).open("rb") as file:
            data = file.read(_MAX_BYTES + 1)
    except OSError:
        return WriteResult.BAD_COPY
    # Checked and written from memory: changing the staged file now has no effect.
    if len(data) > _MAX_BYTES or digest(data) != new_digest:
        return WriteResult.BAD_COPY
    return write_checked(hosts_file.locate().path, data, old_digest)


def _helper_command(arguments: Sequence[str]) -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, HELPER_FLAG, *arguments]
    windowed = Path(sys.executable).with_name("pythonw.exe")
    python = str(windowed) if windowed.is_file() else sys.executable
    # -I ignores the working folder and Python variables of the user.
    return [python, "-I", "-m", "dns_inspector", HELPER_FLAG, *arguments]


# -- called by the application --------------------------------------------------------------


def write_elevated(
    new: bytes, expected: str, window: int = 0, system: str = sys.platform
) -> WriteResult:
    """Ask the system for administrator rights and write. Waits for the user's answer."""
    folder = Path(tempfile.mkdtemp(prefix="dns-inspector-hosts-"))  # only this user can read it
    try:
        staged = folder / "hosts"
        staged.write_bytes(new)
        arguments = (str(staged), digest(new), expected)
        if system == "win32":
            code = hosts_file.run_elevated_and_wait(_helper_command(arguments), window)
            if code is None:
                return WriteResult.CANCELLED
        elif system == "darwin":
            code = _run_authorised(mac_script(*arguments))
        else:
            raise OSError("Saving with administrator rights needs Windows or macOS")
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    return WriteResult(code) if code in list(WriteResult) else WriteResult.FAILED


# The same checks as `write_checked`. The copies are in a folder that only root can change.
_MAC_SCRIPT = """PATH=/usr/bin:/bin:/usr/sbin:/sbin; export PATH
staged={staged}; new={new}; old={old}; target={target}
umask 077
work=$(mktemp -d /tmp/dns-inspector.XXXXXX) || exit 5
finish() {{ rm -rf "$work"; exit "$1"; }}
sum() {{ shasum -a 256 < "$1" | cut -c 1-64; }}
cp "$staged" "$work/new" || finish 6
cp "$target" "$work/old" || finish 5
[ "$(sum "$work/new")" = "$new" ] || finish 6
[ "$(sum "$work/old")" = "$old" ] || finish 3
if cat "$work/new" > "$target" && cmp -s "$work/new" "$target"; then finish 0; fi
cat "$work/old" > "$target"
finish 4
"""


def mac_script(staged: str, new: str, old: str, target: str = "/etc/hosts") -> str:
    values = {"staged": staged, "new": new, "old": old, "target": target}
    return _MAC_SCRIPT.format(**{name: shlex.quote(value) for name, value in values.items()})


def _run_authorised(script: str) -> int:
    """macOS shows its own password dialog; this program only learns the outcome."""
    lines = (
        "on run argv",
        'do shell script (item 1 of argv) with prompt "DNS Inspector wants to save the Hosts '
        'file." with administrator privileges',
        "end run",
    )
    argv = ["/usr/bin/osascript", *(part for line in lines for part in ("-e", line)), script]
    done = subprocess.run(  # noqa: S603 - fixed program, the script is an argument
        argv, capture_output=True, text=True, check=False, stdin=subprocess.DEVNULL
    )
    if done.returncode == 0:
        return WriteResult.WRITTEN
    number = re.search(r"\((-?\d+)\)\s*$", done.stderr)
    code = int(number[1]) if number else WriteResult.FAILED
    return WriteResult.CANCELLED if code == -128 else code
