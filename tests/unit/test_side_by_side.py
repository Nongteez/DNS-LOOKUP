"""Classes, precedence and normalisation of the DNS Comparison tab."""

import pytest

from dns_inspector.analysis.side_by_side import (
    ComparisonStatus,
    Record,
    absent_text,
    compare_side_by_side,
    describe_resolvers,
)
from dns_inspector.models.lookup_result import (
    IPV6_NOT_CHECKED,
    IPV6_UNKNOWN,
    PARTIAL_ANSWER,
    DnsStatus,
    LookupResult,
    number_occurrences,
)
from dns_inspector.models.resolver import (
    PUBLIC_RESOLVERS,
    SYSTEM,
    AddressUse,
    DnsConfig,
    DnsTarget,
    Resolver,
    ResolverChoice,
)

S = ComparisonStatus
NX, NONE = DnsStatus.NXDOMAIN, DnsStatus.NO_RECORDS
TARGETS = [DnsTarget("System default"), DnsTarget("A", "192.0.2.1"), DnsTarget("A", "192.0.2.2")]


def ok(*ips, names=(), message="", ms=10):
    chain = ["a.example.com", *names] if names else []
    return {"dns_status": DnsStatus.RESOLVED, "ips": list(ips), "cname_chain": chain,
            "message": message, "duration_ms": ms}  # fmt: skip


def bad(status, message=""):
    return {"dns_status": status, "message": message}


def compare(*answers):
    """The row for one domain; None stands for a result that does not exist."""
    targets = TARGETS[: len(answers)]
    results = [
        LookupResult(i, "a", "a.example.com", resolver=t.name, requested_server=t.server, **a)
        for i, (t, a) in enumerate(zip(targets, answers, strict=True))
        if a is not None
    ]
    (row,) = compare_side_by_side(results, targets)
    return row


@pytest.mark.parametrize(
    ("answers", "status", "differences"),
    [
        # Sets, equivalent spellings and names
        ((ok("192.0.2.1", "192.0.2.2"), ok("192.0.2.2", "192.0.2.1")), S.IDENTICAL, ()),
        ((ok("192.0.2.1"), ok("192.0.2.2")), S.DIFFERENT, (Record.IPV4,)),
        ((ok("192.0.2.1"), ok("192.0.2.1", "192.0.2.2")), S.DIFFERENT, (Record.IPV4,)),
        ((ok("2001:db8::1"), ok("2001:0DB8:0:0:0:0:0:1")), S.IDENTICAL, ()),
        ((ok("2001:db8::1"), ok("2001:db8::2")), S.DIFFERENT, (Record.IPV6,)),
        ((ok("192.0.2.1"), ok("2001:db8::1")), S.DIFFERENT, (Record.IPV4, Record.IPV6)),
        ((ok("192.0.2.1", names=["Edge.example."]), ok("192.0.2.1", names=["edge.EXAMPLE"])),
         S.IDENTICAL, ()),
        ((ok("192.0.2.1", names=["x.example.net"]), ok("192.0.2.1", names=["y.example.net"])),
         S.DIFFERENT, (Record.CNAME,)),
        ((ok("192.0.2.1", names=["x.example", "y.example"]),
          ok("192.0.2.1", names=["y.example", "x.example"])), S.DIFFERENT, (Record.CNAME,)),
        ((ok("192.0.2.1", ms=1), ok("192.0.2.1", ms=4000)), S.IDENTICAL, ()),
        # Outcomes
        ((ok("192.0.2.1"), bad(NX)), S.DIFFERENT, (Record.STATUS, Record.IPV4)),
        ((bad(NX), bad(NX)), S.UNRESOLVED, ()),
        ((bad(NONE), bad(NONE)), S.UNRESOLVED, ()),
        ((bad(NX), bad(NONE)), S.DIFFERENT, (Record.STATUS,)),
        # Failures are never equal and never an answer
        *(((bad(f), bad(f)), S.ERROR, ()) for f in (
            DnsStatus.TIMEOUT, DnsStatus.SERVFAIL, DnsStatus.REFUSED, DnsStatus.NETWORK_ERROR,
            DnsStatus.TOOL_MISSING, DnsStatus.UNRECOGNISED)),
        ((ok("192.0.2.1"), bad(DnsStatus.TIMEOUT)), S.ERROR, ()),
        ((bad(NX), bad(DnsStatus.SERVFAIL)), S.ERROR, ()),
        # Missing information
        ((ok("192.0.2.1"), None), S.INSUFFICIENT_DATA, ()),
        ((ok("192.0.2.1"), bad(DnsStatus.CANCELLED)), S.INSUFFICIENT_DATA, ()),
        ((ok("192.0.2.1"), bad(DnsStatus.PENDING)), S.INSUFFICIENT_DATA, ()),
        ((ok("192.0.2.1"), ok("192.0.2.1", message=f"x {IPV6_UNKNOWN}")), S.INSUFFICIENT_DATA, ()),
        ((ok("192.0.2.1", "2001:db8::1"), ok("192.0.2.1", message=IPV6_NOT_CHECKED)),
         S.INSUFFICIENT_DATA, ()),
        ((ok("192.0.2.1", "192.0.2.2"), ok("192.0.2.1", message=f"so {PARTIAL_ANSWER}")),
         S.INSUFFICIENT_DATA, ()),
        ((ok("192.0.2.1"), bad(NONE, IPV6_NOT_CHECKED)), S.DIFFERENT, (Record.IPV4,)),
        ((bad(NONE), bad(NONE, IPV6_NOT_CHECKED)), S.INSUFFICIENT_DATA, ()),
        ((ok("192.0.2.1", names=["x.example"]), ok("192.0.2.1")), S.INSUFFICIENT_DATA, ()),
        # Precedence: Different, Error, Insufficient Data, then Identical or Unresolved
        ((ok("192.0.2.1"), ok("192.0.2.2"), bad(DnsStatus.TIMEOUT)), S.DIFFERENT, (Record.IPV4,)),
        ((ok("192.0.2.1"), bad(NX), None), S.DIFFERENT, (Record.STATUS, Record.IPV4)),
        ((ok("192.0.2.1"), bad(DnsStatus.TIMEOUT), None), S.ERROR, ()),
        ((ok("192.0.2.1"), ok("192.0.2.1"), None), S.INSUFFICIENT_DATA, ()),
        ((ok("192.0.2.1"),) * 3, S.IDENTICAL, ()),
        ((bad(NX),) * 3, S.UNRESOLVED, ()),
    ],
)  # fmt: skip
def test_classification(answers, status, differences):
    row = compare(*answers)
    assert (row.status, row.differences) == (status, differences)
    assert compare(*answers).reason == row.reason != ""


