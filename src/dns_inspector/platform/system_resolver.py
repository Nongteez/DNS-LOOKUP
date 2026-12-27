"""Ask the operating system for a name, the way browsers and other programs do.

This answer includes the Hosts file and the DNS cache, which `nslookup` ignores. It is the only
place that uses `socket`, and it runs only when the user asks for one name (ADR-036).
"""

from __future__ import annotations

import socket

_NO_ADDRESS = {
    getattr(socket, name)
    for name in ("EAI_NONAME", "EAI_NODATA")
    if hasattr(socket, name)
} | {11001, 11004}  # fmt: skip  # WSAHOST_NOT_FOUND, WSANO_DATA


def resolve(domain: str) -> list[str]:
    """Addresses without repetition; empty when the name does not exist. Raises OSError."""
    try:
        found = socket.getaddrinfo(domain, None, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        if exc.errno in _NO_ADDRESS:
            return []
        raise
    return list(dict.fromkeys(str(address[0]) for *_, address in found))
