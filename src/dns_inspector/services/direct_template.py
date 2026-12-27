"""The import template for an application inventory."""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from dns_inspector.core.direct_inventory import FIELDS, TEMPLATE_ROWS
from dns_inspector.core.errors import ExportError

_NEEDED = {"name", "domain"}


def write_template(path: Path) -> None:
    book = Workbook()
    sheet = book.active
    sheet.title = "Applications"
    for index, field in enumerate(FIELDS, start=1):
        letter = get_column_letter(index)
        sheet.column_dimensions[letter].width = max(12, field.width / 7)
        # Text, or Excel would turn an address or a port list into a number or a date.
        sheet.column_dimensions[letter].number_format = "@"
        cell = sheet.cell(1, index, field.title)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F2937")
        for row, values in enumerate(TEMPLATE_ROWS, start=2):
            sheet.cell(row, index, values[index - 1] or None).number_format = "@"
    sheet.freeze_panes = "A2"
    guide = book.create_sheet("Guide")
    guide.column_dimensions["A"].width, guide.column_dimensions["B"].width = 28, 90
    lines = [("Column", "What to enter")]
    lines += [
        (f.title, f"{'Required. ' if f.key in _NEEDED else ''}{f.hint}".strip() or "Optional")
        for f in FIELDS
    ]
    lines += [
        ("", ""),
        ("Several origins", "Separate them with commas, or repeat the row of the application."),
        ("Examples", "Delete the example rows on the first sheet before you import."),
    ]
    for row, (name, text) in enumerate(lines, start=1):
        guide.cell(row, 1, name).font = Font(bold=True)
        guide.cell(row, 2, text).alignment = Alignment(wrap_text=True, vertical="top")
    try:
        book.save(path)
    except OSError as exc:
        raise ExportError(f"The template could not be saved: {exc.strerror or exc}") from exc
