"""Web addresses from the profile or a file to nslookup, results, history and exports."""

import json

import pytest
from openpyxl import Workbook

from dns_inspector.analysis.dns_comparison import compare_resolvers
from dns_inspector.analysis.side_by_side import compare_side_by_side, describe_resolvers
from dns_inspector.models.profile import ExecutionSettings
from dns_inspector.models.resolver import SYSTEM, DnsConfig, Resolver, ResolverChoice
from dns_inspector.services.export_service import ExportFormat
from dns_inspector.services.import_service import is_domain, read_table
from dns_inspector.services.reports import comparison_report, dns_report, side_by_side_report
from tests.ui.conftest import context  # noqa: F401

LAB = Resolver("custom:lab", "Lab", "192.0.2.53")
BOTH = DnsConfig.of([ResolverChoice(SYSTEM), ResolverChoice(LAB)])
TEXT = (
    "https://example.com/login?token=s3cret\nhttps://example.com/admin#s3cret\nexample.com\n"
    "https://me:s3cret@other.example.com/\nhttps://api.example.com:8443/v1/s3cret"
)


@pytest.fixture
def run(qtbot, context):  # noqa: F811
    def start(*, once=False, normalize=True, text=TEXT):
        profile = context.profiles.create("Example")
        profile.domain_text, profile.dns = text, BOTH
        profile.settings = ExecutionSettings(
            0, 5, 1, 0, 0, remove_duplicates=once, normalize_urls=normalize
        )
        context.profiles.save(profile)
        with qtbot.waitSignal(context.inspections.finished, timeout=5000):
            session = context.inspections.start(profile)
        return context.history.get(session.id), context.history.results(session.id)

    return start


@pytest.mark.parametrize(("once", "names"), [(True, 2), (False, 4)])
def test_only_host_names_reach_nslookup(run, runner, once, names):
    _, results = run(once=once)
    assert len(runner.calls) == len(results) == names * 2
    assert set(runner.domains) == {"example.com", "api.example.com"}
    sent = json.dumps([list(map(str, call)) for call in runner.calls])
    for part in ("s3cret", "http", "8443", "login", "me:"):
        assert part not in sent


def test_occurrences_stay_apart(run):
    session, results = run()
    rows = compare_side_by_side(results, session.dns.targets)
    assert [r.label for r in rows] == [
        "example.com", "example.com (2)", "example.com (3)", "api.example.com",
    ]  # fmt: skip
    assert [r.original for r in rows] == [
        "https://example.com/…", "https://example.com/…", "example.com",
        "https://api.example.com:8443/…",
    ]  # fmt: skip


def test_retry_keeps_the_occurrence(qtbot, context, run, runner):  # noqa: F811
    session, results = run()
    before = len(runner.calls)
    with qtbot.waitSignal(context.inspections.finished, timeout=5000):
        again = context.inspections.retry(session, results, [2])
    assert len(runner.calls) == before + 1
    assert context.history.results(again.id)[2].domain_label == "example.com (2)"


@pytest.mark.parametrize("fmt", list(ExportFormat))
def test_nothing_secret_is_stored_or_exported(context, run, tmp_path, fmt):  # noqa: F811
    session, results = run()
    rows = compare_side_by_side(results, session.dns.targets)
    reports = [
        dns_report(session, results),
        comparison_report(session, compare_resolvers(results, session.dns.targets)),
        side_by_side_report(session, rows, describe_resolvers(session.dns, results)),
    ]
    assert "s3cret" not in repr(reports) and "s3cret" not in repr((session, results))
    assert "https://example.com/…" in repr(reports)
    for report in reports:
        for path in context.exports.export(tmp_path, fmt, report):
            assert b"s3cret" not in path.read_bytes()
    log = context.storage.layout.logs / "app.log"
    assert not log.exists() or "s3cret" not in log.read_text("utf-8")
    # The profile keeps what was typed.
    assert context.profiles.overview()[0].profile.domain_text == TEXT


def test_switched_off(run, runner):
    session, results = run(normalize=False)
    assert runner.domains == ["example.com", "example.com"] and len(results) == 2
    assert sum(d.domain is None for d in session.domains) == 4


def test_setting_is_stored_and_missing_means_on(context):  # noqa: F811
    profile = context.profiles.create("Example")
    profile.domain_text = "https://a.example.com/x\nb.example.com"
    context.profiles.save(profile)
    assert context.profiles.get(profile.id).domain_count == 2
    profile.settings = ExecutionSettings(normalize_urls=False)
    context.profiles.save(profile)
    stored = context.profiles.get(profile.id)
    assert not stored.settings.normalize_urls and stored.domain_count == 1
    assert not context.profiles.duplicate(profile.id).settings.normalize_urls
    old = {k: v for k, v in ExecutionSettings().to_dict().items() if k != "normalize_urls"}
    assert ExecutionSettings(**old).normalize_urls


@pytest.mark.parametrize("name", ["hosts.xlsx", "hosts.csv", "hosts.txt"])
def test_files_with_addresses(tmp_path, name):
    values = ["https://a.example.com/x?p=1", "b.example.com:443", "C.example.com"]
    path = tmp_path / name
    if name.endswith(".xlsx"):
        book = Workbook()
        for value in ["Address", *values]:
            book.active.append([value])
        book.save(path)
    else:
        path.write_text("\n".join(["Address", *values]), "utf-8")
    table = read_table(path)
    column = table.guess_column(is_domain)
    assert table.values(column, table.guess_header(column, is_domain)) == values
