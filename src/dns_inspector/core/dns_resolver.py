"""Look up one domain with the native nslookup command (a single attempt)."""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from dns_inspector.core.dns_parser import STATUS_MESSAGES, ParsedLookup, parse_nslookup
from dns_inspector.core.validators import normalize_domain, validate_dns_server
from dns_inspector.models.lookup_result import (
    IPV6_NOT_CHECKED,
    IPV6_UNKNOWN,
    PARTIAL_ANSWER,
    DnsStatus,
)
from dns_inspector.platform.command_runner import (
    CommandOutput,
    CommandRunner,
    SubprocessRunner,
    find_nslookup,
)
from dns_inspector.platform.scoped_dns import read_scoped_resolvers, server_for


@dataclass(slots=True)
class Lookup:
    """Outcome of one attempt."""

    parsed: ParsedLookup = field(default_factory=ParsedLookup)
    commands: list[str] = field(default_factory=list)
    stdout: str = ""
    stderr: str = ""
    exit_code: int | None = None
    duration_ms: int = 0
    message: str = ""


def _command_text(command: list[str]) -> str:
    return subprocess.list2cmdline(["nslookup", *command[1:]])


class NslookupResolver:
    def __init__(
        self,
        runner: CommandRunner | None = None,
        *,
        system: str = sys.platform,
        executable: str | None = None,
        scoped_reader: Callable[[], list] = read_scoped_resolvers,
    ) -> None:
        self._runner = runner or SubprocessRunner()
        self._system = system
        self._executable = executable or find_nslookup()
        # Read once per inspection; the resolver is created for each one.
        self._scoped = scoped_reader() if system == "darwin" else []

    @property
    def _records(self) -> tuple[str | None, ...]:
        """Windows asks for A and AAAA itself; older macOS versions only ask for A."""
        return ("A", "AAAA") if self._system == "darwin" else (None,)

    @property
    def is_windows(self) -> bool:
        return self._system == "win32"

    def preview(self, domain: str, server: str | None, timeout_s: int) -> list[str]:
        """The commands `lookup` would run, as text. Nothing is started."""
        server = server or server_for(domain, self._scoped)
        return [
            _command_text(self.build_command(domain, server, timeout_s, record))
            for record in self._records
        ]

    def build_command(
        self, domain: str, server: str | None, timeout_s: int, record: str | None = None
    ) -> list[str]:
        """Build the argument list; both user-controlled values are re-validated."""
        command = [
            self._executable or "nslookup",
            f"-timeout={max(1, timeout_s // 3)}",
            "-retry=1",
        ]
        if record:
            command.append(f"-type={record}")
        # The trailing dot stops nslookup from appending DNS search suffixes.
        command.append(normalize_domain(domain) + ".")
        if server:
            command.append(validate_dns_server(server))
        return command

    def lookup(
        self,
        domain: str,
        server: str | None,
        timeout_s: int,
        cancel: threading.Event,
        acquire: Callable[[], bool] = lambda: True,
    ) -> Lookup:
        """Run one attempt. `acquire` is called before every process start."""
        result = Lookup()
        if not self._executable:
            result.parsed.status = DnsStatus.TOOL_MISSING
            result.message = "The nslookup command was not found on this computer."
            return result
        server = server or server_for(domain, self._scoped)
        for record in self._records:
            if not acquire():
                if record != "AAAA":
                    result.parsed.status = DnsStatus.CANCELLED
                else:
                    result.message = f"Cancelled before the AAAA query; {IPV6_NOT_CHECKED}"
                break
            command = self.build_command(domain, server, timeout_s, record)
            started = time.monotonic()
            output = self._runner.run(command, timeout_s, cancel)
            result.duration_ms += round((time.monotonic() - started) * 1000)
            first = record != "AAAA"
            self._merge(result, output, domain, command, first=first)
            if result.parsed.status not in (DnsStatus.RESOLVED, DnsStatus.NO_RECORDS):
                break
        if not result.message:
            result.message = STATUS_MESSAGES.get(result.parsed.status, "")
        return result

    def _merge(
        self, result: Lookup, output: CommandOutput, domain: str, command: list[str], *, first: bool
    ) -> None:
        result.commands.append(_command_text(command))
        separator = "" if first else "\n"
        result.stdout += separator + output.stdout
        result.stderr += (separator if output.stderr else "") + output.stderr
        result.exit_code = output.exit_code
        parsed = parse_nslookup(output.stdout, output.stderr, domain)
        if output.start_error:
            parsed.status = DnsStatus.TOOL_MISSING
            result.message = f"nslookup could not be started: {output.start_error}"
        elif not parsed.addresses and (output.cancelled or output.timed_out):
            parsed.status = DnsStatus.CANCELLED if output.cancelled else DnsStatus.TIMEOUT
        elif parsed.addresses and self._is_partial(output):
            result.message = f"Part of the lookup timed out, so {PARTIAL_ANSWER}"
        if first:
            result.parsed = parsed
            return
        base = result.parsed
        base.addresses += [ip for ip in parsed.addresses if ip not in base.addresses]
        base.cname_chain = base.cname_chain or parsed.cname_chain
        if parsed.addresses:
            base.status = DnsStatus.RESOLVED
        elif parsed.status not in (DnsStatus.NO_RECORDS, DnsStatus.RESOLVED):
            if base.status is DnsStatus.RESOLVED:
                result.message = f"The AAAA query failed ({parsed.status.label}); {IPV6_UNKNOWN}"
            else:
                base.status = parsed.status

    @staticmethod
    def _is_partial(output: CommandOutput) -> bool:
        """True when a request inside a successful run went unanswered.

        Windows prints a timeout before the server block when only the reverse
        lookup of the server name failed. That does not affect the answer.
        """
        if output.timed_out or output.cancelled:
            return True
        _, _, answer = output.stdout.partition("\n\n")
        return "timed out" in (answer + output.stderr).lower().replace("timed-out", "timed out")
