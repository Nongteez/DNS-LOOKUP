"""macOS split DNS: find the server that serves a given domain.

The macOS system resolver sends some domains to VPN-specific servers. nslookup
ignores that table and reads /etc/resolv.conf, so it is consulted here first.
"""

from __future__ import annotations

import ipaddress
import re
import subprocess
from dataclasses import dataclass, field


@dataclass(slots=True)
class ScopedResolver:
    domain: str = ""
    servers: list[str] = field(default_factory=list)


def parse_scutil(text: str) -> list[ScopedResolver]:
    # Everything after this heading applies per interface, not per domain.
    text = text.split("DNS configuration (for scoped queries)")[0]
    resolvers: list[ScopedResolver] = []
    for line in text.splitlines():
        if re.match(r"\s*resolver #\d+", line):
            resolvers.append(ScopedResolver())
        elif resolvers and (m := re.match(r"\s*domain\s*:\s*(\S+)", line)):
            resolvers[-1].domain = m[1].rstrip(".").lower()
        elif resolvers and (m := re.match(r"\s*nameserver\[\d+\]\s*:\s*(\S+)", line)):
            try:
                server = str(ipaddress.ip_address(m[1].split("%")[0]))
            except ValueError:
                continue
            resolvers[-1].servers.append(server)
    return [r for r in resolvers if r.domain and r.servers]


def server_for(domain: str, resolvers: list[ScopedResolver]) -> str | None:
    """The first server of the longest matching domain suffix."""
    matches = [r for r in resolvers if domain == r.domain or domain.endswith("." + r.domain)]
    return max(matches, key=lambda r: len(r.domain)).servers[0] if matches else None


def read_scoped_resolvers() -> list[ScopedResolver]:
    try:
        done = subprocess.run(
            ["/usr/sbin/scutil", "--dns"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    return parse_scutil(done.stdout)
