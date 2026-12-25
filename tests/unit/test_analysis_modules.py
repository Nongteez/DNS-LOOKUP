"""The analysis engines, with stored results that never came from a lookup."""

import pytest

from waf_dns_inspector.analysis.base_analyzer import RuleAnalyzer
from waf_dns_inspector.analysis.cname_rules import MAX_RULES, CnameMatcher, parse_cname_rules
from waf_dns_inspector.analysis.registry import MODULES, RULE_MODULES, rule_module
from waf_dns_inspector.core.errors import ValidationError
from waf_dns_inspector.models.analysis_result import AnalysisStatus, EvidenceKind
from waf_dns_inspector.models.lookup_result import DnsStatus, LookupResult

MATCHED, NOT_MATCHED, MIXED, NOT_EVALUATED, INSUFFICIENT = AnalysisStatus
CHAIN = {"cnames": "*.example.net > *.example.org"}
BOTH = {"cnames": "*.example.net", "addresses": "192.0.2.0/24"}


def lookup(ips=(), chain=(), status=DnsStatus.RESOLVED):
    names = ["app.example.com", *chain] if chain else []
    return LookupResult(
        3, "app", "app.example.com", status, ips=list(ips), cname_chain=names
    )  # fmt: skip


def judge(module, result, **values):
    (found,) = rule_module(module).analyze([result], values)
    assert found.position == result.position
    return found


def test_every_module_is_fully_declared():
    assert [m.id for m in MODULES] == [
        "internal_waf",
        "radware_cwaf",
        "custom_cidr",
        "dns_comparison",
    ]
    for module in MODULES:
        assert module.name and module.icon and module.description and module.note
        assert not module.requires_network
    for module in RULE_MODULES:
        assert (
            module.default_name
            and module.fields
            and AnalysisStatus.NOT_EVALUATED in module.statuses
        )


def test_no_reference_data_is_shipped():
    """Rules come from the user, so nothing is judged before they are entered."""
    for module in RULE_MODULES:
        found = judge(module.id, lookup(["10.0.14.1"], ["edge.example.net"]))
        assert (found.status, found.matches) == (NOT_EVALUATED, ())
        assert "No reference rules" in found.message


@pytest.mark.parametrize("module", ["internal_waf", "custom_cidr"])
def test_address_modules(module):
    rules = "10.0.14.0/24 Main\n2001:db8::/48\n192.0.2.7 Single"
    found = judge(module, lookup(["10.0.14.1", "2001:db8::5", "198.51.100.1"]), addresses=rules)
    assert found.status is MIXED
    assert [m.text for m in found.matches] == [
        "10.0.14.0/24 (Main)", "2001:db8::/48", "no matching rule",
    ]  # fmt: skip
    assert (found.count_ips(matched=True), found.count_ips(matched=False)) == (2, 1)
    assert judge(module, lookup(["192.0.2.7"]), addresses=rules).status is MATCHED
    empty = judge(module, lookup(status=DnsStatus.TIMEOUT), addresses=rules)
    assert empty.status is NOT_EVALUATED and "Timeout" in empty.message


@pytest.mark.parametrize(
    ("chain", "ips", "values", "expected"),
    [
        (["a.cdn.example.net"], [], {"cnames": "*.cdn.example.net"}, MATCHED),
        (["www.example.org", "a.cdn.example.net"], [], {"cnames": "*.cdn.example.net"}, MATCHED),
        (["cdn.example.net"], [], {"cnames": "*.cdn.example.net"}, NOT_MATCHED),
        (["evil-cdn.example.net.example.org"], [], {"cnames": "*.example.net"}, NOT_MATCHED),
        (["EDGE.example.net"], [], {"cnames": "edge.EXAMPLE.net."}, MATCHED),
        (["a.example.net", "b.example.org"], [], CHAIN, MATCHED),
        (["b.example.org", "a.example.net"], [], CHAIN, NOT_MATCHED),
        ([], ["192.0.2.1"], {"cnames": "*.example.net"}, INSUFFICIENT),
        ([], [], {"addresses": "192.0.2.0/24"}, INSUFFICIENT),
        ([], ["192.0.2.1", "2001:db8::1"], {"addresses": "192.0.2.0/24\n2001:db8::/64"}, MATCHED),
        ([], ["192.0.2.1", "10.0.0.1"], {"addresses": "192.0.2.0/24"}, MIXED),
        (["a.example.net"], ["10.0.0.1"], BOTH, MIXED),
        (["a.example.net"], ["10.0.0.1"], {"cnames": "*.example.net"}, MATCHED),
        ([], ["192.0.2.1"], BOTH, MATCHED),
    ],
)  # fmt: skip
def test_radware_rules(chain, ips, values, expected):
    assert judge("radware_cwaf", lookup(ips, chain), **values).status is expected


def test_radware_keeps_the_evidence():
    found = judge(
        "radware_cwaf",
        lookup([], ["www.example.org", "a.example.net"]),
        cnames="*.example.net Edge",
        addresses="192.0.2.0/24",
        source="Onboarding note",
        updated="2026-01-31",
    )
    assert [(m.value, m.text, m.kind) for m in found.matches] == [
        ("www.example.org", "no matching rule", EvidenceKind.CNAME),
        ("a.example.net", "*.example.net (Edge)", EvidenceKind.CNAME),
    ]
    assert found.count_ips(matched=False) == 0  # names are not addresses
    assert "no address to compare" in found.message


@pytest.mark.parametrize(
    ("values", "words"),
    [
        ({"cnames": "*.net"}, "too general"),
        ({"cnames": "*"}, "too general"),
        ({"cnames": "a.example.net >"}, "missing"),
        ({"cnames": "*a*b*.example.net"}, "wildcards"),
        ({"cnames": "a b.example.net & calc"}, "too general"),
        ({"cnames": " > ".join(["a.example.net"] * 6)}, "at most 5"),
        ({"addresses": "10.0.0.1/8"}, "line 1"),
        ({"addresses": "192.0.2.1\n\nnope"}, "line 3"),
        ({"updated": "31.01.2026"}, "YYYY-MM-DD"),
        ({"source": "x" * 301}, "300"),
    ],
)
def test_invalid_rules_are_refused(values, words):
    with pytest.raises(ValidationError, match=words):
        rule_module("radware_cwaf").analyze([lookup(["192.0.2.1"])], values)


def test_cname_rules_are_read_with_labels_comments_and_duplicates():
    rules, errors, duplicates = parse_cname_rules(
        "# note\n*.example.net  Edge nodes\n*.EXAMPLE.net\na.example.net > b.example.org # Chain"
    )
    assert [(r.text, r.label) for r in rules] == [
        ("*.example.net", "Edge nodes"),
        ("a.example.net > b.example.org", "Chain"),
    ]
    assert not errors and [d.line for d in duplicates] == [3]
    many = "\n".join(f"n{i}.example.net" for i in range(MAX_RULES + 5))
    rules, errors, _ = parse_cname_rules(many)
    assert (len(rules), len(errors)) == (MAX_RULES, 1)


def test_wildcards_stay_fast_for_hostile_names():
    import time

    rules, _, _ = parse_cname_rules("*a*.example.net")
    began = time.perf_counter()
    assert not CnameMatcher(rules).match(["a" * 250 + ".example.org"] * 200)
    assert time.perf_counter() - began < 1


def test_rule_analyzer_cannot_be_used_without_evaluation():
    with pytest.raises(TypeError):
        RuleAnalyzer()
    with pytest.raises(ValidationError):
        rule_module("dns_comparison")
