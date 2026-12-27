"""Backup History: list, preview, comparison, export, deleting and restoring."""

import time
from datetime import datetime, timedelta

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QFileDialog

from dns_inspector.core.errors import AppError
from dns_inspector.models.hosts_backup import BackupKind, Integrity
from dns_inspector.platform import hosts_file, hosts_writer
from dns_inspector.platform.hosts_writer import WriteResult, write_checked
from dns_inspector.ui.components import hosts_history
from dns_inspector.ui.components.hosts_history import PARSED, RAW_TEXT
from dns_inspector.ui.dialogs.hosts_compare_dialog import HostsCompareDialog, RestoreDialog
from dns_inspector.ui.pages.hosts_page import BACKUPS, ENTRIES
from tests.ui.hosts_text import MAP, save
from tests.ui.test_app import answer_dialog, press, texts_in

NEW = "192.0.2.10 h0.example.com # test\n192.0.2.77 new.example.com\n"


@pytest.fixture
def history(qtbot, page, context, hosts_path):
    """One manual backup of MAP; the file has other content now."""
    context.hosts.backup()
    save(hosts_path, NEW)
    qtbot.waitUntil(lambda: page.document.text == NEW)
    page.show_view(BACKUPS)
    qtbot.waitUntil(lambda: len(page.history.model.rows) == 1)
    shows(qtbot, page.history, MAP)  # the newest backup needs no click
    return page.history


def shows(qtbot, history, text):
    qtbot.waitUntil(lambda: history.preview.is_showing and history.preview.raw.content == text)


def click(qtbot, history, row):
    place = history.table.visualRect(history.filter.index(row, 1)).center()
    qtbot.mouseClick(history.table.viewport(), Qt.MouseButton.LeftButton, pos=place)


def add_old(context, stamp, text):
    path = context.hosts.backups.folder / f"hosts_{stamp}_000000.txt"
    path.write_bytes(text.encode())
    return path


def refresh(qtbot, history, count):
    history.refresh()
    qtbot.waitUntil(lambda: len(history.model.rows) == count)


def restore(qtbot, page, action):
    seen = answer_dialog(action)
    page.history.restore_button.click()
    qtbot.waitUntil(lambda: bool(seen))
    qtbot.waitUntil(lambda: not page.saving)
    return seen


def test_empty_history(qtbot, page):
    page.show_view(BACKUPS)
    qtbot.waitUntil(lambda: not page.history._loading)
    assert page.history.empty.title.text() == "No backups yet"
    assert page.history.empty.isVisible() and not page.history.splitter.isVisible()
    assert not page.history.restore_button.isEnabled()
    assert not page.undo_button.isVisible()  # they belong to the two editing views


def test_new_backups_appear_by_themselves(qtbot, page, context):
    page.show_view(BACKUPS)
    page.backup_button.click()
    qtbot.waitUntil(lambda: len(page.history.model.rows) == 1)
    row = [page.history.table.model().index(0, c).data() for c in range(4)]
    assert row[1:] == ["Manual", "3", f"{len(MAP)} B"]
    shows(qtbot, page.history, MAP)


def test_search_and_filters(qtbot, history, context):
    context.hosts.backup(BackupKind.AUTO)
    add_old(context, "2020-01-02_030405", MAP)
    refresh(qtbot, history, 3)
    kinds = [b.kind for b in history.filter.visible_rows()]
    assert kinds == [BackupKind.AUTO, BackupKind.MANUAL, BackupKind.UNKNOWN]  # newest first
    history.kind.setCurrentIndex(history.kind.findData(BackupKind.AUTO))
    assert history.filter.rowCount() == 1
    history.kind.setCurrentIndex(0)
    history.age.setCurrentIndex(1)
    assert history.filter.rowCount() == 2  # today
    history.age.setCurrentIndex(0)
    history.search.setText("2020-01")
    qtbot.waitUntil(lambda: history.filter.rowCount() == 1)
    assert history.selected.integrity is Integrity.UNRECORDED  # the only match is selected
    history.search.setText("zzz")
    qtbot.waitUntil(lambda: history.filter.rowCount() == 0)
    assert history.empty.title.text() == "No backup matches"
    assert not history.compare_button.isEnabled() and history.selected is None
    history.search.clear()
    qtbot.waitUntil(lambda: history.filter.rowCount() == 3)
    shows(qtbot, history, MAP)


