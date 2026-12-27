"""Start the operating system's own curl: no shell, bounded output, cancellable."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Protocol

from dns_inspector.platform.command_runner import decode_output

_POLL_S = 0.05
_BLOCK = 64 * 1024


@dataclass(frozen=True, slots=True)
class CurlOutput:
    stdout: bytes = b""
    stderr: str = ""
    exit_code: int | None = None
    timed_out: bool = False  # curl did not keep its own time limit and was stopped
    cancelled: bool = False
    truncated: bool = False
    start_error: str = ""


class HttpRunner(Protocol):
    def run(
        self, argv: Sequence[str], timeout_s: float, cancel: threading.Event, max_bytes: int
    ) -> CurlOutput: ...


def find_curl() -> str | None:
    """Only the copy that the system maintains. One found on PATH could be anything."""
    if sys.platform == "win32":
        native = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "curl.exe"
    else:
        native = Path("/usr/bin/curl")
    return str(native) if native.is_file() else None


class CurlRunner:
    def run(
        self, argv: Sequence[str], timeout_s: float, cancel: threading.Event, max_bytes: int
    ) -> CurlOutput:
        # A key log would let others read the encrypted traffic of this run.
        env = {k: v for k, v in os.environ.items() if k.upper() != "SSLKEYLOGFILE"}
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
            return CurlOutput(start_error=exc.strerror or str(exc))
        full = threading.Event()
        parts: dict[str, bytes] = {}

        def read(name: str, stream: IO[bytes]) -> None:
            data = bytearray()
            while block := stream.read1(_BLOCK):  # type: ignore[attr-defined]
                data += block[: max_bytes - len(data)]
                if len(data) >= max_bytes:
                    full.set()
                    break
            parts[name] = bytes(data)

        readers = [
            threading.Thread(target=read, args=pair, daemon=True)
            for pair in (("out", process.stdout), ("err", process.stderr))
        ]
        for reader in readers:
            reader.start()
        deadline = time.monotonic() + timeout_s
        timed_out = cancelled = False
        while process.poll() is None:
            cancelled = cancel.wait(_POLL_S)
            timed_out = not cancelled and time.monotonic() >= deadline
            if cancelled or timed_out or full.is_set():
                process.kill()
                break
        process.wait()
        for reader in readers:
            reader.join(2)
        for stream in (process.stdout, process.stderr):
            stream.close()
        return CurlOutput(
            parts.get("out", b""),
            decode_output(parts.get("err", b"")),
            process.returncode,
            timed_out,
            cancelled,
            full.is_set(),
        )
