"""Editing and saving on the Hosts File page. The file is always a temporary one."""

import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QCloseEvent, QKeyEvent, QKeySequence, QTextCursor
from PySide6.QtWidgets import QApplication

from dns_inspector.models.hosts import EntryStatus
from dns_inspector.platform import hosts_file, hosts_writer
from dns_inspector.platform.hosts_writer import WriteResult, write_checked
from dns_inspector.ui.components.hosts_sheet import (
    ADDRESS,
    COMMENT,
    HOSTNAMES,
    LINE,
    ON,
    STATUS,
)
from dns_inspector.ui.dialogs.hosts_compare_dialog import HostsCompareDialog
from dns_inspector.ui.main_window import HOSTS, PROFILES
from dns_inspector.ui.pages.hosts_page import EDITOR_TITLE, ENTRIES, RAW
from dns_inspector.ui.table_models.list_model import TINT_ROLE
from dns_inspector.ui.themes.theme import theme
from tests.ui.hosts_text import MAP, save
from tests.ui.test_app import answer_dialog, press

Key, Modifier = Qt.Key, Qt.KeyboardModifier
CTRL, SHIFT = Modifier.ControlModifier, Modifier.ShiftModifier
VALUES = (ADDRESS, HOSTNAMES, COMMENT)


def grid(page):
    """What the user sees in the three editable columns."""
    model = page.table.model()
    return [tuple(model.index(r, c).data() for c in VALUES) for r in range(model.rowCount())]


def names(page):
    return [row[1] for row in grid(page)]


def select(page, row, column):
    page.table.go_to(row, column)


def remove_first(page):
    select(page, 0, ADDRESS)
    page.remove_button.click()


def current(page):
    index = page.table.currentIndex()
    return index.row(), index.column()


def editor(page):
    return page.table.cell_editor


def paste(page, clipboard, text):
    clipboard.setText(text)
    page.paste()


def saved(qtbot, page, action=None):
    (action or page.save_button.click)()
    qtbot.waitUntil(lambda: not page.saving and not page.has_changes)


def backups(context):
    return [p.read_bytes() for p in (context.storage.layout.backups / "hosts").glob("*.txt")]


# -- cells -------------------------------------------------------------------------------


def test_nothing_changed(page):
    assert not page.unsaved.isVisible() and page.search.isVisible()
    assert not page.save_button.isEnabled() and not page.discard_button.isEnabled()
    assert page.add_button.isEnabled() and not page.raw.isReadOnly()
    assert not page.undo_button.isEnabled() and page.edit_button.text() == EDITOR_TITLE


@pytest.mark.parametrize("button", ["add_button", "append_button"])
def test_a_new_row_takes_typing_at_once(qtbot, page, button, hosts_path):
    getattr(page, button).click()
    assert current(page) == (3, ADDRESS) and page.selected_entries()[0].enabled
    assert not page.has_changes  # an empty row is nothing to save
    qtbot.keyClicks(page.table, "1")  # the first character opens the cell
    qtbot.keyClicks(editor(page), "92.0.2.50")
    qtbot.keyClick(editor(page), Key.Key_Tab)
    assert current(page) == (3, HOSTNAMES)
    assert page.model.rows[3].status is EntryStatus.INCOMPLETE and page.has_changes
    qtbot.keyClicks(page.table, "n")
    qtbot.keyClicks(editor(page), "ew.example.com")
    qtbot.keyClick(editor(page), Key.Key_Return)
    assert grid(page)[3] == ("192.0.2.50", "new.example.com", "")
    assert page.model.rows[3].status is EntryStatus.ACTIVE
    assert hosts_path.read_bytes().decode() == MAP  # until Save Changes
    saved(qtbot, page)
    assert hosts_path.read_bytes().decode() == MAP + "192.0.2.50\tnew.example.com\n"


def test_edit_toggle_remove_and_save(qtbot, page, context, hosts_path):
    before = hosts_path.read_bytes()
    select(page, 1, ADDRESS)
    assert page.toggle_button.text() == "Enable"
    page.toggle_button.click()
    assert page.selected_entries()[0].status is EntryStatus.ACTIVE
    assert page.toggle_button.text() == "Disable"
    assert page.metrics.values["Active"].text() == "3"
    page.model.setData(page.model.index(0, COMMENT), "changed")
    select(page, 2, ADDRESS)
    page.remove_button.click()
    assert not context.hosts_monitor.snapshot.mappings_of("h1.example.com")
    saved(qtbot, page)
    assert hosts_path.read_bytes().decode() == (
        "192.0.2.10 h0.example.com # changed\n192.0.2.11 h1.example.com\n"
    )
    assert context.hosts_monitor.snapshot.mappings_of("h1.example.com")
    assert backups(context) == [before]


