"""Repeated domains: looked up once, or once for each line."""

import json

import pytest

from dns_inspector.analysis.dns_comparison import compare_resolvers
from dns_inspector.models.inspection import DomainEntry
from dns_inspector.models.lookup_result import LookupState
from dns_inspector.models.profile import ExecutionSettings, Profile
from dns_inspector.models.resolver import SYSTEM, DnsConfig, Resolver, ResolverChoice
from dns_inspector.platform.command_runner import CommandOutput
from dns_inspector.services.reports import (
    AnalysisData,
    analysis_report,
    comparison_report,
    dns_report,
)
from tests.fixtures import WIN_HEADER, win_error, win_ok
from tests.ui.conftest import context  # noqa: F401


def reply(answer):
    """One answer of a list; the fake runner gives them in turn."""
    if isinstance(answer, str):
        return CommandOutput(WIN_HEADER, win_error("example.com", answer), 0)
    return CommandOutput(win_ok("example.com", *answer), "", 0)


LAB = Resolver("custom:lab", "Lab", "192.0.2.53")
BOTH = DnsConfig.of([ResolverChoice(SYSTEM), ResolverChoice(LAB)])
TEXT = "example.com\nportal.example.com\nEXAMPLE.com\nnot valid"


@pytest.fixture
def run(qtbot, context):  # noqa: F811
    def start(*, once, dns=DnsConfig(), text=TEXT, workers=1):  # noqa: B008
        stored = context.profiles.overview()
        profile = stored[0].profile if stored else context.profiles.create("Example")
        profile.domain_text, profile.dns = text, dns
        profile.settings = ExecutionSettings(0, 5, workers, 0, 0, remove_duplicates=once)
        context.profiles.save(profile)
        with qtbot.waitSignal(context.inspections.finished, timeout=5000):
            session = context.inspections.start(profile)
        return context.history.get(session.id), context.history.results(session.id)

    return start


@pytest.mark.parametrize(
    ("once", "dns", "lookups"),
    [(True, DnsConfig(), 2), (False, DnsConfig(), 3), (True, BOTH, 4), (False, BOTH, 6)],
)
@pytest.mark.parametrize("workers", [1, 4])
def test_number_of_lookups(run, runner, once, dns, lookups, workers):
    session, results = run(once=once, dns=dns, workers=workers)
    assert len(runner.calls) == len(results) == session.summary.total == lookups
    assert session.domain_count == lookups // len(dns.targets)
    assert [r.position for r in results] == list(range(lookups))
    assert [d.original for d in session.domains] == TEXT.split("\n")  # the input is kept


def test_order_and_identity(run):
    _, results = run(once=False, dns=BOTH)
    assert [(r.original, r.occurrence, r.resolver) for r in results] == [
        ("example.com", 1, "System default"), ("example.com", 1, "Lab"),
        ("portal.example.com", 1, "System default"), ("portal.example.com", 1, "Lab"),
        ("EXAMPLE.com", 2, "System default"), ("EXAMPLE.com", 2, "Lab"),
    ]  # fmt: skip
    assert results[4].domain_label == "example.com (2)"


def test_comparison_keeps_every_occurrence(run, runner):
    runner.answers["example.com", "192.0.2.53"] = [
        reply(["10.0.14.1"]), reply(["10.0.99.9"]),
    ]  # fmt: skip
    runner.answers["example.com"] = ["10.0.14.1"]
    session, results = run(once=False, dns=BOTH)
    rows = compare_resolvers(results, session.dns.targets)
    assert [r.label for r in rows] == ["example.com", "portal.example.com", "example.com (2)"]
    assert [bool(r.differences) for r in rows] == [False, False, True]
    table = comparison_report(session, rows).tables[0]
    assert [c.title for c in table.columns[:3]] == ["Domain", "Occurrence", "Differences"]
    assert [row[:2] for row in table.rows] == [
        ["example.com", 1], ["portal.example.com", 1], ["example.com", 2],
    ]  # fmt: skip


def test_report_columns_stay_without_repeats(run):
    session, results = run(once=True, dns=BOTH)
    rows = compare_resolvers(results, session.dns.targets)
    assert [c.title for c in comparison_report(session, rows).tables[0].columns[:2]] == [
        "Domain", "Differences",
    ]  # fmt: skip


def test_retry_repeats_only_the_chosen_occurrence(qtbot, context, run, runner):  # noqa: F811
    runner.answers["example.com"] = [reply(["10.0.14.1"]), reply("Server failed")]
    session, results = run(once=False)
    assert [r.state for r in results] == [
        LookupState.RESOLVED, LookupState.RESOLVED, LookupState.ERROR,
    ]  # fmt: skip
    runner.answers["example.com"] = ["10.0.14.2"]
    calls = len(runner.calls)
    with qtbot.waitSignal(context.inspections.finished, timeout=5000):
        again = context.inspections.retry(session, results, [2])
    assert len(runner.calls) == calls + 1
    after = context.history.results(again.id)
    assert [(r.occurrence, r.ips) for r in after if r.domain == "example.com"] == [
        (1, ["10.0.14.1"]), (2, ["10.0.14.2"]),
    ]  # fmt: skip
    changes = context.history.compare(session.id, again.id)
    assert [row.domain for row in changes.rows] == ["example.com (2)"]
    assert changes.unchanged == 2


def test_analysis_history_and_exports_keep_every_occurrence(context, run, tmp_path):  # noqa: F811
    session, results = run(once=False)
    values = {"addresses": "10.0.14.0/24"}
    rules = context.analyses.create_configuration("internal_waf", None, "Office", values)
    first = context.analyses.apply(session.id, rules)
    assert first.total == 3
    second = context.analyses.apply(session.id, rules)
    compared = context.analyses.compare(first, second)
    assert (compared.unchanged, compared.rows) == (3, [])
    report = dns_report(session, results)
    assert ("Total Domains", 3) in report.facts and len(report.tables[0].rows) == 3
    assert [row[:2] for row in report.csv.rows] == [
        [1, "example.com"], [2, "portal.example.com"], [3, "example.com"],
    ]  # fmt: skip
    data = AnalysisData(first, context.analyses.rows(first))
    assert len(analysis_report(session, data).tables[0].rows) == 3


def test_profiles_and_inspections_from_before_the_setting(context, run):  # noqa: F811
    session, _ = run(once=False)
    with context.storage.db.transaction() as tx:
        for table in ("profiles", "sessions"):
            stored = tx.execute(f"SELECT id, settings_json FROM {table}").fetchall()
            for row in stored:
                values = json.loads(row["settings_json"])
                assert values.pop("remove_duplicates") is False
                tx.execute(
                    f"UPDATE {table} SET settings_json = ? WHERE id = ?",
                    (json.dumps(values), row["id"]),
                )
    assert context.profiles.get(session.profile_id).settings.remove_duplicates
    assert context.history.get(session.id).settings.remove_duplicates


def test_default_and_copy(context):  # noqa: F811
    assert Profile("1", "A").settings.remove_duplicates
    profile = context.profiles.create("Example")
    profile.settings = ExecutionSettings(remove_duplicates=False)
    context.profiles.save(profile)
    assert not context.profiles.duplicate(profile.id).settings.remove_duplicates
    assert DomainEntry(1, "a", None).is_usable is False
