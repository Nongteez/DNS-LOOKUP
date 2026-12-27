"""Provider mapping, route status, filters and recorded evidence of Direct Access."""

import json
from dataclasses import replace

import pytest

from dns_inspector.analysis.cloud_waf import CloudWafAnalyzer
from dns_inspector.analysis.providers import PRESETS
from dns_inspector.core import direct_filter as f
from dns_inspector.core.direct_filter import ResultQuery, filter_options, provider_counts
from dns_inspector.core.log_sections import COMMAND, STDERR, dns_command, read_log
from dns_inspector.models.direct_access import (
    Exchange,
    Origin,
    RouteStatus,
    Stage,
    Target,
    TechnicalResult,
)
from dns_inspector.models.lookup_result import DnsStatus, LookupResult
from dns_inspector.services.direct_export import DirectFormat, ExportRequest, Scope
from dns_inspector.services.direct_route import OWN_RULE, RouteJudge
from tests.direct_sample import CUSTOM, SECRETS, sample_context, sample_inspection, sample_profile

EDGE = "edge.radwarecloud.net"


@pytest.fixture(scope="module")
def sample(qapp, tmp_path_factory):
    context = sample_context(tmp_path_factory.mktemp("routes"))
    profile = sample_profile(context)
    yield context, profile, *sample_inspection(context, profile)
    context.close()


@pytest.fixture(scope="module")
def judge(sample):
    return RouteJudge(sample[0].analyses.provider_references()[0])


@pytest.fixture(scope="module")
def rows(sample):
    return sample[0].direct.load(sample[2].id).rows


def ask(judge, *names, ips=("203.0.113.10",), provider="Radware", cname="", origins=(),
        status=DnsStatus.RESOLVED):  # fmt: skip
    target = Target(0, "App", "app.example.com", provider=provider, cname=cname,
                    origins=tuple(Origin(o) for o in origins))  # fmt: skip
    chain = ["app.example.com", *names]
    answer = LookupResult(1, "app.example.com", "app.example.com", status, ips=list(ips),
                          cname_chain=chain if names else [])  # fmt: skip
    return judge.judge(target, answer)


def named(rows, name):
    return next(r for r in rows if r.target.name == name)


# -- mapping -----------------------------------------------------------------------------------


def test_the_rules_are_those_of_cloud_waf_analysis(judge):
    """Every built-in provider, and the user's own one with its logo. No second list."""
    keys = {p.provider_id for p in judge.providers}
    assert {p.id for p in PRESETS} <= keys
    own = judge.expected(CUSTOM.upper())
    assert own.name == CUSTOM and own.logo and not own.provider_id


@pytest.mark.parametrize(
    ("name", "provider", "keyword"),
    [
        (EDGE, "Radware", "*.radwarecloud.net"),
        ("d111111abcdef8.cloudfront.net", "AWS", "*.cloudfront.net"),
        ("app.example.com.cdn.cloudflare.net", "Cloudflare", "*.cdn.cloudflare.net"),
        ("app.edge.example.net", CUSTOM, "*.edge.example.net"),
    ],
)
def test_a_match_names_its_evidence(judge, name, provider, keyword):
    found = ask(judge, name, provider=provider)
    assert found.status is RouteStatus.ROUTED
    (detected,) = found.detected
    assert detected.name == provider and keyword in detected.keywords
    assert detected.values == (name,) and detected.references


def test_expected_and_detected_are_apart(judge):
    found = ask(judge, "d111111abcdef8.cloudfront.net")
    assert found.status is RouteStatus.OTHER and "not of Radware" in found.reason
    assert found.expected.name == "Radware" and [p.name for p in found.detected] == ["AWS"]


def test_the_whole_chain_counts(judge):
    found = ask(judge, "first.example.net", EDGE, "lb-1.eu-west-1.elb.amazonaws.com")
    assert found.status is RouteStatus.ROUTED and "also matches AWS" in found.reason
    assert [p.name for p in found.detected] == ["Radware", "AWS"]


def test_the_expected_cname_is_a_rule_of_the_application(judge):
    found = ask(judge, "waf.example.net", provider="New Provider", cname="waf.example.net")
    assert found.status is RouteStatus.ROUTED
    assert found.detected[0].references == (OWN_RULE,)
    missing = ask(judge, EDGE, cname="waf.example.net")
    assert missing.status is RouteStatus.UNVERIFIED and "waf.example.net" in missing.reason


def test_general_hosting_is_no_waf(judge):
    found = ask(judge, "lb-1.eu-west-1.elb.amazonaws.com", provider="AWS")
    assert found.status is RouteStatus.UNVERIFIED and "general hosting" in found.reason


@pytest.mark.parametrize("names", [(), ("unknown.example.net",)])
def test_no_match_never_means_not_routed(judge, names):
    found = ask(judge, *names)
    assert found.status is RouteStatus.UNVERIFIED and not found.detected


