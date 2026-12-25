"""Manual smoke test with the real nslookup and public example names.

Not part of the automated tests, because it sends a few DNS queries.
Usage: python scripts/smoke_real_nslookup.py
"""

import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from waf_dns_inspector.core.dns_resolver import NslookupResolver

CASES = [
    ("example.com", None),
    ("www.microsoft.com", None),  # has a CNAME chain
    ("no-such-host.invalid", None),
    ("_dmarc.example.com", None),  # exists without addresses
    ("example.com", "127.0.0.9"),  # nothing listens here
]

for domain, server in CASES:
    found = NslookupResolver().lookup(domain, server, 5, threading.Event())
    parsed = found.parsed
    print(f"{domain} @ {server or 'system'}: {parsed.status.label}, {found.duration_ms} ms")
    print(f"   server={parsed.server_ip} addresses={parsed.addresses}")
    print(f"   chain={parsed.cname_chain} note={found.message!r}")
