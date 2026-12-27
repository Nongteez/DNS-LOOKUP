"""Where the system keeps its Hosts file, and how to read, show and edit it there.

The external editor is a separate program, and the operating system asks for the permission.
Saving from the application itself is in `hosts_writer`.
"""

from __future__ import annotations

import ctypes
import os
import platform
import stat
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from enum import Enum, auto
from pathlib import Path

_ERROR_CANCELLED = 1223
_VERB = "runas"  # asks through UAC
# Fixed text: no path or other input becomes part of it. It removes itself, then asks for the
# password in Terminal, where only sudo sees it.
_MAC_EDIT_SCRIPT = """#!/bin/sh
/bin/rm -f -- "$0"
echo "Editing /etc/hosts. macOS asks for your password; DNS Inspector never sees it."
echo "Save with Control-O and Return, close with Control-X. Cancel with Control-C."
exec /usr/bin/sudo /usr/bin/nano /etc/hosts
"""


class EditStart(Enum):
    STARTED = auto()
    CANCELLED = auto()


@dataclass(frozen=True, slots=True)
class HostsLocation:
    system: str  # for people: "Windows 11", "macOS 15.1"
    path: Path

    @property
    def resolved(self) -> Path:
        """The physical file: /etc is a link to /private/etc on macOS."""
        try:
            found = self.path.resolve()
        except (OSError, RuntimeError):
            return self.path
        # Windows ignores case, and may write the same path in two ways.
        return self.path if found == self.path else found


@dataclass(frozen=True, slots=True)
class FileState:
    """Changes whenever the file is saved, replaced, removed or created again.

    The last two also show changed permissions: on macOS every one, on Windows only the
    read-only mark. An access list is read again with each refresh and each save.
    """

    modified_ns: int
    size: int
    file_id: int
    changed_ns: int
    mode: int


def locate(system: str = sys.platform) -> HostsLocation:
    if system == "win32":
        name = f"Windows {platform.release()}".strip()
        return HostsLocation(name, _windows_system_directory() / "drivers" / "etc" / "hosts")
    if system == "darwin":
        return HostsLocation(f"macOS {platform.mac_ver()[0]}".strip(), Path("/etc/hosts"))
    return HostsLocation(platform.system() or system, Path("/etc/hosts"))


def _windows_system_directory() -> Path:
    """Ask Windows; it need not be on drive C and an environment variable can be changed."""
    if sys.platform == "win32":
        buffer = ctypes.create_unicode_buffer(32_768)
        if ctypes.windll.kernel32.GetSystemDirectoryW(buffer, len(buffer)):
            return Path(buffer.value)
    return Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"


def file_state(path: Path) -> FileState:
    found = path.stat()
    return FileState(
        found.st_mtime_ns, found.st_size, found.st_ino, found.st_ctime_ns, found.st_mode
    )


def read_bytes(path: Path, limit: int = -1) -> bytes:
    with path.open("rb") as file:
        return file.read(limit)


def is_writable(path: Path) -> bool:
    """Whether this program could change the file. Nothing is written."""
    if sys.platform != "win32":
        return os.access(path, os.W_OK)
    try:
        # os.access() looks only at the read-only attribute on Windows, not at permissions.
        os.close(os.open(path, os.O_WRONLY | os.O_BINARY))
    except OSError:
        return False
    return True


def is_locked(path: Path) -> bool:
    """Marked read-only or immutable. Administrators cannot write such a file either."""
    try:
        found = path.stat()
    except OSError:
        return False
    if sys.platform == "win32":
        return bool(found.st_file_attributes & stat.FILE_ATTRIBUTE_READONLY)
    return bool(getattr(found, "st_flags", 0) & (stat.UF_IMMUTABLE | stat.SF_IMMUTABLE))


def reveal(path: Path, system: str = sys.platform) -> None:
    """Select the file in File Explorer or Finder. Raises OSError."""
    if system == "win32":
        explorer = _windows_system_directory().parent / "explorer.exe"
        _start([str(explorer), "/select,", str(path)])
    elif system == "darwin":
        _start(["/usr/bin/open", "-R", str(path)])
    else:
        raise OSError("This system has no known file manager")


