"""Result of asking one resolver for one domain."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from waf_dns_inspector.models.resolver import SYSTEM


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
    def is_answer(self) -> bool:
        """Only these say something about records; an error does not mean "no addresses"."""
        return self in (DnsStatus.RESOLVED, DnsStatus.NXDOMAIN, DnsStatus.NO_RECORDS)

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
    NOT_EVALUATED = "not_evaluated"  # the inspection has no WAF subnets

    @property
    def label(self) -> str:
        return self.value.replace("_", " ").title()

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
    # What was asked. `server_name` and `server_ip` are what nslookup reported.
    resolver: str = SYSTEM.name
    requested_server: str = ""
    earlier_output: str = ""  # raw output of the attempts before the last one

    @property
    def outcome(self) -> WafStatus:
        """The status to count, filter and retry by.

        Without WAF subnets `waf_status` is always Not Evaluated, so the DNS status
        tells whether the lookup was resolved, unresolved or failed.
        """
        if self.waf_status is not WafStatus.NOT_EVALUATED or self.dns_status is DnsStatus.RESOLVED:
            return self.waf_status
        return WafStatus.UNRESOLVED if self.dns_status.is_answer else WafStatus.ERROR

    def subnet_text(self, match: IpMatch) -> str:
        """Where an address was found, in words."""
        if self.waf_status is WafStatus.NOT_EVALUATED:
            return "not evaluated"
        return match.subnet or "no matching subnet"

    @property
    def requested_text(self) -> str:
        return self.requested_server or SYSTEM.name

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
    def search_text(self) -> list[str]:
        """Everything the result search looks at."""
        return [
            self.domain,
            self.original,
            *self.cname_chain,
            *self.matched_subnets,
            *(m.ip for m in self.ips),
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


def attempt_text(command: str, stdout: str, stderr: str) -> str:
    """Raw output of one attempt, with the command that produced it."""
    parts = [f"> {command}"] if command else []
    if stdout.strip():
        parts.append(stdout.strip("\n"))
    if stderr.strip():
        parts.append("[stderr]\n" + stderr.strip("\n"))
    return "\n\n".join(parts)
