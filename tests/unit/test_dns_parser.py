import pytest

from tests.fixtures import MAC_HEADER, WIN_HEADER, WIN_NOTE, mac_ok, win_error, win_ok
from waf_dns_inspector.core.dns_parser import parse_nslookup
from waf_dns_inspector.models.lookup_result import DnsStatus

D = "app.example.com"


def test_windows_single_address_excludes_server():
    r = parse_nslookup(win_ok(D, "10.0.14.43"), WIN_NOTE, D)
    assert r.status is DnsStatus.RESOLVED
    assert r.addresses == ["10.0.14.43"]
    assert (r.server_name, r.server_ip) == ("dns01.example.net", "10.9.9.9")
    assert r.cname_chain == []


def test_windows_multiple_v4_and_v6():
    r = parse_nslookup(win_ok(D, "2001:db8::1", "2001:db8::2", "10.0.14.43", "10.0.15.21"), "", D)
    assert r.addresses == ["2001:db8::1", "2001:db8::2", "10.0.14.43", "10.0.15.21"]


def test_windows_cname_chain():
    out = (
        WIN_HEADER + "Name:    edge.example.org\r\nAddresses:  10.0.14.1\r\n\t  10.0.14.2\r\n"
        "Aliases:  app.example.com\r\n\t  lb.example.net\r\n\r\n"
    )
    r = parse_nslookup(out, WIN_NOTE, D)
    assert r.cname_chain == [D, "lb.example.net", "edge.example.org"]
    assert r.addresses == ["10.0.14.1", "10.0.14.2"]


def test_windows_localised_labels():
    out = (
        "Serveur :   dns01.example.net\r\nAddress:  10.9.9.9\r\n\r\n"
        "Nom :    edge.example.org\r\nAddresses:  10.0.14.1\r\nAliases:  app.example.com\r\n\r\n"
    )
    r = parse_nslookup(out, "Réponse ne faisant pas autorité :", D)
    assert (r.server_ip, r.addresses) == ("10.9.9.9", ["10.0.14.1"])
    assert r.cname_chain == [D, "edge.example.org"]


def test_localised_error_is_not_guessed():
    r = parse_nslookup(WIN_HEADER, "*** dns01.example.net ne parvient pas à trouver", D)
    assert r.status is DnsStatus.UNRECOGNISED
    assert r.addresses == []


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        # Windows translates the sentence but not the reason it prints at the end.
        # Written from the documented layout, not captured on these systems.
        (
            f"*** dns01.example.net wurde {D} nicht gefunden: Non-existent domain",
            DnsStatus.NXDOMAIN,
        ),
        (
            f"*** dns01.example.net ne parvient pas à trouver {D} : Server failed",
            DnsStatus.SERVFAIL,
        ),
        (f"*** dns01.example.net no encuentra {D}: Query refused", DnsStatus.REFUSED),
    ],
)
def test_translated_sentence_with_a_known_reason(error, expected):
    r = parse_nslookup(WIN_HEADER, error, D)
    assert (r.status, r.addresses) == (expected, [])


def test_server_with_same_address_as_answer_is_still_reported():
    r = parse_nslookup(win_ok(D, "10.9.9.9"), "", D)
    assert r.addresses == ["10.9.9.9"]


def test_unknown_server_name_is_blank():
    r = parse_nslookup(win_ok(D, "10.0.14.1").replace("dns01.example.net", "UnKnown"), "", D)
    assert r.server_name == ""
    assert r.server_ip == "10.9.9.9"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Non-existent domain", DnsStatus.NXDOMAIN),
        ("Server failed", DnsStatus.SERVFAIL),
        ("Query refused", DnsStatus.REFUSED),
        ("No response from server", DnsStatus.TIMEOUT),
    ],
)
def test_windows_errors(text, expected):
    r = parse_nslookup(WIN_HEADER, win_error(D, text), D)
    assert r.status is expected
    assert r.addresses == []
    assert r.server_ip == "10.9.9.9"


def test_windows_no_records():
    err = (
        "*** No internal type for both IPv4 and IPv6 Addresses (A+AAAA) records "
        f"available for {D}.\r\r\n"
    )
    assert parse_nslookup(WIN_HEADER, err, D).status is DnsStatus.NO_RECORDS


def test_windows_timeout():
    wait = "DNS request timed out.\r\n    timeout was 1 seconds.\r\n"
    out = wait + "Server:  UnKnown\r\nAddress:  192.0.2.53\r\n\r\n" + wait
    r = parse_nslookup(out, "*** Request to UnKnown timed-out\r\r\n", D)
    assert (r.status, r.server_ip, r.addresses) == (DnsStatus.TIMEOUT, "192.0.2.53", [])


def test_server_name_timeout_does_not_hide_nxdomain():
    out = "DNS request timed out.\r\n    timeout was 1 seconds.\r\n" + WIN_HEADER
    assert parse_nslookup(out, win_error(D), D).status is DnsStatus.NXDOMAIN


def test_mac_addresses_and_cname():
    out = (
        MAC_HEADER + "Non-authoritative answer:\n"
        "app.example.com\tcanonical name = lb.example.net.\n"
        "lb.example.net\tcanonical name = edge.example.org.\n"
        "Name:\tedge.example.org\nAddress: 10.0.14.1\n"
        "Name:\tedge.example.org\nAddress: 2001:db8::1\n\n"
    )
    r = parse_nslookup(out, "", D)
    assert r.addresses == ["10.0.14.1", "2001:db8::1"]
    assert r.cname_chain == [D, "lb.example.net", "edge.example.org"]
    assert (r.server_name, r.server_ip) == ("", "10.9.9.9")


def test_mac_legacy_aaaa_and_repeated_name():
    out = MAC_HEADER + "Non-authoritative answer:\napp.example.com\thas AAAA address 2001:db8::9\n"
    assert parse_nslookup(out, "", D).addresses == ["2001:db8::9"]
    r = parse_nslookup(mac_ok(D, "10.0.14.1", "10.0.14.2"), "", D)
    assert (r.addresses, r.cname_chain) == (["10.0.14.1", "10.0.14.2"], [])


@pytest.mark.parametrize(
    ("tail", "expected"),
    [
        ("** server can't find app.example.com: NXDOMAIN", DnsStatus.NXDOMAIN),
        ("** server can't find app.example.com: SERVFAIL", DnsStatus.SERVFAIL),
        ("** server can't find app.example.com: REFUSED", DnsStatus.REFUSED),
        ("*** Can't find app.example.com: No answer", DnsStatus.NO_RECORDS),
    ],
)
def test_mac_errors(tail, expected):
    assert parse_nslookup(MAC_HEADER + tail + "\n", "", D).status is expected


def test_mac_without_server_block():
    r = parse_nslookup(";; connection timed out; no servers could be reached\n", "", D)
    assert (r.status, r.server_ip) == (DnsStatus.TIMEOUT, "")
    r = parse_nslookup("", ";; UDP setup with 10.9.9.9#53 failed: network unreachable.", D)
    assert r.status is DnsStatus.NETWORK_ERROR


def test_domain_text_is_not_an_error_message():
    d = "nxdomain-refused.example.com"
    assert parse_nslookup(WIN_HEADER, win_error(d, "Server failed"), d).status is DnsStatus.SERVFAIL


def test_empty_and_garbage_output():
    for text in ("", "\n\n", "??? \x00 garbage: : :"):
        r = parse_nslookup(text, "", D)
        assert (r.status, r.addresses) == (DnsStatus.UNRECOGNISED, [])
