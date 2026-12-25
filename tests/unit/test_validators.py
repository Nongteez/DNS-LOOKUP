import pytest

from waf_dns_inspector.core.errors import ValidationError
from waf_dns_inspector.core.validators import (
    analyze_domains,
    normalize_domain,
    sanitize_filename,
    validate_dns_server,
    validate_name,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  App.Example.COM ", "app.example.com"),
        ("app.example.com.", "app.example.com"),
        ("_dmarc.example.com", "_dmarc.example.com"),
        ("bücher.example", "xn--bcher-kva.example"),
    ],
)
def test_normalize_domain(raw, expected):
    assert normalize_domain(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "", "localhost", "https://a.example.com", "a.example.com/x", "a b.example.com",
        "-type=any.example.com", "a..example.com", "10.0.0.1", "2001:db8::1", "a.example.com:443",
        "a.example.com;calc.example", "a&b.example.com", "x" * 64 + ".example.com",
        ".".join(["a" * 60] * 5), "a.example-.com", "$(id).example.com",
    ],
)  # fmt: skip
def test_rejects_invalid_domains(raw):
    with pytest.raises(ValidationError):
        normalize_domain(raw)


def test_analysis_keeps_every_line_and_flags_duplicates():
    entries = analyze_domains(" A.example.com\n\nbad domain\na.EXAMPLE.com.\nb.example.com")
    assert [e.original for e in entries] == [
        " A.example.com", "bad domain", "a.EXAMPLE.com.", "b.example.com",
    ]  # fmt: skip
    assert [e.is_usable for e in entries] == [True, False, False, True]
    assert entries[1].error and entries[1].line == 3
    assert entries[2].is_duplicate


@pytest.mark.parametrize("value", ["", "dns.example.com", "10.0.0.256", "fe80::1%eth0", "0.0.0.0"])
def test_rejects_dns_servers(value):
    with pytest.raises(ValidationError):
        validate_dns_server(value)


def test_accepts_dns_servers():
    assert validate_dns_server(" 192.0.2.53 ") == "192.0.2.53"
    assert validate_dns_server("2001:DB8::53") == "2001:db8::53"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Example IWAF", "Example_IWAF"),
        ("../../etc/passwd", "etc_passwd"),
        ("a:b*c?.xlsx", "a_b_c_xlsx"),
        ("CON", "CON_"),
        ("...", "Profile"),
        ("ลูกค้า", "ล_กค_า"),
    ],
)
def test_sanitize_filename(raw, expected):
    assert sanitize_filename(raw) == expected


def test_profile_name():
    assert validate_name("  My   profile ") == "My profile"
    for bad in ("", "   ", "x" * 81, "a\x00b"):
        with pytest.raises(ValidationError):
            validate_name(bad)


@pytest.mark.parametrize(
    "text", ["straße.example.com", "βόλος.example.com", "a\u200db.example.com"]
)
def test_ambiguous_letters_are_not_silently_changed(text):
    with pytest.raises(ValidationError, match="xn--"):
        normalize_domain(text)


def test_line_numbers_match_the_editor():
    entries = analyze_domains("a.example.com\x0cb\r\nb.example.com\n\nc.example.com")
    assert [(e.line, e.is_usable) for e in entries] == [(1, False), (2, True), (4, True)]
