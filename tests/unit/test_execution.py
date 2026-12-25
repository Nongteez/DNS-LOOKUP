import sys
import threading
import time
from itertools import pairwise

import pytest

from dns_inspector.core.dns_resolver import NslookupResolver
from dns_inspector.core.errors import ValidationError
from dns_inspector.core.rate_limiter import ExecutionControl, RateLimiter
from dns_inspector.models.inspection import InspectionSession
from dns_inspector.models.lookup_result import DnsStatus, LookupResult, LookupState
from dns_inspector.models.profile import ExecutionSettings
from dns_inspector.models.resolver import DnsConfig
from dns_inspector.platform.command_runner import CommandOutput, SubprocessRunner
from dns_inspector.platform.scoped_dns import parse_scutil, server_for
from dns_inspector.services.lookup_service import LookupService
from tests.fixtures import MAC_HEADER, mac_ok, win_ok

D = "app.example.com"


def make_service(resolver, control=None, **settings):
    values = {"query_delay_ms": 0, "retry_delay_ms": 0, **settings}
    session = InspectionSession(
        "s", "p", "P", "", [], DnsConfig(), ExecutionSettings(**values),
    )  # fmt: skip
    return LookupService(resolver, session, control or ExecutionControl())


# -- commands ---------------------------------------------------------------


def test_the_query_delay_can_be_switched_off(resolver):
    old = ExecutionSettings(**{"query_delay_ms": 700})  # stored before the option existed
    assert old.use_query_delay and old.query_interval_s == 0.7
    for on, interval in ((True, 0.7), (False, 0)):
        service = make_service(resolver, query_delay_ms=700, use_query_delay=on)
        assert service._limiter._interval == interval


def test_command_is_an_argument_list(resolver):
    argv = resolver.build_command(D, "192.0.2.53", 5)
    assert argv == ["nslookup", "-timeout=1", "-retry=1", "app.example.com.", "192.0.2.53"]


@pytest.mark.parametrize(
    ("domain", "server"),
    [
        ("a.example.com & calc", None),
        ("-server=x.example", None),
        (D, "192.0.2.1 & calc"),
        (D, "-x"),
    ],
)
def test_command_rejects_injection(resolver, domain, server):
    with pytest.raises(ValidationError):
        resolver.build_command(domain, server, 5)


def test_missing_nslookup(runner, monkeypatch):
    monkeypatch.setattr("dns_inspector.core.dns_resolver.find_nslookup", lambda: None)
    result = make_service(NslookupResolver(runner, system="win32")).inspect(LookupResult(0, D, D))
    assert (result.state, result.dns_status) == (LookupState.ERROR, DnsStatus.TOOL_MISSING)
    assert runner.calls == []


# -- macOS ------------------------------------------------------------------


class MacRunner:
    def __init__(self, a, aaaa):
        self.outputs = {"-type=A": a, "-type=AAAA": aaaa}
        self.calls = []

    def run(self, argv, timeout_s, cancel):
        self.calls.append(argv)
        return CommandOutput(self.outputs[argv[3]], "", 0)


def mac_lookup(a, aaaa, scoped=()):
    runner = MacRunner(a, aaaa)
    resolver = NslookupResolver(
        runner, system="darwin", executable="nslookup", scoped_reader=lambda: list(scoped)
    )
    return runner, make_service(resolver).inspect(LookupResult(0, D, D))


def test_mac_asks_for_both_families():
    runner, r = mac_lookup(mac_ok(D, "10.0.14.1"), mac_ok(D, "2001:db8::1"))
    assert r.ips == ["10.0.14.1", "2001:db8::1"]
    assert r.state is LookupState.RESOLVED
    assert len(runner.calls) == 2