def test_the_date_filter_counts_whole_days(qtbot, history, context):
    stamp = (datetime.now().astimezone() - timedelta(days=6)).strftime("%Y-%m-%d_000001_000000")
    (context.hosts.backups.folder / f"hosts_{stamp}.txt").write_text(MAP, "utf-8")
    refresh(qtbot, history, 2)
    history.age.setCurrentIndex(2)
    assert history.filter.rowCount() == 2
    history.age.setCurrentIndex(1)
    assert history.filter.rowCount() == 1


def test_preview_is_read_only(qtbot, page, history, hosts_path):
    preview, before = history.preview, hosts_path.stat().st_mtime_ns
    backup = history._context.hosts.backups.path(history.selected)
    data, changed = backup.read_bytes(), backup.stat().st_mtime_ns
    assert [e.hostnames[0] for e in preview.model.rows] == [
        "h0.example.com",
        "h1.example.com",
        "localhost",
    ]
    model = preview.table.model()
    changing = Qt.ItemFlag.ItemIsEditable | Qt.ItemFlag.ItemIsUserCheckable
    columns = range(model.columnCount())
    assert not any(model.flags(model.index(0, c)) & changing for c in columns)
    preview.show_mode(PARSED)
    preview.search.setText("h1.")
    qtbot.waitUntil(lambda: preview.found.text() == "1 of 3")
    preview.show_mode(RAW_TEXT)
    assert preview.raw.toPlainText() == MAP and preview.raw.isReadOnly()
    assert preview.found.text() == "1 found"
    assert preview.raw.textCursor().selectedText() == "h1."
    qtbot.keyClicks(preview.raw, "x")
    assert preview.raw.toPlainText() == MAP and not page.has_changes
    assert hosts_path.read_bytes().decode() == NEW and hosts_path.stat().st_mtime_ns == before
    assert backup.read_bytes() == data and backup.stat().st_mtime_ns == changed


def test_copy_open_and_reveal(qtbot, history, context, clipboard, monkeypatch):
    opened, shown = [], []
    monkeypatch.setattr(hosts_history, "open_folder", opened.append)
    monkeypatch.setattr(hosts_file, "reveal", shown.append)
    actions = {a.text(): a for a in history.build_menu().actions()}
    actions["Copy Content"].trigger()
    qtbot.waitUntil(lambda: clipboard.text() == MAP)
    actions["Open File"].trigger()
    actions["Open Location"].trigger()
    assert opened == shown == [context.hosts.backups.path(history.selected)]


def test_compare(qtbot, page, history):
    shown = []

    def look(dialog):
        assert isinstance(dialog, HostsCompareDialog)
        shown.extend((d.change.label, d.details) for d in dialog.diff.filter.visible_rows())
        titles = [c.title for c in dialog.diff.model.columns]
        assert titles[2].startswith("Backup of ") and titles[4] == "Current Hosts file"
        dialog.diff.show_all.setChecked(True)
        assert dialog.diff.filter.rowCount() > len(shown)
        dialog.reject()

    answer_dialog(look)
    history.compare_button.click()
    qtbot.waitUntil(lambda: bool(shown))
    assert sorted(label for label, _ in shown) == ["Added", "Removed", "Removed"]


def test_export(qtbot, history, tmp_path, monkeypatch):
    target = tmp_path / "copy.txt"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: ("", ""))
    history.export(history.selected)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(target), ""))
    history.export(history.selected)
    assert target.read_bytes().decode() == MAP


def test_delete_asks_first(qtbot, history, context, hosts_path):
    answer_dialog(press("Cancel"))
    history.delete(history.selected)
    assert len(context.hosts.backups.list()) == 1
    answer_dialog(press("Delete Backup"))
    history.delete(history.selected)
    qtbot.waitUntil(lambda: not history.model.rows)
    assert list(context.hosts.backups.folder.iterdir()) == []
    assert hosts_path.read_bytes().decode() == NEW


def test_restore(qtbot, window, page, history, context, hosts_path):
    def confirm(dialog):
        assert isinstance(dialog, RestoreDialog) and not dialog.unsaved.isVisible()
        assert "Verified: the checksum matches" in texts_in(dialog)
        assert dialog.diff.filter.rowCount() == 3
        dialog.restore_button.click()

    restore(qtbot, page, confirm)
    assert hosts_path.read_bytes().decode() == MAP == page.document.text
    assert not page.has_changes and page.metrics.values["Total Entries"].text() == "3"
    assert context.hosts_monitor.snapshot.mappings_of("h0.example.com")
    assert not context.hosts_monitor.snapshot.mappings_of("new.example.com")
    qtbot.waitUntil(lambda: len(history.model.rows) == 2)
    kinds = [b.kind for b in history.filter.visible_rows()]
    assert kinds == [BackupKind.PRE_RESTORE, BackupKind.MANUAL]


