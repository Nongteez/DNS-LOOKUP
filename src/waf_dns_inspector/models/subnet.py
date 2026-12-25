"""Internal WAF subnet rules."""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass

IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network


@dataclass(frozen=True, slots=True)
class SubnetRule:
    network: IPNetwork
    label: str = ""

    @property
    def text(self) -> str:
        """The network as a user writes it: single hosts have no prefix length."""
        if self.network.prefixlen == self.network.max_prefixlen:
            return str(self.network.network_address)
        return str(self.network)

    def to_dict(self) -> dict[str, str]:
        return {"network": str(self.network), "label": self.label}

    @classmethod
    def from_dict(cls, data: dict[str, str]) -> SubnetRule:
        return cls(ipaddress.ip_network(data["network"]), data.get("label", ""))


@dataclass(frozen=True, slots=True)
class LineIssue:
    line: int
    text: str
    message: str


@dataclass(frozen=True, slots=True)
class SubnetAnalysis:
    rules: tuple[SubnetRule, ...]
    errors: tuple[LineIssue, ...]
    duplicates: tuple[LineIssue, ...]