def test_only_a_known_origin_is_not_routed(judge):
    found = ask(judge, ips=("192.0.2.10",), origins=("192.0.2.10",))
    assert found.status is RouteStatus.NOT_ROUTED and "192.0.2.10" in found.reason


def test_without_an_answer(judge):
    failed = ask(judge, ips=(), status=DnsStatus.NXDOMAIN)
    assert failed.status is RouteStatus.DNS_FAILED and not failed.detected
    cancelled = ask(judge, ips=(), status=DnsStatus.CANCELLED)
    assert cancelled.status is RouteStatus.NOT_TESTED


def test_a_provider_without_rules_is_unverified(judge):
    found = ask(judge, "unknown.example.net", provider="New Provider")
    assert found.status is RouteStatus.UNVERIFIED
    assert "no mapping rule for New Provider" in found.reason


# -- the stored inspection ---------------------------------------------------------------------


def test_every_route_status_is_stored(rows):
    assert {r.target.name: r.route for r in rows} == {
        "Customer Portal": RouteStatus.ROUTED,
        "Online Shop": RouteStatus.ROUTED,
        "Partner API": RouteStatus.ROUTED,
        "Careers": RouteStatus.OTHER,
        "Single Sign-On": RouteStatus.ROUTED,
        "Document Service": RouteStatus.NOT_ROUTED,
        "Billing": RouteStatus.ROUTED,
        "Reports": RouteStatus.ROUTED,
        "Legacy Intranet": RouteStatus.UNVERIFIED,
        "Status Page": RouteStatus.DNS_FAILED,
        "ระบบจองคิวออนไลน์": RouteStatus.ROUTED,
        "Media Library": RouteStatus.OTHER,
    }


def test_later_rules_never_change_an_inspection(qapp, tmp_path):
    context = sample_context(tmp_path)
    profile = sample_profile(context)
    full, _ = sample_inspection(context, profile)
    before = context.direct.load(full.id)
    billing = named(before.rows, "Billing")
    module = CloudWafAnalyzer.id
    config = next(
        c
        for overview in context.profiles.overview()
        for c in context.analyses.configurations(module, overview.profile.id)
        if c.name == CUSTOM
    )
    context.analyses.delete_configuration(config.id)
    after = context.direct.load(full.id)
    assert after.rows == before.rows
    kept = named(after.rows, "Billing")
    assert kept.detected[0].keywords == ("*.edge.example.net",)
    assert context.logos.load(kept.detected[0].logo) is not None  # still used by the evidence
    assert context.direct.inspection(full.id).mapping == full.mapping
    again = context.direct_planner.plan(profile, [billing.target.index])
    assert CUSTOM not in {r.name for r in again.mapping}  # a new inspection uses today's rules
    context.close()


# -- filters -----------------------------------------------------------------------------------


def names(rows, text="", **chosen):
    query = ResultQuery(text, {k: frozenset(v) for k, v in chosen.items()})
    return [r.target.name for r in rows if query.matches(r)]


def test_filters_can_be_combined(rows):
    assert names(rows, route={"other_provider"}) == ["Careers", "Media Library"]
    assert names(rows, route={"other_provider"}, normal={"4xx"}) == ["Media Library"]
    assert names(rows, route={"other_provider"}, normal={"4xx"}, direct={"2xx"}) == []
    assert names(rows, detected={f.NOBODY}) == [
        "Document Service", "Legacy Intranet", "Status Page",
    ]  # fmt: skip
    assert names(rows, "192.0.2.110") == ["Media Library"]
    assert names(rows, "SHOP.example") == ["Online Shop"]


def test_one_matching_origin_is_enough_and_is_named(rows):
    portal = named(rows, "Customer Portal")
    query = ResultQuery("", {f.DIRECT: frozenset({"timeout"})})
    assert query.matches(portal) and query.origins(portal) == {1}
    http = ResultQuery("", {f.DIRECT: frozenset({f.HTTP})})
    assert http.origins(portal) == {0}
    assert ResultQuery().origins(portal) is None


def test_options_count_what_they_show(rows):
    options = filter_options(rows)
    for category, found in options.items():
        for option in found:
            assert option.count == len(names(rows, **{category: {option.key}})), option
    codes = {o.key for o in options[f.DIRECT]}
    assert {"200", "302", "403", "2xx", "5xx", "timeout", "refused", "tls"} <= codes
    assert "404" not in codes  # only codes that were observed


def test_provider_counts(rows):
    counts = {p.name if p else None: n for p, n in provider_counts(rows)}
    assert counts == {"Radware": 6, "AWS": 2, CUSTOM: 1, "Cloudflare": 1, None: 3}


def test_a_failure_is_never_shown_as_a_status():
    assert f.response_text(Exchange(TechnicalResult.HTTP_RESPONSE, status=302, reason="Found",
                                    attempts=1)) == "302 Found"  # fmt: skip
    for result in TechnicalResult:
        if result is not TechnicalResult.HTTP_RESPONSE:
            assert f.response_text(Exchange(result)) == result.label
            assert f.response_group(Exchange(result)) in f.FAILURES


