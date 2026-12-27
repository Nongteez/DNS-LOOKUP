"""What is asked with curl, and what its answers mean."""

import threading

import pytest

from dns_inspector.core.direct_assessment import (
    assess_origin,
    build_rows,
    combine,
    combined,
    count,
    identity_evidence,
)
from dns_inspector.core.http_probe import HttpProbe, page_title
from dns_inspector.core.redaction import HIDDEN, redact_header, redact_text
from dns_inspector.models.direct_access import (
    AppEvidence,
    Assessment,
    AssessmentRecord,
    Combined,
    DnsEvidence,
    Exchange,
    Origin,
    Remediation,
    RouteStatus,
    Target,
    TechnicalResult,
    TlsState,
)
from dns_inspector.platform.curl import CurlOutput
from tests.fake_curl import BAD_CERTIFICATE, REFUSED, RESET, TIMEOUT, FakeCurl, Reply, value_of

ORIGIN = Origin("192.0.2.10")
APP = Target(0, "Portal", "portal.example.com", origins=(ORIGIN,))


def ask(reply=None, origin=ORIGIN, target=APP):
    curl = FakeCurl({origin.address if origin else target.domain: reply or Reply()})
    exchange, text = HttpProbe(curl, "curl").request(target, origin, 5, threading.Event())
    return exchange, text, curl.calls[0]


def test_the_request_keeps_the_identity_of_the_application():
    _, _, argv = ask()
    assert argv[1] == "-q"  # the user's own curl settings could turn verification off
    assert value_of(argv, "--url") == "https://portal.example.com/"
    assert value_of(argv, "--resolve") == "portal.example.com:443:192.0.2.10"
    assert value_of(argv, "--noproxy") == "*"
    assert value_of(argv, "--proto") == "=http,https"
    assert value_of(argv, "--max-time") == "5"


def test_certificates_are_always_verified_and_redirects_never_followed():
    for origin in (None, ORIGIN, Origin("origin.example.net", "http", 8080)):
        argv = ask(origin=origin)[2]
        forbidden = {
            "-k",
            "--insecure",
            "--ssl-no-revoke",
            "-L",
            "--location",
            "-x",
            "--proxy",
            "-u",
            "--user",
            "-b",
            "--cookie",
            "-H",
            "--header",
            "-d",
            "--data",
        }
        assert not forbidden & set(argv)


def test_other_kinds_of_origins():
    named = ask(origin=Origin("origin.example.net", "http", 8080))[2]
    assert value_of(named, "--connect-to") == "portal.example.com:8080:origin.example.net:8080"
    assert value_of(named, "--url") == "http://portal.example.com:8080/"
    six = ask(origin=Origin("2001:db8::1", "https", 8443))[2]
    assert value_of(six, "--resolve") == "portal.example.com:8443:[2001:db8::1]"
    assert "--resolve" not in ask(origin=None)[2]


def test_a_response_is_read():
    exchange, text, _ = ask(
        Reply(404, "Nothing Here", "Caf&eacute;  Portal", headers={"X-Served-By": "origin-1"})
    )
    assert exchange.result is TechnicalResult.HTTP_RESPONSE
    assert (exchange.status, exchange.reason) == (404, "Nothing Here")
    assert exchange.title == "Café Portal"
    assert exchange.tls is TlsState.VERIFIED
    assert (exchange.connected_ip, exchange.connected_port) == ("192.0.2.10", 443)
    assert ["X-Served-By", "origin-1"] in exchange.headers
    assert exchange.content_length == exchange.body_bytes > 0
    assert len(exchange.body_digest) == 64
    assert exchange.duration_ms == 42
    assert "[Exit code]\n0" in text and "not stored" in text
    assert "<title>" not in text


def test_a_redirect_is_recorded_and_not_followed():
    exchange, _, _ = ask(
        Reply(302, "Found", headers={"Location": "https://login.example.net/?token=abc123&x=1"})
    )
    assert exchange.status == 302
    assert exchange.location == f"https://login.example.net/?token={HIDDEN}&x=1"


