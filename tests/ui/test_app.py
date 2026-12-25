"""The application as a user drives it, with a fake nslookup."""

import threading

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPushButton

from waf_dns_inspector.models.lookup_result import WafStatus
from waf_dns_inspector.services.export_service import ExportFormat
from waf_dns_inspector.ui.dialogs.base import NameDialog
from waf_dns_inspector.ui.dialogs.compare_dialog import CompareDialog
from waf_dns_inspector.ui.dialogs.import_dialog import ImportDialog
from waf_dns_inspector.ui.dialogs.storage_dialog import StorageDialog
from waf_dns_inspector.ui.main_window import HISTORY, PROFILES, SETTINGS, WORKSPACE
from waf_dns_inspector.ui.pages.workspace_page import CONFIGURATION, RESULTS
from waf_dns_inspector.ui.table_models.results_model import COLUMN_INDEX
from waf_dns_inspector.ui.themes.theme import theme
from waf_dns_inspector.ui.themes.tokens import DARK, LIGHT


def answer_dialog(action):
    """Run `action(dialog)` once a modal dialog is open; collects what it said."""
    seen = []

    def act():
        dialog = QApplication.activeModalWidget()
        if dialog is None:
            QTimer.singleShot(20, act)
            return
        seen.extend(w.text() for w in dialog.findChildren(QLabel))
        action(dialog)

    QTimer.singleShot(0, act)
    return seen


def press(text):
    def act(dialog):
        next(b for b in dialog.findChildren(QPushButton) if b.text() == text).click()

    return act


def run_all(qtbot, window, context):
    with qtbot.waitSignal(context.inspections.finished, timeout=10_000):
        window.workspace.run()
    qtbot.waitUntil(lambda: not window.workspace.results._live)


def test_create_profile_opens_configuration(qtbot, window, context):
    assert window.profiles.view == 1  # empty state

    def fill(dialog):
        assert isinstance(dialog, NameDialog)
        dialog.submit_button.click()
        assert dialog.error.text() == "Enter a profile name"
        dialog.input.setText("My WAF")
        dialog.submit_button.click()

    answer_dialog(fill)
    window.profiles.new_button.click()
    assert window.pages.currentIndex() == WORKSPACE
    assert window.workspace.current_tab == CONFIGURATION
    assert context.profiles.overview()[0].profile.name == "My WAF"


def test_duplicate_name_is_explained(qtbot, window, context, profile):
    dialog = NameDialog(window, "New", "Create", context.profiles.create, "EXAMPLE")
    qtbot.addWidget(dialog)
    dialog.submit_button.click()
    assert "already exists" in dialog.error.text()
    assert dialog.result() != QDialog.DialogCode.Accepted


def test_profile_list_actions(qtbot, window, context, profile):
    window.navigate(PROFILES)
    window.profiles.duplicate(profile)
    assert len(window.profiles.rows) == 2
    window.profiles.search.setText("copy")
    assert len(window.profiles.rows) == 1
    window.profiles.search.setText("zzz")
    assert window.profiles.view == 2
    window.profiles.search.clear()
    said = answer_dialog(press("Cancel"))
    window.profiles.delete(profile)
    assert any("deleted permanently" in text for text in said)
    assert len(window.profiles.rows) == 2
    answer_dialog(press("Delete Profile"))
    window.profiles.delete(profile)
    assert len(window.profiles.rows) == 1


def test_keyboard_opens_profile(qtbot, window, profile):
    window.navigate(PROFILES)
    row = window.profiles.rows[0]
    row.setFocus()
    qtbot.keyClick(row, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: window.pages.currentIndex() == WORKSPACE)


def test_every_button_is_reachable_and_named(window):
    buttons = window.findChildren(QPushButton)
    assert buttons
    for button in buttons:
        name = button.text() or button.accessibleName() or button.toolTip()
        assert name, "button without a name"
        assert button.focusPolicy() & Qt.FocusPolicy.TabFocus


