"""The built-in references, and the providers that evidence names."""

import ipaddress
from datetime import date
from pathlib import Path

import pytest

import dns_inspector
from dns_inspector.analysis.providers import PRESETS, analyze_references, find_providers
from dns_inspector.analysis.registry import RULE_MODULES, rule_module
from dns_inspector.core.errors import ValidationError
from dns_inspector.models.analysis_result import AnalysisSession, AnalysisStatus, Reference
from dns_inspector.models.lookup_result import DnsStatus, LookupResult

MATCHED, NOT_MATCHED, MIXED, NOT_EVALUATED, INSUFFICIENT = AnalysisStatus
CUSTOM, RADWARE = rule_module("custom_cidr"), rule_module("radware_cwaf")
PRESET = {p.id: Reference(f"preset:{p.id}", p.title, p.values) for p in PRESETS}
CLOUDFRONT = "d13wrwt4cu6u6r.cloudfront.net"


def lookup(chain=(), ips=(), position=0):
    names = ["app.example.com", *chain] if chain else []
    return LookupResult(
        position, "app", "app.example.com", DnsStatus.RESOLVED, ips=list(ips), cname_chain=names
    )


def judge(result, *references, module=CUSTOM):
    """The result, and the names of the providers it would show."""
    (found,) = analyze_references(module, [result], references)
    first, *more = references
    session = AnalysisSession(
        "a", "i", module.id, first.id, first.name, first.values, "", more=tuple(more)
    )
    return found, find_providers(module, session, found)


def names(providers):
    return [p.name for p in providers]


def test_the_four_presets_are_complete_and_valid():
    assert [(p.id, p.name) for p in PRESETS] == [
        ("radware", "Radware"),
        ("cloudflare", "Cloudflare"),
        ("aws", "AWS"),
        ("azure", "Microsoft Azure"),
    ]
    logos = Path(dns_inspector.__file__).parent / "assets" / "providers"
    for preset in PRESETS:
        checks = CUSTOM.validate(preset.values)
        assert not any(c.duplicates for c in checks.values())
        assert preset.source and preset.services
        assert date.fromisoformat(preset.updated) >= date(2026, 12, 25)
        assert (logos / preset.logo).is_file()
        for address in preset.addresses:
            assert ipaddress.ip_network(address).is_global
    assert (logos / "README.md").is_file()


def test_modules_offer_the_right_presets():
    assert {m.id: m.provider_ids for m in RULE_MODULES} == {
        "internal_waf": (),
        "radware_cwaf": ("radware", "cloudflare", "aws", "azure"),
        "custom_cidr": ("radware", "cloudflare", "aws", "azure"),
    }


@pytest.mark.parametrize(
    ("target", "provider", "service"),
    [
        ("abc.v1.radwarecloud.net", "radware", "Cloud WAF"),
        ("ABC.radwarecloud.net", "radware", "Cloud WAF"),
        (CLOUDFRONT, "aws", "CloudFront"),
        ("lb-1.us-west-2.elb.amazonaws.com", "aws", "Elastic Load Balancing"),
        ("lb-1.elb.eu-west-1.amazonaws.com", "aws", "Elastic Load Balancing"),
        ("a.lb-1.elb.eu-west-1.amazonaws.com", "aws", "Elastic Load Balancing"),
        ("shop.z01.azurefd.net", "azure", "Front Door"),
        ("shop-1a2b.westeurope-01.azurewebsites.net", "azure", "App Service"),
        ("vm.westus.cloudapp.azure.com", "azure", "Public IP DNS"),
        ("www.example.com.cdn.cloudflare.net", "cloudflare", "CDN / WAF"),
    ],
)
def test_documented_names_match_only_their_provider(target, provider, service):
    for provider_id, reference in PRESET.items():
        found, providers = judge(lookup([target]), reference)
        if provider_id == provider:
            assert found.status is MATCHED and len(providers) == 1
            assert (providers[0].provider_id, providers[0].services) == (provider, [service])
            assert providers[0].evidence[0].value == target
        else:
            assert (found.status, providers) == (NOT_MATCHED, [])


@pytest.mark.parametrize(
    "target",
    [
        "radwarecloud.net",
        "evilradwarecloud.net",
        "a.radwarecloud.net.example.org",
        "xcloudfront.net",
        "cloudfront.net.example.org",
        "notelb.amazonaws.com",
        "s3.eu-west-1.amazonaws.com",
        "azurefd.net.example.org",
        "www.cloudflare.net",
    ],
)
def test_similar_names_do_not_match(target):
    found, providers = judge(lookup([target]), *PRESET.values())
    assert (found.status, providers) == (NOT_MATCHED, [])