@pytest.mark.parametrize(
    ("reply", "result", "assessment"),
    [
        (TIMEOUT, TechnicalResult.TIMEOUT, Assessment.UNREACHABLE),
        (Reply(code=28, error="Operation timed out"), TechnicalResult.TIMEOUT,
         Assessment.INCONCLUSIVE),
        (REFUSED, TechnicalResult.REFUSED, Assessment.UNREACHABLE),
        (BAD_CERTIFICATE, TechnicalResult.TLS_FAILED, Assessment.REVIEW),
        (RESET, TechnicalResult.NETWORK_ERROR, Assessment.INCONCLUSIVE),
        (Reply(code=6, error="Could not resolve host", connected=False),
         TechnicalResult.DNS_FAILED, Assessment.INCONCLUSIVE),
        (Reply(code=52, error="Empty reply from server"), TechnicalResult.NETWORK_ERROR,
         Assessment.INCONCLUSIVE),
        (Reply(403, "Forbidden"), TechnicalResult.HTTP_RESPONSE, Assessment.OBSERVED),
        (Reply(200), TechnicalResult.HTTP_RESPONSE, Assessment.OBSERVED),
        (Reply(200, ip="198.51.100.9"), TechnicalResult.UNEXPECTED_ENDPOINT, Assessment.REVIEW),
    ],
)  # fmt: skip
def test_results_and_their_automatic_assessment(reply, result, assessment):
    exchange, text, _ = ask(reply)
    assert exchange.result is result
    assert assess_origin(AppEvidence(), exchange)[0] is assessment
    assert exchange.tls is not TlsState.VERIFIED or not reply.code
    assert reply.error.split(" - ")[0] in text


def test_a_certificate_problem_is_never_called_blocked():
    exchange, _, _ = ask(BAD_CERTIFICATE)
    assert exchange.tls is TlsState.FAILED
    assert exchange.connected
    assert "does not show that access is blocked" in assess_origin(AppEvidence(), exchange)[1]


def test_an_answer_that_ends_early_is_still_an_answer():
    class Cut(FakeCurl):
        def _answer(self, argv):
            whole = super()._answer(argv)
            return CurlOutput(whole.stdout, whole.stderr, 56)

    exchange, _ = HttpProbe(Cut(), "curl").request(APP, ORIGIN, 5, threading.Event())
    assert exchange.result is TechnicalResult.HTTP_RESPONSE
    assert exchange.notes and not exchange.body_digest  # nothing to compare


def test_interim_answers_are_skipped():
    class Early(FakeCurl):
        def _answer(self, argv):
            whole = super()._answer(argv)
            hint = b"HTTP/1.1 103 Early Hints\r\nLink: </x>\r\n\r\n"
            stderr = whole.stderr.split("@@DNS")[0]  # without measurements
            return CurlOutput(hint + whole.stdout, stderr, 0)

    exchange, _ = HttpProbe(Early(), "curl").request(APP, ORIGIN, 5, threading.Event())
    assert (exchange.status, exchange.title) == (200, "Example")


def test_cancelling_and_a_missing_program():
    class Stopped(FakeCurl):
        def _answer(self, argv):
            return CurlOutput(cancelled=True, exit_code=1)

    probe = HttpProbe(Stopped(), "curl")
    assert probe.request(APP, ORIGIN, 5, threading.Event())[0].result is TechnicalResult.CANCELLED
    never = HttpProbe(FakeCurl(), "curl").request(APP, ORIGIN, 5, threading.Event(), lambda: False)
    assert never[0].result is TechnicalResult.CANCELLED

    class Missing(FakeCurl):
        def _answer(self, argv):
            return CurlOutput(start_error="Access denied")

    exchange, text = HttpProbe(Missing(), "curl").request(APP, ORIGIN, 5, threading.Event())
    assert exchange.result is TechnicalResult.NETWORK_ERROR
    assert "Access denied" in text


def test_the_engine_must_be_recent_enough():
    curl = FakeCurl()
    assert HttpProbe(curl, "curl").engine().problem == ""
    curl.version = "curl 7.55.1 (Windows)\n"
    assert "7.70" in HttpProbe(curl, "curl").engine().problem


def test_titles():
    assert page_title(b"<TITLE lang=x>\n A &amp; B </TITLE>", "") == "A & B"
    assert page_title("<title>ทดสอบ</title>".encode("cp874"), "text/html; charset=cp874") == "ทดสอบ"
    assert page_title(b"<title>x</title>", "text/html; charset=nonsense") == "x"
    assert page_title(b"no title", "") == ""


# -- secrets ------------------------------------------------------------