def test_configuration_is_saved_and_reloaded(qtbot, window, context, profile):
    window.open_profile(profile.id)
    page = window.workspace.configuration
    page.domains.setPlainText("A.example.com\na.example.com\nbad entry")
    page.subnets.setPlainText("10.0.0.5/24")
    page.dns_custom.setChecked(True)
    page.dns_server.setText("nonsense")
    page.spins["workers"].setValue(4)
    qtbot.waitUntil(lambda: "1 duplicate " in page.domain_stats.text())
    assert "1 invalid" in page.domain_stats.text()
    assert "host bits" in page.subnet_status.text()
    assert page.dns_error.text()
    window.navigate(PROFILES)
    stored = context.profiles.get(profile.id)
    assert stored.domain_text.endswith("bad entry") and stored.settings.workers == 4
    window.open_profile(profile.id)
    assert page.dns_server.text() == "nonsense" and page.dns_custom.isChecked()
    page.remove_duplicates()
    assert page.domains.toPlainText() == "A.example.com\nbad entry"


def test_edits_do_not_leak_between_profiles(window, context, profile):
    other = context.profiles.create("Other")
    window.open_profile(profile.id)
    window.workspace.configuration.domains.setPlainText("edited.example.com")
    window.open_profile(other.id)
    assert context.profiles.get(profile.id).domain_text == "edited.example.com"
    window.navigate(PROFILES)
    assert context.profiles.get(other.id).domain_text == ""


def test_invalid_configuration_explains_itself(window, context, profile):
    window.open_profile(profile.id)
    window.workspace.configuration.subnets.setPlainText("")
    said = answer_dialog(press("Close"))
    window.workspace.run()
    assert any("at least one Internal WAF subnet" in t for t in said)
    assert not context.inspections.is_running


def test_run_shows_results_filters_and_details(qtbot, window, context, runner, profile):
    runner.answers |= {
        "h1.example.com": ["10.0.15.21"],
        "h2.example.com": ["10.0.14.43", "10.0.15.21"],
        "h3.example.com": "Server failed",
    }
    window.open_profile(profile.id)
    run_all(qtbot, window, context)
    assert window.workspace.current_tab == RESULTS
    page = window.workspace.results
    assert [page.metrics[k].text() for k in ("Matched", "Not Matched", "Mixed", "Errors")] == [
        "3", "1", "1", "1",
    ]  # fmt: skip
    page.search.setText("10.0.15.21")
    assert page.filter.rowCount() == 2
    page.status_actions[WafStatus.MIXED].setChecked(True)
    assert [r.domain for r in page.filter.visible_results()] == ["h2.example.com"]
    page.search.setText("nothing")
    assert page._table_stack.currentIndex() == 1
    page.clear_filters()
    assert page.filter.rowCount() == 6

    page.table.selectRow(2)
    qtbot.keyClick(page.table, Qt.Key.Key_Return)
    assert page.details.isVisible() and page.details.result.domain == "h2.example.com"
    page.details.copy_raw.click()
    assert "10.0.15.21" in QGuiApplication.clipboard().text()
    page.table.selectRow(0)
    assert page.details.result.domain == "h0.example.com"
    window._escape()
    assert not page.details.isVisible()

    page.table.selectAll()
    page.copy_domains()
    assert len(QGuiApplication.clipboard().text().split("\n")) == 6
    page.table.sortByColumn(COLUMN_INDEX["no"], Qt.SortOrder.DescendingOrder)
    assert page.filter.result_at(0).domain == "h5.example.com"

    runner.answers.clear()
    with qtbot.waitSignal(context.inspections.finished):
        page.retry_button.click()
    qtbot.waitUntil(lambda: page.metrics["Errors"].text() == "0")
    assert len(context.history.list(profile.id)) == 2


