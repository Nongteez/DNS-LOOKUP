"""Backup History: the Hosts file backups, and beside them the content of the selected one."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QResizeEvent, QShowEvent
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QMenu,
    QSplitter,
    QStackedLayout,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from dns_inspector.app import AppContext
from dns_inspector.core.clock import local_text
from dns_inspector.core.errors import AppError
from dns_inspector.models.hosts import EntryStatus, HostsContent, HostsEntry, HostsText
from dns_inspector.models.hosts_backup import BackupKind, HostsBackup, Integrity
from dns_inspector.platform.hosts_writer import digest
from dns_inspector.ui.actions import Notify, open_folder
from dns_inspector.ui.components.basic import (
    Button,
    ElidedLabel,
    EmptyState,
    IconLabel,
    TabBar,
    label,
)
from dns_inspector.ui.components.facts import Fact, add_facts, fact_grid
from dns_inspector.ui.components.hosts_editor import HostsEditor
from dns_inspector.ui.components.hosts_sheet import READ_ONLY_COLUMNS
from dns_inspector.ui.components.table import DataTable
from dns_inspector.ui.dialogs.base import confirm, show_error
from dns_inspector.ui.dialogs.hosts_compare_dialog import integrity_text
from dns_inspector.ui.status_style import INTEGRITY_STYLE
from dns_inspector.ui.table_models.list_model import ListColumn, ListFilter, ListModel
from dns_inspector.ui.text import tooltip
from dns_inspector.ui.themes.theme import theme
from dns_inspector.ui.themes.tokens import Size, Space
from dns_inspector.workers.task import run_in_background

RAW_TEXT, PARSED = range(2)
_CONTENT, _MESSAGE = range(2)
_COPY = "Copy Content"
_NOT_RECORDED = "Not recorded"
_LIST_SHARE, _PREVIEW_SHARE = 40, 60
_ROOM_FOR_MAPPINGS = 370  # width of the list; below it the preview still shows the number
_ROOM_FOR_COPY = 590  # width of the preview; below it the button has only its icon
_ROOM_FOR_DETAILS = 340  # height of the preview
_DAYS = (("Any date", None), ("Today", 0), ("Last 7 days", 6), ("Last 30 days", 29))


def _time(created: str) -> str:
    return local_text(created, "Unknown")


def _count(value: int | None) -> str:
    return "Unknown" if value is None else f"{value:,}"


def _size(value: int) -> str:
    """Short, for the list. The preview shows the exact number."""
    if value < 1000:
        return f"{value} B"
    return f"{value / 1024:.1f} KB" if value < 1_000_000 else f"{value / 1024 / 1024:.1f} MB"


def _short_kind(kind: BackupKind) -> str:
    return "Unknown" if kind is BackupKind.UNKNOWN else kind.label.removesuffix(" Backup")


def _warning(backup: HostsBackup) -> tuple[str, str] | None:
    """Only a backup that cannot be restored is marked in the list."""
    damaged = backup.integrity in (Integrity.CHANGED, Integrity.UNREADABLE)
    return INTEGRITY_STYLE[backup.integrity] if damaged else None


_CREATED, _TYPE, _MAPPINGS, _SIZE = range(4)
_COLUMNS: list[ListColumn[HostsBackup]] = [
    ListColumn("Created", 144, lambda b: _time(b.created), sort=lambda b: b.created),
    ListColumn(
        "Type",
        100,
        lambda b: _short_kind(b.kind),
        icon=_warning,
        tip=lambda b: f"{b.kind.label}\n{b.name}\n{integrity_text(b)}",
    ),
    ListColumn("Mappings", 84, lambda b: _count(b.total), sort=lambda b: b.total or 0),
    ListColumn("Size", 66, lambda b: _size(b.size), sort=lambda b: b.size),
]


class BackupTable(DataTable):
    def resizeEvent(self, event: QResizeEvent) -> None:
        """Rather one column less than scrolling sideways."""
        self.setColumnHidden(_MAPPINGS, self.width() < _ROOM_FOR_MAPPINGS)
        super().resizeEvent(event)


class HostsHistory(QWidget):
    compare_requested = Signal(object)  # HostsBackup
    restore_requested = Signal(object)

    def __init__(self, context: AppContext, notify: Notify) -> None:
        super().__init__()
        self._context = context
        self._notify = notify
        self._loading = self._again = False
        self.busy = False  # while the Hosts file is written
        self._wanted = ""  # name of the selected backup, which outlives reading the folder again
        self._shown: HostsBackup | None = None  # what the preview shows or is reading
        self._request = 0
        self._updating = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Space.MD)
        layout.addLayout(self._toolbar())
        self.preview = HostsPreview()
        self.preview.copy_button.clicked.connect(self._copy_selected)
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(Space.MD)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(self._list())
        self.splitter.addWidget(self.preview)
        for index, share in enumerate((_LIST_SHARE, _PREVIEW_SHARE)):
            self.splitter.setStretchFactor(index, share)
        self.splitter.setSizes([_LIST_SHARE * 10, _PREVIEW_SHARE * 10])
        self.splitter.handle(1).setToolTip("Drag to change the width of both sides")
        holder = QWidget()
        self._stack = QStackedLayout(holder)
        self._stack.addWidget(self.splitter)
        self.empty = EmptyState("archive", "No backups yet", "")
        self._stack.addWidget(self.empty)
        layout.addWidget(holder, 1)
        self._typing = QTimer(self, singleShot=True, interval=150)
        self._typing.timeout.connect(self._filter)
        self.search.textChanged.connect(lambda: self._typing.start())
        # A small file is there at once. Only a slow one replaces the old text with a note.
        self._waiting = QTimer(self, singleShot=True, interval=150)
        self._waiting.timeout.connect(lambda: self.preview.show_message("Reading the backup…"))
        self._filter()

    # -- construction ------------------------------------------------------------------

    def _list(self) -> DataTable:
        self.model: ListModel[HostsBackup] = ListModel(_COLUMNS)
        self.filter = ListFilter(self.model)
        self.table = BackupTable(self.filter, "Hosts file backups", multi=False)
        header = self.table.horizontalHeader()
        header.setSortIndicator(_CREATED, Qt.SortOrder.DescendingOrder)
        self.table.setSortingEnabled(True)
        for index, column in enumerate(_COLUMNS):
            self.table.setColumnWidth(index, column.width)
        header.setSectionResizeMode(_TYPE, QHeaderView.ResizeMode.Stretch)
        self.table.setMinimumWidth(284)
        self.table.activated_row.connect(lambda _: self.preview.focus_content())
        self.table.selectionModel().selectionChanged.connect(lambda *_: self._selection_changed())
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        return self.table

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._load()

    def _toolbar(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(Space.SM)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search backups")
        self.search.setAccessibleName("Search backups")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(120)
        self.search.setMaximumWidth(260)
        row.addWidget(self.search, 1)
        self.kind = QComboBox()
        self.kind.setAccessibleName("Backup type")
        self.kind.addItem("All types", None)
        for kind in BackupKind:
            self.kind.addItem(kind.label, kind)
        self.age = QComboBox()
        self.age.setAccessibleName("Creation date")
        for text, days in _DAYS:
            self.age.addItem(text, days)
        for box in (self.kind, self.age):
            box.setMinimumWidth(108)  # narrower than its longest text in the smallest window
            box.currentIndexChanged.connect(lambda _: self._filter())
            row.addWidget(box)
        row.addStretch()
        self.compare_button = Button(
            "Compare",
            "git-compare-arrows",
            tooltip="Compare with the current Hosts file",
            on_click=lambda: self.compare_requested.emit(self.selected),
        )
        self.restore_button = Button(
            "Restore",
            "history",
            tooltip="Shows what would change and asks before anything is written",
            on_click=lambda: self.restore_requested.emit(self.selected),
        )
        self.more_button = Button("", "ellipsis", tooltip="More actions")
        self.more_button.clicked.connect(
            lambda: self._menu(self.more_button.mapToGlobal(self.more_button.rect().bottomLeft()))
        )
        for button in (
            self.compare_button,
            self.restore_button,
            self.more_button,
        ):
            row.addWidget(button)
        return row

    # -- list --------------------------------------------------------------------------

    @property
    def selected(self) -> HostsBackup | None:
        rows = self.table.selected_rows()
        return self.filter.row_at(rows[0]) if rows else None

    def open(self) -> None:
        """The tab was opened: start with the newest backup."""
        self._wanted = ""
        if not self.preview.is_showing:
            self._shown = None  # try again; the file was perhaps in use
        self.refresh()

    def refresh(self) -> None:
        """Read the folder again. Backups can also be added or removed outside."""
        if self._loading:
            self._again = True
            return
        self._loading = True

        def done(backups: list[HostsBackup]) -> None:
            self._loading = False
            self._show(backups)
            if self._again:
                self._again = False
                self.refresh()

        def failed(message: str) -> None:
            self._loading = self._again = False
            self._show([])
            self.empty.title.setText("The backups cannot be shown")
            self.empty.text.setText(message)

        run_in_background(self, self._context.hosts.backups.list, done, failed)

    def _show(self, backups: list[HostsBackup]) -> None:
        self._updating = True  # selecting the same backup again is no change for the preview
        if self.model.rows != backups:
            self.model.set_rows(backups)
        self._filter()

    def _filter(self) -> None:
        self._typing.stop()
        needle = self.search.text().strip().casefold()
        kind, days = self.kind.currentData(), self.age.currentData()
        oldest = ""
        if days is not None:
            today = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
            oldest = local_text((today - timedelta(days=days)).isoformat())

        def accepts(backup: HostsBackup) -> bool:
            return (
                (kind is None or backup.kind == kind)  # Qt returns the plain text
                and (not oldest or local_text(backup.created, "") >= oldest)
                and (not needle or any(needle in t.casefold() for t in backup.search_text))
            )

        self._updating = True  # Qt may select a neighbour of a row that disappears
        self.filter.set_filter(accepts)
        found, total = self.filter.rowCount(), len(self.model.rows)
        self._stack.setCurrentIndex(0 if found else 1)
        self.empty.title.setText("No backup matches" if total else "No backups yet")
        self.empty.text.setText(
            "Change the search text or the filters."
            if total
            else "Choose Backup to make one. DNS Inspector also makes one before every save."
        )
        self._select_wanted()
        self._updating = False
        self._selection_changed()

    def _select_wanted(self) -> None:
        """The same backup as before or else the newest one, in whatever order the table is."""
        visible = {backup.name: row for row, backup in enumerate(self.filter.visible_rows())}
        newest = next((b.name for b in self.model.rows if b.name in visible), "")
        name = self._wanted if self._wanted in visible else newest
        if name and not (self.selected and self.selected.name == name):
            self.table.selectRow(visible[name])

    def _selection_changed(self) -> None:
        if self._updating:
            return
        if self.selected:
            self._wanted = self.selected.name
        self.update_buttons()
        self._load()

    def _load(self) -> None:
        """Show the content of the selected backup, as it is in its file."""
        backup = self.selected
        if not self.isVisible() or (backup is not None and backup == self._shown):
            return
        self._shown = backup
        self._request += 1
        request = self._request
        if backup is None:
            self._waiting.stop()
            self.preview.show_message("Select a backup to see its content.")
            return
        self._waiting.start()

        def done(found: tuple[HostsText, HostsContent]) -> None:
            if request == self._request:  # otherwise another backup was selected meanwhile
                self._waiting.stop()
                self.preview.show_backup(backup, *found)
                if digest(found[0].data) != backup.checksum:
                    self.refresh()  # changed since the folder was read

        def failed(message: str) -> None:
            if request == self._request:
                self._waiting.stop()
                self.preview.show_message(message, backup)
                self.refresh()  # it may be gone; an unchanged entry is not read again

        run_in_background(self, lambda: self._context.hosts.backups.content(backup), done, failed)

    def update_buttons(self) -> None:
        backup = self.selected
        readable = backup is not None and backup.integrity is not Integrity.UNREADABLE
        self.compare_button.setEnabled(readable)
        self.restore_button.setEnabled(readable and not self.busy)
        self.more_button.setEnabled(backup is not None)

    def _context_menu(self, place: QPoint) -> None:
        if self.table.indexAt(place).isValid():
            self._menu(self.table.viewport().mapToGlobal(place))

    def _menu(self, position: QPoint) -> None:
        if menu := self.build_menu():
            menu.exec(position)
            menu.deleteLater()

    def build_menu(self) -> QMenu | None:
        backup = self.selected
        if backup is None:
            return None
        menu = QMenu(self)
        readable, ready = self.compare_button.isEnabled(), self.restore_button.isEnabled()
        for text, icon, run, usable in (
            (
                "Compare with Current Hosts File",
                "git-compare-arrows",
                lambda: self.compare_requested.emit(backup),
                readable,
            ),
            ("Restore Backup…", "history", lambda: self.restore_requested.emit(backup), ready),
            ("", "", None, False),
            ("Copy Content", "copy", lambda: self.copy_content(backup), readable),
            ("Open File", "file-text", lambda: self.open_file(backup), True),
            ("Open Location", "folder-open", lambda: self.reveal(backup), True),
            ("Export Backup…", "download", lambda: self.export(backup), readable),
            ("", "", None, False),
            ("Delete Backup…", "trash-2", lambda: self.delete(backup), not self.busy),
        ):
            if run is None:
                menu.addSeparator()
                continue
            action = menu.addAction(theme().icon(icon), text)
            action.setEnabled(usable)
            action.triggered.connect(lambda _=False, r=run: r())
        return menu

    # -- actions -----------------------------------------------------------------------

    def focus_search(self) -> None:
        inside = self.preview.isAncestorOf(self.focusWidget()) if self.focusWidget() else False
        (self.preview.search if inside else self.search).setFocus()

    def _copy_selected(self) -> None:
        if self.selected:
            self.copy_content(self.selected)

    def copy_content(self, backup: HostsBackup) -> None:
        def done(found: tuple[HostsText, HostsContent]) -> None:
            QGuiApplication.clipboard().setText(found[0].text)
            self._notify("Content of the backup copied")

        run_in_background(
            self, lambda: self._context.hosts.backups.content(backup), done, self._failed
        )

    def _path(self, backup: HostsBackup) -> Path | None:
        try:
            path = self._context.hosts.backups.path(backup)
            if not path.is_file():
                raise AppError(f"{backup.name} no longer exists in the backup folder.")
        except AppError as exc:
            self._failed(str(exc))
            return None
        return path

    def open_file(self, backup: HostsBackup) -> None:
        if path := self._path(backup):
            open_folder(path)

    def reveal(self, backup: HostsBackup) -> None:
        try:
            self._context.hosts.reveal(backup)
        except AppError as exc:
            self._failed(str(exc))

    def export(self, backup: HostsBackup) -> None:
        start = self._context.storage.layout.exports / backup.name
        name, _ = QFileDialog.getSaveFileName(
            self, "Export backup", str(start), "Text files (*.txt);;All files (*)"
        )
        if not name:
            return
        try:
            target = self._context.hosts.backups.export(backup, Path(name))
        except AppError as exc:
            self._failed(str(exc))
        else:
            self._notify(f"Saved {target.name}", "Open folder", lambda: open_folder(target.parent))

    def delete(self, backup: HostsBackup) -> None:
        if not confirm(
            self,
            "Delete this backup?",
            f"{backup.name}\n{backup.kind.label}, {local_text(backup.created, 'date unknown')}\n\n"
            "Only this backup is deleted, and it cannot be undone. The Hosts file of this "
            "computer does not change.",
            "Delete Backup",
            danger=True,
        ):
            return
        try:
            self._context.hosts.backups.delete(backup)
        except AppError as exc:
            self._failed(str(exc))
        else:
            self._notify("Backup deleted")
        self.refresh()

    def _failed(self, message: str) -> None:
        show_error(self, message)
        self.refresh()


def _state_text(backup: HostsBackup) -> str:
    kind = "Type not recorded" if backup.kind is BackupKind.UNKNOWN else backup.kind.label
    unrecorded = backup.integrity is Integrity.UNRECORDED
    return f"{kind} · {'Checksum not recorded' if unrecorded else backup.integrity.label}"


class HostsPreview(QWidget):
    """One backup, as text or as entries. Nothing here can change it."""

    def __init__(self) -> None:
        super().__init__()
        self._user_choice: bool | None = None  # whether the user wants to see the details
        self._stack = QStackedLayout(self)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Space.SM)
        layout.addLayout(self._heading())
        layout.addLayout(self._facts())
        self.state = QWidget()
        state = QHBoxLayout(self.state)
        state.setContentsMargins(0, 0, 0, 0)
        state.setSpacing(Space.XS)
        self._integrity = QHBoxLayout()
        state.addLayout(self._integrity)
        self.summary = ElidedLabel(role="muted")
        state.addWidget(self.summary, 1)
        layout.addWidget(self.state)
        self.details = QWidget()
        self._details_layout = QVBoxLayout(self.details)
        self._details_layout.setContentsMargins(0, 0, 0, 0)
        self._details_grid = QWidget()
        self._details_layout.addWidget(self._details_grid)
        layout.addWidget(self.details)
        self.model: ListModel[HostsEntry] = ListModel(READ_ONLY_COLUMNS)
        self.filter = ListFilter(self.model)
        self.table = DataTable(self.filter, "Entries of the backup")
        self.table.horizontalHeader().setSortIndicator(-1, self.filter.sortOrder())
        self.table.setSortingEnabled(True)
        for index, column in enumerate(READ_ONLY_COLUMNS):
            self.table.setColumnWidth(index, column.width)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.raw = HostsEditor("Raw content of the backup", read_only=True)
        for view in (self.raw, self.table):
            view.setMinimumHeight(40)  # with a notice above, the smallest window has no more
        self._views = QStackedWidget()
        self._views.addWidget(self.raw)
        self._views.addWidget(self.table)
        layout.addWidget(self._views, 1)
        self._stack.addWidget(content)
        self.message = EmptyState("file-text", "", "")
        self.message.text.setFixedWidth(300)
        self._stack.addWidget(self.message)
        self._typing = QTimer(self, singleShot=True, interval=150)
        self._typing.timeout.connect(self._search)
        self.search.textChanged.connect(lambda: self._typing.start())
        self.search.returnPressed.connect(self.raw.find_next)
        self.show_mode(RAW_TEXT)
        self.show_message("Select a backup to see its content.")

    def _heading(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(Space.SM)
        self.tabs = TabBar(
            [("Raw File Content", "file-text"), ("Parsed Entries", "list-checks")], secondary=True
        )
        self.tabs.changed.connect(self.show_mode)
        row.addWidget(self.tabs, 1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search content")
        self.search.setAccessibleName("Search the content of this backup")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(64)  # the wider font of macOS needs the room
        self.search.setMaximumWidth(180)
        row.addWidget(self.search)
        self.copy_button = Button(_COPY, "copy", tooltip="Copies the whole content of this backup")
        self.copy_button.setAccessibleName(_COPY)
        self.copy_button.setMinimumWidth(Size.CONTROL)  # it can lose its text
        row.addWidget(self.copy_button)
        self.details_button = Button(
            "", "info", "ghost", tooltip="Type, integrity, source, storage location and checksum"
        )
        self.details_button.setCheckable(True)
        self.details_button.clicked.connect(self._choose_details)
        row.addWidget(self.details_button)
        return row

    def _facts(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(Space.SM)
        self.title = label("", "strong")
        row.addWidget(self.title)
        self.created = ElidedLabel(role="muted")
        row.addWidget(self.created, 1)
        self.found = label("", "muted")
        row.addWidget(self.found)
        return row

    def show_backup(self, backup: HostsBackup, source: HostsText, content: HostsContent) -> None:
        self.title.setText(backup.name)
        size = f"{len(source.data):,} bytes"
        self.created.setText(f"{local_text(backup.created, 'Date unknown')} · {size} · Read-only")
        while item := self._integrity.takeAt(0):
            item.widget().deleteLater()
        mark = IconLabel(*INTEGRITY_STYLE[backup.integrity])
        mark.setToolTip(tooltip(integrity_text(backup)))
        self._integrity.addWidget(mark)
        self.summary.setText(
            f"{_state_text(backup)} · {_count(backup.total)} mappings: "
            f"{_count(backup.active)} active, {_count(backup.commented)} commented"
        )
        self._show_details(backup)
        self.model.set_rows(content.entries)
        self.raw.setPlainText("")
        self.raw.show_text(source.text)
        self.raw.set_marks(
            (e.line, "danger_soft") for e in content.entries if e.status is EntryStatus.INVALID
        )
        self._stack.setCurrentIndex(_CONTENT)
        self._search()

    def _show_details(self, backup: HostsBackup) -> None:
        holder = QWidget()
        grid = fact_grid()
        grid.setVerticalSpacing(2)
        holder.setLayout(grid)
        facts = [
            Fact("System", backup.system or _NOT_RECORDED),
            Fact("Source", backup.source or _NOT_RECORDED, bool(backup.source)),
            Fact("Stored in", backup.folder, True),
            Fact("SHA-256", backup.checksum, True),
        ]
        add_facts(grid, 0, facts, name_width=64)
        self._details_layout.replaceWidget(self._details_grid, holder)
        self._details_grid.deleteLater()
        self._details_grid = holder

    def show_message(self, text: str, backup: HostsBackup | None = None) -> None:
        """Instead of a content, so that no other backup is mistaken for the selected one."""
        self.message.title.setText("This backup cannot be shown" if backup else "")
        self.message.title.setVisible(backup is not None)
        self.message.text.setText(text)
        self._stack.setCurrentIndex(_MESSAGE)

    @property
    def is_showing(self) -> bool:
        return self._stack.currentIndex() == _CONTENT

    def focus_content(self) -> None:
        if self.is_showing:
            self._views.currentWidget().setFocus()

    def _choose_details(self, visible: bool) -> None:
        self._user_choice = visible
        self._fit_details()

    def _fit_details(self) -> None:
        """The content matters most, so a low window shows the details only on request."""
        visible = self._user_choice
        if visible is None:
            visible = self.height() >= _ROOM_FOR_DETAILS
        self.details_button.setChecked(visible)
        self.details.setVisible(visible)
        self.state.setVisible(visible)

    def minimumSizeHint(self) -> QSize:
        """Without the details, or the window could not become low enough to hide them."""
        size = super().minimumSizeHint()
        for part in (self.state, self.details):
            if not part.isHidden():
                size.setHeight(size.height() - part.minimumSizeHint().height() - Space.SM)
        return size

    def resizeEvent(self, event: QResizeEvent) -> None:
        text = _COPY if self.width() >= _ROOM_FOR_COPY else ""
        if self.copy_button.text() != text:
            self.copy_button.setText(text)
        super().resizeEvent(event)
        self._fit_details()

    def show_mode(self, index: int) -> None:
        self.tabs.select(index)
        self._views.setCurrentIndex(index)
        self._search()

    def _search(self) -> None:
        self._typing.stop()
        needle = self.search.text().strip()
        if self._views.currentIndex() == RAW_TEXT:
            found = self.raw.search(needle)
            self.found.setText(f"{found:,} found" if needle else "")
            return
        small = needle.casefold()
        self.filter.set_filter(
            (lambda e: any(small in text.casefold() for text in e.search_text)) if small else None
        )
        total = len(self.model.rows)
        self.found.setText(f"{self.filter.rowCount():,} of {total:,}" if small else "")
