import pytest

from waf_dns_inspector.analysis.registry import rule_module
from waf_dns_inspector.core.subnet_matcher import SubnetMatcher, parse_subnets
from waf_dns_inspector.models.analysis_result import AnalysisStatus
from waf_dns_inspector.models.lookup_result import DnsStatus, LookupResult

RULES = "10.0.14.0/24 Primary\n10.0.18.0/24\n192.0.2.7\n2001:db8:14::/48, v6\n2001:db8::7"


def status(ips, rules=RULES):
    lookup = LookupResult(0, "a", "a.example.com", DnsStatus.RESOLVED, ips=ips)
    return rule_module("internal_waf").analyze([lookup], {"addresses": rules})[0].status


@pytest.mark.parametrize(
    ("ips", "expected"),
    [
        (["10.0.14.43"], AnalysisStatus.MATCHED),
        (["10.0.18.25"], AnalysisStatus.MATCHED),
        (["10.0.15.21"], AnalysisStatus.NOT_MATCHED),
        (["10.0.14.43", "10.0.15.21"], AnalysisStatus.MIXED),
        (["10.0.14.43", "10.0.18.25"], AnalysisStatus.MATCHED),
        (["10.0.140.1"], AnalysisStatus.NOT_MATCHED),  # a string prefix would match
        (["192.0.2.7"], AnalysisStatus.MATCHED),
        (["192.0.2.70"], AnalysisStatus.NOT_MATCHED),
        (["2001:db8:14::1"], AnalysisStatus.MATCHED),
        (["2001:db8::7"], AnalysisStatus.MATCHED),
        (["2001:db8:15::1"], AnalysisStatus.NOT_MATCHED),
        (["10.0.14.1", "2001:db8:15::1"], AnalysisStatus.MIXED),
        (["::ffff:10.0.14.1"], AnalysisStatus.MATCHED),
        ([], AnalysisStatus.NOT_EVALUATED),
    ],
)
def test_classification(ips, expected):
    assert status(ips) is expected


def test_overlap_reports_most_specific_subnet():
    matcher = SubnetMatcher(parse_subnets("10.0.0.0/8 wide\n10.0.14.0/24 narrow").rules)
    hit = matcher.match("10.0.14.1")
    assert (hit.text, hit.label) == ("10.0.14.0/24", "narrow")
    assert matcher.match("10.1.0.1").text == "10.0.0.0/8"


def test_parse_reports_errors_duplicates_and_labels():
    result = parse_subnets(
        "10.0.14.0/24 # Main\n10.0.14.5/24\nnope\n\n# note\n10.0.14.0/24\n192.0.2.4"
    )
    assert [(r.text, r.label) for r in result.rules] == [
        ("10.0.14.0/24", "Main"),
        ("192.0.2.4", ""),
    ]
    assert [e.line for e in result.errors] == [2, 3]
    assert "10.0.14.0/24" in result.errors[0].message
    assert [d.line for d in result.duplicates] == [6]