def test_the_check_box_switches_an_entry(qtbot, page):
    index = page.table.model().index(0, ON)
    qtbot.mouseClick(
        page.table.viewport(),
        Qt.MouseButton.LeftButton,
        pos=page.table.visualRect(index).topLeft() + QPoint(16, page.table.rowHeight(0) // 2),
    )
    assert page.document.text.startswith("# 192.0.2.10 h0.example.com # test\n")
    assert page.model.rows[0].status is EntryStatus.COMMENTED


def test_double_click_and_escape(qtbot, page):
    place = page.table.visualRect(page.table.model().index(0, HOSTNAMES)).center()
    qtbot.mouseClick(page.table.viewport(), Qt.MouseButton.LeftButton, pos=place)
    qtbot.mouseDClick(page.table.viewport(), Qt.MouseButton.LeftButton, pos=place)
    editor(page).setText("other.example.com")
    qtbot.keyClick(editor(page), Key.Key_Escape)
    assert names(page)[0] == "h0.example.com" and not page.has_changes


def test_calculated_columns_cannot_be_edited(page):
    model = page.table.model()
    editable = [
        c
        for c in range(model.columnCount())
        if model.flags(model.index(0, c)) & Qt.ItemFlag.ItemIsEditable
    ]
    assert editable == list(VALUES)


def test_address_and_hostname_are_marked_apart(page, clipboard):
    page.add_entry()
    paste(page, clipboard, "192.0.2.999\tok.example.com\n192.0.2.9\tbad/name\n")

    def marked(row):
        return [c for c in VALUES if page.model.index(row, c).data(TINT_ROLE)]

    assert marked(3) == [ADDRESS] and marked(4) == [HOSTNAMES] and marked(0) == []
    assert grid(page)[3][0] == "192.0.2.999" and grid(page)[4][1] == "bad/name"


# -- clipboard ---------------------------------------------------------------------------


@pytest.mark.parametrize("end", ["\n", "\r\n"])
def test_a_column_of_addresses_then_one_of_hostnames(page, clipboard, end):
    page.add_entry()
    paste(page, clipboard, end.join(f"192.0.2.{n}" for n in range(60, 64)) + end)
    assert [row[0] for row in grid(page)[3:]] == [f"192.0.2.{n}" for n in range(60, 64)]
    select(page, 3, HOSTNAMES)
    paste(page, clipboard, end.join(f"p{n}.example.com" for n in range(4)))
    assert grid(page)[3] == ("192.0.2.60", "p0.example.com", "")
    assert all(e.status is EntryStatus.ACTIVE for e in page.model.rows[3:])
    assert len(grid(page)) == 7


def test_three_columns_skip_the_calculated_ones(page, clipboard):
    select(page, 2, ADDRESS)
    paste(page, clipboard, "192.0.2.1\ta.example.com\tone\n192.0.2.2\tb.example.com\ttwo")
    assert grid(page)[2:] == [
        ("192.0.2.1", "a.example.com", "one"),
        ("192.0.2.2", "b.example.com", "two"),
    ]
    assert grid(page)[0] == ("192.0.2.10", "h0.example.com", "test")
    page.undo()  # the whole paste is one step
    assert page.document.text == MAP and not page.has_changes


def test_partial_columns_leave_the_rest_alone(page, clipboard):
    select(page, 0, HOSTNAMES)
    paste(page, clipboard, "x.example.com\ny.example.com")
    assert grid(page)[:2] == [
        ("192.0.2.10", "x.example.com", "test"),
        ("192.0.2.11", "y.example.com", ""),
    ]
    assert page.model.rows[1].status is EntryStatus.COMMENTED


def test_values_that_do_not_fit_are_reported(window, page, clipboard):
    select(page, 0, COMMENT)
    paste(page, clipboard, "note\textra")
    assert "extra values were not pasted" in window._toast._text.toolTip()
    assert grid(page)[0][2] == "note"


def test_invalid_values_are_kept_but_not_saved(page, clipboard, hosts_path):
    page.add_entry()
    paste(page, clipboard, "not-an-ip\tz.example.com")
    assert grid(page)[3][:2] == ("not-an-ip", "z.example.com")
    said = answer_dialog(press("Close"))
    page.save_button.click()
    assert any("Line 4" in text for text in said)
    assert current(page) == (3, ADDRESS) and page._views.currentIndex() == ENTRIES
    assert hosts_path.read_bytes().decode() == MAP


def test_copy_gives_cells_for_a_spreadsheet(qtbot, page, clipboard):
    page.table.select_block([0, 1], [ADDRESS, HOSTNAMES])
    qtbot.keyClick(page.table, Key.Key_C, CTRL)
    assert clipboard.text() == "192.0.2.10\th0.example.com\n192.0.2.11\th1.example.com"
    page.table.select_block([0], range(8))  # calculated columns would not paste back
    page.table.copy()
    assert clipboard.text() == "192.0.2.10\th0.example.com\ttest"
    page.table.select_block([0], [STATUS])
    page.table.copy()
    assert clipboard.text() == "Active"


def test_cut_and_paste_with_keys(qtbot, page, clipboard):
    page.table.select_block([0], VALUES)
    qtbot.keyClick(page.table, Key.Key_X, CTRL)
    assert grid(page)[0] == ("", "", "") and page.model.rows[0].status is EntryStatus.INCOMPLETE
    select(page, 1, ADDRESS)
    qtbot.keyClick(page.table, Key.Key_V, CTRL)
    assert grid(page)[1] == ("192.0.2.10", "h0.example.com", "test")


def test_one_value_fills_the_selection(page, clipboard):
    page.table.select_block([0, 1], [ADDRESS])
    paste(page, clipboard, "192.0.2.200")
    assert [row[0] for row in grid(page)] == ["192.0.2.200", "192.0.2.200", "::1"]


def test_several_cells_pasted_into_an_open_editor(qtbot, page, clipboard):
    page.add_entry()
    page.table.edit(page.table.currentIndex())
    clipboard.setText("192.0.2.1\ta.example.com\n192.0.2.2\tb.example.com")
    qtbot.keyClick(editor(page), Key.Key_V, CTRL)
    assert names(page)[3:] == ["a.example.com", "b.example.com"]


def test_pasting_in_a_filtered_table_changes_visible_rows_only(qtbot, page, clipboard):
    page.search.setText("h1.")
    qtbot.waitUntil(lambda: page.filter.rowCount() == 1)
    select(page, 0, ADDRESS)
    paste(page, clipboard, "192.0.2.90\n192.0.2.91")
    assert [row[0] for row in grid(page)] == ["192.0.2.10", "192.0.2.90", "::1", "192.0.2.91"]
    assert page.search.text() == ""


def test_sorting_does_not_reorder_the_file(qtbot, page, hosts_path):
    page.table.sortByColumn(ADDRESS, Qt.SortOrder.DescendingOrder)
    row = names(page).index("h1.example.com")
    page.table.model().setData(page.table.model().index(row, COMMENT), "sorted")
    assert names(page)[row] == "h1.example.com"  # it does not jump away
    saved(qtbot, page)
    assert hosts_path.read_bytes().decode() == MAP.replace(
        "h1.example.com", "h1.example.com\t# sorted"
    )


# -- keyboard ----------------------------------------------------------------------------


def test_keys_move_through_the_cells(qtbot, page):
    select(page, 0, ADDRESS)
    seen = []
    for key, modifier in [
        (Key.Key_Tab, Modifier.NoModifier),
        (Key.Key_Tab, Modifier.NoModifier),
        (Key.Key_Tab, Modifier.NoModifier),
        (Key.Key_Backtab, SHIFT),
        (Key.Key_Return, Modifier.NoModifier),
        (Key.Key_Return, SHIFT),
    ]:
        qtbot.keyClick(page.table, key, modifier)
        seen.append(current(page))
    assert seen == [
        (0, HOSTNAMES),
        (0, COMMENT),
        (1, ADDRESS),
        (0, COMMENT),
        (1, COMMENT),
        (0, COMMENT),
    ]


def test_selection_with_keys_and_mouse(qtbot, page):
    select(page, 0, HOSTNAMES)
    qtbot.keyClick(page.table, Key.Key_Down, SHIFT)
    assert page.table.selected_cells() == [(0, HOSTNAMES), (1, HOSTNAMES)]
    qtbot.keyClick(page.table, Key.Key_A, CTRL)
    assert len(page.table.selected_cells()) == 9
    model, port = page.table.model(), page.table.viewport()
    left = Qt.MouseButton.LeftButton
    qtbot.mouseClick(port, left, pos=page.table.visualRect(model.index(0, LINE)).center())
    assert page.table.selected_cells() == [(0, c) for c in VALUES]
    qtbot.mouseClick(port, left, CTRL, page.table.visualRect(model.index(2, LINE)).center())
    assert page.table.selected_rows() == [0, 2]
    page.remove_entries()
    assert names(page) == ["h1.example.com"]


def test_delete_clears_cells_and_undo_brings_them_back(qtbot, page):
    page.table.select_block([0, 1], [HOSTNAMES])
    qtbot.keyClick(page.table, Key.Key_Delete)
    assert names(page)[:2] == ["", ""] and grid(page)[0][0] == "192.0.2.10"
    qtbot.keyClick(page.table, Key.Key_Z, CTRL)
    assert names(page)[0] == "h0.example.com" and not page.has_changes
    qtbot.keySequence(page.table, QKeySequence(QKeySequence.StandardKey.Redo))
    assert names(page)[0] == "" and not page.redo_button.isEnabled()


def test_the_save_shortcut_takes_the_value_being_typed(qtbot, window, page, hosts_path):
    select(page, 0, HOSTNAMES)
    page.table.edit(page.table.currentIndex())
    editor(page).setText("typed.example.com")
    command = next(c for c in window.commands() if c.text == "Save Hosts File")
    assert command.keys == ("Ctrl+S",)
    saved(qtbot, page, command.run)
    assert hosts_path.read_bytes().startswith(b"192.0.2.10 typed.example.com # test\n")


def test_shortcuts_are_unique(window):
    keys = [key for command in window.commands() for key in command.keys]
    assert len(keys) == len(set(keys))


# -- raw text ----------------------------------------------------------------------------


def test_both_views_show_one_working_copy(qtbot, page, hosts_path):
    page.show_view(RAW)
    page.raw.moveCursor(QTextCursor.MoveOperation.End)
    page.raw.insertPlainText("192.0.2.60 typed.example.com\n")
    assert page.unsaved.isVisible() and page.save_button.isEnabled()
    page.show_view(ENTRIES)
    assert names(page)[-1] == "typed.example.com"
    select(page, 0, ADDRESS)
    page.toggle_button.click()
    page.show_view(RAW)
    assert page.raw.toPlainText().startswith("# 192.0.2.10 h0.example.com # test\n")
    assert page.raw.toPlainText().endswith("typed.example.com\n")
    qtbot.keyClick(page.raw, Key.Key_Z, CTRL)  # the change from the table is one step
    assert page.document.text.startswith("192.0.2.10 h0")
    saved(qtbot, page)
    assert hosts_path.read_bytes().decode() == MAP + "192.0.2.60 typed.example.com\n"


def test_going_back_to_the_saved_text_is_no_change(page):
    page.show_view(RAW)
    page.raw.insertPlainText("#")
    assert page.has_changes
    page.undo_button.click()
    assert not page.has_changes and not page.unsaved.isVisible()
    page.redo_button.click()
    assert page.raw.toPlainText() == "#" + MAP


def test_text_outside_the_basic_plane_is_updated_correctly(page):
    page.show_view(RAW)
    page.document.type_text("# \U0001f600\u00a0x\n" + MAP)
    page.refresh()
    page.document.type_text("# \U0001f600\u00a0y\U0001f680\n" + MAP + "end")
    page.refresh()
    assert page.raw.content == page.document.text


def test_undo_in_the_text_belongs_to_the_editor(page):
    """Without this, a menu could use the key before the editor sees it."""
    event = QKeyEvent(QEvent.Type.ShortcutOverride, Key.Key_Z, CTRL)
    event.ignore()
    QApplication.sendEvent(page.raw, event)
    assert event.isAccepted()


def test_invalid_text_is_not_saved(page, hosts_path):
    page.show_view(RAW)
    page.raw.insertPlainText("nonsense x.example.com\n")
    said = answer_dialog(press("Close"))
    page.save_button.click()
    assert any("Line 1" in text for text in said)
    assert page._views.currentIndex() == RAW and page.has_changes
    assert hosts_path.read_bytes().decode() == MAP


# -- leaving, conflicts and saving -------------------------------------------------------


def test_discard_asks_first(page):
    remove_first(page)
    answer_dialog(press("Cancel"))
    page.discard_button.click()
    assert page.has_changes
    answer_dialog(press("Discard Changes"))
    page.discard_button.click()
    assert not page.has_changes and names(page)[0] == "h0.example.com"


def test_removal_can_be_undone(window, page):
    remove_first(page)
    assert "1 row removed" in window._toast._text.text()
    window._toast._action.click()
    assert not page.has_changes and len(names(page)) == 3


def test_leaving_the_page_asks_about_unsaved_changes(window, page):
    remove_first(page)
    answer_dialog(press("Cancel"))
    window.nav[PROFILES].click()
    assert window.pages.currentIndex() == HOSTS
    assert window.nav[HOSTS].isChecked() and not window.nav[PROFILES].isChecked()
    answer_dialog(press("Leave Page"))
    window.nav[PROFILES].click()
    assert window.pages.currentIndex() == PROFILES and page.has_changes
    window.navigate(HOSTS)  # coming back needs no question
    assert len(names(page)) == 2


def test_a_conflict_can_be_reviewed_and_reloaded(qtbot, page, hosts_path):
    remove_first(page)
    save(hosts_path, MAP + "192.0.2.99 theirs.example.com\n")
    qtbot.waitUntil(page.conflict.isVisible)
    shown = []

    def look(dialog):
        assert isinstance(dialog, HostsCompareDialog)
        shown.extend(d.change.label for d in dialog.diff.filter.visible_rows())
        dialog.reject()

    answer_dialog(look)
    page.review_conflict()
    qtbot.waitUntil(lambda: bool(shown))
    assert shown == ["Removed", "Removed"] and page.has_changes
    answer_dialog(press("Discard Changes"))
    page.discard()
    assert names(page)[-1] == "theirs.example.com" and not page.conflict.isVisible()


def test_undo_still_works_after_saving(qtbot, page, hosts_path):
    remove_first(page)
    saved(qtbot, page)
    page.undo()
    assert page.has_changes and len(names(page)) == 3
    saved(qtbot, page)
    assert hosts_path.read_bytes().decode() == MAP


def test_an_external_change_keeps_the_edits_and_asks(
    qtbot,
    page,
    hosts_path,
    context,
):
    remove_first(page)
    mine = page.document.text
    save(hosts_path, "192.0.2.99 theirs.example.com\n")
    qtbot.waitUntil(page.conflict.isVisible)
    assert page.document.text == mine
    answer_dialog(press("Cancel"))
    page.save_button.click()
    assert not page.saving and hosts_path.read_bytes().startswith(b"192.0.2.99")
    saved(qtbot, page, lambda: (answer_dialog(press("Replace File")), page.save_button.click()))
    assert hosts_path.read_bytes().decode() == mine and not page.conflict.isVisible()
    assert backups(context) == [b"192.0.2.99 theirs.example.com\n"]


def test_discard_after_an_external_change_shows_the_new_file(
    qtbot,
    page,
    hosts_path,
):
    remove_first(page)
    save(hosts_path, "192.0.2.99 theirs.example.com\n")
    qtbot.waitUntil(page.conflict.isVisible)
    page.forget_changes()
    assert names(page) == ["theirs.example.com"] and not page.conflict.isVisible()


@pytest.mark.parametrize("allowed", [True, False])
def test_administrator_rights_only_when_saving(
    qtbot,
    window,
    page,
    hosts_path,
    monkeypatch,
    allowed,
):
    asked = []

    def answer(data, version, _window):
        asked.append(True)
        return write_checked(hosts_path, data, version) if allowed else WriteResult.CANCELLED

    monkeypatch.setattr(hosts_file, "is_writable", lambda _: False)
    monkeypatch.setattr(hosts_writer, "write_elevated", answer)
    remove_first(page)
    assert asked == []
    page.save_button.click()
    assert page.saving and page.raw.isReadOnly() and not page.add_button.isEnabled()
    qtbot.waitUntil(lambda: not page.saving)
    assert asked == [True] and page.has_changes is not allowed
    if not allowed:
        assert "Not authorised" in window._toast._text.text() and page.save_button.isEnabled()
        assert hosts_path.read_bytes().decode() == MAP


def test_a_failed_save_keeps_the_edits(qtbot, page, hosts_path, monkeypatch):
    monkeypatch.setattr(hosts_writer, "write_checked", lambda *_: WriteResult.FAILED)
    remove_first(page)
    said = answer_dialog(press("Close"))
    page.save_button.click()
    qtbot.waitUntil(lambda: any("could not be written" in text for text in said))
    qtbot.waitUntil(page.save_button.isEnabled)
    assert page.has_changes and page.unsaved.isVisible()


def test_closing_asks_about_unsaved_changes(window, page):
    remove_first(page)
    answer_dialog(press("Cancel"))
    event = QCloseEvent()
    window.closeEvent(event)
    assert not event.isAccepted()
    page.saving = True
    event = QCloseEvent()
    window.closeEvent(event)  # no question, but it waits for the system
    assert not event.isAccepted()


def test_external_editor_warns_about_unsaved_changes(page, monkeypatch):
    monkeypatch.setattr(hosts_file, "edit_as_admin", lambda *_: pytest.fail("opened"))
    remove_first(page)
    answer_dialog(press("Cancel"))
    page.edit()


def test_a_large_file_is_parsed_in_the_background(qtbot, page, hosts_path):
    text = "".join(f"0.0.0.0 h{i}.example.com\n" for i in range(10_000))
    save(hosts_path, text)
    qtbot.waitUntil(lambda: page.filter.rowCount() == 10_000)
    select(page, 5, ADDRESS)
    page.remove_button.click()
    qtbot.waitUntil(lambda: page.filter.rowCount() == 9_999)
    assert page.add_button.isEnabled()


def test_a_read_from_before_the_save_is_not_shown(qtbot, page, context, hosts_path):
    monitor = context.hosts_monitor
    monitor.stop()
    qtbot.waitUntil(lambda: not monitor._reading)
    monitor._active = True
    old = monitor.snapshot
    monitor._reading = True  # a slow read of the old content is on its way
    save(hosts_path, "192.0.2.80 saved.example.com\n")
    monitor.adopt(context.hosts.read())
    monitor._done(None, old)
    assert names(page) == ["saved.example.com"]
    qtbot.waitUntil(lambda: not monitor._reading)
    assert names(page) == ["saved.example.com"]


def test_invalid_lines_are_marked_in_the_raw_text(qtbot, page, hosts_path):
    def marked():
        return [s.cursor.blockNumber() + 1 for s in page.raw.extraSelections()]

    save(hosts_path, MAP + "nonsense x.example.com\n")
    qtbot.waitUntil(lambda: page.document.text.endswith("nonsense x.example.com\n"))
    page.show_view(RAW)
    assert marked() == [4]
    page.raw.insertPlainText("more nonsense\n")
    qtbot.waitUntil(lambda: marked() == [1, 5])


def test_colouring_the_hidden_text_is_no_edit(qtbot, page):
    """Qt reports new colours as a changed text, also while the raw text is still empty."""
    page.raw._colours.rehighlight()
    qtbot.wait(20)
    assert page.document.text == MAP and not page.has_changes
    page.show_view(RAW)
    page.show_view(ENTRIES)
    remove_first(page)  # the hidden raw text is now older than the working copy
    mine = page.document.text
    for mode in ("dark", "light"):
        theme().apply(mode)
        qtbot.wait(20)
    assert page.document.text == mine
    page.show_view(RAW)
    assert page.raw.content == mine
    page.raw.insertPlainText("# typed\n")
    assert page.document.text == "# typed\n" + mine


def test_a_first_visit_leaves_no_changes(qtbot, window, context, hosts_path):
    save(hosts_path, MAP)
    window.navigate(HOSTS)
    qtbot.waitUntil(lambda: context.hosts_monitor.snapshot.raw == MAP)
    qtbot.wait(50)
    assert not window.hosts.has_changes
    window.navigate(PROFILES)  # a question would wait here
    assert window.pages.currentIndex() == PROFILES


def test_leaving_with_an_open_cell_asks_as_well(window, page):
    select(page, 0, HOSTNAMES)
    page.table.edit(page.table.currentIndex())
    editor(page).setText("typed.example.com")
    answer_dialog(press("Cancel"))
    window.navigate(PROFILES)
    assert window.pages.currentIndex() == HOSTS and names(page)[0] == "typed.example.com"