# -- reports -----------------------------------------------------------------------------------


def exported(sample, tmp_path, kind, **more):
    context, profile, full, _ = sample
    request = ExportRequest(full.id, kind, profile.report, **more)
    return context.direct_exports.export(tmp_path, request)


def test_a_filtered_export_has_only_what_was_shown(sample, tmp_path):
    query = ResultQuery("", {f.DIRECT: frozenset({"timeout"}), f.ROUTE: frozenset({"routed"})})
    path = exported(sample, tmp_path, DirectFormat.JSON, scope=Scope.FILTERED, query=query)
    data = json.loads(path.read_text("utf-8"))
    found = {
        a["target"]["name"]: [o["configured"]["address"] for o in a["origins"]]
        for a in data["applications"]
    }
    assert found == {
        "Customer Portal": ["192.0.2.11"], "Partner API": ["192.0.2.31"],
        "Billing": ["198.51.100.70", "2001:db8::70"],
    }  # fmt: skip
    assert "Timeout" in json.dumps(data["filter"])
    # The assessment is that of the application, also when the origin behind it is left out.
    portal = data["applications"][0]
    assert "confirmed" in json.dumps(portal)
    assert data["applications"][0]["origins_outside_the_filter"] == 2


def test_a_filter_without_matches_makes_no_report(sample, tmp_path):
    from dns_inspector.core.errors import ValidationError

    query = ResultQuery("nothing like this")
    with pytest.raises(ValidationError):
        exported(sample, tmp_path, DirectFormat.XLSX, scope=Scope.FILTERED, query=query)


def test_other_customers_references_stay_private(qapp, tmp_path):
    context = sample_context(tmp_path)
    profile = sample_profile(context)
    other = context.profiles.create("Other Example Customer")
    context.analyses.create_configuration(
        CloudWafAnalyzer.id, other.id, "Private Reference",
        {"provider": "", "logo": "", "cnames": "*.private.example.org"},
    )  # fmt: skip
    full, _ = sample_inspection(context, profile)
    assert "Private Reference" in {r.name for r in full.mapping}
    request = ExportRequest(full.id, DirectFormat.JSON, profile.report)
    text = context.direct_exports.export(tmp_path / "out", request).read_text("utf-8")
    assert CUSTOM in text and "rivate" not in text.replace("Private Use", "")
    context.close()


# -- the recorded output -----------------------------------------------------------------------


def test_the_log_is_read_back_exactly(sample):
    context, _, full, _ = sample
    logs = {(e.stage, e.origin): e.text for e in context.direct.logs(full.id, 0)}
    (dns,) = read_log(logs[Stage.DNS, -1])
    assert dns_command(dns).startswith("nslookup") and "portal.example.com" in dns_command(dns)
    assert dns_command(dns) in logs[Stage.DNS, -1]
    (direct,) = read_log(logs[Stage.DIRECT, 0])
    assert "--resolve portal.example.com:443:192.0.2.10" in direct.get(COMMAND)
    assert direct.request[:2] == ["GET / HTTP/1.1", "Host: portal.example.com"]
    assert direct.timing[-1].startswith("Total: ")
    assert direct.get(STDERR) in direct.output
    assert len({e.app for e in context.direct.logs(full.id, 0)}) == 1


def test_a_log_can_have_attempts_and_be_cut():
    text = (
        "=== Attempt 1 ===\n[Command]\ncurl a\n[Standard error]\n* no\n"
        "=== Attempt 2 ===\n[Command]\ncurl b\n[The log was cut at 1,000 characters]\n"
    )
    first, second = read_log(text)
    assert (first.get(COMMAND), second.get(COMMAND)) == ("curl a", "curl b")
    assert (first.is_cut, second.is_cut) == (False, True)
    assert read_log("") == [] and read_log("free text")[0].sections == {}


def test_a_server_cannot_fake_a_section(sample):
    context, _, full, _ = sample
    text = next(e.text for e in context.direct.logs(full.id, 0) if e.stage is Stage.DIRECT)
    forged = text.replace("* Trying", "[Command]\ncurl --forged\n* Trying", 1)
    assert "forged" not in read_log(forged)[0].get(COMMAND)


def test_logs_of_an_earlier_version_are_redacted_again():
    text = "[Command]\ncurl x\n[Standard output, headers]\nSet-Cookie: id=not-for-reports\n"
    said = str(read_log(text))
    assert not any(s in said for s in (*SECRETS, "not-for-reports"))


def test_the_expected_provider_of_the_profile_is_the_default(sample):
    context, profile, _, _ = sample
    changed = replace(profile, settings=replace(profile.settings, expected_provider="Cloudflare"))
    plan = context.direct_planner.plan(changed)
    found = {t.name: t.provider for t in plan.targets}
    assert found["Customer Portal"] == "Cloudflare" and found["Billing"] == CUSTOM