def test_a_cancelled_restore_changes_nothing(qtbot, page, history, context, hosts_path):
    restore(qtbot, page, press("Cancel"))
    assert hosts_path.read_bytes().decode() == NEW
    assert len(context.hosts.backups.list()) == 1


@pytest.mark.parametrize("answer", [WriteResult.CANCELLED, WriteResult.DENIED, None])
def test_restore_with_unsaved_changes_and_administrator_rights(
    qtbot, window, page, history, hosts_path, monkeypatch, answer
):
    page.show_view(ENTRIES)
    page.table.go_to(0, 3)
    page.remove_entries()
    mine = page.document.text
    page.show_view(BACKUPS)
    asked = []

    def elevated(data, version, _window):
        asked.append(True)
        return answer or write_checked(hosts_path, data, version)

    monkeypatch.setattr(hosts_file, "is_writable", lambda _: False)
    monkeypatch.setattr(hosts_writer, "write_elevated", elevated)

    def confirm(dialog):
        assert dialog.unsaved.isVisible() and asked == []
        if answer is WriteResult.DENIED:
            said.extend(answer_dialog(press("Close")))
        dialog.restore_button.click()

    said = []
    restore(qtbot, page, confirm)
    assert asked == [True]
    if answer is None:
        assert page.document.text == MAP and not page.has_changes
    else:
        assert page.document.text == mine and page.has_changes
        assert hosts_path.read_bytes().decode() == NEW


def test_a_changed_backup_is_refused(qtbot, page, history, context, hosts_path):
    context.hosts.backups.path(history.selected).write_text("192.0.2.66 x.example.com\n")
    seen = restore(qtbot, page, press("Close"))
    assert any("changed after it was made" in text for text in seen)
    assert hosts_path.read_bytes().decode() == NEW


def test_one_click_shows_the_content(qtbot, page, history, context):
    context.hosts.backup(BackupKind.AUTO)  # holds NEW, like the current file
    add_old(context, "2020-01-02_030405", "# old\n")
    history.refresh()
    qtbot.waitUntil(lambda: len(history.model.rows) == 3)
    assert history.selected.kind is BackupKind.MANUAL  # a new backup does not change the choice
    shows(qtbot, history, MAP)
    for row, text in ((0, NEW), (2, "# old\n"), (1, MAP)):
        click(qtbot, history, row)
        shows(qtbot, history, text)
        backup = history.filter.row_at(row)
        assert history.preview.title.text() == backup.name
        assert f"{len(text)} bytes" in history.preview.created.text()
    qtbot.keyClick(history.table, Qt.Key.Key_Down)
    shows(qtbot, history, "# old\n")
    page.show_view(ENTRIES)
    page.show_view(BACKUPS)  # opening the tab starts with the newest one again
    shows(qtbot, history, NEW)


def test_the_last_selection_wins(qtbot, history, context, monkeypatch):
    """A slow file must not appear under the name of the one selected after it."""
    context.hosts.backup()
    refresh(qtbot, history, 2)
    backups, real = context.hosts.backups, context.hosts.backups.content
    slow = history.filter.row_at(0).name

    def content(backup):
        if backup.name == slow:
            time.sleep(0.3)
        return real(backup)

    monkeypatch.setattr(backups, "content", content)
    click(qtbot, history, 0)
    click(qtbot, history, 1)
    shows(qtbot, history, MAP)
    qtbot.wait(400)
    assert history.preview.raw.content == MAP and history.preview.title.text() != slow
    click(qtbot, history, 0)
    qtbot.waitUntil(lambda: not history.preview.is_showing)  # not the text of the other one
    shows(qtbot, history, NEW)


def test_the_preview_ignores_the_working_copy(qtbot, page, history):
    page.show_view(ENTRIES)
    page.table.go_to(0, 3)
    page.remove_entries()
    page.show_view(BACKUPS)
    shows(qtbot, history, MAP)


def test_details_of_an_older_backup_are_not_invented(qtbot, history, context):
    add_old(context, "2020-01-02_030405", MAP)
    refresh(qtbot, history, 2)
    click(qtbot, history, 1)
    qtbot.waitUntil(lambda: "2020" in history.preview.title.text())
    preview = history.preview
    assert preview.summary.text().startswith("Type not recorded · Checksum not recorded · 3 mapp")
    preview.details_button.setChecked(False)
    preview.details_button.click()
    assert preview.details.isVisible()
    said = texts_in(preview.details)
    assert said.count("Not recorded") == 2 and history.selected.checksum in said


