"""Result of asking one resolver for one domain."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum

from dns_inspector.models.resolver import SYSTEM, DnsTarget

# Stored with a result, because its status alone cannot tell what is missing.
IPV6_NOT_CHECKED = "IPv6 was not checked."
IPV6_UNKNOWN = "IPv6 is unknown."
PARTIAL_ANSWER = "some addresses may be missing."


class DnsStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    RESOLVED = "resolved"
    NXDOMAIN = "nxdomain"
    NO_RECORDS = "no_records"
    SERVFAIL = "servfail"
    REFUSED = "refused"
    TIMEOUT = "timeout"
    NETWORK_ERROR = "network_error"
    TOOL_MISSING = "tool_missing"
    UNRECOGNISED = "unrecognised"
    CANCELLED = "cancelled"

    @property
    def label(self) -> str:
        return _DNS_LABELS[self]

    @property
    def is_answer(self) -> bool:
        """Only these say something about records; an error does not mean "no addresses"."""
        return self in (DnsStatus.RESOLVED, DnsStatus.NXDOMAIN, DnsStatus.NO_RECORDS)

    @property
    def is_transient(self) -> bool:
        """Only these are worth asking again; the others are definitive."""
        return self in (DnsStatus.TIMEOUT, DnsStatus.SERVFAIL, DnsStatus.NETWORK_ERROR)


_DNS_LABELS = {
    DnsStatus.PENDING: "Pending",
    DnsStatus.RUNNING: "Looking up",
    DnsStatus.RESOLVED: "Resolved",
    DnsStatus.NXDOMAIN: "NXDOMAIN",
    DnsStatus.NO_RECORDS: "No records",
    DnsStatus.SERVFAIL: "SERVFAIL",
    DnsStatus.REFUSED: "REFUSED",
    DnsStatus.TIMEOUT: "Timeout",
    DnsStatus.NETWORK_ERROR: "Network error",
    DnsStatus.TOOL_MISSING: "nslookup missing",
    DnsStatus.UNRECOGNISED: "Unrecognised output",
    DnsStatus.CANCELLED: "Cancelled",
}


class LookupState(StrEnum):
    """The DNS status in the groups that are counted, filtered and retried."""

    RESOLVED = "resolved"
    UNRESOLVED = "unresolved"
    ERROR = "error"
    CANCELLED = "cancelled"
    PENDING = "pending"
    RUNNING = "running"

    @property
    def label(self) -> str:
        return self.value.capitalize()


@dataclass(slots=True)
class LookupResult:
    position: int
    original: str
    domain: str
    dns_status: DnsStatus = DnsStatus.PENDING
    server_name: str = ""
    server_ip: str = ""
    ips: list[str] = field(default_factory=list)
    cname_chain: list[str] = field(default_factory=list)
    command: str = ""
    stdout: str = ""
    stderr: str = ""
    exit_code: int | None = None
    duration_ms: int = 0
    timestamp: str = ""
    retry_count: int = 0
    message: str = ""
    # What was asked. `server_name` and `server_ip` are what nslookup reported.
    resolver: str = SYSTEM.name
    requested_server: str = ""
    earlier_output: str = ""  # raw output of the attempts before the last one
    # 2 for the second time a domain is asked for in one inspection, and so on. Not stored:
    # `number_occurrences` derives it from the order of the results.
    occurrence: int = 1

    @property
    def state(self) -> LookupState:
        status = self.dns_status
        if status.value in LookupState:
            return LookupState(status.value)
        return LookupState.UNRESOLVED if status.is_answer else LookupState.ERROR

    @property
    def domain_label(self) -> str:
        """The domain, told apart from an earlier occurrence in the same inspection."""
        return occurrence_label(self.domain, self.occurrence)

    @property
    def is_final(self) -> bool:
        return self.dns_status not in (DnsStatus.PENDING, DnsStatus.RUNNING)

    @property
    def is_complete(self) -> bool:
        """False when a request inside the lookup went unanswered."""
        return PARTIAL_ANSWER not in self.message

    @property
    def ipv6_known(self) -> bool:
        """False when only the A query was answered."""
        return IPV6_NOT_CHECKED not in self.message and IPV6_UNKNOWN not in self.message

    @property
    def target(self) -> DnsTarget:
        return DnsTarget(self.resolver, self.requested_server)

    @property
    def requested_text(self) -> str:
        return self.requested_server or SYSTEM.name

    @property
    def ipv4(self) -> list[str]:
        return [ip for ip in self.ips if ":" not in ip]

    @property
    def ipv6(self) -> list[str]:
        return [ip for ip in self.ips if ":" in ip]

    @property
    def search_text(self) -> list[str]:
        """Everything the result search looks at."""
        return [
            self.domain,
            self.original,
            *self.cname_chain,
            *self.ips,
            self.dns_status.label,
            self.resolver,
            self.requested_server,
        ]

    @property
    def cname_text(self) -> str:
        """Alias targets, without the queried name itself."""
        return " → ".join(self.cname_chain[1:])

    @property
    def raw_output(self) -> str:
        last = attempt_text(self.command, self.stdout, self.stderr)
        if not self.earlier_output:
            return last
        return f"{self.earlier_output}\n\n[Last attempt]\n{last}"


def occurrence_label(domain: str, occurrence: int) -> str:
    return f"{domain} ({occurrence})" if occurrence > 1 else domain


def number_occurrences(results: Iterable[LookupResult]) -> None:
    """Count how often each server was asked for the same domain, in the order of the results."""
    seen: Counter[tuple[str, str, str]] = Counter()
    for result in results:
        key = result.domain, result.resolver, result.requested_server
        seen[key] += 1
        result.occurrence = seen[key]


def attempt_text(command: str, stdout: str, stderr: str) -> str:
    """Raw output of one attempt, with the command that produced it."""
    parts = [f"> {command}"] if command else []
    if stdout.strip():
        parts.append(stdout.strip("\n"))
    if stderr.strip():
        parts.append("[stderr]\n" + stderr.strip("\n"))
    return "\n\n".join(parts)