def test_mac_missing_aaaa_is_not_an_error():
    none = MAC_HEADER + f"*** Can't find {D}: No answer\n"
    _, r = mac_lookup(mac_ok(D, "10.0.14.1"), none)
    assert (r.state, r.dns_status) == (LookupState.RESOLVED, DnsStatus.RESOLVED)
    _, r = mac_lookup(none, mac_ok(D, "2001:db8::1"))
    assert (r.state, r.dns_status) == (LookupState.RESOLVED, DnsStatus.RESOLVED)
    _, r = mac_lookup(none, none)
    assert (r.state, r.dns_status) == (LookupState.UNRESOLVED, DnsStatus.NO_RECORDS)


def test_mac_nxdomain_needs_one_query():
    runner, r = mac_lookup(MAC_HEADER + f"** server can't find {D}: NXDOMAIN\n", "")
    assert r.dns_status is DnsStatus.NXDOMAIN
    assert len(runner.calls) == 1


SCUTIL = """DNS configuration

resolver #1
  nameserver[0] : 192.0.2.1
  flags    : Request A records

resolver #2
  domain   : example.com
  nameserver[0] : 10.9.9.9
  nameserver[1] : 10.9.9.10

resolver #3
  domain   : corp.example.com.
  nameserver[0] : 10.8.8.8

DNS configuration (for scoped queries)

resolver #1
  domain   : other.example
  nameserver[0] : 192.0.2.99
"""


def test_mac_scoped_resolver():
    scoped = parse_scutil(SCUTIL)
    assert server_for("app.example.com", scoped) == "10.9.9.9"
    assert server_for("app.corp.example.com", scoped) == "10.8.8.8"
    assert server_for("notexample.com", scoped) is None
    assert server_for("a.other.example", scoped) is None
    runner, _ = mac_lookup(mac_ok(D, "10.0.14.1"), mac_ok(D, "2001:db8::1"), scoped)
    assert runner.calls[0][-1] == "10.9.9.9"


# -- retry and timeout --------------------------------------------------------


def test_transient_errors_are_retried(runner, resolver):
    slow = CommandOutput(timed_out=True)
    runner.answers[D] = [slow, CommandOutput(win_ok(D, "10.0.14.1"), "", 0)]
    r = make_service(resolver, retries=2).inspect(LookupResult(0, D, D))
    assert (r.state, r.retry_count, len(runner.calls)) == (LookupState.RESOLVED, 1, 2)


def test_timeout_after_all_retries(runner, resolver):
    runner.answers[D] = CommandOutput(timed_out=True)
    r = make_service(resolver, retries=2).inspect(LookupResult(0, D, D))
    assert (r.state, r.dns_status) == (LookupState.ERROR, DnsStatus.TIMEOUT)
    assert (r.retry_count, len(runner.calls)) == (2, 3)


@pytest.mark.parametrize("text", ["Non-existent domain", "Query refused"])
def test_definitive_answers_are_not_retried(runner, resolver, text):
    runner.answers[D] = text
    make_service(resolver, retries=3).inspect(LookupResult(0, D, D))
    assert len(runner.calls) == 1


def test_partial_answer_is_flagged(runner, resolver):
    out = win_ok(D, "10.0.14.1").replace("Name:", "DNS request timed out.\r\nName:")
    runner.answers[D] = CommandOutput(out.replace("\r", ""), "", 0)
    r = make_service(resolver).inspect(LookupResult(0, D, D))
    assert r.state is LookupState.RESOLVED
    assert "may be missing" in r.message


def test_requested_server_is_passed_and_kept_apart_from_the_reported_one(runner, resolver):
    runner.answers[D] = CommandOutput(win_ok(D, "10.0.14.1").replace("\r", ""), "", 0)
    r = make_service(resolver).inspect(LookupResult(0, D, D, requested_server="192.0.2.53"))
    assert runner.calls[0][-1] == "192.0.2.53"
    assert (r.requested_server, r.server_ip) == ("192.0.2.53", "10.9.9.9")
    assert r.ips == ["10.0.14.1"]


