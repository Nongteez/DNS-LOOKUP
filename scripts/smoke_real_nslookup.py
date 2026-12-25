"""Manual smoke test with the real nslookup and public example names.

Not part of the automated tests, because it sends DNS queries.
Usage: python scripts/smoke_real_nslookup.py [--public]

`--public` also runs a comparison of the system server and all built-in public
servers through the inspection engine, in a temporary storage folder.
"""

import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtCore import QCoreApplication

from waf_dns_inspector.app import AppContext
from waf_dns_inspector.core.dns_resolver import NslookupResolver
from waf_dns_inspector.core.errors import ConfirmationRequired
from waf_dns_inspector.models.profile import ExecutionSettings
from waf_dns_inspector.models.resolver import (
    PUBLIC_RESOLVERS,
    AddressUse,
    DnsConfig,
    DnsMode,
    ResolverChoice,
)
from waf_dns_inspector.services.resolver_comparison import compare_resolvers
from waf_dns_inspector.services.storage_service import StorageService

CASES = [
    ("example.com", None),
    ("www.microsoft.com", None),  # has a CNAME chain
    ("no-such-host.invalid", None),
    ("_dmarc.example.com", None),  # exists without addresses
    ("example.com", "127.0.0.9"),  # nothing listens here
]
COMPARED = "example.com\nwww.iana.org\nno-such-host.invalid"


def single_lookups() -> None:
    for domain, server in CASES:
        found = NslookupResolver().lookup(domain, server, 5, threading.Event())
        parsed = found.parsed
        print(f"{domain} @ {server or 'system'}: {parsed.status.label}, {found.duration_ms} ms")
        print(f"   server={parsed.server_ip} addresses={parsed.addresses}")
        print(f"   chain={parsed.cname_chain} note={found.message!r}")


def comparison() -> None:
    app = QCoreApplication([])
    choices = [ResolverChoice()]
    choices += [ResolverChoice(resolver, AddressUse.BOTH) for resolver in PUBLIC_RESOLVERS]
    with tempfile.TemporaryDirectory() as folder:
        context = AppContext(StorageService(Path(folder) / "s", remember_location=False))
        profile = context.profiles.create("Smoke test")
        profile.domain_text, profile.subnet_text = COMPARED, "10.0.14.0/24"
        profile.dns = DnsConfig(DnsMode.COMPARE, tuple(choices))
        profile.settings = ExecutionSettings(query_delay_ms=500, workers=4)
        context.profiles.save(profile)
        try:
            context.inspections.start(profile)
            raise SystemExit("ERROR: started without confirmation")
        except ConfirmationRequired:
            print("\nConfirmation is required before public servers are asked: yes")
        context.inspections.finished.connect(app.quit)
        session = context.inspections.start(profile, public_confirmed=True)
        app.exec()
        stored = context.history.get(session.id)
        results = context.history.results(session.id)
        print(f"{stored.status.value}, {len(results)} lookups")
        for r in results:
            print(f"   {r.domain} @ {r.resolver} {r.requested_server}: {r.dns_status.label}, "
                  f"reported {r.server_ip}, {len(r.ips)} addresses, {r.duration_ms} ms, "
                  f"{r.retry_count} retries")  # fmt: skip
        for row in compare_resolvers(results, stored.dns.targets):
            print(f"   {row.domain}: {row.text}")
        context.close()


single_lookups()
if "--public" in sys.argv:
    comparison()
