"""Parse subnet configuration and classify resolved addresses."""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Iterable, Sequence

from waf_dns_inspector.core.validators import split_lines
from waf_dns_inspector.models.lookup_result import IpMatch, WafStatus
from waf_dns_inspector.models.subnet import IPNetwork, LineIssue, SubnetAnalysis, SubnetRule

_LINE = re.compile(r"(?P<net>[^\s,;#]+)[\s,;#]*(?P<label>.*)")


def parse_subnets(text: str) -> SubnetAnalysis:
    """Read one subnet or address per line, each with an optional label after it."""
    rules: list[SubnetRule] = []
    errors: list[LineIssue] = []
    duplicates: list[LineIssue] = []
    seen: set[IPNetwork] = set()
    for number, line in enumerate(split_lines(text), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = _LINE.match(stripped)
        value = match["net"] if match else stripped
        try:
            network = ipaddress.ip_network(value)
        except ValueError:
            errors.append(LineIssue(number, stripped, _explain(value)))
            continue
        if network in seen:
            duplicates.append(LineIssue(number, stripped, f"{value} is already listed"))
            continue
        seen.add(network)
        rules.append(SubnetRule(network, match["label"].strip() if match else ""))
    return SubnetAnalysis(tuple(rules), tuple(errors), tuple(duplicates))


def _explain(value: str) -> str:
    try:
        suggestion = ipaddress.ip_network(value, strict=False)
    except ValueError:
        return f"{value!r} is not a valid IP address or CIDR range"
    return f"{value} has host bits set; did you mean {suggestion}?"


class SubnetMatcher:
    """Matches addresses against rules; the most specific rule wins on overlap."""

    def __init__(self, rules: Iterable[SubnetRule]) -> None:
        self._rules = sorted(rules, key=lambda r: r.network.prefixlen, reverse=True)

    @property
    def has_rules(self) -> bool:
        return bool(self._rules)

    def match(self, ip: str) -> IpMatch:
        address = ipaddress.ip_address(ip)
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
            address = address.ipv4_mapped
        for rule in self._rules:
            if address.version == rule.network.version and address in rule.network:
                return IpMatch(ip, rule.text, rule.label)
        return IpMatch(ip)

    def match_all(self, ips: Iterable[str]) -> list[IpMatch]:
        return [self.match(ip) for ip in ips]


def classify(matches: Sequence[IpMatch]) -> WafStatus:
    if not matches:
        return WafStatus.UNRESOLVED
    hits = sum(m.subnet is not None for m in matches)
    if hits == len(matches):
        return WafStatus.MATCHED
    return WafStatus.MIXED if hits else WafStatus.NOT_MATCHED
