"""Running right after typing, autosave, and inspections without WAF subnets."""

import csv

import pytest
from openpyxl import load_workbook
from PySide6.QtCore import QMimeData, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel

from tests.ui.test_app import answer_dialog, press
from waf_dns_inspector.models.inspection import SessionStatus
from waf_dns_inspector.models.lookup_result import DnsStatus, WafStatus
from waf_dns_inspector.models.profile import ExecutionSettings
from waf_dns_inspector.models.resolver import (
    SYSTEM,
    DnsConfig,
    DnsMode,
    Resolver,
    ResolverChoice,
)
from waf_dns_inspector.services.export_service import ExportFormat
from waf_dns_inspector.ui.dialogs.base import NameDialog
from waf_dns_inspector.ui.pages.workspace_page import RESULTS
from waf_dns_inspector.ui.table_models.results_model import COLUMN_INDEX

TWO = "a.example.com\r\nb.example.com"


def create_profile(window, name="New"):
    def fill(dialog):
        assert isinstance(dialog, NameDialog)
        dialog.input.setText(name)
        dialog.submit_button.click()

    answer_dialog(fill)
    window.profiles.new_button.click()


def paste(editor, text):
    data = QMimeData()
    data.setText(text)
    editor.insertFromMimeData(data)


def finish(qtbot, window, context):
    qtbot.waitUntil(lambda: not context.inspections.is_running, timeout=10_000)
    qtbot.waitUntil(lambda: not window.workspace.results._live)


# Before the analysis (250 ms), between it and autosave (600 ms), and after autosave.
@pytest.mark.parametrize("wait_ms", [0, 350, 900])
def test_new_profile_runs_at_any_moment_after_pasting(qtbot, window, context, wait_ms):
    create_profile(window)
    paste(window.workspace.configuration.domains, TWO)
    qtbot.wait(wait_ms)
    qtbot.mouseClick(window.workspace.run_button, Qt.MouseButton.LeftButton)
    assert context.inspections.is_running, "the run did not start"
    assert window.workspace.current_tab == RESULTS
    stored = context.history.list()[0]
    assert (stored.summary.total, stored.has_subnets) == (2, False)


def test_run_key_works_right_after_pasting(qtbot, window, context):
    create_profile(window)
    paste(window.workspace.configuration.domains, TWO)
    window.activateWindow()
    assert QTest.qWaitForWindowActive(window)
    qtbot.keyClick(window, Qt.Key.Key_F5)
    assert context.inspections.is_running


def test_autosave_stores_edits_by_itself(qtbot, window, context, profile):
    window.open_profile(profile.id)
    page = window.workspace.configuration
    page.domains.setPlainText("typed.example.com")
    page.spins["workers"].setValue(3)
    qtbot.waitUntil(
        lambda: context.profiles.get(profile.id).domain_text == "typed.example.com", timeout=3000
    )
    assert context.profiles.get(profile.id).settings.workers == 3


def test_edits_survive_a_failed_save(window, context, profile, monkeypatch):
    from waf_dns_inspector.core.errors import StorageError

    window.open_profile(profile.id)
    page = window.workspace.configuration
    page.domains.setPlainText("typed.example.com")

    def fail(_):
        raise StorageError("disk full")

    with monkeypatch.context() as patch:
        patch.setattr(context.profiles, "save", fail)
        answer_dialog(lambda dialog: dialog.reject())
        assert not page.flush()
    assert page.flush()
    assert context.profiles.get(profile.id).domain_text == "typed.example.com"


def test_closing_asks_when_the_last_save_fails(window, context, profile, monkeypatch):
    from waf_dns_inspector.core.errors import StorageError

    window.open_profile(profile.id)
    window.workspace.configuration.domains.setPlainText("typed.example.com")

    def fail(_):
        raise StorageError("disk full")

    with monkeypatch.context() as patch:
        patch.setattr(context.profiles, "save", fail)
        answer_dialog(lambda error: (answer_dialog(press("Cancel")), error.reject()))
        assert not window.close()
    assert window.close()
    assert context.profiles.get(profile.id).domain_text == "typed.example.com"


def test_opening_the_same_profile_keeps_pending_edits(window, context, profile):
    """The "View" action of a message opens the profile that is being edited."""
    window.open_profile(profile.id)
    window.workspace.configuration.domains.setPlainText("typed.example.com")
    window.open_profile(profile.id)
    assert window.workspace.configuration.domains.toPlainText() == "typed.example.com"
    assert context.profiles.get(profile.id).domain_text == "typed.example.com"


@pytest.mark.parametrize(
    "subnets", ["not-a-subnet", "10.0.0.5/24", "10.0.14.0/24\n10.0.0.256", ","]
)
def test_invalid_subnets_are_refused(window, context, subnets):
    create_profile(window)
    page = window.workspace.configuration
    paste(page.domains, TWO)
    paste(page.subnets, subnets)
    said = answer_dialog(press("Close"))
    window.workspace.run()
    assert any("Fix the subnet on line" in text for text in said)
    assert not context.inspections.is_running and not context.history.list()


@pytest.mark.parametrize("subnets", ["", "  \n\n", "# to be filled in"])
def test_subnets_are_optional(qtbot, window, context, runner, profile, subnets):
    profile.subnet_text = subnets
    context.profiles.save(profile)
    window.open_profile(profile.id)
    assert "WAF status is not evaluated" in window.workspace.configuration.subnet_status.text()
    window.workspace.run()
    finish(qtbot, window, context)
    results = window.workspace.results.model.results
    assert {r.waf_status for r in results} == {WafStatus.NOT_EVALUATED}
    assert all(r.ips and r.dns_status is DnsStatus.RESOLVED for r in results)


