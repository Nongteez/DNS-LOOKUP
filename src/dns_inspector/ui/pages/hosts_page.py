"""The Hosts file of this computer: its state, one working copy edited in two views, and backups.

The table and the raw text change the same `HostsDocument`. Only Save Changes and a confirmed
restore write the file.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QKeySequence, QShowEvent, QTextCursor
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QStackedLayout,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from dns_inspector.app import AppContext
from dns_inspector.core.clock import local_text, plural
from dns_inspector.core.errors import AppError
from dns_inspector.core.hosts_compare import DiffLine, compare_texts
from dns_inspector.core.hosts_document import HostsDocument, Values, decode
from dns_inspector.core.hosts_parser import parse_hosts
from dns_inspector.models.hosts import EntryStatus, HostsContent, HostsEntry, HostsSnapshot
from dns_inspector.models.hosts_backup import HostsBackup
from dns_inspector.platform.hosts_file import EditStart
from dns_inspector.services.hosts_service import SavedHosts, version_of
from dns_inspector.ui.actions import Notify
from dns_inspector.ui.commands import IS_MAC, keys_text
from dns_inspector.ui.components.basic import (
    Banner,
    Button,
    EmptyState,
    IconLabel,
    TabBar,
    label,
    panel,
)
from dns_inspector.ui.components.facts import Fact, add_facts, fact_grid
from dns_inspector.ui.components.hosts_editor import LARGE, HostsEditor
from dns_inspector.ui.components.hosts_history import HostsHistory
from dns_inspector.ui.components.hosts_sheet import (
    ADDRESS,
    FIELDS,
    HOSTNAMES,
    HOSTS_COLUMNS,
    HostsSheet,
    HostsSheetModel,
    cell_problem,
    clipboard_cells,
    fields_from,
)
from dns_inspector.ui.components.summary import Metric, SummaryCards
from dns_inspector.ui.dialogs.base import confirm, show_error
from dns_inspector.ui.dialogs.hosts_compare_dialog import HostsCompareDialog, RestoreDialog
from dns_inspector.ui.status_style import HOSTS_STYLE
from dns_inspector.ui.table_models.list_model import ListFilter
from dns_inspector.ui.themes.theme import theme
from dns_inspector.ui.themes.tokens import Radius, Space
from dns_inspector.workers.task import run_in_background

ENTRIES, RAW, BACKUPS = range(3)
_TABLE, _NO_ENTRIES, _NO_MATCH = range(3)
EDITOR_TITLE = "Open Editor as Admin" if IS_MAC else "Open Notepad as Admin"


class HostsPage(QWidget):
    def __init__(self, context: AppContext, notify: Notify) -> None:
        super().__init__()
        self.setObjectName("page")
        self._context = context
        self._notify = notify
        self.document = HostsDocument()
        self._content = HostsContent()
        self._parsed = -1  # the revision of the document that `_content` describes
        self._raw_shows = -1  # the revision that the raw text holds
        self._rows_fit = True  # whether the line numbers of the table are those of the document
        self._parsing = False
        self._version = ""  # of the file that the working copy started from
        self.saving = False
        self._filling = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(Space.XL, Space.XL, Space.XL, Space.LG)
        layout.setSpacing(Space.MD)
        layout.addLayout(self._heading())
        layout.addLayout(self._actions())
        layout.addWidget(self._state())
        self.problem = Banner("warning")
        layout.addWidget(self.problem)
        self.conflict = Banner(
            "warning",
            "Another program changed the Hosts file while you were editing. Your changes are kept "
            "here, and nothing is overwritten without asking.",
            Button("Review", "git-compare-arrows", on_click=self.review_conflict),
        )
        reload_button = Button("Reload File", "rotate-ccw", on_click=self.discard)
        self.conflict.layout().addWidget(reload_button)
        layout.addWidget(self.conflict)
        self.metrics = SummaryCards(
            [
                Metric("Total Entries", "list-checks"),
                Metric("Active", *HOSTS_STYLE[EntryStatus.ACTIVE]),
                Metric("Commented", *HOSTS_STYLE[EntryStatus.COMMENTED]),
                Metric("Invalid Lines", *HOSTS_STYLE[EntryStatus.INVALID]),
                Metric("Duplicate Names", "copy", "warning"),
                Metric("Conflicting Names", "triangle-alert", "warning"),
            ]
        )
        layout.addWidget(self.metrics)
        layout.addLayout(self._tab_row())
        self._views = QStackedWidget()
        self._views.addWidget(self._entries())
        self._views.addWidget(self._raw())
        self.history = HostsHistory(context, notify)
        self.history.compare_requested.connect(self.compare_backup)
        self.history.restore_requested.connect(self.prepare_restore)
        self._views.addWidget(self.history)
        layout.addWidget(self._views, 1)
        # A block list can have 100,000 lines, so typing does not filter at every letter.
        self._typing = QTimer(self, singleShot=True, interval=150)
        self._typing.timeout.connect(self._filter)
        self.search.textChanged.connect(lambda: self._typing.start())
        self._parse_later = QTimer(self, singleShot=True, interval=200)
        self._parse_later.timeout.connect(self._parse)
        self.show_view(ENTRIES)
        context.hosts_monitor.changed.connect(self._file_changed)
        self._file_changed()

    # -- construction --------------------------------------------------------------

    def _heading(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(Space.SM)
        row.addWidget(label("Hosts File", "title"))
        self.unsaved = QWidget()
        mark = QHBoxLayout(self.unsaved)
        mark.setContentsMargins(Space.SM, 0, 0, 0)
        mark.setSpacing(Space.XS)
        mark.addWidget(IconLabel("pencil", "warning"))
        mark.addWidget(label("Unsaved changes, not in effect yet", "strong"))
        self.unsaved.setToolTip("The system uses the saved Hosts file until you save")
        row.addWidget(self.unsaved)
        row.addStretch()
        self.discard_button = Button("Discard Changes", "rotate-ccw", on_click=self.discard)
        self.save_button = Button(
            "Save Changes",
            "check",
            "primary",
            tooltip="Backs up the file, writes your changes and reads the file again. If this "
            "needs administrator rights, the system asks for them now. "
            f"({keys_text('Ctrl+S')})",
            on_click=self.save,
        )
        row.addWidget(self.discard_button)
        row.addWidget(self.save_button)
        return row

    def _tab_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(Space.XS)
        self.tabs = TabBar(
            [
                ("Parsed Entries", "list-checks"),
                ("Raw File Content", "file-text"),
                ("Backup History", "history"),
            ],
            secondary=True,
        )
        self.tabs.changed.connect(self.show_view)
        row.addWidget(self.tabs, 1)
        self.undo_button = Button(
            "", "undo-2", "ghost", tooltip=f"Undo ({keys_text('Ctrl+Z')})", on_click=self.undo
        )
        redo = QKeySequence(QKeySequence.StandardKey.Redo)
        redo_keys = redo.toString(QKeySequence.SequenceFormat.NativeText)
        self.redo_button = Button(
            "", "redo-2", "ghost", tooltip=f"Redo ({redo_keys})", on_click=self.redo
        )
        row.addWidget(self.undo_button)
        row.addWidget(self.redo_button)
        return row

    def _actions(self) -> QHBoxLayout:
        editor = "nano in Terminal with sudo" if IS_MAC else "Notepad"
        file_manager = "Finder" if IS_MAC else "File Explorer"
        self.edit_button = Button(
            EDITOR_TITLE,
            "terminal" if IS_MAC else "pencil",
            tooltip=f"Opens the saved file in {editor} with administrator rights. "
            "You do not need this to edit here.",
            on_click=self.edit,
        )
        self.folder_button = Button(
            "Open Folder",
            "folder-open",
            tooltip=f"Shows the file in {file_manager}",
            on_click=self.reveal,
        )
        self.refresh_button = Button(
            "Refresh",
            "rotate-ccw",
            tooltip="Reads the file now. Saved changes also appear by themselves.",
            on_click=self.read_again,
        )
        self.copy_button = Button("Copy File Path", "copy", on_click=self.copy_path)
        self.backup_button = Button(
            "Backup",
            "archive",
            tooltip="Saves an exact copy in the storage folder. See Backup History.",
            on_click=self.backup,
        )
        row = QHBoxLayout()
        row.setSpacing(Space.SM)
        for button in (
            self.folder_button,
            self.edit_button,
            self.refresh_button,
            self.copy_button,
            self.backup_button,
        ):
            row.addWidget(button)
        row.addStretch()
        return row

    def _state(self) -> QWidget:
        frame, box = panel()
        box.setContentsMargins(Space.LG, Space.MD, Space.LG, Space.MD)
        self._state_box = box
        self._state_facts = QWidget()
        self.facts: list[Fact] = []
        box.addWidget(self._state_facts)
        return frame

    def _entries(self) -> QWidget:
        self.model = HostsSheetModel()
        self.model.cell_edited.connect(
            lambda line, field, value: self._change_cells({line: {field: value}})
        )
        self.model.toggled.connect(
            lambda line, enabled: self._change_cells({line: {"enabled": enabled}})
        )
        self.filter = ListFilter(self.model)
        # Rows stay where they are while the user edits them, also in a sorted table.
        self.filter.setDynamicSortFilter(False)
        self.table = HostsSheet(self.filter, "Hosts file entries")
        # The order of the file, without the cost of sorting, until a heading is clicked.
        self.table.horizontalHeader().setSortIndicator(-1, self.filter.sortOrder())
        self.table.setSortingEnabled(True)
        for index, column in enumerate(HOSTS_COLUMNS):
            self.table.setColumnWidth(index, column.width)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.selectionModel().selectionChanged.connect(lambda *_: self._update_buttons())
        self.table.paste_requested.connect(self.paste)
        self.table.clear_requested.connect(self.clear_cells)
        self.table.toggle_requested.connect(self.toggle_entries)
        self.table.undo_requested.connect(self.undo)
        self.table.redo_requested.connect(self.redo)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(
            lambda place: self._entry_menu(self.table.viewport().mapToGlobal(place))
        )
        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(Space.MD)
        column.addLayout(self._entry_toolbar())
        widget = QWidget()
        column.addWidget(widget, 1)
        self.entries_stack = QStackedLayout(widget)
        self.entries_stack.addWidget(self._sheet())
        # Hidden pages count as well, and a banner must still fit the smallest window.
        widget.setMinimumHeight(self.entries_stack.widget(_TABLE).minimumSizeHint().height())
        self.first_button = Button("Add Entry", "plus", on_click=self.add_entry)
        self.empty = EmptyState("file-text", "No entries", "", self.first_button)
        self.entries_stack.addWidget(self.empty)
        self.entries_stack.addWidget(
            EmptyState(
                "search",
                "No entry matches",
                "Change the search text.",
                Button("Clear search", on_click=self.search.clear),
            )
        )
        return page

    def _sheet(self) -> QFrame:
        """The table is only as high as its rows, so that a new row can be added right below."""
        frame = QFrame()
        frame.setProperty("surface", "panel")
        box = QVBoxLayout(frame)
        box.setContentsMargins(1, Radius.SM, 1, Radius.SM)
        box.setSpacing(0)
        box.addWidget(self.table, 1)
        self.append_button = Button(
            "Add Entry", "plus", "ghost", tooltip="Adds a row at the end", on_click=self.add_entry
        )
        row = QHBoxLayout()
        row.setContentsMargins(Space.XS, 2, 0, 0)
        row.addWidget(self.append_button)
        row.addStretch()
        box.addLayout(row)
        box.addStretch()
        self.table.height_changed.connect(
            lambda: self.table.setMaximumHeight(min(self.table.content_height, 16_000_000))
        )
        return frame

    def _entry_toolbar(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(Space.SM)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search entries")
        self.search.setAccessibleName("Search entries")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(160)
        self.search.setMaximumWidth(260)
        row.addWidget(self.search, 1)
        self.shown = label("", "muted")
        row.addWidget(self.shown)
        row.addStretch()
        self.add_button = Button("Add Entry", "plus", on_click=self.add_entry)
        self.toggle_button = Button("Disable", "ban", on_click=self.toggle_entries)
        self.toggle_button.setToolTip("A disabled entry stays in the file as a comment")
        self.remove_button = Button("Remove", "trash-2", on_click=self.remove_entries)
        for button in (self.add_button, self.toggle_button, self.remove_button):
            row.addWidget(button)
        return row

    def _raw(self) -> QWidget:
        self.raw = HostsEditor("Raw content of the Hosts file")
        self.raw.textChanged.connect(self._raw_edited)
        self.raw.undo_requested.connect(self.undo)
        self.raw.redo_requested.connect(self.redo)
        return self.raw

    # -- content -------------------------------------------------------------------

    @property
    def snapshot(self) -> HostsSnapshot:
        return self._context.hosts_monitor.snapshot

    @property
    def has_changes(self) -> bool:
        return self.document.is_changed

    @property
    def _file_differs(self) -> bool:
        """Whether the file on disk is another version than the one being edited."""
        return version_of(self.snapshot) != self._version

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._fill_raw()

    def show_view(self, index: int) -> None:
        self.table.finish_editing()
        self.tabs.select(index)
        self._views.setCurrentIndex(index)
        self._parse()  # the table must not wait for a pause in typing
        self._fill_raw()
        if index == BACKUPS:
            self.history.open()
        self._update_buttons()

    def _file_changed(self) -> None:
        """The monitor read another version. Edits are never replaced by it."""
        snapshot = self.snapshot
        editing = self.table.state() == HostsSheet.State.EditingState or bool(self.document.drafts)
        same = version_of(snapshot) == self._version
        if self.has_changes or editing:
            if self.document.text == snapshot.raw and snapshot.source:
                self.document.saved(snapshot.source)
                self._version = version_of(snapshot)
        elif not same or self.document.base is None or snapshot.source is None:
            self._start_from(snapshot)
        self.refresh()

    def _start_from(self, snapshot: HostsSnapshot) -> None:
        self.document.load(snapshot.source)
        self._version = version_of(snapshot)
        self._content, self._parsed = snapshot.content, self.document.revision
        self._rows_fit = True

    def refresh(self) -> None:
        """Show the state of the file and the working copy. This does not read the file."""
        self._show_facts(self.snapshot)
        self._show_content()
        self._fill_raw()

    def _raw_edited(self) -> None:
        # Qt also reports new colours, for example after a change of the theme. A hidden editor can
        # hold an older text, which must never replace the working copy.
        if self._filling or self._raw_shows != self.document.revision:
            return
        self.document.type_text(self.raw.content)
        self._raw_shows = self.document.revision
        self._rows_fit = False
        self._parse_later.start()
        self._update_buttons()

    def _parse(self) -> None:
        self._parse_later.stop()
        document = self.document
        if document.revision == self._parsed or self._parsing:
            return
        text, drafts, revision = document.text, document.drafts, document.revision
        if len(text) < LARGE:
            self._parse_done(revision, parse_hosts(text, drafts))
            return
        self._parsing = True

        def done(content: HostsContent) -> None:
            self._parsing = False
            if revision == self.document.revision:
                self._parse_done(revision, content)
            else:
                self._parse()  # changed again; an outdated answer is not shown

        def failed(message: str) -> None:
            self._parsing = False
            show_error(self, message)

        run_in_background(self, lambda: parse_hosts(text, drafts), done, failed)

    def _parse_done(self, revision: int, content: HostsContent) -> None:
        self._content, self._parsed = content, revision
        self._rows_fit = True
        self._show_content()

    def _show_content(self) -> None:
        content, snapshot = self._content, self.snapshot
        active = content.count(EntryStatus.ACTIVE)
        commented = content.count(EntryStatus.COMMENTED)
        self.metrics.set_values(
            {
                "Total Entries": active + commented,
                "Active": active,
                "Commented": commented,
                "Invalid Lines": content.count(EntryStatus.INVALID),
                "Duplicate Names": len(content.duplicates),
                "Conflicting Names": len(content.conflicts),
            },
            [
                ("Active", active, HOSTS_STYLE[EntryStatus.ACTIVE][1]),
                ("Commented", commented, HOSTS_STYLE[EntryStatus.COMMENTED][1]),
            ],
            active + commented,
        )
        known = self.document.base is not None
        self.empty.title.setText("No entries" if known else "Nothing to show")
        self.empty.text.setText(
            "The Hosts file maps no names yet."
            if known
            else snapshot.message or "The Hosts file is being read."
        )
        if self._parsed == self.document.revision:
            self.model.update_rows(content.entries)
        self._show_page()
        self._mark_raw()
        self._update_buttons()

    def _mark_raw(self) -> None:
        invalid = (e.line for e in self._content.entries if e.status is EntryStatus.INVALID)
        self.raw.set_marks((line, "danger_soft") for line in invalid)

    def _update_buttons(self) -> None:
        changed, ready = self.has_changes, self.document.can_edit and not self.saving
        self.unsaved.setVisible(changed)
        self.save_button.setEnabled(changed and ready)
        self.save_button.setText("Saving…" if self.saving else "Save Changes")
        differs = self.snapshot.is_available and self._file_differs
        self.discard_button.setEnabled((changed or differs) and not self.saving)
        self.conflict.setVisible(differs and not self.saving)
        obstacle = self.document.base.obstacle if self.document.base else ""
        message = self.snapshot.message or obstacle
        self.problem.text.setText(message)
        self.problem.setVisible(bool(message))
        self.raw.setReadOnly(not ready)
        editing = self._views.currentIndex() != BACKUPS
        self.raw.can_undo, self.raw.can_redo = self.document.can_undo, self.document.can_redo
        for button, usable in (
            (self.undo_button, self.raw.can_undo),
            (self.redo_button, self.raw.can_redo),
        ):
            button.setVisible(editing)
            button.setEnabled(ready and usable)
        if self.history.busy != self.saving:
            self.history.busy = self.saving
            self.history.update_buttons()
        for button in (self.edit_button, self.backup_button):
            button.setEnabled(self.snapshot.is_available and not self.saving)
        ready = ready and self._rows_fit
        self.model.can_edit = ready
        selected = self.selected_entries()
        for button in (self.add_button, self.append_button, self.first_button):
            button.setEnabled(ready)
        self.first_button.setVisible(self.document.can_edit)
        self.remove_button.setEnabled(ready and bool(selected))
        usable = [e for e in selected if self.model.can_toggle(e)]
        self.toggle_button.setEnabled(ready and bool(usable))
        disabling = not usable or any(e.enabled for e in usable)
        self.toggle_button.setText("Disable" if disabling else "Enable")
        self.toggle_button.set_icon("ban" if disabling else "check")

    def _show_facts(self, snapshot: HostsSnapshot) -> None:
        known = snapshot.is_available
        left = [Fact("Operating system", snapshot.system), Fact("Hosts file", snapshot.path, True)]
        if snapshot.resolved_path != snapshot.path:
            left.append(Fact("Physical path", snapshot.resolved_path, True))
        left.append(Fact("Last modified", local_text(snapshot.modified, "Unknown")))
        write = "Yes" if snapshot.writable else "No, the system asks when you save"
        if snapshot.locked:
            write = "No, the file is marked read-only"
        right = [
            Fact("Availability", snapshot.availability.label),
            Fact("Read permission", "Yes" if known else "Unknown"),
            Fact("Write permission", write if known else "Unknown"),
        ]
        if snapshot.availability.value == "denied":
            right[1] = Fact("Read permission", "No")
        if [*left, *right] == self.facts:
            return
        self.facts = [*left, *right]
        holder = QWidget()
        columns = QHBoxLayout(holder)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(Space.XL)
        for facts, share in ((left, 3), (right, 2)):  # a path needs more room
            grid = fact_grid()
            row = add_facts(grid, 0, facts, name_width=112)
            grid.setRowStretch(row, 1)
            columns.addLayout(grid, share)
        self._state_box.replaceWidget(self._state_facts, holder)
        self._state_facts.deleteLater()
        self._state_facts = holder

    def _fill_raw(self) -> None:
        """Only while it is visible: laying out a large text takes time."""
        if not self.isVisible() or self._views.currentIndex() != RAW:
            return
        self._filling = True
        try:
            self.raw.show_text(self.document.text)
            self._raw_shows = self.document.revision
        finally:
            self._filling = False
        self._mark_raw()  # marks need the lines that they belong to

    def _filter(self) -> None:
        self._typing.stop()
        needle = self.search.text().strip().casefold()
        self.filter.set_filter(
            (lambda e: any(needle in text.casefold() for text in e.search_text)) if needle else None
        )
        self._show_page()

    def _show_page(self) -> None:
        needle = self.search.text().strip()
        visible, total = self.filter.rowCount(), len(self.model.rows)
        self.shown.setText(f"{visible:,} of {total:,}" if needle else "")
        page = _TABLE if visible else _NO_MATCH if total else _NO_ENTRIES
        self.entries_stack.setCurrentIndex(page)

    # -- editing entries -----------------------------------------------------------

    def selected_entries(self) -> list[HostsEntry]:
        return [self.filter.row_at(row) for row in self.table.selected_rows()]

    def _change_cells(
        self, changes: Mapping[int, Values], new_rows: Sequence[Values] = ()
    ) -> list[int]:
        """Every change of the table goes through here, as one step that can be undone."""
        if not self.model.can_edit:
            return []
        added = self.document.set_cells(changes, new_rows)
        if len(self.document.text) >= LARGE:
            self._show_changed_rows(changes, added)
        self._after_table_change()
        return added

    def _show_changed_rows(self, changes: Mapping[int, Values], added: Sequence[int]) -> None:
        """A large file is parsed in the background, but the user sees the change at once."""
        found = self.document.entries([*changes, *added])
        rows = [found.get(e.line, e) for e in self.model.rows]
        self.model.update_rows([*rows, *(found[n] for n in added if n in found)])

    def _after_table_change(self) -> None:
        self._parse()
        self._fill_raw()
        self._show_page()
        self._update_buttons()

    def add_entry(self) -> None:
        self.table.finish_editing()
        self._show_all_rows()
        if self._change_cells({}, [{}]):
            row = self.filter.rowCount() - 1
            self.table.go_to(row, ADDRESS)
            self.table.scrollToBottom()
            self.table.setFocus()

    def _show_all_rows(self) -> None:
        """Or a new row could be hidden by the search."""
        if self.search.text():
            self.search.clear()
            self._filter()

    def paste(self) -> None:
        """Spread the clipboard over the editable cells, from the selected cell on."""
        if not self.model.can_edit:
            return
        start, column = self.table.paste_start()
        cells = clipboard_cells(column)
        if not cells:
            return
        chosen = self.table.selected_cells()
        if len(cells) == 1 and len(cells[0]) == 1 and len(chosen) > 1:
            self._set_cells(chosen, cells[0][0])  # one value for all selected cells
            return
        fields = fields_from(column)
        values = [{f: v for (_, f), v in zip(fields, row, strict=False)} for row in cells]
        lines = [self.filter.row_at(r).line for r in range(start, self.filter.rowCount())]
        extra = values[len(lines) :]
        if extra:
            self._show_all_rows()
        shown = {e.line: e for e in self.model.rows}
        added = self._change_cells(dict(zip(lines, values, strict=False)), extra)
        width = min(len(fields), max(len(row) for row in cells))
        touched = {*lines[: len(values)], *added}
        rows = [r for r, e in enumerate(self.filter.visible_rows()) if e.line in touched]
        if len(rows) <= 2_000:  # selecting more takes longer than pasting
            self.table.select_block(rows, [c for c, _ in fields[:width]])
        self._tell_about_paste(cells, len(fields), len(added), len(shown))

    def _tell_about_paste(
        self, cells: Sequence[Sequence[str]], room: int, added: int, before: int
    ) -> None:
        lost = sum(any(value.strip() for value in row[room:]) for row in cells)
        if lost:
            self._notify(
                f"{plural(lost, 'row')} had more columns than fit right of the selected cell. "
                "The extra values were not pasted.",
                "Undo",
                self.undo,
            )
        elif added and before:
            self._notify(f"{plural(len(cells), 'row')} pasted, {added:,} of them new")

    def _set_cells(self, cells: Sequence[tuple[int, int]], value: str) -> None:
        changes: dict[int, dict[str, str]] = {}
        for row, column in cells:
            changes.setdefault(self.filter.row_at(row).line, {})[FIELDS[column]] = value
        self._change_cells(changes)

    def clear_cells(self) -> None:
        self._set_cells(self.table.selected_cells(), "")

    def toggle_entries(self) -> None:
        entries = [e for e in self.selected_entries() if self.model.can_toggle(e)]
        enable = not any(e.enabled for e in entries)
        self._change_cells({e.line: {"enabled": enable} for e in entries if e.enabled != enable})

    def remove_entries(self) -> None:
        lines = {e.line for e in self.selected_entries()}
        if not lines or not self.model.can_edit:
            return
        self.table.clearSelection()
        self.document.remove(lines)
        self._rows_fit = False
        self._after_table_change()
        revision = self.document.revision

        def undo() -> None:
            if self.document.revision == revision:
                self.undo()

        self._notify(f"{plural(len(lines), 'row')} removed, not saved yet", "Undo", undo)

    def undo(self) -> None:
        self._step_history(self.document.undo)

    def redo(self) -> None:
        self._step_history(self.document.redo)

    def _step_history(self, step: Callable[[], None]) -> None:
        if self.saving or not self.document.can_edit:
            return
        before, revision = self.document.text, self.document.revision
        step()
        if self.document.revision == revision:
            return
        self._rows_fit = False
        self._after_table_change()
        if self._views.currentIndex() == RAW:
            self.raw.go_to_change(before)

    def _entry_menu(self, position: QPoint) -> None:
        if menu := self.build_entry_menu():
            menu.exec(position)
            menu.deleteLater()

    def build_entry_menu(self) -> QMenu:
        menu = QMenu(self)
        ready, cells = self.model.can_edit, bool(self.table.selected_cells())
        toggle = self.toggle_button
        for text, icon, run, usable in (
            ("Cut", "", self.table.cut, ready and cells),
            ("Copy", "copy", self.table.copy, self.table.selectionModel().hasSelection()),
            ("Paste", "", self.paste, ready),
            ("Clear Cells", "eraser", self.clear_cells, ready and cells),
            ("", "", None, False),
            (
                toggle.text(),
                "check" if toggle.text() == "Enable" else "ban",
                self.toggle_entries,
                toggle.isEnabled(),
            ),
            ("Remove Rows", "trash-2", self.remove_entries, self.remove_button.isEnabled()),
        ):
            if run is None:
                menu.addSeparator()
                continue
            action = menu.addAction(text)
            if icon:
                action.setIcon(theme().icon(icon))
            action.setEnabled(usable)
            action.triggered.connect(lambda _=False, r=run: r())
        return menu

    # -- saving --------------------------------------------------------------------

    def discard(self) -> None:
        if confirm(
            self,
            "Discard your changes?",
            "The page shows the Hosts file as it is on disk. Your edits are lost.",
            "Discard Changes",
            danger=True,
        ):
            self.forget_changes()

    def forget_changes(self) -> None:
        self._start_from(self.snapshot)
        self.refresh()

    def save(self) -> None:
        self.table.finish_editing()
        if self.saving or not self.has_changes:
            return
        if problems := self.document.problems():
            self._show_problems(problems)
            return
        version = self._version
        if self._file_differs and self.snapshot.is_available:
            if not confirm(
                self,
                "Replace the changed Hosts file?",
                "Another program changed the Hosts file after you started editing. Saving replaces "
                "its version with yours. The current file is backed up first.",
                "Replace File",
                danger=True,
            ):
                return
            version = version_of(self.snapshot)
        try:
            data = self.document.encode()
        except AppError as exc:
            show_error(self, str(exc), "Not saved")
            return
        self._write(lambda window: self._context.hosts.save(data, version, window))

    def _write(self, action: Callable[[int], SavedHosts | None]) -> None:
        window = int(self.window().winId())
        self.saving = True
        self._update_buttons()
        run_in_background(self, lambda: action(window), self._saved, self._save_failed)

    def _show_problems(self, problems: list[tuple[int, str]]) -> None:
        lines = "\n".join(f"Line {number}: {text}" for number, text in problems[:5])
        if len(problems) > 5:
            lines += f"\nand {len(problems) - 5:,} more"
        self._show_line(problems[0][0])
        show_error(self, f"Correct these lines first. Nothing was written.\n\n{lines}", "Not saved")

    def _show_line(self, number: int) -> None:
        """In the table when it has the line, otherwise in the text."""
        row = -1
        if self._views.currentIndex() != RAW:
            self._show_all_rows()
            self._parse()
            rows = enumerate(self.filter.visible_rows())
            row = next((r for r, e in rows if e.line == number), -1)
        if row >= 0:
            self.show_view(ENTRIES)
            entry = self.filter.row_at(row)
            column = HOSTNAMES if not cell_problem(entry, ADDRESS) else ADDRESS
            self.table.go_to(row, column)
            self.table.setFocus()
            return
        self.show_view(RAW)
        cursor = QTextCursor(self.raw.document().findBlockByNumber(number - 1))
        self.raw.setTextCursor(cursor)
        self.raw.setFocus()

    def _saved(self, saved: SavedHosts | None) -> None:
        self.saving = False
        if saved is None:
            self._update_buttons()
            self._notify("Not authorised, so the Hosts file is unchanged. Your edits are kept.")
            return
        source = saved.snapshot.source
        if source and self.document.text == source.text:
            self.document.saved(source)  # undo still works after saving
            self._version = version_of(saved.snapshot)
        else:
            self._start_from(saved.snapshot)
        self._context.hosts_monitor.adopt(saved.snapshot)  # refreshes the page as well
        self._parse()
        self.history.refresh()
        self._notify("Hosts file saved and checked", "Show backup", lambda: self.show_view(BACKUPS))

    def _save_failed(self, message: str, title: str = "Not saved") -> None:
        self.saving = False
        self._update_buttons()
        self._context.hosts_monitor.refresh()
        self.history.refresh()
        show_error(self, message, title)

    def focus_search(self) -> None:
        if self._views.currentIndex() == BACKUPS:
            self.history.focus_search()
            return
        self.show_view(ENTRIES)
        self.search.setFocus()

    # -- other versions ------------------------------------------------------------

    def review_conflict(self) -> None:
        old, new = self.snapshot.raw, self.document.text
        self._compare(
            lambda: compare_texts(old, new),
            lambda lines: HostsCompareDialog(
                self,
                "Your changes and the new Hosts file",
                "Added and removed describe what saving your version would do to the file.",
                lines,
                "Hosts file on disk",
                "Your unsaved version",
            ).exec(),
        )

    def compare_backup(self, backup: HostsBackup) -> None:
        current = self.snapshot.raw

        def compare() -> list[DiffLine]:
            source, _ = self._context.hosts.backups.content(backup)
            return compare_texts(source.text, current)

        def show(lines: list[DiffLine]) -> None:
            created = local_text(backup.created, backup.name)
            HostsCompareDialog(
                self,
                "Compare with the current Hosts file",
                "What changed from the backup to the file that this computer uses now. Unsaved "
                "changes are not part of it.",
                lines,
                f"Backup of {created}",
                "Current Hosts file",
            ).exec()

        if self._file_is_known():
            self._compare(compare, show)

    def prepare_restore(self, backup: HostsBackup) -> None:
        """Check the backup and show what would change. Nothing is written before the answer."""
        if self.saving or not self._file_is_known():
            return
        now, version = self.snapshot.source, version_of(self.snapshot)

        def compare() -> tuple[list[DiffLine], bool]:
            data = self._context.hosts.backups.verified(backup)
            old = now.text if now else ""
            return compare_texts(old, decode(data).text), now is not None and data == now.data

        def ask(found: tuple[list[DiffLine], bool]) -> None:
            lines, same = found
            if same:
                self._notify("The Hosts file already has the content of this backup")
                return
            dialog = RestoreDialog(
                self,
                backup,
                lines,
                has_changes=self.has_changes,
                needs_rights=not self.snapshot.writable,
            )
            if dialog.exec():
                self._write_restore(backup, version)

        self._compare(compare, ask)

    def _write_restore(self, backup: HostsBackup, version: str) -> None:
        def restored(saved: SavedHosts | None) -> None:
            self.saving = False
            if saved is None:
                self._update_buttons()
                self._notify("Not authorised, so the backup was not restored.")
                return
            self._start_from(saved.snapshot)
            self._context.hosts_monitor.adopt(saved.snapshot)
            self.history.refresh()
            self._notify("Backup restored and checked")

        window = int(self.window().winId())
        self.saving = True
        self._update_buttons()
        run_in_background(
            self,
            lambda: self._context.hosts.restore(backup, version, window),
            restored,
            lambda message: self._save_failed(message, "Not restored"),
        )

    def _file_is_known(self) -> bool:
        if not self.snapshot.is_available:
            show_error(self, self.snapshot.message or "The Hosts file has not been read yet.")
        return self.snapshot.is_available

    def _compare[T](self, work: Callable[[], T], show: Callable[[T], object]) -> None:
        def failed(message: str) -> None:
            show_error(self, message)
            self.history.refresh()

        run_in_background(self, work, show, failed)

    # -- actions -------------------------------------------------------------------

    def read_again(self) -> None:
        self._context.hosts_monitor.refresh()

    def copy_path(self) -> None:
        QGuiApplication.clipboard().setText(self.snapshot.path)
        self._notify("File path copied")

    def reveal(self) -> None:
        try:
            self._context.hosts.reveal()
        except AppError as exc:
            show_error(self, str(exc))

    def backup(self) -> None:
        def done(made: HostsBackup) -> None:
            self.history.refresh()
            self._notify(f"Saved {made.name}", "Show backup", lambda: self.show_view(BACKUPS))

        run_in_background(
            self,
            self._context.hosts.backup,
            done,
            lambda message: show_error(self, message, "Backup failed"),
        )

    def edit(self) -> None:
        if self.has_changes and not confirm(
            self,
            "Open the file without your changes?",
            "The external editor shows the Hosts file as it is on disk. Your unsaved changes stay "
            "on this page. If you save in both places, you have to choose one version.",
            "Open Editor",
        ):
            return
        window = int(self.window().winId())
        self.edit_button.setEnabled(False)  # the UAC question is open until it is answered
        run_in_background(
            self,
            lambda: self._context.hosts.edit_as_admin(window),
            self._edit_decided,
            self._edit_failed,
        )

    def _edit_decided(self, outcome: EditStart) -> None:
        self._update_buttons()
        if outcome is EditStart.CANCELLED:
            self._notify("Not authorised, so the editor was not opened.")
        elif IS_MAC:
            self._notify("Continue in Terminal. Saved changes appear here by themselves.")
        else:
            self._notify("Opened in Notepad. Saved changes appear here by themselves.")

    def _edit_failed(self, message: str) -> None:
        self._update_buttons()
        show_error(self, message)
