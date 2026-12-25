import pytest

from dns_inspector.analysis.dns_comparison import Difference, compare_resolvers
from dns_inspector.core.errors import ValidationError
from dns_inspector.core.validators import validate_dns_config
from dns_inspector.models.lookup_result import DnsStatus, LookupResult
from dns_inspector.models.resolver import (
    PUBLIC_RESOLVERS,
    SYSTEM,
    AddressUse,
    DnsConfig,
    DnsMode,
    DnsTarget,
    Resolver,
    ResolverChoice,
)
from dns_inspector.services.resolver_service import ResolverService
from dns_inspector.services.settings_service import SettingsService
from dns_inspector.storage.repositories import PresetRepository

CLOUDFLARE = PUBLIC_RESOLVERS[0]
LAB = Resolver("custom:1", "Lab", "192.0.2.53")


def compare(*choices):
    return DnsConfig(DnsMode.COMPARE, tuple(choices))


def single(resolver, use=AddressUse.PRIMARY):
    return DnsConfig(choices=(ResolverChoice(resolver, use),))


def test_system_resolver_is_the_default():
    config = DnsConfig()
    assert config.targets == [DnsTarget("System default", "")]
    assert config.public_targets == []


def test_provider_addresses():
    assert {r.name: (r.primary, r.secondary) for r in PUBLIC_RESOLVERS} == {
        "Cloudflare": ("1.1.1.1", "1.0.0.1"),
        "Google Public DNS": ("8.8.8.8", "8.8.4.4"),
        "Quad9": ("9.9.9.9", "149.112.112.112"),
        "OpenDNS": ("208.67.222.222", "208.67.220.220"),
    }


def test_primary_secondary_and_both():
    assert single(CLOUDFLARE).targets[0].server == "1.1.1.1"
    assert single(CLOUDFLARE, AddressUse.SECONDARY).targets[0].server == "1.0.0.1"
    both = compare(ResolverChoice(CLOUDFLARE, AddressUse.BOTH))
    assert [t.server for t in both.targets] == ["1.1.1.1", "1.0.0.1"]


@pytest.mark.parametrize(
    ("server", "public"),
    [
        ("1.1.1.1", True),
        ("2606:4700:4700::1111", True),
        ("::ffff:8.8.8.8", True),
        ("10.0.0.53", False),
        ("192.168.1.1", False),
        ("fd00::53", False),
        ("127.0.0.1", False),
        ("", False),
        ("nonsense", False),
    ],
)
def test_public_servers_are_recognised_by_address(server, public):
    assert DnsTarget("Any name", server).is_public is public


@pytest.mark.parametrize("config", [
    DnsConfig(),
    single(CLOUDFLARE, AddressUse.SECONDARY),
    compare(ResolverChoice(), ResolverChoice(LAB), ResolverChoice(CLOUDFLARE, AddressUse.BOTH)),
])  # fmt: skip
def test_config_round_trip(config):
    assert DnsConfig.from_dict(config.to_dict()) == config


def test_version_1_config_is_read():
    assert DnsConfig.from_dict({"mode": "system", "server": ""}) == DnsConfig()
    old = DnsConfig.from_dict({"mode": "custom", "server": " 2001:DB8::53 "})
    assert old.targets == [DnsTarget("Custom DNS", "2001:db8::53")]
    broken = DnsConfig.from_dict({"mode": "custom", "server": "nonsense"})
    assert broken.targets[0].server == "nonsense"  # kept as typed


@pytest.mark.parametrize(
    ("config", "message"),
    [
        (single(LAB, AddressUse.SECONDARY), "Lab: Enter a valid"),
        (single(Resolver("custom", "Custom DNS", "")), "Enter a valid"),
        (single(Resolver("custom", "X", "192.0.2.1 & calc")), "Enter a valid"),
        (compare(ResolverChoice()), "at least two"),
        (compare(), "at least one"),
        (compare(ResolverChoice(LAB), ResolverChoice(Resolver("custom:2", "B", "192.0.2.53"))),
         "same server"),
        (compare(*(ResolverChoice(Resolver(f"custom:{i}", f"R{i}", f"192.0.2.{i}"))
                   for i in range(1, 12))), "at most"),
    ],
)  # fmt: skip
def test_unusable_configurations_are_refused(config, message):
    """Most of all, a missing address must never become a query to the system server."""
    with pytest.raises(ValidationError, match=message):
        validate_dns_config(config)


