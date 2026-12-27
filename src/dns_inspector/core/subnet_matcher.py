"""Parse address rules and find the rule for an address."""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Iterable
from functools import lru_cache

from dns_inspector.core.validators import split_lines
from dns_inspector.models.subnet import IPNetwork, LineIssue, SubnetAnalysis, SubnetRule

_LINE = re.compile(r"(?P<net>[^\s,;#]+)[\s,;#]*(?P<label>.*)")


@lru_cache(maxsize=32)  # the same rules judge every application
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
    """Finds the most specific rule for an address.

    Rules are grouped by prefix length, so the time does not grow with their number.
    """

    def __init__(self, rules: Iterable[SubnetRule]) -> None:
        groups: dict[tuple[int, int], dict[int, SubnetRule]] = {}
        for rule in rules:
            network = rule.network
            group = groups.setdefault((network.version, network.prefixlen), {})
            group.setdefault(int(network.network_address), rule)
        self._groups = sorted(groups.items(), key=lambda item: item[0][1], reverse=True)

    def match(self, ip: str) -> SubnetRule | None:
        address = ipaddress.ip_address(ip)
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
            address = address.ipv4_mapped
        number, bits = int(address), address.max_prefixlen
        for (version, prefix), rules in self._groups:
            if version == address.version:
                host_bits = bits - prefix
                if rule := rules.get(number >> host_bits << host_bits):
                    return rule
        return None
