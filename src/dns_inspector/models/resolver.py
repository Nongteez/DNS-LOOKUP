"""DNS resolvers: what a profile can choose and which server each lookup asks."""

from __future__ import annotations

import contextlib
import ipaddress
from collections.abc import Iterable
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any

CUSTOM_PREFIX = "custom"
MAX_TARGETS = 10
# IPv6 addresses that carry traffic to an IPv4 server elsewhere: 6to4, Teredo and local NAT64.
_TUNNELS = tuple(ipaddress.ip_network(n) for n in ("2002::/16", "2001::/32", "64:ff9b:1::/48"))


@dataclass(frozen=True, slots=True)
class Resolver:
    """A named DNS provider. The system resolver has no address of its own."""

    key: str
    name: str
    primary: str = ""
    secondary: str = ""

    @property
    def is_system(self) -> bool:
        return self.key == SYSTEM.key

    @property
    def is_custom(self) -> bool:
        return self.key.startswith(CUSTOM_PREFIX)


SYSTEM = Resolver("system", "System default")
PUBLIC_RESOLVERS = (
    Resolver("cloudflare", "Cloudflare", "1.1.1.1", "1.0.0.1"),
    Resolver("google", "Google Public DNS", "8.8.8.8", "8.8.4.4"),
    Resolver("quad9", "Quad9", "9.9.9.9", "149.112.112.112"),
    Resolver("opendns", "OpenDNS", "208.67.222.222", "208.67.220.220"),
)


@dataclass(frozen=True, slots=True)
class DnsTarget:
    """One server to ask. An empty `server` means the server the system is configured with."""

    name: str
    server: str = ""

    @property
    def label(self) -> str:
        return f"{self.name} ({self.server})" if self.server else self.name

    @property
    def lookup_title(self) -> str:
        """Names the origin of an answer. A custom server is never shown as a provider."""
        if not self.server:
            return "Local DNS Lookup"
        for known in PUBLIC_RESOLVERS:
            if self.name == known.name and self.server in (known.primary, known.secondary):
                return f"{known.name.removesuffix(' Public DNS')} DNS Lookup"
        return "Custom DNS Lookup"

    @property
    def is_public(self) -> bool:
        """True for an address on the internet, whatever the resolver is called."""
        if not self.server:
            return False
        try:
            address = ipaddress.ip_address(self.server.strip())
        except ValueError:
            return False
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
            address = address.ipv4_mapped
        return address.is_global or any(address in network for network in _TUNNELS)


class AddressUse(StrEnum):
    PRIMARY = "primary"
    SECONDARY = "secondary"
    BOTH = "both"


@dataclass(frozen=True, slots=True)
class ResolverChoice:
    resolver: Resolver = SYSTEM
    use: AddressUse = AddressUse.PRIMARY

    @property
    def targets(self) -> list[DnsTarget]:
        r = self.resolver
        if r.is_system:
            return [DnsTarget(r.name)]
        servers = {
            AddressUse.PRIMARY: [r.primary],
            AddressUse.SECONDARY: [r.secondary],
            AddressUse.BOTH: [r.primary, r.secondary],
        }[self.use]
        return [DnsTarget(r.name, s) for s in servers]


class DnsMode(StrEnum):
    SINGLE = "single"
    COMPARE = "compare"


@dataclass(frozen=True, slots=True)
class DnsConfig:
    """The resolvers of a profile or an inspection.

    Each choice holds the full resolver, not only its key, so a stored
    inspection stays correct when a custom resolver is changed or deleted.
    """

    mode: DnsMode = DnsMode.SINGLE
    choices: tuple[ResolverChoice, ...] = (ResolverChoice(),)

    @property
    def is_compare(self) -> bool:
        return self.mode is DnsMode.COMPARE

    @property
    def targets(self) -> list[DnsTarget]:
        if self.is_compare:
            return [t for choice in self.choices for t in choice.targets]
        return self.choices[0].targets[:1]

    @property
    def public_targets(self) -> list[DnsTarget]:
        return [t for t in self.targets if t.is_public]

    @classmethod
    def of(cls, choices: Iterable[ResolverChoice]) -> DnsConfig:
        """The mode follows from the number of servers. Nothing chosen is kept as such."""
        chosen = tuple(choices)
        servers = sum(len(c.targets) for c in chosen)
        return cls(DnsMode.SINGLE if servers == 1 else DnsMode.COMPARE, chosen)

    def normalized(self) -> DnsConfig:
        """The same servers in the form that `of` creates."""
        if self.is_compare:
            return DnsConfig.of(self.choices)
        first = self.choices[0]
        use = AddressUse.PRIMARY if first.use is AddressUse.BOTH else first.use
        return DnsConfig.of([replace(first, use=use)])

    def describe(self) -> str:
        text = ", ".join(t.label for t in self.targets)
        return f"Compare: {text}" if self.is_compare else text

    def with_resolvers(self, resolvers: list[Resolver]) -> DnsConfig:
        """Use the current definition of every resolver that still exists."""
        current = {r.key: r for r in resolvers}
        choices = (replace(c, resolver=current.get(c.resolver.key, c.resolver))
                   for c in self.choices)  # fmt: skip
        return replace(self, choices=tuple(choices))

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode.value,
            "choices": [
                {
                    "key": c.resolver.key,
                    "name": c.resolver.name,
                    "primary": c.resolver.primary,
                    "secondary": c.resolver.secondary,
                    "use": c.use.value,
                }
                for c in self.choices
            ],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DnsConfig:
        if "choices" not in data:  # version 1.0 stored one optional server
            if data["mode"] != "custom":
                return cls()
            server = data.get("server", "").strip()
            # Invalid text is kept as typed and refused with an explanation at the start of a run.
            with contextlib.suppress(ValueError):
                server = str(ipaddress.ip_address(server))
            legacy = Resolver(CUSTOM_PREFIX, "Custom DNS", server)
            return cls(choices=(ResolverChoice(legacy),))
        choices = tuple(
            ResolverChoice(
                Resolver(c["key"], c["name"], c["primary"], c["secondary"]), AddressUse(c["use"])
            )
            for c in data["choices"]
        )
        mode = DnsMode(data["mode"])
        if not choices and mode is DnsMode.SINGLE:
            return cls()
        return cls(mode, choices)
