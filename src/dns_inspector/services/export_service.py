"""Write reports as xlsx, csv and txt."""

from __future__ import annotations

import csv
import logging
from collections.abc import Sequence
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import TextIO

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from dns_inspector.analysis.side_by_side import ComparisonStatus
from dns_inspector.core.clock import local_text
from dns_inspector.core.errors import ExportError
from dns_inspector.core.validators import sanitize_filename
from dns_inspector.models.analysis_result import AnalysisStatus
from dns_inspector.models.lookup_result import DnsStatus, LookupResult
from dns_inspector.services.reports import Column, Report, Table

log = logging.getLogger(__name__)

EXCEL_CELL_LIMIT = 32_767


class ExportFormat(StrEnum):
    XLSX = "xlsx"
    CSV = "csv"
    TXT = "txt"


_GOOD, _BAD = ("DCFCE7", "166534"), ("FEE2E2", "991B1B")
_WARN, _NEUTRAL = ("FEF3C7", "92400E"), ("F1F5F9", "475569")
_STATUS_COLORS = {
    AnalysisStatus.MATCHED.label: _GOOD,
    AnalysisStatus.NOT_MATCHED.label: _BAD,
    AnalysisStatus.MIXED.label: _WARN,
    AnalysisStatus.NOT_EVALUATED.label: _NEUTRAL,
    AnalysisStatus.INSUFFICIENT_DATA.label: _NEUTRAL,
    ComparisonStatus.IDENTICAL.value: _GOOD,
    ComparisonStatus.DIFFERENT.value: _WARN,
    ComparisonStatus.UNRESOLVED.value: _WARN,
    ComparisonStatus.ERROR.value: _BAD,
    **{s.label: _NEUTRAL if s.is_answer else _BAD for s in DnsStatus},
    DnsStatus.RESOLVED.label: _GOOD,
    DnsStatus.CANCELLED.label: _NEUTRAL,
}
_HEADER_FILL = PatternFill("solid", fgColor="1F2937")
_HEADER_FONT = Font(bold=True, color="FFFFFF")
_LINE = Border(bottom=Side(style="thin", color="E5E7EB"))
_TOP = Alignment(vertical="top", wrap_text=True)
_RULE, _THIN = "=" * 80, "-" * 80


class ExportService:
    def export(self, folder: Path, fmt: ExportFormat, report: Report) -> list[Path]:
        """Write one report; returns every file that was created."""
        base = sanitize_filename(report.profile_name)
        stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        kind = report.file_kind
        if fmt is ExportFormat.TXT and kind == "DNS_Report":
            kind = "NSLookup_Raw"
        target = folder / base
        try:
            target.mkdir(parents=True, exist_ok=True)
            path = _reserve(target, f"{base}_{kind}_{stamp}", fmt.value)
            try:
                if fmt is ExportFormat.XLSX:
                    return self._write_xlsx(path, report)
                if fmt is ExportFormat.CSV:
                    self._write_csv(path, report.csv)
                else:
                    self._write_txt(path, report)
                return [path]
            except BaseException:
                path.unlink(missing_ok=True)
                raise
        except OSError as exc:
            # Without the path: it contains the name of the profile.
            log.error("Export to %s failed: %s", fmt, exc.strerror or type(exc).__name__)
            raise ExportError(f"The report could not be written: {exc.strerror or exc}") from exc

    # -- csv ---------------------------------------------------------------------

    @staticmethod
    def _write_csv(path: Path, table: Table) -> None:
        with path.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow([csv_safe(c.title.replace("\n", ": ")) for c in table.columns])
            writer.writerows([csv_safe(value) for value in row] for row in table.rows)

    # -- txt ---------------------------------------------------------------------

    def _write_txt(self, path: Path, report: Report) -> None:
        with path.open("w", encoding="utf-8") as out:
            out.write(f"{_RULE}\nDNS INSPECTOR - {report.title}\n{_RULE}\n")
            _write_fields(out, report.facts)
            out.write("\n" + "\n".join(report.notes) + "\n")
            for table in report.tables:
                if not table.is_lookups:
                    self._write_text_table(out, table)
            for result in report.raw:
                _write_lookup(out, result)

    @staticmethod
    def _write_text_table(out: TextIO, table: Table) -> None:
        out.write(f"\n{_RULE}\n{table.title.upper()}\n{_RULE}\n")
        if not table.rows:
            out.write("(none)\n")
        names = [c.title.replace("\n", ": ") for c in table.columns]
        for row in table.rows:
            _write_fields(out, zip(names, row, strict=True))
            out.write(f"{_THIN}\n")

    # -- xlsx --------------------------------------------------------------------

    def _write_xlsx(self, path: Path, report: Report) -> list[Path]:
        created = [path]
        oversized = any(len(r.raw_output) > EXCEL_CELL_LIMIT for r in report.raw)
        companion = path.with_name(path.stem + "_Raw.txt") if oversized else None
        if companion:
            self._write_txt(companion, report)
            created.append(companion)
        book = Workbook(write_only=True)
        self._summary_sheet(book.create_sheet("Summary"), report)
        for table in report.tables:
            self._table_sheet(book.create_sheet(table.title[:31]), table)
        if report.raw:
            self._raw_sheet(book.create_sheet("Raw Output"), report.raw, companion)
        book.save(path)
        return created

    @staticmethod
    def _summary_sheet(sheet: Worksheet, report: Report) -> None:
        sheet.column_dimensions["A"].width = 34
        sheet.column_dimensions["B"].width = 70
        sheet.freeze_panes = "A2"
        sheet.append([_header(sheet, "Field"), _header(sheet, "Value")])
        notes = [("Note", note) for note in report.notes]
        for name, value in [("Report", report.title.title()), *report.facts, *notes]:
            title = _cell(sheet, name)
            title.font = Font(bold=True)
            sheet.append([title, _cell(sheet, value)])

    @staticmethod
    def _table_sheet(sheet: Worksheet, table: Table) -> None:
        _set_columns(sheet, table.columns, len(table.rows))
        for row in table.rows:
            cells = [_cell(sheet, value) for value in row]
            for cell, value, column in zip(cells, row, table.columns, strict=True):
                if column.is_status and (colors := _STATUS_COLORS.get(str(value))):
                    cell.fill = PatternFill("solid", fgColor=colors[0])
                    cell.font = Font(bold=True, color=colors[1])
            sheet.append(cells)

    @staticmethod
    def _raw_sheet(
        sheet: Worksheet, results: Sequence[LookupResult], companion: Path | None
    ) -> None:
        columns = [
            Column("No.", 6), Column("Domain", 40), Column("DNS Provider", 20),
            Column("Command", 50), Column("Exit Code", 10), Column("Duration (ms)", 14),
            Column("Timestamp", 20), Column("Output", 100),
        ]  # fmt: skip
        _set_columns(sheet, columns, len(results))
        for r in results:
            raw = r.raw_output
            if companion and len(raw) > EXCEL_CELL_LIMIT:
                note = f"\n[Cut at the Excel cell limit. Complete output: {companion.name}]"
                raw = raw[: EXCEL_CELL_LIMIT - len(note)] + note
            exit_code = "" if r.exit_code is None else r.exit_code
            values = (
                r.position + 1, r.domain, r.resolver, r.command, exit_code, r.duration_ms,
                local_text(r.timestamp, ""), raw,
            )  # fmt: skip
            cells = [_cell(sheet, v) for v in values]
            cells[7].font = Font(name="Consolas", size=9)
            sheet.append(cells)