def test_secrets_are_removed():
    secret = "s3cr3tvalue99"
    exchange, text, _ = ask(
        Reply(
            headers={
                "Set-Cookie": f"JSESSIONID={secret}; Path=/",
                "X-Auth-Token": secret,
                "X-Debug": f"Bearer {secret}",
                "Link": f"<https://user:{secret}@example.com/?api_key={secret}&a=1>",
            },
            diagnostics=f"< Set-Cookie: JSESSIONID={secret}\n> Authorization: Basic {secret}\n"
            "* Cert: -----BEGIN CERTIFICATE-----\nMIIabc\n-----END CERTIFICATE-----",
        ),
        target=Target(0, "P", "portal.example.com", path=f"/x?token={secret}&page=2"),
    )
    assert secret not in text and secret not in repr(exchange)
    assert "MIIabc" not in text
    assert ["Set-Cookie", f"JSESSIONID={HIDDEN}"] in exchange.headers
    assert "page=2" in exchange.url
    assert "a=1" in text


def test_ordinary_headers_stay():
    for name, value in (
        ("Server", "nginx"),
        ("WWW-Authenticate", 'Basic realm="Portal"'),
        ("Content-Security-Policy", "default-src 'self'"),
    ):
        assert redact_header(name, value) == value
    jwt = "eyJhbGciOiJI.eyJzdWIiOiIx.abc_def"
    assert redact_text(f"x {jwt} y") == f"x {HIDDEN} y"
    assert redact_text(redact_text(f"Cookie: a={jwt}")) == f"Cookie: {HIDDEN}"


# -- assessments ------------------------------------------------------------

A = Assessment


def answer(status=200, title="Portal", digest="d1"):
    return Exchange(TechnicalResult.HTTP_RESPONSE, status=status, title=title, body_digest=digest)


def test_confirmation_needs_evidence_of_the_application():
    normal = answer()
    assert "same content" in identity_evidence(normal, answer(title=""))
    assert "same page title" in identity_evidence(normal, answer(digest="other"))
    for direct in (
        answer(title="Welcome", digest="other"),
        answer(403),
        answer(title="", digest=""),
    ):
        assert identity_evidence(normal, direct) == ""
    assert identity_evidence(answer(403), answer(403)) == ""
    assert identity_evidence(None, answer()) == ""


def test_a_hosts_entry_prevents_confirmation():
    app = AppEvidence(DnsEvidence(hosts_override=["192.0.2.1"]), answer())
    assert assess_origin(app, answer())[0] is A.REVIEW


@pytest.mark.parametrize(
    ("origins", "expected"),
    [
        ([A.UNREACHABLE, A.CONFIRMED, A.UNREACHABLE], A.CONFIRMED),
        ([A.UNREACHABLE, A.OBSERVED], A.OBSERVED),
        ([A.UNREACHABLE, A.UNREACHABLE], A.UNREACHABLE),
        ([A.UNREACHABLE, A.NOT_TESTED], A.INCONCLUSIVE),
        ([A.UNREACHABLE, A.REVIEW], A.REVIEW),
        ([A.NOT_TESTED], A.NOT_TESTED),
        ([], A.NOT_TESTED),
    ],
)
def test_an_open_origin_is_never_hidden(origins, expected):
    assert combine(origins) is expected


def rows_of(records=()):
    target = Target(0, "P", "p.example.com", origins=(ORIGIN, Origin("192.0.2.11")))
    empty = Target(1, "Q", "q.example.com")
    timeout = Exchange(TechnicalResult.TIMEOUT)
    evidence = {0: AppEvidence(None, answer(), {0: answer(), 1: timeout})}
    return build_rows([target, empty], evidence, records)


def test_manual_assessments_stand_beside_the_automatic_ones():
    record = AssessmentRecord(0, -1, A.UNREACHABLE, Remediation.REMEDIATED, "closed")
    row = rows_of([record])[0]
    assert row.automatic is A.CONFIRMED
    assert row.final is A.CONFIRMED  # an application cannot hide a confirmed origin
    first = AssessmentRecord(0, 0, A.INCONCLUSIVE, Remediation.OPEN, "shared page")
    latest = AssessmentRecord(0, 0, A.REVIEW, Remediation.OPEN, "second look")
    row = rows_of([first, latest])[0]
    assert row.origins[0].automatic is A.CONFIRMED and row.origins[0].final is A.REVIEW
    assert (row.final, row.remarks) == (A.REVIEW, "second look")


def test_a_later_timeout_does_not_remediate():
    row = rows_of([AssessmentRecord(0, 1, None, Remediation.OPEN)])[0]
    assert row.origins[1].final is A.UNREACHABLE
    assert row.remediation is Remediation.OPEN and row.needs_action