def test_cloudfront_is_not_radware_unless_the_user_says_so():
    assert judge(lookup([CLOUDFRONT]), PRESET["radware"], module=RADWARE)[1] == []
    own = Reference("own", "Our Radware sites", {"provider": "radware", "cnames": CLOUDFRONT})
    found, providers = judge(lookup([CLOUDFRONT]), own, module=RADWARE)
    assert found.status is MATCHED and names(providers) == ["Radware"]
    assert providers[0].references == ("Our Radware sites",)
    assert providers[0].services == []  # nothing documented supports a service
    assert judge(lookup(["dother.cloudfront.net"]), own, module=RADWARE)[1] == []


def test_every_name_and_address_is_looked_at():
    chain = ["www.example.org", "edge.example.org", "abc.v1.radwarecloud.net"]
    assert names(judge(lookup(chain), PRESET["radware"])[1]) == ["Radware"]
    ips = ["192.0.2.1", "104.16.1.1", "2001:db8::1", "2606:4700::1111"]
    found, providers = judge(lookup(ips=ips), PRESET["cloudflare"])
    assert found.status is MIXED
    assert [m.value for m in providers[0].evidence] == ["104.16.1.1", "2606:4700::1111"]
    assert providers[0].services == []  # an address does not name a service
    assert (found.count_ips(matched=True), found.count_ips(matched=False)) == (2, 2)


def test_several_references_keep_their_evidence_apart():
    result = lookup(["abc.v1.radwarecloud.net", CLOUDFRONT], ["104.16.1.1", "192.0.2.1"])
    found, providers = judge(result, *PRESET.values())
    assert names(providers) == ["Radware", "Cloudflare", "AWS"]
    assert [[m.value for m in p.evidence] for p in providers] == [
        ["abc.v1.radwarecloud.net"],
        ["104.16.1.1"],
        [CLOUDFRONT],
    ]
    assert found.status is MATCHED  # one reference matches in full
    assert (found.count_ips(matched=True), found.count_ips(matched=False)) == (1, 1)
    assert "Microsoft Azure: Not Matched" in found.message
    # The same reference alone says exactly what it always said.
    assert judge(result, PRESET["aws"])[0] == CUSTOM.analyze([result], PRESET["aws"].values)[0]


def test_the_most_telling_status_wins():
    mixed = lookup(ips=["104.16.1.1", "192.0.2.1"])
    assert judge(mixed, PRESET["aws"], PRESET["cloudflare"])[0].status is MIXED
    assert judge(lookup(ips=["192.0.2.1"]), *PRESET.values())[0].status is NOT_MATCHED
    assert judge(lookup(), PRESET["aws"], PRESET["azure"])[0].status is INSUFFICIENT
    empty = Reference("e", "Empty", {})
    assert judge(mixed, empty, empty)[0].status is NOT_EVALUATED
    assert judge(mixed, empty)[1] == []


def test_a_provider_is_shown_once():
    own = Reference("own", "Our hosts", {"provider": "aws", "cnames": CLOUDFRONT, "logo": "x"})
    ((provider),) = judge(lookup([CLOUDFRONT]), PRESET["aws"], own)[1]
    assert provider.references == ("AWS", "Our hosts") and provider.logo == "x"
    two = [Reference(i, f"Partner {i}", {"cnames": "*.example.net"}) for i in ("1", "2")]
    assert names(judge(lookup(["a.example.net"]), *two)[1]) == ["Partner 1", "Partner 2"]


def test_other_modules_name_no_provider():
    waf = rule_module("internal_waf")
    internal = Reference("i", "Subnets", {"addresses": "192.0.2.0/24"})
    found, providers = judge(lookup(ips=["192.0.2.1"]), internal, module=waf)
    assert (found.status, providers) == (MATCHED, [])


def test_address_lists_of_custom_analysis_keep_their_meaning():
    """Before names were possible, a missing address was Not Evaluated."""
    alone = Reference("a", "List", {"addresses": "192.0.2.0/24"})
    assert judge(lookup(["a.example.net"]), alone)[0].status is NOT_EVALUATED
    both = Reference("b", "Both", {"addresses": "192.0.2.0/24", "cnames": "*.example.org"})
    assert judge(lookup(), both)[0].status is INSUFFICIENT


def test_an_invalid_additional_reference_is_named():
    bad = Reference("b", "Partner", {"addresses": "nope"})
    with pytest.raises(ValidationError, match="Partner: Reference addresses, line 1"):
        judge(lookup(), PRESET["aws"], bad)