def test_reasons_name_the_resolver():
    row = compare(ok("192.0.2.1"), ok("192.0.2.2"), bad(DnsStatus.TIMEOUT))
    assert row.reason == "Different: IPv4 (A); Timeout from A (192.0.2.2)"
    assert compare(bad(NX), bad(NX)).reason == "All resolvers answered NXDOMAIN"
    assert "Only some resolvers reported a CNAME" in compare(
        ok("192.0.2.1", names=["x.example"]), ok("192.0.2.1")).reason  # fmt: skip


def test_the_resolver_that_differs_is_found():
    same, other = ok("192.0.2.1"), ok("192.0.2.9")
    assert compare(same, other, same).outliers(Record) == {1}
    assert compare(same, other).outliers(Record) == {0, 1}  # no majority
    failed = compare(same, other, bad(DnsStatus.TIMEOUT))
    assert failed.outliers(Record) == {0, 1}
    assert compare(same, same, same).outliers(Record) == frozenset()


def test_an_empty_answer_is_not_a_missing_one():
    row = compare(ok("192.0.2.1"), ok("192.0.2.1", message=IPV6_UNKNOWN), bad(DnsStatus.TIMEOUT))
    assert [absent_text(r, Record.IPV6) for r in (*row.results, None)] == [
        "No record", "Not checked", "Timeout", "Not collected",
    ]  # fmt: skip
    assert absent_text(row.results[0], Record.CNAME) == "Not reported"


def test_two_addresses_of_one_provider_stay_apart():
    row = compare(ok("192.0.2.1"), ok("192.0.2.1"), ok("192.0.2.5"))
    assert [r.requested_server for r in row.results] == ["", "192.0.2.1", "192.0.2.2"]
    assert row.status is S.DIFFERENT


def test_occurrences_reconcile():
    results = [
        LookupResult(i, "a", "a.example.com", resolver=t.name, requested_server=t.server, **ok(ip))
        for i, (t, ip) in enumerate(
            [(TARGETS[0], "192.0.2.1"), (TARGETS[1], "192.0.2.1"),
             (TARGETS[0], "192.0.2.1"), (TARGETS[1], "192.0.2.2")])
    ]  # fmt: skip
    number_occurrences(results)
    rows = compare_side_by_side(results, TARGETS[:2])
    assert [(r.label, r.status) for r in rows] == [
        ("a.example.com", S.IDENTICAL), ("a.example.com (2)", S.DIFFERENT),
    ]  # fmt: skip


def test_resolvers_are_described_without_guessing():
    office = Resolver("custom:1", "Office", "192.0.2.53")
    outside = Resolver("custom:2", "Outside", "8.8.4.4")
    dns = DnsConfig.of(
        [ResolverChoice(SYSTEM), ResolverChoice(PUBLIC_RESOLVERS[1], AddressUse.BOTH),
         ResolverChoice(office), ResolverChoice(outside)]
    )  # fmt: skip
    results = [LookupResult(0, "a", "a", server_ip="10.0.0.53", server_name="ns.example.com")]
    found = describe_resolvers(dns, results)
    assert [i.kind for i in found] == [
        "System resolver", "Public DNS", "Public DNS", "Custom DNS", "Custom DNS, public address",
    ]  # fmt: skip
    assert found[0].configured == "Set by the operating system"
    assert found[0].reported == ("10.0.0.53  ns.example.com",)
    assert found[1].configured == "8.8.8.8" and found[1].reported_text == "Not reported"
