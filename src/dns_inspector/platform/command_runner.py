"""Run one external command safely: no shell, hard timeout, cancellable."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

_POLL_S = 0.1


@dataclass(frozen=True, slots=True)
class CommandOutput:
    stdout: str = ""
    stderr: str = ""
    exit_code: int | None = None
    timed_out: bool = False
    cancelled: bool = False
    start_error: str = ""


class CommandRunner(Protocol):
    def run(
        self, argv: Sequence[str], timeout_s: float, cancel: threading.Event
    ) -> CommandOutput: ...


def find_nslookup() -> str | None:
    """Prefer the operating system's own copy over anything on PATH."""
    if sys.platform == "win32":
        native = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "nslookup.exe"
    else:
        native = Path("/usr/bin/nslookup")
    return str(native) if native.is_file() else shutil.which("nslookup")


def decode_output(data: bytes) -> str:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("oem" if sys.platform == "win32" else "latin-1", errors="replace")
    return text.replace("\r", "")


class SubprocessRunner:
    def run(self, argv: Sequence[str], timeout_s: float, cancel: threading.Event) -> CommandOutput:
        env = os.environ.copy()
        if sys.platform != "win32":
            env["LC_ALL"] = "C"
        try:
            process = subprocess.Popen(  # noqa: S603 - argument list, validated, no shell
                list(argv),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError as exc:
            return CommandOutput(start_error=exc.strerror or str(exc))
        deadline = time.monotonic() + timeout_s
        timed_out = cancelled = False
        while True:
            try:
                out, err = process.communicate(
                    timeout=max(0.01, min(_POLL_S, deadline - time.monotonic()))
                )
                break
            except subprocess.TimeoutExpired:
                cancelled = cancel.is_set()
                timed_out = not cancelled and time.monotonic() >= deadline
                if cancelled or timed_out:
                    process.kill()
                    out, err = process.communicate()
                    break
        return CommandOutput(
            decode_output(out), decode_output(err), process.returncode, timed_out, cancelled
        )
