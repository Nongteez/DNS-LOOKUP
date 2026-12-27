"""The application inventory as a spreadsheet: type, paste, import, check and correct."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from PySide6.QtCore import QModelIndex, QPoint, QSize, Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QGuiApplication
from PySide6.QtWidgets import (
    QComboBox,
    QCompleter,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

from dns_inspector.app import AppContext
from dns_inspector.core.cell_text import read_cells
from dns_inspector.core.clock import plural
from dns_inspector.core.direct_inventory import (
    BY_KEY,
    FIELDS,
    KEYS,
    Check,
    applications_from,
    check_inventory,
    guess_columns,
)
from dns_inspector.core.errors import AppError
from dns_inspector.models.direct_access import Application, RouteProvider
from dns_inspector.services.direct_route import RouteJudge
from dns_inspector.services.direct_template import write_template
from dns_inspector.ui.actions import Notify, open_folder
from dns_inspector.ui.components.basic import Button, ElidedLabel, EmptyState, label
from dns_inspector.ui.components.file_drop import dropped_file
from dns_inspector.ui.components.provider_logo import LogoImages
from dns_inspector.ui.components.sheet import CellSheet, SheetModel
from dns_inspector.ui.dialogs.base import Dialog, confirm, show_error
from dns_inspector.ui.direct.import_dialog import EXTENSIONS, InventoryImportDialog
from dns_inspector.ui.direct.parts import choice, search_field
from dns_inspector.ui.table_models.list_model import TINT_ROLE, ListColumn, ListFilter
from dns_inspector.ui.text import tooltip
from dns_inspector.ui.themes.theme import theme
from dns_inspector.ui.themes.tokens import Size, Space

NUMBER, STATE = 0, 1
_PROVIDER_ROLES = (
    Qt.ItemDataRole.DisplayRole,
    Qt.ItemDataRole.DecorationRole,
    Qt.ItemDataRole.ForegroundRole,
    Qt.ItemDataRole.ToolTipRole,
)
_FIRST = 2  # column of the first field
_ALWAYS = ("name", "domain", "origins", "provider", "protocol", "port", "path")
_HISTORY = 100


@dataclass(frozen=True, slots=True)
class Row:
    number: int
    app: Application
    check: Check

    @property
    def state(self) -> tuple[str, str, str]:
        """Wording, icon and colour."""
        if self.app.is_empty:
            return "Empty", "circle-dashed", "text_muted"
        if self.check.errors:
            return "Invalid", "circle-alert", "error"
        if self.check.missing_origin:
            return "No origin", "circle-dashed", "warning"
        if self.check.problems:
            return "Check", "triangle-alert", "warning"
        return "Ready", "circle-check", "text_secondary"


def _columns() -> list[ListColumn[Row]]:
    return [
        ListColumn("#", 48, lambda r: str(r.number + 1), sort=lambda r: r.number),
        ListColumn(
            "Check",
            112,
            lambda r: r.state[0],
            icon=lambda r: r.state[1:],
            token=lambda r: r.state[2],
            tip=lambda r: "\n".join(p.text for p in r.check.problems) or r.state[0],
        ),
        *(ListColumn(f.title, f.width, lambda r, k=f.key: getattr(r.app, k)) for f in FIELDS),
    ]


class _Model(SheetModel[Row]):
    edited = Signal(int, str, str)  # row number, field, value

    def __init__(self, images: LogoImages) -> None:
        super().__init__(_columns())
        self._images = images
        self.expected: Callable[[str], RouteProvider] = RouteProvider
        self.default = ""

    def set_providers(self, expected: Callable[[str], RouteProvider], default: str) -> None:
        self.expected, self.default = expected, default
        if self.rows:
            column = _FIRST + KEYS.index("provider")
            self.dataChanged.emit(self.index(0, column), self.index(len(self.rows) - 1, column))

    def _provider(self, row: Row, role: int) -> Any:
        """The logo of the provider that applies, and what an empty cell stands for."""
        own = row.app.provider.strip()
        provider = self.expected(own or self.default)
        if role == Qt.ItemDataRole.DecorationRole:
            return self._images.icon(provider.provider_id, provider.logo, Size.LOGO_CELL)
        if role == Qt.ItemDataRole.ForegroundRole:
            return None if own else theme().color("text_muted")
        if role == Qt.ItemDataRole.DisplayRole:
            return own or f"{self.default} (default)"
        text = provider.name if own else f"{provider.name}, the default of the profile"
        if not provider.references:
            text += (
                "\nNo mapping rule is known for this name, so its route cannot be verified. Add a "
                "reference profile in Cloud WAF Analysis, or enter the expected CNAME."
            )
        return tooltip(text)

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        flags = super().flags(index)
        if index.isValid() and index.column() >= _FIRST:
            flags |= Qt.ItemFlag.ItemIsEditable
        return flags

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = 0) -> Any:
        if role == Qt.ItemDataRole.ToolTipRole and section >= _FIRST:
            return tooltip(FIELDS[section - _FIRST].hint) or None
        return super().headerData(section, orientation, role)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if index.isValid() and index.column() >= _FIRST:
            row, key = self.rows[index.row()], KEYS[index.column() - _FIRST]
            if role == Qt.ItemDataRole.EditRole:
                return getattr(row.app, key)
            if role in (TINT_ROLE, Qt.ItemDataRole.ToolTipRole) and not row.app.is_empty:
                problems = [p for p in row.check.problems if p.field == key]
                if problems and role == TINT_ROLE:
                    bad = any(p.is_error for p in problems)
                    return "danger_soft" if bad else "warning_soft"
                if problems:
                    return tooltip("\n".join(p.text for p in problems))
            if key == "provider" and not row.app.is_empty and role in _PROVIDER_ROLES:
                return self._provider(row, role)
        return super().data(index, role)

    def setData(self, index: QModelIndex, value: Any, role: int = Qt.ItemDataRole.EditRole) -> bool:
        if not index.isValid() or role != Qt.ItemDataRole.EditRole or index.column() < _FIRST:
            return False
        row, key = self.rows[index.row()], KEYS[index.column() - _FIRST]
        if str(value) != getattr(row.app, key):
            self.edited.emit(row.number, key, str(value))
        return True


class InventorySheet(CellSheet):
    ROW_COLUMN = NUMBER

    def __init__(self, model: ListFilter[Row]) -> None:
        super().__init__(model, "Application inventory")
        self.EDITABLE = tuple(range(_FIRST, _FIRST + len(KEYS)))
        self.setProperty("inset", False)
        self.setIconSize(QSize(Size.LOGO_CELL, Size.LOGO_CELL))

    def show_fields(self, shown: Iterable[str]) -> None:
        """Typing, pasting and Tab skip the hidden columns."""
        keys = set(shown)
        self.EDITABLE = tuple(_FIRST + i for i, k in enumerate(KEYS) if k in keys)
        for index, key in enumerate(KEYS):
            self.setColumnHidden(_FIRST + index, key not in keys)


class SetValueDialog(Dialog):
    """One value for many rows."""

    def __init__(
        self, parent: QWidget, count: int, key: str, providers: Sequence[str] = ()
    ) -> None:
        super().__init__(parent, "Set a value", f"For {plural(count, 'selected row')}.")
        self.field: QComboBox = choice("Column", [(f.title, f.key) for f in FIELDS])
        self.field.setCurrentIndex(max(0, self.field.findData(key)))
        self.value = QLineEdit()
        self.value.setAccessibleName("Value")
        self._completer = QCompleter(list(providers), self)
        self._completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._completer.setCompletionMode(QCompleter.CompletionMode.UnfilteredPopupCompletion)
        self._names = ", ".join(providers)
        self.hint = label("", "caption", wrap=True)
        self.field.currentIndexChanged.connect(self._explain)
        for title, widget in (("Column", self.field), ("Value", self.value)):
            self.body.addWidget(label(title, "strong"))
            self.body.addWidget(widget)
        self.body.addWidget(self.hint)
        self.add_button("Cancel")
        self.add_button("Set Value", "primary", self.accept, default=True)
        self._explain()
        self.value.setFocus()

    def _explain(self) -> None:
        field = BY_KEY[self.field.currentData()]
        text = field.hint or "An empty value clears it."
        is_provider = field.key == "provider"
        if is_provider and self._names:
            text += f". Known providers: {self._names}"
        self.value.setCompleter(self._completer if is_provider else None)
        self.hint.setText(text)


class InventoryPanel(QWidget):
    changed = Signal()  # the user edited something
    selection_changed = Signal()

    def __init__(self, context: AppContext, notify: Notify) -> None:
        super().__init__()
        self._context, self._notify = context, notify
        self.applications: list[Application] = []
        self.checks: list[Check] = []
        self._undo: list[list[Application]] = []
        self._redo: list[list[Application]] = []
        self._shown = set(_ALWAYS)
        self.setAcceptDrops(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Space.SM)
        layout.addLayout(self._toolbar())
        layout.addLayout(self._filters())
        self.images = LogoImages(context.logos)
        self.model = _Model(self.images)
        self._providers: list[str] = []
        self.filter: ListFilter[Row] = ListFilter(self.model)
        # A row must not jump or vanish while the user corrects it.
        self.filter.setDynamicSortFilter(False)
        self.table = InventorySheet(self.filter)
        self.table.horizontalHeader().setSortIndicator(-1, self.filter.sortOrder())
        self.table.setSortingEnabled(True)
        for index, column in enumerate(self.model.columns):
            self.table.setColumnWidth(index, column.width)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        self.model.edited.connect(lambda row, key, value: self._change({row: {key: value}}))
        self.table.paste_requested.connect(self.paste)
        self.table.clear_requested.connect(self._clear_cells)
        self.table.undo_requested.connect(self.undo)
        self.table.redo_requested.connect(self.redo)
        self.table.selectionModel().selectionChanged.connect(self._selected)
        self.table.selectionModel().currentChanged.connect(lambda *_: self._explain())
        body = QWidget()
        self._stack = QStackedLayout(body)
        self._stack.addWidget(self.table)
        buttons = QWidget()
        row = QHBoxLayout(buttons)
        row.addWidget(Button("Import…", "upload", "primary", on_click=self.choose_file))
        row.addWidget(Button("Add Row", "plus", on_click=self.add_row))
        empty = EmptyState(
            "list-checks",
            "Enter the applications to check",
            "Import an Excel or CSV file, paste cells from a spreadsheet, or add rows. Enter "
            "only origins that you are authorized to test.",
        )
        empty.layout().insertWidget(4, buttons, 0, Qt.AlignmentFlag.AlignHCenter)
        self._stack.addWidget(empty)
        self._stack.addWidget(
            EmptyState("search", "No row matches", "Change the search or the filter.")
        )
        layout.addWidget(body, 1)
        bottom = QHBoxLayout()
        self.summary = label("", "secondary")
        bottom.addWidget(self.summary)
        bottom.addSpacing(Space.MD)
        self.problem = ElidedLabel("", "warning")
        bottom.addWidget(self.problem, 1)
        layout.addLayout(bottom)
        self.load([])

    def _toolbar(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(Space.SM)
        self.add_button = Button("Add Row", "plus", on_click=self.add_row)
        self.import_button = Button(
            "Import…", "upload", tooltip="Import from Excel or CSV", on_click=self.choose_file
        )
        self.template_button = Button(
            "Template…", "download", tooltip="Save an Excel file with all columns and examples",
            on_click=self.save_template,
        )  # fmt: skip
        self.set_button = Button("Set Value…", "pencil", on_click=self.set_value)
        self.delete_button = Button("Delete Rows", "trash-2", on_click=self.delete_rows)
        self.undo_button = Button("", "undo-2", "ghost", tooltip="Undo", on_click=self.undo)
        self.redo_button = Button("", "redo-2", "ghost", tooltip="Redo", on_click=self.redo)
        for button in (
            self.add_button, self.import_button, self.template_button, self.set_button,
            self.delete_button, self.undo_button, self.redo_button,
        ):  # fmt: skip
            row.addWidget(button)
        row.addStretch()
        return row

    def _filters(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(Space.SM)
        self.search = search_field("Search applications", self.apply_filter)
        row.addWidget(self.search, 1)
        self.show_box = choice(
            "Rows to show",
            [("All rows", ""), ("With errors", "invalid"), ("Without an origin", "missing"),
             ("Ready to test", "ready")],
            self.apply_filter,
        )  # fmt: skip
        row.addWidget(self.show_box)
        self.columns_button = Button("Columns", "columns-3")
        self.columns_button.clicked.connect(self._columns_menu)
        row.addWidget(self.columns_button)
        self.combine_button = Button(
            "Combine Duplicates", "link",
            tooltip="Join rows with the same name and domain into one application",
            on_click=self.combine,
        )  # fmt: skip
        row.addWidget(self.combine_button)
        row.addStretch()
        return row

    # -- data ------------------------------------------------------------------------------

    def load(self, applications: Sequence[Application]) -> None:
        """Show an inventory. Nothing of the former one can be undone into it."""
        self._undo, self._redo = [], []
        filled = {k for a in applications for k in KEYS if getattr(a, k).strip()}
        self._shown = set(_ALWAYS) | filled
        self.table.show_fields(self._shown)
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.show_box.setCurrentIndex(0)
        self._show(list(applications))

    def _show(self, applications: list[Application]) -> None:
        self.applications = applications
        self.checks = check_inventory(applications)
        self.model.update_rows(
            [Row(i, a, c) for i, (a, c) in enumerate(zip(applications, self.checks, strict=True))]
        )
        self._refresh()

    def set_providers(self, judge: RouteJudge, default: str) -> None:
        """What the names in the column Expected Provider mean."""
        self._providers = [p.name for p in judge.providers]
        self.model.set_providers(judge.expected, default)

    def _refresh(self) -> None:
        rows = self.model.rows
        used = [r for r in rows if not r.app.is_empty]
        invalid = sum(bool(r.check.errors) for r in used)
        missing = sum(r.check.missing_origin for r in used)
        origins = sum(len(r.check.target.origins) for r in used if r.check.target)
        text = f"{plural(len(used), 'application')}, {plural(origins, 'origin')}"
        if missing:
            text += f" · {missing:,} without an origin"
        if invalid:
            text += f" · {invalid:,} with errors"
        self.summary.setText(text)
        self._stack.setCurrentIndex(1 if not rows else 0 if self.filter.rowCount() else 2)
        self.undo_button.setEnabled(bool(self._undo))
        self.redo_button.setEnabled(bool(self._redo))
        names = [(r.app.name.strip().casefold(), r.app.domain.strip().casefold()) for r in used]
        self.combine_button.setVisible(len(set(names)) < len(names))
        self._selected()

    def commit(self) -> None:
        self.table.finish_editing()

    def _store(self, applications: list[Application]) -> None:
        self._undo = [*self._undo[1 - _HISTORY :], self.applications]
        self._redo = []
        self._show(applications)
        self.changed.emit()

    def _change(self, values: dict[int, dict[str, str]]) -> None:
        """New values by row number and field. Rows after the last one are added."""
        applications = list(self.applications)
        for number, fields in values.items():
            while number >= len(applications):
                applications.append(Application())
            applications[number] = replace(applications[number], **fields)
        if applications != self.applications:
            self._store(applications)

    def undo(self) -> None:
        self._step(self._undo, self._redo)

    def redo(self) -> None:
        self._step(self._redo, self._undo)

    def _step(self, source: list[list[Application]], other: list[list[Application]]) -> None:
        if source:
            self.commit()
            other.append(self.applications)
            self._show(source.pop())
            self.changed.emit()

    # -- selection --------------------------------------------------------------------------

    def selected_numbers(self) -> list[int]:
        """Row numbers of the inventory with a selected cell."""
        return [self.filter.row_at(r).number for r in self.table.selected_rows()]

    def _selected(self) -> None:
        any_row = self.table.selectionModel().hasSelection()
        self.set_button.setEnabled(any_row)
        self.delete_button.setEnabled(any_row)
        self._explain()
        self.selection_changed.emit()

    def _explain(self) -> None:
        index = self.table.currentIndex()
        text = ""
        if index.isValid():
            row = self.filter.row_at(index.row())
            if not row.app.is_empty and row.check.problems:
                text = f"Row {row.number + 1}: {'; '.join(p.text for p in row.check.problems)}"
        self.problem.setText(text)

    # -- editing -----------------------------------------------------------------------------

    def add_row(self) -> None:
        self.commit()
        self.search.clear()
        self.show_box.setCurrentIndex(0)
        self._store([*self.applications, Application()])
        self._go_to_number(len(self.applications) - 1)
        self.table.setFocus()

    def _go_to_number(self, number: int) -> None:
        for view_row in range(self.filter.rowCount()):
            if self.filter.row_at(view_row).number == number:
                self.table.go_to(view_row, self.table.EDITABLE[0])
                return

    def delete_rows(self) -> None:
        self.commit()
        numbers = set(self.selected_numbers())
        if not numbers:
            return
        self._store([a for i, a in enumerate(self.applications) if i not in numbers])
        self._notify(f"{plural(len(numbers), 'row')} deleted", "Undo", self.undo)

    def _clear_cells(self) -> None:
        values: dict[int, dict[str, str]] = {}
        for row, column in self.table.selected_cells():
            number = self.filter.row_at(row).number
            values.setdefault(number, {})[KEYS[column - _FIRST]] = ""
        self._change(values)

    def set_value(self) -> None:
        self.commit()
        numbers = self.selected_numbers()
        if not numbers:
            return
        column = self.table.currentIndex().column()
        dialog = SetValueDialog(self, len(numbers), KEYS[max(0, column - _FIRST)], self._providers)
        if dialog.exec():
            key = dialog.field.currentData()
            self._reveal({key})
            self._change({n: {key: dialog.value.text()} for n in numbers})

    def paste(self) -> None:
        """Cells go where the cursor is. Rows with column names are added as applications."""
        rows = read_cells(QGuiApplication.clipboard().text())
        if not rows:
            return
        fields, has_header = guess_columns(rows)
        if has_header and len(rows) > 1:
            self._add(applications_from(rows[1:], fields))
            return
        start, column = self.table.paste_start()
        cells = self.table.selected_cells()
        keys = [KEYS[c - _FIRST] for c in self.table.EDITABLE if c >= column]
        if len(rows) == 1 and len(rows[0]) == 1 and len(cells) > 1:  # one value for all of them
            values: dict[int, dict[str, str]] = {}
            for row, cell in cells:
                number = self.filter.row_at(row).number
                values.setdefault(number, {})[KEYS[cell - _FIRST]] = rows[0][0].strip()
            self._change(values)
            return
        if any(len(row) > len(keys) for row in rows):
            show_error(
                self,
                f"The copied cells have {max(map(len, rows))} columns, but only {len(keys)} are "
                "shown from here to the right. Start further to the left or show more columns.",
                "The cells do not fit",
            )
            return
        shown = [self.filter.row_at(r).number for r in range(start, self.filter.rowCount())]
        numbers = shown[: len(rows)]
        numbers += [len(self.applications) + i for i in range(len(rows) - len(numbers))]
        self._change(
            {
                number: dict(zip(keys, (v.strip() for v in row), strict=False))
                for number, row in zip(numbers, rows, strict=True)
            }
        )
        self._notify(f"{plural(len(rows), 'row')} pasted", "Undo", self.undo)

    def _add(self, applications: list[Application], *, instead: bool = False) -> None:
        kept = [] if instead else [a for a in self.applications if not a.is_empty]
        self._reveal({k for a in applications for k in KEYS if getattr(a, k).strip()})
        self._store([*kept, *applications])
        self._notify(f"{plural(len(applications), 'application')} added", "Undo", self.undo)

    def combine(self) -> None:
        self.commit()
        rows = [[getattr(a, k) for k in KEYS] for a in self.applications]
        joined = applications_from(rows, KEYS)
        gone = sum(not a.is_empty for a in self.applications) - len(joined)
        self._store(joined)
        self._notify(f"{plural(gone, 'row')} combined", "Undo", self.undo)

    # -- files ---------------------------------------------------------------------------------

    def choose_file(self) -> None:
        kinds = " ".join(f"*{e}" for e in EXTENSIONS)
        name, _ = QFileDialog.getOpenFileName(self, "Import applications", "", f"Tables ({kinds})")
        if name:
            self.import_file(Path(name))

    def import_file(self, path: Path) -> None:
        self.commit()
        dialog = InventoryImportDialog(self, path, self.applications)
        if not dialog.exec():
            return
        instead = dialog.replace.isChecked()
        used = sum(not a.is_empty for a in self.applications)
        if instead and used and not confirm(
            self,
            "Replace the inventory?",
            f"{plural(used, 'application')} will be replaced by the imported ones. You can undo "
            "this while the profile is open. Stored inspections do not change.",
            "Replace Inventory",
        ):  # fmt: skip
            return
        self._add(dialog.applications, instead=instead)

    def save_template(self) -> None:
        start = self._context.storage.layout.exports / "Direct_Access_Template.xlsx"
        name, _ = QFileDialog.getSaveFileName(
            self, "Save the template", str(start), "Excel workbook (*.xlsx)"
        )
        if not name:
            return
        try:
            write_template(Path(name))
        except AppError as exc:
            show_error(self, str(exc))
        else:
            folder = Path(name).parent
            self._notify("Template saved", "Open folder", lambda: open_folder(folder))

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if dropped_file(event.mimeData()):
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        if path := dropped_file(event.mimeData()):
            event.acceptProposedAction()
            self.import_file(path)

    # -- view ----------------------------------------------------------------------------------

    def apply_filter(self) -> None:
        needle, state = self.search.text().strip().casefold(), self.show_box.currentData()
        tests: dict[str, Callable[[Row], bool]] = {
            "invalid": lambda r: bool(r.check.errors) and not r.app.is_empty,
            "missing": lambda r: r.check.missing_origin,
            "ready": lambda r: r.check.target is not None,
        }

        def accepts(row: Row) -> bool:
            return (not state or tests[state](row)) and (
                not needle or any(needle in getattr(row.app, k).casefold() for k in KEYS)
            )

        self.commit()
        self.filter.set_filter(accepts if needle or state else None)
        self._refresh()

    def show_errors(self) -> None:
        self.show_box.setCurrentIndex(self.show_box.findData("invalid"))

    def _reveal(self, keys: set[str]) -> None:
        if not keys <= self._shown:
            self._shown |= keys
            self.table.show_fields(self._shown)

    def _columns_menu(self) -> None:
        menu = QMenu(self)
        for field in FIELDS:
            action = menu.addAction(field.title)
            action.setCheckable(True)
            action.setChecked(field.key in self._shown)
            action.setEnabled(field.key not in ("name", "domain"))
            action.toggled.connect(lambda on, k=field.key: self._toggle_column(k, on))
        menu.exec(self.columns_button.mapToGlobal(self.columns_button.rect().bottomLeft()))
        menu.deleteLater()

    def _toggle_column(self, key: str, visible: bool) -> None:
        self._shown = self._shown | {key} if visible else self._shown - {key}
        self.table.show_fields(self._shown)

    def _context_menu(self, place: QPoint) -> None:
        menu = QMenu(self)
        some = self.table.selectionModel().hasSelection()
        for icon, text, run, usable in (
            ("copy", "Copy", self.table.copy, some),
            ("file-text", "Paste", self.paste, True),
            ("pencil", "Set Value…", self.set_value, some),
            ("trash-2", "Delete Rows", self.delete_rows, some),
        ):
            action = menu.addAction(theme().icon(icon), text)
            action.setEnabled(usable)
            action.triggered.connect(lambda _=False, r=run: r())
        menu.exec(self.table.viewport().mapToGlobal(place))
        menu.deleteLater()
