"""Filter options come from stored rows; options are alternatives, categories combine."""

import pytest

from dns_inspector.analysis.providers import PRESETS, analyze_references, find_providers
from dns_inspector.analysis.registry import rule_module
from dns_inspector.analysis.result_filter import (
    DNS_STATUS,
    MATCH_TYPE,
    NO_PROVIDER,
    PROVIDER,
    RECORDS,
    REFERENCE,
    RESOLVER,
    STATUS,
    ResultFilter,
)
from dns_inspector.models.analysis_profile import MANUAL
from dns_inspector.models.analysis_result import (
    AnalysisRow,
    AnalysisSession,
    AnalysisStatus,
    Reference,
)
from dns_inspector.models.lookup_result import DnsStatus, LookupResult

CUSTOM = rule_module("custom_cidr")
PRESET = {p.id: Reference(f"preset:{p.id}", p.title, p.values) for p in PRESETS}
AWS, CLOUDFLARE = ("aws", "AWS"), ("cloudflare", "Cloudflare")
OK, MATCHED = DnsStatus.RESOLVED, AnalysisStatus.MATCHED


def lookup(position, chain=(), ips=(), status=OK, server=""):
    names = ["app.example.com", *chain] if chain else []
    resolver = {"resolver": "Cloudflare", "requested_server": server} if server else {}
    return LookupResult(
        position, "app", "app.example.com", status, ips=list(ips), cname_chain=names, **resolver
    )


LOOKUPS = [
    lookup(0, ["d1.cloudfront.net"], ["192.0.2.1"]),
    lookup(1, ["d1.cloudfront.net", "x.cdn.cloudflare.net"], ["104.16.1.1"]),
    lookup(2, (), ["2606:4700::1", "192.0.2.9"], server="1.1.1.1"),
    lookup(3, ["edge.example.net"], ["192.0.2.7"]),
    lookup(4, status=DnsStatus.NXDOMAIN),
    lookup(5, status=DnsStatus.TIMEOUT, server="1.1.1.1"),
]


def build(*references, module=CUSTOM, lookups=LOOKUPS):
    judged = analyze_references(module, lookups, references)
    first, *more = references
    session = AnalysisSession(
        "a", "i", module.id, first.id, first.name, first.values, "", more=tuple(more)
    )
    rows = [AnalysisRow(a, b) for a, b in zip(lookups, judged, strict=True)]
    found = ResultFilter(
        module, session, rows, lambda row: find_providers(module, session, row.analysis)
    )
    return found, lambda **chosen: [
        r.lookup.position for r in rows if found.accepts(r, {k: set(v) for k, v in chosen.items()})
    ]


def options(found):
    return {c.key: [o.label for o in c.options] for c in found.categories}


@pytest.fixture
def several():
    manual = Reference("m", "Manual rules", {MANUAL: "yes", "cnames": "edge.example.net"})
    return build(manual, PRESET["aws"], PRESET["cloudflare"])


def test_options_come_from_the_rows(several):
    assert options(several[0]) == {
        STATUS: ["Matched", "Not Matched", "Mixed", "Not Evaluated", "Insufficient Data"],
        PROVIDER: ["Cloudflare", "AWS", "No Provider"],
        DNS_STATUS: ["Resolved", "NXDOMAIN", "Timeout"],
        MATCH_TYPE: ["CNAME", "IPv4", "IPv6", "CIDR"],
        RECORDS: [
            "Has CNAME", "Has IPv4", "Has IPv6", "Multiple IP Addresses",
            "No resolved IP addresses",
        ],
        RESOLVER: ["System default", "Cloudflare (1.1.1.1)"],
        REFERENCE: ["Manual rules", "AWS", "Cloudflare"],
    }  # fmt: skip


def test_a_row_with_several_providers_is_found_by_each(several):
    _, rows = several
    assert rows(provider=[AWS]) == [0, 1]
    assert rows(provider=[CLOUDFLARE]) == [1, 2]
    assert rows(provider=[AWS, CLOUDFLARE]) == [0, 1, 2]
    assert rows(provider=[NO_PROVIDER]) == [3, 4, 5]  # 3 matched the manual rules
    assert rows(provider=[NO_PROVIDER], status=[MATCHED]) == [3]
    assert rows(provider=[NO_PROVIDER, AWS], status=[MATCHED]) == [0, 1, 3]


def test_every_category(several):
    found, rows = several
    assert rows() == [0, 1, 2, 3, 4, 5]
    assert rows(dns=[DnsStatus.NXDOMAIN, DnsStatus.TIMEOUT]) == [4, 5]
    assert rows(match=["CNAME"]) == [0, 1, 3]
    assert rows(match=["IPv6"]) == [2] and rows(match=["IPv4"]) == [1]
    assert rows(match=["CIDR"]) == [1, 2]
    assert rows(records=["Has CNAME"]) == [0, 1, 3]
    assert rows(records=["Has IPv6"]) == rows(records=["Multiple IP Addresses"]) == [2]
    assert rows(records=["No resolved IP addresses"]) == [4, 5]
    resolver = next(c for c in found.categories if c.key == RESOLVER)
    assert rows(resolver=[resolver.options[1].key]) == [2, 5]
    assert rows(resolver=[resolver.options[1].key], dns=[OK]) == [2]
    assert rows(reference=[""]) == [3] and rows(reference=["preset:aws"]) == [0, 1]
    assert rows(reference=["", "preset:aws"], records=["Has IPv4"]) == [0, 1, 3]


def test_chain_rules_are_a_type_of_their_own():
    rule = {"cnames": "*.cloudfront.net > *.cloudflare.net\nedge.example.net", "provider": ""}
    found, rows = build(Reference("r", "Own", rule))
    assert options(found)[MATCH_TYPE] == ["CNAME", "CNAME Chain"]
    assert rows(match=["CNAME Chain"]) == [1] and rows(match=["CNAME"]) == [3]
    assert options(found)[PROVIDER] == ["Own", "No Provider"]


def test_categories_that_cannot_hide_anything_are_left_out():
    manual = Reference("", "Manual rules", {MANUAL: "yes", "cnames": "*.cloudfront.net"})
    found, rows = build(manual, lookups=LOOKUPS[:1])
    assert list(options(found)) == [STATUS, PROVIDER]
    assert options(found)[PROVIDER] == ["No Provider"] and rows(provider=[NO_PROVIDER]) == [0]


def test_internal_waf_has_no_provider_filter():
    waf = rule_module("internal_waf")
    found, rows = build(Reference("i", "Subnets", {"addresses": "192.0.2.0/24"}), module=waf)
    assert PROVIDER not in options(found) and REFERENCE not in options(found)
    assert options(found)[MATCH_TYPE] == ["IPv4", "CIDR"] and rows(match=["CIDR"]) == [0, 2, 3]
    assert "Insufficient Data" not in options(found)[STATUS]