@pytest.fixture
def dns_only(qtbot, window, context, runner, profile):
    runner.answers.update(
        {"h1.example.com": "Non-existent domain", "h2.example.com": "Server failed"}
    )
    profile.subnet_text = ""
    context.profiles.save(profile)
    window.open_profile(profile.id)
    window.workspace.run()
    finish(qtbot, window, context)
    return window.workspace.results


def test_dns_only_results_page(qtbot, window, context, runner, dns_only):
    page = dns_only
    for row in range(6):
        assert page.filter.index(row, COLUMN_INDEX["waf"]).data() == "Not Evaluated"
    assert page.filter.index(1, COLUMN_INDEX["dns"]).data() == "NXDOMAIN"
    shown = {n: page.metrics[n].text() for n, c in page.metric_cells.items() if c.isVisible()}
    assert shown == {
        "Total Domains": "6", "Completed": "6", "Resolved": "4", "Unresolved": "1", "Errors": "1",
    }  # fmt: skip
    assert page.table.isColumnHidden(COLUMN_INDEX["subnet"])
    assert "DNS only" in page.context_line.text() and "not evaluated" in page.note.text()
    page.status_actions[WafStatus.ERROR].setChecked(True)
    assert [r.domain for r in page.filter.visible_results()] == ["h2.example.com"]
    page.clear_filters()
    page.table.selectRow(0)
    page._open_details()
    texts = [w.text() for w in page.details.findChildren(QLabel)]
    assert "Not Evaluated" in texts and "no matching subnet" not in texts
    # A failed lookup can still be retried, although its WAF status is not "Error".
    assert page.failed_positions() == [2]
    runner.answers["h2.example.com"] = ["10.0.14.9"]
    window.workspace.retry(page.failed_positions())
    finish(qtbot, window, context)
    assert page.metrics["Errors"].text() == "0" and page.metrics["Resolved"].text() == "5"


def test_view_adapts_when_switching_between_kinds(qtbot, window, context, profile, dns_only):
    first = context.history.list()[0]
    window.workspace.configuration.subnets.setPlainText("10.0.14.0/24")
    window.workspace.run()
    finish(qtbot, window, context)
    page = window.workspace.results
    assert (
        page.metric_cells["Matched"].isVisible() and not page.metric_cells["Resolved"].isVisible()
    )
    assert not page.table.isColumnHidden(COLUMN_INDEX["subnet"])
    window.workspace.show_session(first)
    assert not page.metric_cells["Matched"].isVisible()
    second = next(s for s in context.history.list() if s.id != first.id)
    comparison = context.history.compare(first.id, second.id)
    # The same answers: adding subnets is not a change of the domains.
    assert comparison.rows == [] and comparison.evaluation_differs


def test_dns_only_history_and_changes(qtbot, window, context, runner, dns_only):
    history = window.workspace.history
    window.workspace.show_tab(2)
    cells = [history.model.index(0, c).data() for c in range(history.model.columnCount())]
    titles = [c.title for c in history.model.columns]
    row = dict(zip(titles, cells, strict=True))
    assert row["Matched"] == "—" and row["Resolved"] == "4" and row["Errors"] == "1"
    assert not history.table.isColumnHidden(titles.index("Resolved"))
    runner.answers["h0.example.com"] = "Non-existent domain"
    window.workspace.run()
    finish(qtbot, window, context)
    newer, older = context.history.list()
    assert older.status is SessionStatus.COMPLETED
    from waf_dns_inspector.ui.dialogs.compare_dialog import transition

    comparison = context.history.compare(older.id, newer.id)
    assert [transition(r) for r in comparison.rows] == ["Resolved → NXDOMAIN"]


def test_dns_only_exports(tmp_path, context, dns_only):
    session = context.history.get(dns_only.session.id)
    results = context.history.results(session.id)
    export = context.exports.export
    book = load_workbook(export(tmp_path, ExportFormat.XLSX, session, results)[0])
    assert "Not Matched & Mixed" not in book.sheetnames
    summary = {row[0].value: row[1].value for row in book["Summary"].iter_rows()}
    assert summary["Internal WAF Status"] == "Not Evaluated"
    assert summary["Configured WAF Subnets"] == "None"
    assert (summary["Resolved Count"], summary["Error Count"]) == (4, 1)
    assert "Matched Count" not in summary
    with export(tmp_path, ExportFormat.CSV, session, results)[0].open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert {r["Internal WAF Status"] for r in rows} == {"Not Evaluated"}
    assert rows[0]["IP to Subnet"] == "10.0.14.10 -> not evaluated"
    text = export(tmp_path, ExportFormat.TXT, session, results)[0].read_text("utf-8")
    assert "was not evaluated" in text and "no matching subnet" not in text


def test_dns_only_resolver_comparison(qtbot, window, context, runner, profile):
    runner.answers["h1.example.com", "192.0.2.53"] = "Non-existent domain"
    profile.subnet_text, profile.settings = "", ExecutionSettings(0, 5, 2, 0, 0)
    lab = Resolver("custom:1", "Lab", "192.0.2.53")
    profile.dns = DnsConfig(DnsMode.COMPARE, (ResolverChoice(SYSTEM), ResolverChoice(lab)))
    context.profiles.save(profile)
    window.open_profile(profile.id)
    window.workspace.run()
    finish(qtbot, window, context)
    rows = window.workspace.results.comparison.rows
    assert [r.text for r in rows[:2]] == ["Same answer", "DNS status, IPs"]