def test_a_missing_backup_leaves_the_list(qtbot, history, context):
    context.hosts.backup()
    refresh(qtbot, history, 2)
    context.hosts.backups.path(history.filter.row_at(0)).unlink()
    click(qtbot, history, 0)
    qtbot.waitUntil(lambda: len(history.model.rows) == 1)
    shows(qtbot, history, MAP)  # the next one


def test_an_unreadable_backup_is_explained(qtbot, history, context, monkeypatch):
    monkeypatch.setattr("dns_inspector.services.hosts_backups.MAX_BYTES", 200)
    add_old(context, "2020-01-02_030405", "#" * 300)
    refresh(qtbot, history, 2)
    click(qtbot, history, 1)
    message = history.preview.message
    qtbot.waitUntil(lambda: "cannot be read" in message.text.text())
    assert message.isVisible() and not history.restore_button.isEnabled()
    assert history.more_button.isEnabled()  # it can still be deleted
    click(qtbot, history, 0)
    shows(qtbot, history, MAP)


def test_opening_the_tab_reads_a_file_that_was_in_use_again(
    qtbot, page, history, context, monkeypatch
):
    def in_use(_):
        raise AppError("The file is in use.")

    context.hosts.backup()
    with monkeypatch.context() as patch:
        patch.setattr(context.hosts.backups, "content", in_use)
        refresh(qtbot, history, 2)
        click(qtbot, history, 0)
        qtbot.waitUntil(lambda: history.preview.message.text.text() == "The file is in use.")
    page.show_view(ENTRIES)
    page.show_view(BACKUPS)
    shows(qtbot, history, NEW)


def test_a_backup_changed_outside_is_marked(qtbot, history, context):
    context.hosts.backup()
    refresh(qtbot, history, 2)
    path = context.hosts.backups.path(history.filter.row_at(0))
    path.write_bytes(b"192.0.2.66 x.example.com\n")
    click(qtbot, history, 0)
    qtbot.waitUntil(lambda: "· Changed ·" in history.preview.summary.text())
    assert history.preview.raw.content == "192.0.2.66 x.example.com\n"


def test_copy_button_copies_the_selected_backup(qtbot, history, clipboard):
    history.preview.copy_button.click()
    qtbot.waitUntil(lambda: clipboard.text() == MAP)


def test_split_view(qtbot, window, history):
    window.resize(1280, 820)
    qtbot.wait(20)
    left, right = history.splitter.sizes()
    assert abs(left / (left + right) - 0.4) < 0.03
    bar = history.table.horizontalScrollBar()
    assert bar.maximum() == 0 and history.preview.details.isVisible()
    assert not history.table.isColumnHidden(2)
    handle = history.splitter.handle(1)
    button = Qt.MouseButton.LeftButton
    qtbot.mousePress(handle, button, pos=handle.rect().center())
    qtbot.mouseMove(handle, handle.rect().center() + QPoint(-100, 0))
    qtbot.mouseRelease(handle, button, pos=handle.rect().center())
    assert history.splitter.sizes()[0] < left - 50
    qtbot.waitUntil(lambda: bar.maximum() == 0)
    window.resize(1000, 640)
    qtbot.wait(20)
    assert (window.width(), window.height()) == (1000, 640)
    qtbot.waitUntil(lambda: bar.maximum() == 0)
    assert not history.preview.details.isVisible()
    assert history.preview.raw.viewport().height() >= 3 * history.preview.raw.fontMetrics().height()


def test_the_same_content_is_not_written_again(qtbot, window, page, history, context, hosts_path):
    save(hosts_path, MAP)
    qtbot.waitUntil(lambda: page.document.text == MAP)
    history.restore_button.click()
    qtbot.waitUntil(lambda: "already has" in window._toast._text.toolTip())
    assert len(context.hosts.backups.list()) == 1


def test_every_view_fits_the_smallest_window(qtbot, window, page, history, hosts_path):
    page.show_view(ENTRIES)
    page.table.go_to(0, 3)
    page.remove_entries()
    save(hosts_path, MAP)
    qtbot.waitUntil(page.conflict.isVisible)
    for part in (page, history, history.preview):
        part.ensurePolished()
    widths = {
        "history": history.minimumSizeHint().width(),
        "preview": history.preview.minimumSizeHint().width(),
        "page": page.minimumSizeHint().width(),
        "window": window.minimumSizeHint().width(),
    }
    assert widths["window"] <= 1000, widths
    assert window.minimumSizeHint().height() <= 640