def _write_fields(out: TextIO, fields) -> None:
    """`Name: value` lines; further lines of a value are indented. Empty values are left out."""
    for name, value in fields:
        text = str(value)
        if text:
            shown = text.replace("\n", "\n" + " " * 28)
            out.write(f"{name + ':':<28}{shown}\n")


def _write_lookup(out: TextIO, r: LookupResult) -> None:
    out.write(f"\n{_RULE}\n[{r.position + 1}] {r.domain}\n{_THIN}\n")
    server = " ".join(x for x in (r.server_name, r.server_ip) if x)
    _write_fields(
        out,
        (
            ("DNS status", r.dns_status.label),
            ("DNS provider", r.resolver),
            ("Requested server", r.requested_text),
            ("Reported server", server or "not reported"),
            ("Looked up", local_text(r.timestamp)),
            ("Message", r.message),
            ("Resolved IP addresses", "\n".join(r.ips) or "(none)"),
            ("CNAME chain", "\n".join(r.cname_chain[1:])),
        ),
    )
    out.write(f"\nRaw output:\n{r.raw_output or '(no output)'}\n")


def _set_columns(sheet: Worksheet, columns: Sequence[Column], rows: int) -> None:
    for index, column in enumerate(columns, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = column.width
    if any("\n" in c.title for c in columns):
        sheet.row_dimensions[1].height = 32
    sheet.freeze_panes = "C2"
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{rows + 1}"
    sheet.append([_header(sheet, c.title) for c in columns])


def _header(sheet: Worksheet, text: str) -> WriteOnlyCell:
    cell = _cell(sheet, text)
    cell.fill, cell.font = _HEADER_FILL, _HEADER_FONT
    cell.alignment = Alignment(vertical="center", wrap_text=True)
    return cell


def _cell(sheet: Worksheet, value: object) -> WriteOnlyCell:
    """Create a cell. Text is always stored as text, never as a formula."""
    if isinstance(value, str):
        text = ILLEGAL_CHARACTERS_RE.sub("", value)[:EXCEL_CELL_LIMIT]
        cell = WriteOnlyCell(sheet, text)
        cell.data_type = "s"
        cell.quotePrefix = text.startswith(("=", "+", "-", "@"))
    else:
        cell = WriteOnlyCell(sheet, value)
    cell.alignment, cell.border = _TOP, _LINE
    return cell


def csv_safe(value: object) -> object:
    """Prefix text that a spreadsheet would otherwise run as a formula."""
    if isinstance(value, str) and value.lstrip(" ").startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


def _reserve(folder: Path, stem: str, suffix: str) -> Path:
    """Create a new empty file; never touches an existing one."""
    for number in range(1, 1000):
        path = folder / f"{stem}{f'_{number}' if number > 1 else ''}.{suffix}"
        try:
            path.touch(exist_ok=False)
        except FileExistsError:
            continue
        return path
    raise ExportError("Too many reports with the same name exist in this folder.")
