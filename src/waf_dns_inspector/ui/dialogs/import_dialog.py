"""Preview a file and choose which column holds the domains."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QRadioButton,
    QWidget,
)

from waf_dns_inspector.core.clock import plural
from waf_dns_inspector.core.validators import analyze_domains
from waf_dns_inspector.services.import_service import MAX_ROWS, ImportTable, read_table
from waf_dns_inspector.ui.components.basic import label
from waf_dns_inspector.ui.components.table import DataTable
from waf_dns_inspector.ui.dialogs.base import Dialog
from waf_dns_inspector.ui.table_models.list_model import ListColumn, ListModel
from waf_dns_inspector.ui.themes.tokens import Space
from waf_dns_inspector.workers.task import run_in_background

_PREVIEW_ROWS = 100


class ImportDialog(Dialog):
    def __init__(self, parent: QWidget | None, path: Path, *, has_existing: bool) -> None:
        super().__init__(parent, "Import domains", path.name, width=640)
        self._path = path
        self._table: ImportTable | None = None
        self.values: list[str] = []

        form = QGridLayout()
        form.setHorizontalSpacing(Space.MD)
        self.sheet_label = label("Worksheet", "secondary")
        self.sheet = QComboBox()
        self.sheet.setAccessibleName("Worksheet")
        self.sheet.activated.connect(lambda: self._load(self.sheet.currentText()))
        self.column = QComboBox()
        self.column.setAccessibleName("Domain column")
        self.column.activated.connect(lambda: self._choose_column(self.column.currentIndex()))
        self.header = QCheckBox("First row is a header")
        self.header.toggled.connect(self._update)
        form.addWidget(self.sheet_label, 0, 0)
        form.addWidget(self.sheet, 0, 1)
        form.addWidget(label("Domain column", "secondary"), 1, 0)
        form.addWidget(self.column, 1, 1)
        form.addWidget(self.header, 1, 2)
        form.setColumnStretch(1, 1)
        self.body.addLayout(form)

        self._model: ListModel[list[str]] = ListModel([])
        self.preview = DataTable(self._model, "Import preview", multi=False)
        self.preview.setMinimumHeight(240)
        self.preview.horizontalHeader().setStretchLastSection(True)
        self.body.addWidget(self.preview, 1)
        self.status = label("Reading file…", "secondary", wrap=True)
        self.body.addWidget(self.status)

        modes = QHBoxLayout()
        self.append = QRadioButton("Add to the current list")
        self.replace = QRadioButton("Replace the current list")
        group = QButtonGroup(self)
        for button in (self.append, self.replace):
            group.addButton(button)
            button.setVisible(has_existing)
            modes.addWidget(button)
        self.append.setChecked(True)
        modes.addStretch()
        self.body.addLayout(modes)

        self.add_button("Cancel")
        self.import_button = self.add_button("Import", "primary", self.accept, default=True)
        self._load(None)

    def _load(self, sheet: str | None) -> None:
        self.import_button.setEnabled(False)
        self.status.setText("Reading file…")
        run_in_background(
            self, lambda: read_table(self._path, sheet), self._loaded, self.status.setText
        )

    def _loaded(self, table: ImportTable) -> None:
        self._table = table
        several = len(table.sheets) > 1
        self.sheet_label.setVisible(several)
        self.sheet.setVisible(several)
        self.sheet.clear()
        self.sheet.addItems(table.sheets)
        self.sheet.setCurrentText(table.sheet)
        self.column.clear()
        first = table.rows[0] if table.rows else []
        for index in range(table.column_count):
            title = first[index].strip()[:40] if index < len(first) else ""
            self.column.addItem(f"Column {index + 1}{f'  ({title})' if title else ''}")
        self._choose_column(table.guess_column())

    def _choose_column(self, index: int) -> None:
        if self._table is None:
            return
        self.column.setCurrentIndex(index)
        self.header.setChecked(self._table.guess_header(index))
        self._update()

    def _update(self) -> None:
        table = self._table
        if table is None:
            return
        chosen, has_header = max(0, self.column.currentIndex()), self.header.isChecked()
        self.values = table.values(chosen, has_header)
        entries = analyze_domains("\n".join(self.values))
        invalid = sum(e.domain is None for e in entries)
        duplicates = sum(e.is_duplicate for e in entries)
        unique = plural(len(entries) - invalid - duplicates, "unique domain")
        text = f"{plural(len(entries), 'row')}: {unique}"
        if duplicates:
            text += f", {plural(duplicates, 'duplicate')}"
        if invalid:
            text += f", {invalid} invalid (kept in the list so you can fix them)"
        if table.truncated:
            text += f". Only the first {MAX_ROWS:,} rows were read"
        self.status.setText(text if entries else "No values found in this column.")
        self.import_button.setEnabled(bool(entries))
        self._show_preview(table, chosen, has_header)

    def _show_preview(self, table: ImportTable, chosen: int, has_header: bool) -> None:
        first = table.rows[0] if has_header and table.rows else []

        def column(index: int) -> ListColumn[list[str]]:
            title = first[index] if index < len(first) and first[index] else f"Column {index + 1}"
            return ListColumn(
                f"{title}  (selected)" if index == chosen else title,
                260 if index == chosen else 130,
                lambda row: row[index] if index < len(row) else "",
                token=lambda _: "text" if index == chosen else "text_muted",
            )

        self._model.columns = [column(i) for i in range(table.column_count)]
        rows = table.rows[1:] if has_header else table.rows
        self._model.set_rows(rows[:_PREVIEW_ROWS])
        for index, item in enumerate(self._model.columns):
            self.preview.setColumnWidth(index, item.width)
