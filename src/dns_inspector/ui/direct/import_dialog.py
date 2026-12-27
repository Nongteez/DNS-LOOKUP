"""Preview a file, say what its columns mean and check the applications in it."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from dns_inspector.core.clock import plural
from dns_inspector.core.direct_inventory import (
    BY_KEY,
    FIELDS,
    applications_from,
    check_inventory,
    guess_columns,
)
from dns_inspector.models.direct_access import Application
from dns_inspector.services.import_service import MAX_ROWS, ImportTable, read_table
from dns_inspector.ui.components.basic import ElidedLabel, ignore_wheel, label, scroll
from dns_inspector.ui.components.table import DataTable
from dns_inspector.ui.dialogs.base import Dialog
from dns_inspector.ui.table_models.list_model import ListColumn, ListModel
from dns_inspector.ui.themes.tokens import Space
from dns_inspector.workers.task import run_in_background

EXTENSIONS = (".xlsx", ".csv", ".txt")
_PREVIEW_ROWS = 100
_IGNORED = "Do not import"


def _key(app: Application) -> tuple[str, str]:
    return " ".join(app.name.split()).casefold(), app.domain.strip().casefold()


class InventoryImportDialog(Dialog):
    def __init__(self, parent: QWidget | None, path: Path, existing: Sequence[Application]) -> None:
        super().__init__(parent, "Import applications", path.name, width=860)
        self._path = path
        self._existing = {_key(a) for a in existing if not a.is_empty}
        self._table: ImportTable | None = None
        self.applications: list[Application] = []  # what will be added
        self.boxes: list[QComboBox] = []

        top = QHBoxLayout()
        self.sheet_label = label("Worksheet", "secondary")
        self.sheet = QComboBox()
        self.sheet.setAccessibleName("Worksheet")
        self.sheet.activated.connect(lambda: self._load(self.sheet.currentText()))
        self.header = QCheckBox("First row holds the column names")
        self.header.toggled.connect(self._update)
        for widget in (self.sheet_label, self.sheet, self.header):
            top.addWidget(widget)
        top.addStretch()
        self.body.addLayout(top)

        halves = QHBoxLayout()
        halves.setSpacing(Space.LG)
        left = QVBoxLayout()
        left.addWidget(label("Columns of the file", "strong"))
        self._mapping = QGridLayout()
        self._mapping.setContentsMargins(0, 0, Space.SM, 0)
        self._mapping.setColumnStretch(0, 1)
        holder = QWidget()
        outer = QVBoxLayout(holder)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addLayout(self._mapping)
        outer.addStretch()
        area = scroll(holder)
        area.setFixedWidth(330)
        left.addWidget(area, 1)
        halves.addLayout(left)
        right = QVBoxLayout()
        right.addWidget(label("Applications that will be imported", "strong"))
        self._model: ListModel[Application] = ListModel([])
        self.preview = DataTable(self._model, "Import preview", multi=False)
        self.preview.setMinimumHeight(260)
        right.addWidget(self.preview, 1)
        halves.addLayout(right, 1)
        self.body.addLayout(halves, 1)
        self.status = label("Reading file…", "secondary", wrap=True)
        self.body.addWidget(self.status)

        modes = QHBoxLayout()
        self.append = QRadioButton("Add to the inventory")
        self.replace = QRadioButton("Replace the inventory")
        group = QButtonGroup(self)
        for button in (self.append, self.replace):
            group.addButton(button)
            button.setVisible(bool(self._existing))
            modes.addWidget(button)
        self.append.setChecked(True)
        self.append.toggled.connect(self._update)
        self.skip = QCheckBox("Skip applications that are already in the inventory")
        self.skip.setChecked(True)
        self.skip.toggled.connect(self._update)
        modes.addWidget(self.skip)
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
        self._table = None  # the boxes are filled first
        several = len(table.sheets) > 1
        self.sheet_label.setVisible(several)
        self.sheet.setVisible(several)
        self.sheet.clear()
        self.sheet.addItems(table.sheets)
        self.sheet.setCurrentText(table.sheet)
        # A worksheet is read to a fixed width; columns without any text need no choice.
        used = [i for row in table.rows for i, cell in enumerate(row) if cell.strip()]
        width = max(used, default=-1) + 1
        table = replace(table, rows=[row[:width] for row in table.rows])
        fields, has_header = guess_columns(table.rows)
        self.header.setChecked(has_header)
        while item := self._mapping.takeAt(0):
            item.widget().deleteLater()
        self.boxes = []
        first = table.rows[0] if table.rows else []
        for index, key in enumerate(fields):
            title = first[index].strip() if index < len(first) else ""
            name = ElidedLabel(title or f"Column {index + 1}", "secondary")
            name.setMinimumWidth(110)
            box = QComboBox()
            ignore_wheel(box)
            box.setAccessibleName(f"Meaning of column {index + 1}, {title}")
            box.addItem(_IGNORED, "")
            for field in FIELDS:
                box.addItem(field.title, field.key)
            box.setCurrentIndex(box.findData(key))
            box.currentIndexChanged.connect(self._update)
            self._mapping.addWidget(name, index, 0)
            self._mapping.addWidget(box, index, 1)
            self.boxes.append(box)
        self._table = table
        self._update()

    def _update(self) -> None:
        table = self._table
        self.skip.setVisible(bool(self._existing) and self.append.isChecked())
        if table is None:
            return
        columns = [box.currentData() or "" for box in self.boxes]
        rows = table.rows[1:] if self.header.isChecked() else table.rows
        found = applications_from(rows, columns)
        known = [a for a in found if _key(a) in self._existing] if self.append.isChecked() else []
        if known and self.skip.isChecked():
            skipped = {id(a) for a in known}
            found = [a for a in found if id(a) not in skipped]
        self.applications = found
        checks = check_inventory(found)
        origins = sum(len(c.target.origins) for c in checks if c.target)
        invalid = sum(c.target is None for c in checks)
        missing = sum(c.missing_origin for c in checks)
        text = f"{plural(len(found), 'application')} with {plural(origins, 'valid origin')}"
        if missing:
            text += f", {missing:,} without an origin"
        if invalid:
            text += f", {invalid:,} with errors (imported, so that you can correct them)"
        if known:
            doing = "skipped" if self.skip.isChecked() else "added a second time"
            text += f". Already in the inventory: {len(known):,}, {doing}"
        if table.truncated:
            text += f". Only the first {MAX_ROWS:,} rows were read"
        used = [c for c in columns if c]
        twice = {c for c in used if c != "origins" and used.count(c) > 1}
        if twice:
            text = f"Choose “{BY_KEY[next(iter(twice))].title}” for one column only."
        elif not {"name", "domain"} <= set(used):
            text = "Choose the columns that hold the application name and the domain."
        self.status.setText(text)
        self.import_button.setEnabled(bool(found) and not twice and {"name", "domain"} <= set(used))
        shown = [f for f in FIELDS if f.key in used]
        self._model.columns = [
            ListColumn(f.title, min(f.width, 170), lambda a, k=f.key: getattr(a, k)) for f in shown
        ]
        self._model.set_rows(found[:_PREVIEW_ROWS])
        for index, column in enumerate(self._model.columns):
            self.preview.setColumnWidth(index, column.width)