def test_live_controls(qtbot, window, context, runner, profile):
    runner.gate = threading.Event()
    window.open_profile(profile.id)
    window.workspace.run()
    space, page = window.workspace, window.workspace.results
    assert space.pause_button.isVisible() and not space.run_button.isVisible()
    assert page.progress_panel.isVisible() and window.running.isVisible()
    qtbot.waitUntil(lambda: page.model.results[0].waf_status is WafStatus.RUNNING)
    space.pause_button.click()
    assert space.pause_button.text() == "Resume"
    assert page.progress_state.text().startswith("Paused")
    space.pause_button.click()
    window.navigate(SETTINGS)  # leaving and returning keeps the live view
    window._show_running()
    assert page.progress_panel.isVisible()
    with qtbot.waitSignal(context.inspections.finished):
        space.cancel_button.click()
    qtbot.waitUntil(lambda: space.run_button.isVisible())
    assert not page.progress_panel.isVisible()
    assert page.retry_button.isEnabled()


def test_results_appear_before_the_run_ends(qtbot, window, context, runner, profile):
    runner.delay = 0.05
    window.open_profile(profile.id)
    window.workspace.run()
    page = window.workspace.results
    qtbot.waitUntil(lambda: page.model.results[0].waf_status is WafStatus.MATCHED)
    assert context.inspections.is_running
    assert page.model.results[5].waf_status is WafStatus.PENDING


def test_history_view_compare_delete(qtbot, window, context, runner, profile, monkeypatch):
    window.open_profile(profile.id)
    run_all(qtbot, window, context)
    runner.answers["h1.example.com"] = ["10.0.15.1"]
    run_all(qtbot, window, context)
    window.navigate(HISTORY)
    page = window.history
    assert page.model.rowCount() == 2
    page.table.selectAll()
    assert page.compare_button.isEnabled() and not page.view_button.isEnabled()
    opened = []
    monkeypatch.setattr(CompareDialog, "exec", lambda self: opened.append(self))
    page.compare_button.click()
    row = opened[0].model.rows[0]
    assert (len(opened[0].model.rows), row.domain) == (1, "h1.example.com")
    assert opened[0].model.index(0, 1).data() == "Matched → Not Matched"
    page.table.selectRow(1)
    page.view_button.click()
    assert window.workspace.results.metrics["Matched"].text() == "6"
    window.navigate(HISTORY)
    page.table.selectRow(1)
    answer_dialog(press("Delete"))
    page.delete_button.click()
    assert page.model.rowCount() == 1


def test_export_from_results(qtbot, window, context, profile):
    window.open_profile(profile.id)
    run_all(qtbot, window, context)
    page = window.workspace.results
    page.search.setText("h1.")
    page.export(ExportFormat.CSV, filtered=True)
    folder = context.storage.layout.exports / "Example"
    qtbot.waitUntil(lambda: any(p.stat().st_size for p in folder.glob("*.csv")), timeout=5000)
    qtbot.waitUntil(window._toast.isVisible)
    text = next(folder.glob("*.csv")).read_text("utf-8-sig")
    assert "h1.example.com" in text and "h2.example.com" not in text


def test_import_dialog(qtbot, window, tmp_path):
    path = tmp_path / "d.csv"
    path.write_text("No,Host\n1,a.example.com\n2,a.example.com\n3,bad host\n")
    dialog = ImportDialog(window, path, has_existing=True)
    qtbot.addWidget(dialog)
    qtbot.waitUntil(dialog.import_button.isEnabled)
    assert dialog.column.currentIndex() == 1 and dialog.header.isChecked()
    assert "1 unique domain, 1 duplicate, 1 invalid" in dialog.status.text()
    assert dialog.values == ["a.example.com", "a.example.com", "bad host"]
    broken = tmp_path / "x.xlsx"
    broken.write_bytes(b"nope")
    dialog = ImportDialog(window, broken, has_existing=False)
    qtbot.addWidget(dialog)
    qtbot.waitUntil(lambda: "damaged" in dialog.status.text())
    assert not dialog.import_button.isEnabled()


