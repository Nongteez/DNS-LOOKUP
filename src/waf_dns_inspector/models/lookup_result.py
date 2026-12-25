"""Result of looking up one domain."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class DnsStatus(StrEnum):
    PENDING = "pending"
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
    def is_transient(self) -> bool:
        """Only these are worth asking again; the others are definitive."""
        return self in (DnsStatus.TIMEOUT, DnsStatus.SERVFAIL, DnsStatus.NETWORK_ERROR)


_DNS_LABELS = {
    DnsStatus.PENDING: "Pending",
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


class WafStatus(StrEnum):
    MATCHED = "matched"
    NOT_MATCHED = "not_matched"
    MIXED = "mixed"
    UNRESOLVED = "unresolved"
    ERROR = "error"
    PENDING = "pending"
    RUNNING = "running"
    CANCELLED = "cancelled"

    @property
    def label(self) -> str:
        return self.value.replace("_", " ").capitalize().replace("Not matched", "Not Matched")

    @property
    def is_final(self) -> bool:
        return self not in (WafStatus.PENDING, WafStatus.RUNNING)


@dataclass(frozen=True, slots=True)
class IpMatch:
    ip: str
    subnet: str | None = None
    label: str = ""

    @property
    def is_v6(self) -> bool:
        return ":" in self.ip


@dataclass(slots=True)
class LookupResult:
    position: int
    original: str
    domain: str
    waf_status: WafStatus = WafStatus.PENDING
    dns_status: DnsStatus = DnsStatus.PENDING
    server_name: str = ""
    server_ip: str = ""
    ips: list[IpMatch] = field(default_factory=list)
    cname_chain: list[str] = field(default_factory=list)
    command: str = ""
    stdout: str = ""
    stderr: str = ""
    exit_code: int | None = None
    duration_ms: int = 0
    timestamp: str = ""
    retry_count: int = 0
    message: str = ""

    @property
    def ipv4(self) -> list[str]:
        return [m.ip for m in self.ips if not m.is_v6]

    @property
    def ipv6(self) -> list[str]:
        return [m.ip for m in self.ips if m.is_v6]

    @property
    def matched_subnets(self) -> list[str]:
        return list(dict.fromkeys(m.subnet for m in self.ips if m.subnet))

    @property
    def cname_text(self) -> str:
        """Alias targets, without the queried name itself."""
        return " → ".join(self.cname_chain[1:])

    @property
    def raw_output(self) -> str:
        parts = [f"> {self.command}"] if self.command else []
        if self.stdout.strip():
            parts.append(self.stdout.strip("\n"))
        if self.stderr.strip():
            parts.append("[stderr]\n" + self.stderr.strip("\n"))
        return "\n\n".join(parts)
