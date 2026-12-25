"""Running right after typing, autosave, and DNS results without any analysis."""

import pytest
from PySide6.QtCore import QMimeData, Qt
from PySide6.QtTest import QTest

from dns_inspector.models.inspection import SessionStatus
from dns_inspector.ui.commands import IS_MAC
from dns_inspector.ui.dialogs.base import NameDialog
from dns_inspector.ui.dialogs.compare_dialog import transition
from dns_inspector.ui.pages.workspace_page import RESULTS
from dns_inspector.ui.table_models.results_model import COLUMN_INDEX, COLUMNS
from tests.ui.test_app import answer_dialog, press, texts_in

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
    assert stored.summary.total == 2


def test_run_key_works_right_after_pasting(qtbot, window, context):
    create_profile(window)
    paste(window.workspace.configuration.domains, TWO)
    if IS_MAC:  # the native menu bar receives the keys there, not the window
        actions = [a for m in window._menu_bar.actions() for a in m.menu().actions()]
        next(a for a in actions if a.text() == "Run NSLookup").trigger()
    else:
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
    from dns_inspector.core.errors import StorageError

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
    from dns_inspector.core.errors import StorageError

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


@pytest.fixture
def finished(qtbot, window, context, runner, profile):
    runner.answers.update(
        {"h1.example.com": "Non-existent domain", "h2.example.com": "Server failed"}
    )
    window.open_profile(profile.id)
    window.workspace.run()
    finish(qtbot, window, context)
    return window.workspace.results.dns


def test_dns_results_need_no_analysis(qtbot, window, context, finished, runner):
    page = finished
    assert page.filter.index(1, COLUMN_INDEX["dns"]).data() == "NXDOMAIN"
    assert {name: value.text() for name, value in page.metrics.values.items()} == {
        "Total Domains": "6", "Completed": "6", "Resolved": "4", "Unresolved": "1", "Errors": "1",
    }  # fmt: skip
    titles = " ".join(c.title for c in COLUMNS)
    assert "WAF" not in titles and "Subnet" not in titles
    page.table.selectRow(0)
    page.open_details()
    texts = " ".join(texts_in(page.details))
    assert "Resolved" in texts and "rule" not in texts
    assert page.failed_positions() == [2]
    runner.answers["h2.example.com"] = ["10.0.14.9"]
    window.workspace.retry(page.failed_positions())
    finish(qtbot, window, context)
    values = page.metrics.values
    assert (values["Errors"].text(), values["Resolved"].text()) == ("0", "5")


def test_history_shows_dns_counts_and_changes(qtbot, window, context, runner, finished):
    history = window.workspace.history
    window.workspace.show_tab(2)
    row = {c.title: c.text(history.model.rows[0]) for c in history.model.columns}
    assert (row["Resolved"], row["Unresolved"], row["Errors"]) == ("4", "1", "1")
    runner.answers["h0.example.com"] = "Non-existent domain"
    window.workspace.run()
    finish(qtbot, window, context)
    newer, older = context.history.list()
    assert older.status is SessionStatus.COMPLETED
    comparison = context.history.compare(older.id, newer.id)
    assert [transition(r) for r in comparison.rows] == ["Resolved → NXDOMAIN"]