def test_theme_switch(window, context):
    window.navigate(SETTINGS)
    window.settings.theme_buttons["dark"].click()
    assert theme().palette is DARK and context.settings.values.theme == "dark"
    window.settings.theme_buttons["light"].click()
    assert theme().palette is LIGHT


def test_column_choice_is_remembered(qtbot, window, context, profile):
    window.workspace.results.set_column_visible("cname", False)
    assert window.workspace.results.table.isColumnHidden(COLUMN_INDEX["cname"])
    assert context.settings.values.hidden_columns == ["cname"]


def test_restore_replaces_the_open_profile(window, context, profile):
    backup = context.storage.db.backup()
    window.open_profile(profile.id)
    window.workspace.configuration.domains.setPlainText("later.example.com")
    answer_dialog(press("Restore"))
    window.settings.restore(backup)
    window.navigate(PROFILES)
    assert "h0.example.com" in context.profiles.get(profile.id).domain_text


def test_move_storage(window, context, profile, tmp_path):
    answer_dialog(press("Change Folder"))
    window.settings.move_storage(tmp_path / "new place")
    assert window.settings.folder.text() == str(tmp_path / "new place")
    window.navigate(PROFILES)
    assert len(window.profiles.rows) == 1


@pytest.mark.parametrize("size", [(1000, 640), (1920, 1080)])
def test_window_sizes(window, profile, size):
    window.open_profile(profile.id)
    window.resize(*size)
    assert (window.width(), window.height()) == size
    assert window.minimumSizeHint().width() <= 1000


def test_close_during_run_asks_first(qtbot, window, context, runner, profile):
    runner.gate = threading.Event()
    window.open_profile(profile.id)
    window.workspace.run()
    answer_dialog(press("Cancel"))
    assert not window.close()
    answer_dialog(press("Cancel Inspection and Close"))
    assert window.close()


def test_storage_dialog_warns_about_cloud_folders(qtbot, qapp, tmp_path):
    dialog = StorageDialog(tmp_path / "OneDrive" / "Desktop" / "WAF DNS Inspector")
    qtbot.addWidget(dialog)
    assert not dialog._cloud.isHidden() and "OneDrive" in dialog._cloud.text.text()


def test_large_list_stays_responsive(qtbot, window, context, profile):
    """10,000 rows: opening, filtering and sorting stay well under a second."""
    import time

    from waf_dns_inspector.models.lookup_result import IpMatch, LookupResult

    page = window.workspace.results
    rows = [
        LookupResult(i, f"h{i}", f"h{i}.example.com", WafStatus.MATCHED, ips=[IpMatch("10.0.14.1")])
        for i in range(10_000)
    ]
    for action in (
        lambda: page.model.set_results(rows),
        lambda: page.search.setText("h99"),
        lambda: page.search.clear(),
        lambda: page.table.sortByColumn(1, Qt.SortOrder.DescendingOrder),
        lambda: page._refresh_totals(),
    ):
        began = time.perf_counter()
        action()
        assert time.perf_counter() - began < 1.0


def test_user_text_is_never_markup(qtbot, window, context, tmp_path):
    hostile = '<img src="//198.51.100.1/x">'
    context.profiles.create(hostile)
    window.navigate(PROFILES)
    tips = [w.toolTip() for w in window.profiles.rows[0].findChildren(QLabel)]
    path = tmp_path / "x.csv"
    path.write_text(f"{hostile}\na.example.com\n")
    dialog = ImportDialog(window, path, has_existing=False)
    qtbot.addWidget(dialog)
    qtbot.waitUntil(dialog.import_button.isEnabled)
    dialog.header.setChecked(False)
    index = dialog.preview.model().index(0, 0)
    assert hostile in index.data()
    tips.append(index.data(Qt.ItemDataRole.ToolTipRole))
    assert any("&lt;img" in t for t in tips)
    assert not any("<img" in t for t in tips)
    for text in window.profiles.rows[0].findChildren(QLabel):
        assert text.textFormat() is Qt.TextFormat.PlainText or not text.text()