def test_applications_and_origins_are_counted_apart():
    totals = count(rows_of())
    assert (totals.applications, totals.origins, totals.missing_origins) == (2, 2, 1)
    assert totals.responding == 1
    assert totals.app_finals[A.CONFIRMED] == 1 and totals.app_finals[A.NOT_TESTED] == 1
    assert totals.origin_finals[A.CONFIRMED] == totals.origin_finals[A.UNREACHABLE] == 1
    assert sum(totals.app_finals.values()) == totals.applications
    assert sum(totals.origin_finals.values()) == totals.origins


# -- the route and the direct access together -------------------------------------------------


@pytest.mark.parametrize(
    ("assessment", "expected"),
    [
        (A.CONFIRMED, "Routed — Direct Access Exposed"),
        (A.OBSERVED, "Routed — Potential Exposure"),
        (A.UNREACHABLE, "Routed — Origin Unreachable"),
        (A.REVIEW, "Routed — Review Required"),
        (A.NOT_TESTED, "Routed — Direct Access Not Tested"),
        (A.INCONCLUSIVE, "Inconclusive"),
    ],
)
def test_combined_results_of_routed_applications(assessment, expected):
    assert combined(RouteStatus.ROUTED, assessment).label == expected


@pytest.mark.parametrize("assessment", list(A))
def test_only_a_verified_route_is_called_routed(assessment):
    assert combined(RouteStatus.NOT_ROUTED, assessment) is Combined.NOT_ROUTED
    assert combined(RouteStatus.OTHER, assessment) is Combined.OTHER
    assert combined(RouteStatus.UNVERIFIED, assessment) is Combined.UNVERIFIED
    assert combined(RouteStatus.DNS_FAILED, assessment) is Combined.INCONCLUSIVE
    assert combined(RouteStatus.NOT_TESTED, assessment) is Combined.INCONCLUSIVE


def routed_row(*direct, records=()):
    addresses = [f"192.0.2.{10 + n}" for n in range(len(direct))]
    target = Target(0, "P", "p.example.com", origins=tuple(map(Origin, addresses)))
    dns = DnsEvidence(route=RouteStatus.ROUTED, addresses=["203.0.113.10"])
    evidence = {0: AppEvidence(dns, answer(), dict(enumerate(direct)))}
    return build_rows([target], evidence, records)[0]


def test_one_open_origin_decides_the_application():
    closed = Exchange(TechnicalResult.TIMEOUT)
    row = routed_row(closed, answer(), closed)
    assert row.combined is Combined.EXPOSED
    assert [o.combined for o in row.origins] == [
        Combined.UNREACHABLE, Combined.EXPOSED, Combined.UNREACHABLE,
    ]  # fmt: skip
    assert "1 of 3 origins" in row.combined_reason and "192.0.2.11" in row.combined_reason
    hidden = AssessmentRecord(0, -1, A.UNREACHABLE)
    assert routed_row(closed, answer(), closed, records=[hidden]).combined is Combined.EXPOSED


@pytest.mark.parametrize(
    ("direct", "expected"),
    [
        (answer(title="Welcome", digest="other"), Combined.POTENTIAL),  # 200 alone
        (answer(403, title="Forbidden", digest="x"), Combined.POTENTIAL),
        (Exchange(TechnicalResult.TLS_FAILED, connected=True), Combined.REVIEW),
        (Exchange(TechnicalResult.UNEXPECTED_ENDPOINT, status=200), Combined.REVIEW),
        (Exchange(TechnicalResult.REFUSED), Combined.UNREACHABLE),
        (Exchange(TechnicalResult.TIMEOUT), Combined.UNREACHABLE),
        (Exchange(TechnicalResult.TIMEOUT, connected=True), Combined.INCONCLUSIVE),
    ],
)
def test_weak_evidence_is_neither_exposure_nor_protection(direct, expected):
    assert routed_row(direct).combined is expected


def test_the_address_of_a_cloud_waf_is_no_exposed_origin():
    target = Target(0, "P", "p.example.com", origins=(ORIGIN,))
    direct = answer()
    direct.connected_ip = "192.0.2.10"
    evidence = {0: AppEvidence(DnsEvidence(route=RouteStatus.ROUTED), answer(), {0: direct})}
    row = build_rows([target], evidence, (), lambda _, ip: f"Provider of {ip}")[0]
    assert row.combined is Combined.REVIEW
    assert "Provider of 192.0.2.10" in row.origins[0].reason