def edit_as_admin(path: Path, window: int = 0, system: str = sys.platform) -> EditStart:
    """Open an editor with administrator rights. Raises OSError.

    On Windows this returns after the user has answered the UAC question. On macOS the question
    is asked in Terminal, so a cancelled password is visible only there.
    """
    if system == "win32":
        return _run_elevated(_windows_system_directory() / "notepad.exe", f'"{path}"', window)
    if system == "darwin":
        handle, name = tempfile.mkstemp(prefix="edit-hosts-", suffix=".command")
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as file:
            file.write(_MAC_EDIT_SCRIPT)
        Path(name).chmod(0o700)
        # A file that Terminal opens needs no permission to control Terminal, unlike AppleScript.
        _start(["/usr/bin/open", "-a", "Terminal", name])
        return EditStart.STARTED
    raise OSError("Editing with administrator rights is supported on Windows and macOS only")


def _start(argv: list[str]) -> None:
    subprocess.Popen(  # noqa: S603 - argument list with fixed programs, no shell
        argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )


class _ExecuteInfo(ctypes.Structure):
    """SHELLEXECUTEINFOW"""

    _fields_ = [
        ("cbSize", ctypes.c_ulong),
        ("fMask", ctypes.c_ulong),
        ("hwnd", ctypes.c_void_p),
        ("lpVerb", ctypes.c_wchar_p),
        ("lpFile", ctypes.c_wchar_p),
        ("lpParameters", ctypes.c_wchar_p),
        ("lpDirectory", ctypes.c_wchar_p),
        ("nShow", ctypes.c_int),
        ("hInstApp", ctypes.c_void_p),
        ("lpIDList", ctypes.c_void_p),
        ("lpClass", ctypes.c_wchar_p),
        ("hkeyClass", ctypes.c_void_p),
        ("dwHotKey", ctypes.c_ulong),
        ("hIcon", ctypes.c_void_p),
        ("hProcess", ctypes.c_void_p),
    ]


def _shell_execute(info: _ExecuteInfo) -> int:
    """0, or the Windows error code. Runs in a worker thread, which has no COM yet."""
    shell = ctypes.WinDLL("shell32", use_last_error=True)
    ole = ctypes.WinDLL("ole32")
    initialised = ole.CoInitializeEx(None, 0x2 | 0x4) >= 0  # apartment, no OLE 1
    try:
        if shell.ShellExecuteExW(ctypes.byref(info)):
            return 0
        return ctypes.get_last_error() or -1
    finally:
        if initialised:
            ole.CoUninitialize()


def _run_elevated(program: Path, parameters: str, window: int) -> EditStart:
    started = _elevate(str(program), parameters, window)
    if started:
        ctypes.WinDLL("kernel32").CloseHandle(ctypes.c_void_p(started))
    return EditStart.CANCELLED if started is None else EditStart.STARTED


def run_elevated_and_wait(argv: list[str], window: int) -> int | None:
    """Exit code of a program that ran with administrator rights; None when it was refused."""
    started = _elevate(argv[0], subprocess.list2cmdline(argv[1:]), window)
    if started is None:
        return None
    # Without a handle the outcome is unknown. The caller reads the file again in any case.
    return _wait_for_exit(started) if started else -1


def _elevate(program: str, parameters: str, window: int) -> int | None:
    """Handle of the started process, or None when the user cancelled. Raises OSError."""
    info = _ExecuteInfo()
    info.cbSize = ctypes.sizeof(info)
    # Wait until the start is decided, no message boxes of the shell, give the process handle.
    info.fMask = 0x100 | 0x400 | 0x40
    info.hwnd = window or None  # so that the UAC question appears in front
    info.lpVerb = _VERB
    info.lpFile = program
    info.lpParameters = parameters
    info.lpDirectory = str(_windows_system_directory())
    info.nShow = 1
    error = _shell_execute(info)
    if error == _ERROR_CANCELLED:
        return None
    if error:
        raise OSError(error, f"Windows error {error}")
    return info.hProcess or 0


def _wait_for_exit(handle: int, timeout_ms: int = 60_000) -> int:
    kernel = ctypes.WinDLL("kernel32")
    pointer, code = ctypes.c_void_p(handle), ctypes.c_long(-1)
    try:
        if kernel.WaitForSingleObject(pointer, timeout_ms) == 0:
            kernel.GetExitCodeProcess(pointer, ctypes.byref(code))
        return code.value
    finally:
        kernel.CloseHandle(pointer)
