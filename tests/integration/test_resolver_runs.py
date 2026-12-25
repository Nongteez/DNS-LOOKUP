"""Inspections with a chosen resolver and with several resolvers."""

import csv
import threading
from itertools import pairwise

import pytest
from openpyxl import load_workbook

from waf_dns_inspector.analysis.dns_comparison import compare_resolvers
from waf_dns_inspector.core.errors import ConfirmationRequired, ValidationError
from waf_dns_inspector.models.lookup_result import DnsStatus, LookupState
from waf_dns_inspector.models.profile import ExecutionSettings
from waf_dns_inspector.models.resolver import (
    PUBLIC_RESOLVERS,
    DnsConfig,
    DnsMode,
    Resolver,
    ResolverChoice,
)
from waf_dns_inspector.services.export_service import ExportFormat, ExportService
from waf_dns_inspector.services.history_service import Change, HistoryService
from waf_dns_inspector.services.reports import comparison_report, dns_report
from waf_dns_inspector.workers.worker_manager import InspectionController

LAB = Resolver("custom:1", "Lab", "192.0.2.53")
BRANCH = Resolver("custom:2", "Branch", "192.0.2.54")
CLOUDFLARE = PUBLIC_RESOLVERS[0]


def compare(*resolvers):
    return DnsConfig(DnsMode.COMPARE, tuple(ResolverChoice(r) for r in resolvers))


@pytest.fixture
def controller(qapp, sessions, resolver):
    c = InspectionController(sessions, lambda: resolver)
    yield c
    c.shutdown()


@pytest.fixture
def profile(service):
    p = service.create("Example")
    p.domain_text = "\n".join(f"h{i}.example.com" for i in range(4))
    p.settings = ExecutionSettings(0, 5, 1, 0, 0)
    p.dns = DnsConfig(DnsMode.COMPARE, (ResolverChoice(), *compare(LAB, BRANCH).choices))
    service.save(p)
    return p


def run(qtbot, controller, action):
    with qtbot.waitSignal(controller.finished, timeout=10_000) as blocker:
        action()
    return blocker.args[0]


def server_of(call):
    return "" if call[-1].endswith(".") else call[-1]


def test_every_resolver_is_asked_for_every_domain(qtbot, controller, sessions, runner, profile):
    runner.answers["h1.example.com", "192.0.2.53"] = ["10.0.15.1"]
    runner.answers["h2.example.com", "192.0.2.54"] = "Server failed"
    session = run(qtbot, controller, lambda: controller.start(profile))
    results = sessions.results(session.id)
    assert session.summary.total == 12 and session.domain_count == 4
    assert [server_of(c) for c in runner.calls[:3]] == ["", "192.0.2.53", "192.0.2.54"]
    assert [(r.resolver, r.requested_server) for r in results[:3]] == [
        ("System default", ""), ("Lab", "192.0.2.53"), ("Branch", "192.0.2.54"),
    ]  # fmt: skip
    assert (results[3].ips, results[4].ips) == (["10.0.14.10"], ["10.0.15.1"])
    assert results[8].dns_status is DnsStatus.SERVFAIL
    # The address of the asked server is never an answer.
    assert not {ip for r in results for ip in r.ips} & {"192.0.2.53", "192.0.2.54", "10.9.9.9"}


def test_query_delay_covers_all_resolvers_workers_and_retries(qtbot, controller, runner, profile):
    profile.settings = ExecutionSettings(40, 5, 6, 1, 0)
    runner.answers["h0.example.com", "192.0.2.53"] = "Server failed"
    run(qtbot, controller, lambda: controller.start(profile))
    assert len(runner.starts) == 13  # 4 domains x 3 resolvers + 1 retry
    gaps = [b - a for a, b in pairwise(sorted(runner.starts))]
    assert min(gaps) >= 0.030, gaps


@pytest.mark.parametrize("dns", [
    DnsConfig(choices=(ResolverChoice(CLOUDFLARE),)),
    compare(LAB, CLOUDFLARE),
    DnsConfig(choices=(ResolverChoice(Resolver("custom:9", "Office", "8.8.8.8")),)),
])  # fmt: skip
def test_public_servers_need_confirmation(qtbot, controller, sessions, runner, profile, dns):
    profile.dns = dns
    with pytest.raises(ConfirmationRequired):
        controller.start(profile)
    assert runner.calls == [] and sessions.list() == [] and not controller.is_running
    session = run(qtbot, controller, lambda: controller.start(profile, public_confirmed=True))
    results = sessions.results(session.id)
    public = [r.position for r in results if r.requested_server in ("1.1.1.1", "8.8.8.8")]
    calls = len(runner.calls)
    with pytest.raises(ConfirmationRequired):
        controller.retry(session, results, public[:1])
    assert len(runner.calls) == calls


