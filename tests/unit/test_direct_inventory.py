"""Checking and importing the inventory of Direct Access."""

import pytest

from dns_inspector.core.direct_inventory import (
    applications_from,
    check_application,
    check_inventory,
    field_of,
    guess_columns,
    parse_origin,
)
from dns_inspector.core.errors import ValidationError
from dns_inspector.models.direct_access import Application, Origin


def app(**values):
    return Application(**{"name": "Portal", "domain": "portal.example.com", **values})


def test_defaults_are_https_443_and_the_root():
    target = check_application(app(origins="192.0.2.10")).target
    assert (target.protocol, target.port, target.path) == ("https", 443, "/")
    assert target.origins == (Origin("192.0.2.10", "https", 443),)
    assert target.url() == target.url(target.origins[0]) == "https://portal.example.com/"


def test_any_number_of_origins_with_their_own_protocol_and_port():
    many = ", ".join(f"192.0.2.{n}" for n in range(1, 12))
    target = check_application(
        app(origins=f"{many}\n198.51.100.1:8443; http://198.51.100.2 [2001:db8::1]:444 2001:db8::2",
            port="9443")
    ).target  # fmt: skip
    assert len(target.origins) == 15
    assert target.origins[0].port == 9443
    assert target.origins[-4:] == (
        Origin("198.51.100.1", "https", 8443),
        Origin("198.51.100.2", "http", 80),
        Origin("2001:db8::1", "https", 444),
        Origin("2001:db8::2", "https", 9443),
    )
    assert target.url(target.origins[-3]) == "http://portal.example.com/"
    assert target.origins[-2].label == "https://[2001:db8::1]:444"


@pytest.mark.parametrize(
    ("field", "value", "text"),
    [
        ("name", "", "name"),
        ("domain", "", "domain"),
        ("domain", "no_dots", "fully qualified"),
        ("domain", "192.0.2.1", "IP address"),
        ("protocol", "ftp", "https or http"),
        ("port", "0", "1 to 65535"),
        ("port", "70000", "1 to 65535"),
        ("port", "²", "1 to 65535"),
        ("path", "login", "Start the path"),
        ("path", "/a b", "spaces"),
        ("path", "/a\r\nX: y", "spaces"),
        ("path", "/a#b", "#"),
        ("origins", "192.0.2.0/24", "range"),
        ("origins", "2001:db8::/32", "range"),
        ("origins", "300.1.1.1", "not a valid IP"),
        ("origins", "0.0.0.0", "cannot be"),
        ("origins", "224.0.0.1", "cannot be"),
        ("origins", "fe80::1%eth0", "not"),
        ("origins", "-oProxy", "not"),
        ("origins", "portal.example.com", "not an origin"),
        ("origin_host", "portal.example.com", "public domain"),
        ("cname", "-x.example.com", "invalid"),
    ],
)
def test_invalid_values_are_explained(field, value, text):
    check = check_application(app(**{"origins": "192.0.2.10", field: value}))
    assert check.target is None
    assert text in check.of(field)


def test_a_missing_origin_is_marked_and_never_filled_in():
    check = check_application(app(health="Healthy"))
    assert check.missing_origin
    assert check.target.origins == ()
    assert "not be tested" in check.of("origins")
    assert check.target.health == "Healthy"


def test_an_origin_host_is_used_only_without_an_address():
    named = check_application(app(origin_host="origin.example.net")).target
    assert named.origins == (Origin("origin.example.net"),)
    both = check_application(app(origin_host="origin.example.net", origins="192.0.2.1")).target
    assert [o.address for o in both.origins] == ["192.0.2.1"]


def test_duplicates():
    twice = check_application(app(origins="192.0.2.1 192.0.2.1"))
    assert len(twice.target.origins) == 1
    assert "twice" in twice.of("origins")
    rows = [app(origins="192.0.2.1"), app(name="Other", origins="192.0.2.2"), app(path="/x")]
    first, second, third = check_inventory(rows)
    assert first.target and third.target
    assert second.target is None
    assert "Row 1" in second.of("domain")


def test_paths_are_encoded_but_not_twice():
    assert check_application(app(path="/ก%20a?x=1&y=[2]")).target.path == "/%E0%B8%81%20a?x=1&y=[2]"


def test_bad_text_never_passes_as_an_origin():
    for text in ("--config=x", "a b", "192.0.2.1:x", "[::1", "http://", "@evil.example.com", "::g"):
        with pytest.raises(ValidationError):
            parse_origin(text, "https", 443)


def test_headings_are_recognised():
    assert field_of("Hostname") == "domain"
    assert field_of(" Origin IP 3 ") == field_of("Origin IP (2)") == "origins"
    assert field_of("Something") == ""
    heads = ["Application", "Domain", "Origin IP 1", "Origin IP 2", "Domain"]
    assert guess_columns([heads, ["a"]]) == (["name", "domain", "origins", "origins", ""], True)
    assert guess_columns([["Portal", "portal.example.com", "192.0.2.1"]]) == (
        ["name", "domain", "origins"],
        False,
    )


@pytest.mark.parametrize("title", ["Origin IPs", "Origin IP(s)", "Origin Addresses", "Origin IP"])
def test_usual_names_for_the_origin_column(title):
    assert guess_columns([["Application", "Hostname", title]]) == (
        ["name", "domain", "origins"],
        True,
    )


def test_rows_of_one_application_are_combined():
    columns = ["name", "domain", "origins", "port", "health"]
    apps = applications_from(
        [
            ["Portal", "portal.example.com", "192.0.2.1", "443", "Up"],
            ["portal", "PORTAL.example.com", "192.0.2.2", "8443", "Down"],
            ["", "", "192.0.2.3", "", ""],
            ["Shop", "shop.example.com", "198.51.100.1", "", ""],
        ],
        columns,
    )
    assert [a.name for a in apps] == ["Portal", "Shop"]
    assert apps[0].origins == "192.0.2.1, 192.0.2.2:8443, 192.0.2.3"
    assert apps[0].health == "192.0.2.1: Up; 192.0.2.2:8443: Down"
    assert [o.port for o in check_application(apps[0]).target.origins] == [443, 8443, 443]
