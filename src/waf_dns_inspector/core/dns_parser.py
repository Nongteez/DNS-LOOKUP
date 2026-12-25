"""Parse nslookup output from Windows and BIND (macOS) by structure.

Windows translates labels such as "Name:" and "Addresses:", so labels are not
relied on. What is stable is the layout: the first block describes the DNS
server, and every later block describes the answer.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass, field

from waf_dns_inspector.models.lookup_result import DnsStatus

_FIELD = re.compile(r"^(?P<label>\S[^:]*?)\s*:(?:\s+(?P<value>\S.*?))?\s*$")
_CNAME = re.compile(r"^(?P<alias>\S+)\s+canonical name = (?P<target>\S+?)\.?\s*$", re.IGNORECASE)
_HAS_ADDRESS = re.compile(r"^\S+\s+has (?:AAAA )?address\s+(?P<ip>\S+)\s*$", re.IGNORECASE)
_HOSTNAME = re.compile(r"[A-Za-z0-9_](?:[A-Za-z0-9_.-]*[A-Za-z0-9_])?\.?")

# Checked in this order: a definitive answer outranks a timeout, because Windows
# also reports a timeout for the reverse lookup of the server's own name.
_ERRORS: tuple[tuple[DnsStatus, tuple[str, ...]], ...] = (
    (DnsStatus.NXDOMAIN, ("non-existent domain", "nxdomain")),
    (DnsStatus.SERVFAIL, ("server failed", "servfail")),
    (
        DnsStatus.NETWORK_ERROR,
        (
            "connection refused",
            "unreachable",
            "no route to host",
            "can't find address for server",
            "couldn't get address for",
            "can't find server",
        ),
    ),
    (DnsStatus.REFUSED, ("query refused", "refused")),
    (DnsStatus.NO_RECORDS, ("no answer", "records available for")),
    (
        DnsStatus.TIMEOUT,
        ("timed out", "timed-out", "no response from server", "no servers could be reached"),
    ),
)

STATUS_MESSAGES = {
    DnsStatus.NXDOMAIN: "The DNS server says this name does not exist.",
    DnsStatus.NO_RECORDS: "The name exists but has no A or AAAA records.",
    DnsStatus.SERVFAIL: "The DNS server failed to answer (SERVFAIL).",
    DnsStatus.REFUSED: "The DNS server refused the query.",
    DnsStatus.TIMEOUT: "No answer arrived in time. Check the VPN and the DNS server.",
    DnsStatus.NETWORK_ERROR: "The DNS server could not be reached. Check the VPN and network.",
    DnsStatus.UNRECOGNISED: "nslookup returned output this version cannot interpret. "
    "See the raw output.",
}


@dataclass(slots=True)
class ParsedLookup:
    status: DnsStatus = DnsStatus.UNRECOGNISED
    server_name: str = ""
    server_ip: str = ""
    addresses: list[str] = field(default_factory=list)
    cname_chain: list[str] = field(default_factory=list)


def _as_ip(token: str) -> str | None:
    """Accept '10.0.0.1', '10.0.0.1#53' and scoped 'fe80::1%5'."""
    try:
        return str(ipaddress.ip_address(token.strip().split("#")[0].split("%")[0]))
    except ValueError:
        return None


def parse_nslookup(stdout: str, stderr: str, domain: str) -> ParsedLookup:
    parsed = ParsedLookup()
    lines = [line.rstrip() for line in stdout.replace("\r", "").split("\n")]
    body = _read_server(lines, parsed)
    has_name = _read_answer(body, parsed, domain)
    parsed.status = _status(parsed, stdout + "\n" + stderr, domain, has_name)
    return parsed


def _read_server(lines: list[str], parsed: ParsedLookup) -> list[str]:
    """Consume the first block that holds an address and return the rest."""
    previous = ""
    for index, line in enumerate(lines):
        found = _FIELD.match(line)
        value = (found["value"] or "") if found else ""
        ip = _as_ip(value) if value else None
        if ip:
            parsed.server_ip = ip
            name = previous.split("#")[0]
            if name.lower() != "unknown" and not _as_ip(name):
                parsed.server_name = name
            end = index + 1
            while end < len(lines) and lines[end].strip():
                end += 1
            return lines[end:]
        previous = value
    return []


def _read_answer(lines: list[str], parsed: ParsedLookup, domain: str) -> bool:
    name_label = name = label = ""
    aliases: list[str] = []
    links: dict[str, str] = {}
    for line in lines:
        if line.lower().startswith("authoritative answers can be found"):
            break
        if link := _CNAME.match(line):
            links[link["alias"].rstrip(".").lower()] = link["target"].lower()
            continue
        if direct := _HAS_ADDRESS.match(line):
            _add_address(parsed, direct["ip"])
            continue
        if line[:1].isspace():
            value = line.strip()  # continuation of the previous field
        elif found := _FIELD.match(line):
            label, value = found["label"], found["value"] or ""
        else:
            continue
        if not value or _add_address(parsed, value) or not _HOSTNAME.fullmatch(value):
            continue
        host = value.rstrip(".").lower()
        if not name:
            name_label, name = label, host
        elif label != name_label:
            aliases.append(host)
    parsed.cname_chain = _chain(domain, name, aliases, links)
    return bool(name)


def _add_address(parsed: ParsedLookup, token: str) -> bool:
    ip = _as_ip(token)
    if ip and ip not in parsed.addresses:
        parsed.addresses.append(ip)
    return ip is not None


def _chain(domain: str, name: str, aliases: list[str], links: dict[str, str]) -> list[str]:
    if links:  # BIND states every link explicitly
        chain = [domain]
        while (target := links.get(chain[-1])) and target not in chain:
            chain.append(target)
        return chain if len(chain) > 1 else []
    if aliases:  # Windows lists the aliases in order and the final name separately
        return list(dict.fromkeys([domain, *aliases, name]))
    return []


def _status(parsed: ParsedLookup, text: str, domain: str, has_name: bool) -> DnsStatus:
    if parsed.addresses:
        return DnsStatus.RESOLVED
    # A host called "refused.example.com" must not look like an error message.
    lowered = text.lower().replace(domain, "")
    if parsed.server_name:
        lowered = lowered.replace(parsed.server_name.lower(), "")
    for status, needles in _ERRORS:
        if any(needle in lowered for needle in needles):
            return status
    if has_name or parsed.cname_chain:
        return DnsStatus.NO_RECORDS
    return DnsStatus.UNRECOGNISED