def test_presets(db, tmp_path):
    service = ResolverService(PresetRepository(db), SettingsService(tmp_path / "settings.json"))
    lab = service.save(" Lab ", "192.0.2.53", " 2001:DB8::53 ")
    assert (lab.name, lab.secondary) == ("Lab", "2001:db8::53")
    assert service.available()[0] is SYSTEM and service.available()[-1] == lab
    changed = service.save("Lab 2", "192.0.2.54", key=lab.key)
    assert service.custom() == [changed]
    used = compare(ResolverChoice(), ResolverChoice(lab))
    assert used.with_resolvers(service.available()).targets[1].server == "192.0.2.54"
    for values, message in (
        (("", "192.0.2.1"), "Enter a name"),
        (("LAB 2", "192.0.2.1"), "already exists"),
        (("cloudflare", "192.0.2.1"), "built-in"),
        (("New", "x"), "Primary server"),
        (("New", "192.0.2.1", "x"), "Secondary server"),
        (("New", "192.0.2.1", "192.0.2.1"), "same as the primary"),
    ):
        with pytest.raises(ValidationError, match=message):
            service.save(*values)
    service.delete(lab.key)
    assert service.custom() == []
    # The profile keeps the definition it was saved with.
    assert used.with_resolvers(service.available()) == used


# -- comparison ---------------------------------------------------------------

A, B = DnsTarget("System default"), DnsTarget("Cloudflare", "1.1.1.1")


def result(target, dns=DnsStatus.RESOLVED, ips=("10.0.14.1",), cname=()):
    return LookupResult(
        0, "a.example.com", "a.example.com", dns, ips=list(ips), cname_chain=list(cname),
        resolver=target.name, requested_server=target.server,
    )  # fmt: skip


@pytest.mark.parametrize(
    ("other", "expected"),
    [
        ({}, set()),
        ({"ips": ("10.0.14.2",)}, {Difference.IPS}),
        (
            {"ips": ("1.2.3.4",)},
            {Difference.IPS, Difference.SCOPE},
        ),
        (
            {"dns": DnsStatus.NXDOMAIN, "ips": ()},
            {Difference.DNS, Difference.IPS},
        ),
        # A timeout is a different status, but says nothing about addresses.
        (
            {"dns": DnsStatus.TIMEOUT, "ips": ()},
            {Difference.DNS},
        ),
        ({"cname": ("a.example.com", "b.example.net")}, {Difference.CNAME}),
        ({"dns": DnsStatus.CANCELLED, "ips": ()}, set()),
    ],
)
def test_differences(other, expected):
    (row,) = compare_resolvers([result(A), result(B, **other)], [A, B])
    assert set(row.differences) == expected


def test_comparison_wording():
    def text(*results):
        return compare_resolvers(results, [A, B])[0].text

    waiting = {"dns": DnsStatus.PENDING, "ips": ()}
    timeout = {"dns": DnsStatus.TIMEOUT, "ips": ()}
    assert text(result(A), result(B)) == "Same answer"
    assert text(result(A), result(B, **waiting)) == "Waiting"
    assert text(result(A)) == "Partial"  # a filtered export without the other resolver
    assert text(result(A, **timeout), result(B, **timeout)) == "Not comparable"


@pytest.mark.parametrize(
    "server",
    ["::ffff:8.8.8.8", "2002:808:808::1", "2001:0:808:808::", "64:ff9b::808:808",
     "64:ff9b:1::808:808", "2001:4860:4860::8888"],
)  # fmt: skip
def test_ipv6_forms_of_public_servers_are_public(server):
    assert DnsTarget("Office DNS", server).is_public
