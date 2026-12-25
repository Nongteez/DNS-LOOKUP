"""Host names from web addresses, and what is kept of the address."""

import pytest

from dns_inspector.core.errors import ValidationError
from dns_inspector.core.validators import (
    analyze_domains,
    domain_from_input,
    lookup_entries,
    normalize_domain,
    without_details,
)
from dns_inspector.models.profile import ExecutionSettings

PLAIN = ["app.example.com", "_dmarc.example.com", "host.corp.local", "a_b.intranet.example",
         "app.example.com.", "bücher.example", "xn--bcher-kva.example"]  # fmt: skip


@pytest.mark.parametrize(
    ("raw", "domain"),
    [
        ("https://example.com/login", "example.com"),
        ("http://example.com/index.html", "example.com"),
        ("https://api.example.com:8443/v1/users", "api.example.com"),
        ("example.com/login", "example.com"),
        ("example.com:443", "example.com"),
        ("https://example.com/?id=123", "example.com"),
        ("https://example.com/#dashboard", "example.com"),
        ("www.example.com", "www.example.com"),
        ("EXAMPLE.COM", "example.com"),
        ("  HTTPS://Example.COM  ", "example.com"),
        ("https://example.com?x=1", "example.com"),
        ("example.com#top", "example.com"),
        ("example.com/go?to=https://other.example.org", "example.com"),
        ("example.com/@user", "example.com"),
        ("https://example.com./x", "example.com"),
        ("https://intranet.corp.local/app", "intranet.corp.local"),
        ("https://bücher.example/a", "xn--bcher-kva.example"),
    ],
)
def test_host_name_is_found(raw, domain):
    assert domain_from_input(raw) == domain


@pytest.mark.parametrize(
    "raw",
    [
        "ftp://example.com", "file:///etc/hosts", "javascript:alert(1)", "mailto:a@example.com",
        "https://", "https:///example.com", "https:/example.com", "//example.com/x",
        "http://https://example.com", "https://example.com:", "example.com:99999", "example.com:4a",
        "example.com:-1", "example.com:443:80", "https://example.com:٤٤٣/",
        # Which part is the host?
        "https://user:secret@example.com/", "https://example.com@other.example.org/",
        "https://example.com\\@other.example.org/", "https://example.com\uff0fx.example.org/",
        "https://ex%61mple.com/", "https://[example.com]/", "https://[::1",
        # Addresses in any notation
        "https://192.0.2.1/", "https://[2001:db8::1]:443/", "192.0.2.1:80", "10.0.0.0/8",
        "https://127.1/", "https://0x7f.0x1/", "https://2130706433/", "2001:db8::1",
        # Names that are refused without an address too
        "https://localhost/", "https://-type=any.example.com/", "https://a..example.com/",
        "https://straße.example.com/", "https://$(id).example.com/", "https://a.example.com;x/",
        # More than one value, or characters that urlsplit() would remove
        "https://a.example.com https://b.example.com", "https://exa\tmple.com/",
        "https://example.com/\x00", "[www.example.com](https://www.example.com)",
    ],
)  # fmt: skip
def test_unclear_input_is_refused(raw):
    with pytest.raises(ValidationError):
        domain_from_input(raw)


@pytest.mark.parametrize("raw", PLAIN)
def test_names_are_read_as_before(raw):
    assert domain_from_input(raw) == domain_from_input(raw, normalize_urls=False)
    assert domain_from_input(raw) == normalize_domain(raw)


@pytest.mark.parametrize("raw", ["https://example.com", "example.com/x", "example.com:443"])
def test_switched_off(raw):
    with pytest.raises(ValidationError):
        domain_from_input(raw, normalize_urls=False)
    assert domain_from_input("EXAMPLE.com", normalize_urls=False) == "example.com"


def test_duplicates_are_found_after_normalization():
    text = "https://example.com/login\nhttps://example.com/admin\nexample.com"
    entries = analyze_domains(text)
    assert [e.original for e in entries] == text.split("\n")
    assert [e.is_duplicate for e in entries] == [False, True, True]
    assert [e.is_normalized for e in entries] == [True, True, False]
    assert len(lookup_entries(entries)) == 1
    assert len(lookup_entries(entries, remove_duplicates=False)) == 3


@pytest.mark.parametrize(
    ("raw", "kept"),
    [
        (" App.example.com ", " App.example.com "),
        ("not valid", "not valid"),
        ("https://example.com", "https://example.com"),
        ("https://example.com:8443/", "https://example.com:8443/"),
        ("https://example.com/reset/s3cret", "https://example.com/…"),
        ("example.com?token=s3cret", "example.com?…"),
        ("https://example.com#s3cret", "https://example.com#…"),
        ("https://me:s3cret@example.com/", "https://…"),
        ("https://me:s3/cret@example.com/", "https://…"),
        ("me:s3cret@example.com", "…"),
        ("ftp://me:s3cret@example.com", "…"),
    ],
)
def test_secrets_are_not_kept_with_an_inspection(raw, kept):
    assert without_details(analyze_domains(raw)[0]).original == kept


def test_default_is_on():
    assert ExecutionSettings().normalize_urls
    assert ExecutionSettings(**{"remove_duplicates": False}).normalize_urls