def test_failed_server_never_falls_back(runner, resolver):
    runner.answers[D, "192.0.2.53"] = "Server failed"
    r = make_service(resolver, retries=2).inspect(
        LookupResult(0, D, D, requested_server="192.0.2.53")
    )
    assert r.dns_status is DnsStatus.SERVFAIL
    assert {c[-1] for c in runner.calls} == {"192.0.2.53"} and len(runner.calls) == 3


def test_raw_output_of_every_attempt_is_kept(runner, resolver):
    ok = CommandOutput(win_ok(D, "10.0.14.1").replace("\r", ""), "", 0)
    runner.answers[D] = [CommandOutput("", "*** first failure: Server failed", 0), ok]
    r = make_service(resolver, retries=1).inspect(LookupResult(0, D, D))
    assert r.state is LookupState.RESOLVED and r.retry_count == 1
    assert "[Attempt 1: SERVFAIL]" in r.raw_output and "first failure" in r.raw_output
    assert r.raw_output.index("[Last attempt]") < r.raw_output.index("10.0.14.1")


def test_preview_is_what_runs(runner, resolver):
    shown = resolver.preview(D, "192.0.2.53", 5)
    assert runner.calls == []
    r = make_service(resolver).inspect(LookupResult(0, D, D, requested_server="192.0.2.53"))
    assert shown == [r.command]


# -- rate limiter --------------------------------------------------------------


def test_interval_holds_across_threads():
    limiter, control, starts = RateLimiter(0.05), ExecutionControl(), []

    def work():
        for _ in range(3):
            assert limiter.acquire(control)
            starts.append(time.monotonic())

    threads = [threading.Thread(target=work) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    starts.sort()
    # Allow for the time between acquire() returning and the timestamp.
    assert starts[-1] - starts[0] >= 11 * 0.05 - 0.02
    assert min(b - a for a, b in pairwise(starts)) >= 0.03


def test_retries_use_the_limiter(runner, resolver):
    runner.answers[D] = CommandOutput(timed_out=True)
    make_service(resolver, retries=2, query_delay_ms=80).inspect(LookupResult(0, D, D))
    gaps = [b - a for a, b in pairwise(runner.starts)]
    assert min(gaps) >= 0.07


def test_cancel_releases_paused_and_waiting_threads():
    limiter, control, results = RateLimiter(60), ExecutionControl(), []
    assert limiter.acquire(control)
    control.pause()
    threads = [
        threading.Thread(target=lambda: results.append(limiter.acquire(control))) for _ in range(3)
    ]
    [t.start() for t in threads]
    control.cancel()
    [t.join(2) for t in threads]
    assert results == [False] * 3


# -- real processes (harmless Python children, no DNS) -----------------------------


def test_process_timeout_and_cancel():
    argv = [sys.executable, "-c", "import time; print('x', flush=True); time.sleep(30)"]
    began = time.monotonic()
    output = SubprocessRunner().run(argv, 0.8, threading.Event())
    assert output.timed_out and time.monotonic() - began < 5
    cancel = threading.Event()
    threading.Timer(0.2, cancel.set).start()
    began = time.monotonic()
    output = SubprocessRunner().run(argv, 20, cancel)
    assert output.cancelled and time.monotonic() - began < 5


def test_process_output_and_start_error():
    code = "import sys; print('out'); print('err', file=sys.stderr); sys.exit(3)"
    output = SubprocessRunner().run([sys.executable, "-c", code], 20, threading.Event())
    assert (output.stdout, output.stderr, output.exit_code) == ("out\n", "err\n", 3)
    assert SubprocessRunner().run(["/no/such/program"], 1, threading.Event()).start_error


@pytest.mark.parametrize(
    "bad", [{"workers": 0}, {"workers": 11}, {"timeout_s": 61}, {"retries": 4}]
)
def test_settings_limits(bad):
    with pytest.raises(ValueError):
        ExecutionSettings(**bad)