def test_retry_asks_the_same_resolver(qtbot, controller, sessions, runner, profile):
    runner.answers["h2.example.com", "192.0.2.53"] = "Server failed"
    first = run(qtbot, controller, lambda: controller.start(profile))
    results = sessions.results(first.id)
    failed = [r.position for r in results if r.state is LookupState.ERROR]
    assert failed == [7]
    runner.calls.clear()
    runner.answers.clear()
    second = run(qtbot, controller, lambda: controller.retry(first, results, failed))
    assert [server_of(c) for c in runner.calls] == ["192.0.2.53"]
    again = sessions.results(second.id)
    assert again[7].resolver == "Lab" and again[7].state is LookupState.RESOLVED
    assert sessions.results(first.id) == results


def test_cancel_during_a_comparison(qtbot, controller, sessions, runner, profile):
    runner.gate = threading.Event()
    with qtbot.waitSignal(controller.finished, timeout=5000) as done:
        session = controller.start(profile)
        qtbot.waitUntil(lambda: bool(runner.calls))
        controller.cancel()
    assert done.args[0].summary.cancelled == 12
    assert all(r.state is LookupState.CANCELLED for r in sessions.results(session.id))


def test_history_compares_the_same_resolver(qtbot, controller, sessions, runner, profile):
    history = HistoryService(sessions)
    first = run(qtbot, controller, lambda: controller.start(profile))
    runner.answers["h1.example.com", "192.0.2.53"] = ["10.0.15.1"]
    second = run(qtbot, controller, lambda: controller.start(profile))
    found = history.compare(first.id, second.id)
    assert not found.resolvers_differ and found.unchanged == 11
    (row,) = found.rows
    assert (row.domain, row.target.name) == ("h1.example.com", "Lab")
    assert row.changes == (Change.IPS,)

    profile.dns = DnsConfig(choices=(ResolverChoice(LAB),))
    third = run(qtbot, controller, lambda: controller.start(profile))
    only_shared = history.compare(second.id, third.id)
    assert only_shared.resolvers_differ
    assert (only_shared.rows, only_shared.unchanged) == ([], 4)

    profile.dns = DnsConfig(choices=(ResolverChoice(Resolver("custom:3", "C", "192.0.2.55")),))
    fourth = run(qtbot, controller, lambda: controller.start(profile))
    assert len(history.compare(third.id, fourth.id).rows) == 1  # single against single
    with pytest.raises(ValidationError, match="no DNS resolver in common"):
        history.compare(second.id, fourth.id)


def test_exports_of_a_comparison(qtbot, controller, sessions, runner, profile, tmp_path):
    runner.answers["h1.example.com", "192.0.2.53"] = ["10.0.15.1"]
    session = run(qtbot, controller, lambda: controller.start(profile))
    session, results = sessions.get(session.id), sessions.results(session.id)
    exports = ExportService()
    report = comparison_report(session, compare_resolvers(results, session.dns.targets))
    (path,) = exports.export(tmp_path, ExportFormat.XLSX, report)
    book = load_workbook(path)
    rows = list(book["Resolver Comparison"].iter_rows(values_only=True))
    assert len(rows) == 5 and len(rows[0]) == 2 + 3 * 4
    assert rows[0][6] == "Lab (192.0.2.53)\nDNS Status"
    assert rows[1][1] == "Same answer" and "IPs" in rows[2][1]
    assert (rows[2][3], rows[2][7]) == ("10.0.14.10", "10.0.15.1")
    summary = {r[0]: r[1] for r in book["Summary"].iter_rows(values_only=True)}
    assert (summary["Total Domains"], summary["Total Lookups"]) == (4, 12)
    assert summary["Domains with Differences"] == "1 of 4"
    (path,) = exports.export(tmp_path, ExportFormat.CSV, report)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        table = list(csv.DictReader(stream))
    assert table[1]["Lab (192.0.2.53): IP Addresses"] == "10.0.15.1"
    assert table[1]["Analysis Module"] == "Resolver Comparison" and table[1]["Inspection Date"]
    (path,) = exports.export(tmp_path, ExportFormat.TXT, report)
    assert "1 of 4" in path.read_text("utf-8")

    (path,) = exports.export(tmp_path, ExportFormat.CSV, dns_report(session, results))
    with path.open(encoding="utf-8-sig", newline="") as stream:
        table = list(csv.DictReader(stream))
    assert table[1]["DNS Provider"] == "Lab"
    assert table[1]["Requested DNS Server"] == "192.0.2.53"
    assert table[0]["Requested DNS Server"] == "System default"
