"""Several Cloud WAF providers at once: what matches, what is "Not used" and what is unknown."""

import pytest

from dns_inspector.analysis.provider_statistics import domain_statistics, is_not_used
from dns_inspector.analysis.providers import PRESETS, analyze_references, find_providers
from dns_inspector.analysis.registry import rule_module
from dns_inspector.models.analysis_profile import MANUAL
from dns_inspector.models.analysis_result import (
    AnalysisRow,
    AnalysisSession,
    AnalysisStatus,
    Reference,
)
from dns_inspector.models.lookup_result import DnsStatus, LookupResult

CLOUD = rule_module("radware_cwaf")
PRESET = {p.id: Reference(f"preset:{p.id}", p.title, p.values) for p in PRESETS}
OK = DnsStatus.RESOLVED


def lookup(domain, chain=(), ips=("192.0.2.1",), status=OK):
    names = [domain, *chain] if chain else []
    return LookupResult(0, domain, domain, status, ips=list(ips), cname_chain=names)


def judge(lookups, *references):
    for position, found in enumerate(lookups):
        found.position = position
    first, *more = references
    judged = analyze_references(CLOUD, lookups, references)
    session = AnalysisSession(
        "a", "i", CLOUD.id, first.id, first.name, first.values, "", more=tuple(more)
    )
    rows = [AnalysisRow(a, b) for a, b in zip(lookups, judged, strict=True)]
    return session, rows, domain_statistics(CLOUD, session, rows)


def test_overlapping_matches_count_a_domain_once():
    lookups = [
        lookup("a.example.com", ["x.radwarecloud.net", "d1.cloudfront.net"]),
        lookup("b.example.com", ["d2.cloudfront.net"]),
        lookup("c.example.com", ["edge.example.net"]),
    ]
    session, rows, found = judge(lookups, PRESET["radware"], PRESET["aws"], PRESET["cloudflare"])
    assert found.total == 3 and found.counts == {"matched": 2, "not_matched": 1}
    assert [(p.name, p.domains, p.share) for p in found.providers] == [
        ("Radware", 1, "33.3%"), ("AWS", 2, "66.7%"), ("Cloudflare", 0, "0%"),
        ("Not used", 1, "33.3%"),
    ]  # fmt: skip
    radware, aws = find_providers(CLOUD, session, rows[0].analysis)
    assert [m.value for m in radware.evidence] == ["x.radwarecloud.net"]
    assert [m.rule for m in aws.evidence] == ["*.cloudfront.net"]


def test_repeated_lookups_of_a_domain_count_once():
    lookups = [
        lookup("a.example.com", ["d1.cloudfront.net"]),
        lookup("a.example.com", ["edge.example.net"]),
        lookup("b.example.com", ["edge.example.net"]),
        lookup("b.example.com", status=DnsStatus.TIMEOUT, ips=()),
    ]
    _, _, found = judge(lookups, PRESET["aws"])
    assert found.total == 2 and found.counts == {"matched": 1, "insufficient_data": 1}
    # One DNS server that did not answer leaves it open whether a provider is used.
    assert [(p.name, p.domains) for p in found.providers] == [("AWS", 1), ("Not used", 0)]


@pytest.mark.parametrize(
    ("found", "status", "not_used"),
    [
        (lookup("a", ["edge.example.net"]), AnalysisStatus.NOT_MATCHED, True),
        (lookup("a", ips=(), status=DnsStatus.NXDOMAIN), AnalysisStatus.INSUFFICIENT_DATA, False),
        (lookup("a", ips=(), status=DnsStatus.TIMEOUT), AnalysisStatus.INSUFFICIENT_DATA, False),
        (lookup("a", ips=(), status=DnsStatus.SERVFAIL), AnalysisStatus.INSUFFICIENT_DATA, False),
        # The alias was read, but the name behind it does not exist.
        (
            lookup("a", ["edge.example.net"], ips=(), status=DnsStatus.NXDOMAIN),
            AnalysisStatus.NOT_MATCHED,
            False,
        ),
        # Radware is known by names only, so an answer without one says nothing about it.
        (lookup("a"), AnalysisStatus.INSUFFICIENT_DATA, False),
    ],
)
def test_only_sufficient_data_is_not_used(found, status, not_used):
    session, (row,), statistics = judge([found], PRESET["radware"], PRESET["cloudflare"])
    assert row.analysis.status is status
    assert is_not_used(CLOUD, session, row) is not_used
    assert statistics.providers[-1].domains == int(not_used)


def test_a_match_is_never_hidden_by_missing_data():
    found = lookup("a", ips=["104.16.1.1"])
    session, (row,), _ = judge([found], PRESET["radware"], PRESET["cloudflare"])
    assert row.analysis.status is AnalysisStatus.MATCHED
    assert [p.name for p in find_providers(CLOUD, session, row.analysis)] == ["Cloudflare"]
    assert "Radware Cloud WAF: Insufficient Data" in row.analysis.message


def test_custom_analysis_keeps_its_order():
    custom = rule_module("custom_cidr")
    (found,) = analyze_references(custom, [lookup("a")], [PRESET["radware"], PRESET["cloudflare"]])
    assert found.status is AnalysisStatus.NOT_MATCHED


def test_earlier_manual_rules_have_no_breakdown():
    manual = Reference("m", "Manual rules", {MANUAL: "yes", "cnames": "*.example.org"})
    session, (row,), found = judge([lookup("a", ["edge.example.net"])], manual)
    assert found.providers == () and not is_not_used(CLOUD, session, row)
    assert found.counts == {"not_matched": 1}


def test_profiles_with_the_same_name_stay_apart():
    one = Reference("1", "Partner", {"provider": "", "cnames": "a.example.net"})
    two = Reference("2", "Partner", {"provider": "", "cnames": "b.example.net"})
    lookups = [lookup("a", ["a.example.net"]), lookup("b", ["a.example.net"])]
    _, _, found = judge(lookups, one, two)
    assert [p.domains for p in found.providers] == [2, 0, 0]
