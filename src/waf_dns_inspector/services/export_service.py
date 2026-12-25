"""Write inspection reports as xlsx, csv and txt."""

from __future__ import annotations

import csv
from collections.abc import Callable, Sequence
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

from waf_dns_inspector.core.clock import local_text
from waf_dns_inspector.core.errors import ExportError
from waf_dns_inspector.core.validators import sanitize_filename
from waf_dns_inspector.models.inspection import InspectionSession, Summary
from waf_dns_inspector.models.lookup_result import LookupResult, WafStatus
from waf_dns_inspector.services.resolver_comparison import DomainComparison, compare_resolvers

EXCEL_CELL_LIMIT = 32_767
DISCLAIMER = (
    "Subnet matching shows whether DNS points to the configured Internal WAF networks. "
    "It does not prove that HTTP/HTTPS traffic passes through the WAF or that protection is on."
)


DNS_ONLY_NOTE = (
    "No Internal WAF subnets were configured. This report shows DNS results only; "
    "the WAF status was not evaluated."
)


class ExportFormat(StrEnum):
    XLSX = "xlsx"
    CSV = "csv"
    TXT = "txt"


COLUMNS: tuple[tuple[str, int, Callable[[LookupResult], object]], ...] = (
    ("No.", 6, lambda r: r.position + 1),
    ("Domain", 40, lambda r: r.domain),
    ("Original Input", 40, lambda r: r.original),
    ("DNS Provider", 20, lambda r: r.resolver),
    ("Requested DNS Server", 22, lambda r: r.requested_text),
    ("Internal WAF Status", 20, lambda r: r.waf_status.label),
    ("DNS Status", 18, lambda r: r.dns_status.label),
    ("Resolved IPv4", 22, lambda r: "\n".join(r.ipv4)),
    ("Resolved IPv6", 34, lambda r: "\n".join(r.ipv6)),
    ("Matched Subnet", 22, lambda r: "\n".join(r.matched_subnets)),
    (
        "IP to Subnet",
        38,
        lambda r: "\n".join(f"{m.ip} -> {r.subnet_text(m)}" for m in r.ips),
    ),
    ("CNAME Chain", 44, lambda r: "\n".join(r.cname_chain[1:])),
    ("Reported Server Name", 26, lambda r: r.server_name),
    ("Reported Server IP", 20, lambda r: r.server_ip),
    ("Duration (ms)", 14, lambda r: r.duration_ms),
    ("Retries", 9, lambda r: r.retry_count),
    ("Exit Code", 10, lambda r: "" if r.exit_code is None else r.exit_code),
    ("Timestamp", 20, lambda r: local_text(r.timestamp, "")),
    ("Message", 48, lambda r: r.message),
)

_STATUS_INDEX = next(i for i, c in enumerate(COLUMNS) if c[0] == "Internal WAF Status")
_STATUS_COLORS = {
    WafStatus.MATCHED.label: ("DCFCE7", "166534"),
    WafStatus.NOT_MATCHED.label: ("FEE2E2", "991B1B"),
    WafStatus.MIXED.label: ("FEF3C7", "92400E"),
    WafStatus.UNRESOLVED.label: ("F1F5F9", "475569"),
    WafStatus.ERROR.label: ("FEE2E2", "991B1B"),
}
_HEADER_FILL = PatternFill("solid", fgColor="1F2937")
_HEADER_FONT = Font(bold=True, color="FFFFFF")
_LINE = Border(bottom=Side(style="thin", color="E5E7EB"))
_TOP = Alignment(vertical="top", wrap_text=True)


class ExportService:
    def export(
        self,
        folder: Path,
        fmt: ExportFormat,
        session: InspectionSession,
        results: Sequence[LookupResult],
        scope: str = "All results",
    ) -> list[Path]:
        """Write one report; returns every file that was created."""
        base = sanitize_filename(session.profile_name)
        stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        kind = "NSLookup_Raw" if fmt is ExportFormat.TXT else "DNS_Report"
        target = folder / base
        try:
            target.mkdir(parents=True, exist_ok=True)
            path = _reserve(target, f"{base}_{kind}_{stamp}", fmt.value)
            try:
                if fmt is ExportFormat.XLSX:
                    return self._write_xlsx(path, session, results, scope)
                if fmt is ExportFormat.CSV:
                    self._write_csv(path, results)
                else:
                    self._write_txt(path, session, results, scope)
                return [path]
            except BaseException:
                path.unlink(missing_ok=True)
                raise
        except OSError as exc:
            raise ExportError(f"The report could not be written: {exc.strerror or exc}") from exc

    def _write_csv(self, path: Path, results: Sequence[LookupResult]) -> None:
        with path.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow([name for name, _, _ in COLUMNS])
            for result in results:
                writer.writerow([csv_safe(value(result)) for _, _, value in COLUMNS])

    def _write_txt(
        self,
        path: Path,
        session: InspectionSession,
        results: Sequence[LookupResult],
        scope: str,
    ) -> None:
        rule, thin = "=" * 80, "-" * 80
        with path.open("w", encoding="utf-8") as out:
            out.write(f"{rule}\nWAF DNS INSPECTOR - RAW NSLOOKUP REPORT\n{rule}\n")
            out.write(f"Profile:              {session.profile_name}\n")
            out.write(f"Inspection started:   {local_text(session.started_at)}\n")
            out.write(f"DNS configuration:    {session.dns.describe()}\n")
            out.write(f"Scope:                {scope} ({len(results)})\n")
            out.write("Configured subnets:\n")
            for subnet in session.subnets:
                out.write(f"  - {subnet.text}{f'  ({subnet.label})' if subnet.label else ''}\n")
            if not session.has_subnets:
                out.write("  (none)\n")
            out.write(f"\n{_note(session)}\n")
            if session.dns.is_compare:
                self._write_differences(out, session, results)
            for r in results:
                out.write(f"\n{rule}\n[{r.position + 1}] {r.domain}\n{thin}\n")
                out.write(f"Internal WAF status:  {r.waf_status.label}\n")
                out.write(f"DNS status:           {r.dns_status.label}\n")
                out.write(f"DNS provider:         {r.resolver}\n")
                out.write(f"Requested server:     {r.requested_text}\n")
                server = " ".join(x for x in (r.server_name, r.server_ip) if x)
                out.write(f"Reported server:      {server or 'not reported'}\n")
                out.write(f"Looked up:            {local_text(r.timestamp)}\n")
                if r.message:
                    out.write(f"Message:              {r.message}\n")
                out.write("Resolved IP addresses:\n")
                for match in r.ips:
                    out.write(f"  - {match.ip} -> {r.subnet_text(match)}\n")
                if not r.ips:
                    out.write("  (none)\n")
                out.write(f"\nRaw output:\n{r.raw_output or '(no output)'}\n")

    @staticmethod
    def _write_differences(
        out: TextIO, session: InspectionSession, results: Sequence[LookupResult]
    ) -> None:
        rows = compare_resolvers(results, session.dns.targets)
        different = [row for row in rows if row.differences]
        out.write(f"\nRESOLVER COMPARISON\n{'-' * 80}\n")
        out.write(f"{len(different)} of {len(rows)} domains have different answers\n")
        for row in different:
            out.write(f"  - {row.domain}: {row.text}\n")

    def _write_xlsx(
        self,
        path: Path,
        session: InspectionSession,
        results: Sequence[LookupResult],
        scope: str,
    ) -> list[Path]:
        created = [path]
        oversized = any(len(r.raw_output) > EXCEL_CELL_LIMIT for r in results)
        companion = path.with_name(path.stem + "_Raw.txt") if oversized else None
        if companion:
            self._write_txt(companion, session, results, scope)
            created.append(companion)
        book = Workbook(write_only=True)
        self._summary_sheet(book.create_sheet("Summary"), session, results, scope)
        self._result_sheet(book.create_sheet("DNS Results"), results)
        if session.has_subnets:  # an empty sheet would look like "everything matched"
            self._result_sheet(
                book.create_sheet("Not Matched & Mixed"),
                [r for r in results if r.waf_status in (WafStatus.NOT_MATCHED, WafStatus.MIXED)],
            )
        if session.dns.is_compare:
            self._comparison_sheet(book.create_sheet("Resolver Comparison"), session, results)
        self._raw_sheet(book.create_sheet("Raw Output"), results, companion)
        book.save(path)
        return created

    def _summary_sheet(
        self,
        sheet: Worksheet,
        session: InspectionSession,
        results: Sequence[LookupResult],
        scope: str,
    ) -> None:
        summary = Summary.of(results)
        servers = dict.fromkeys(r.server_ip for r in results if r.server_ip)
        rows: list[tuple[str, object]] = [
            ("Profile Name", session.profile_name),
            ("Inspection Date", local_text(session.started_at)),
            ("Inspection Status", session.status.label),
            ("Scope", scope),
            ("DNS Configuration", session.dns.describe()),
            ("Reported DNS Server", "\n".join(servers) or "Not reported"),
            (
                "Configured WAF Subnets",
                "\n".join(f"{s.text}  {s.label}".strip() for s in session.subnets) or "None",
            ),
            ("Total Domains", len({r.domain for r in results})),
            ("Total Lookups", summary.total),
            *(
                (
                    ("Matched Count", summary.matched),
                    ("Not Matched Count", summary.not_matched),
                    ("Mixed Count", summary.mixed),
                )
                if session.has_subnets
                else (
                    ("Internal WAF Status", WafStatus.NOT_EVALUATED.label),
                    ("Resolved Count", summary.not_evaluated),
                )
            ),
            ("Unresolved Count", summary.unresolved),
            ("Error Count", summary.error),
            ("Cancelled Count", summary.cancelled),
            ("Note", _note(session)),
        ]
        sheet.column_dimensions["A"].width = 28
        sheet.column_dimensions["B"].width = 70
        sheet.freeze_panes = "A2"
        sheet.append([_header(sheet, "Field"), _header(sheet, "Value")])
        for name, value in rows:
            label = _cell(sheet, name)
            label.font = Font(bold=True)
            sheet.append([label, _cell(sheet, value)])

    def _comparison_sheet(
        self, sheet: Worksheet, session: InspectionSession, results: Sequence[LookupResult]
    ) -> None:
        """One row per domain and a block of columns per resolver."""
        targets = session.dns.targets
        rows = compare_resolvers(results, targets)
        fields: tuple[tuple[str, int, Callable[[LookupResult], str]], ...] = (
            ("WAF Status", 16, lambda r: r.waf_status.label),
            ("DNS Status", 14, lambda r: r.dns_status.label),
            ("IP Addresses", 24, lambda r: "\n".join(m.ip for m in r.ips)),
            ("CNAME", 30, lambda r: "\n".join(r.cname_chain[1:])),
            ("Matched Subnet", 20, lambda r: "\n".join(r.matched_subnets)),
        )
        names = [("Domain", 40), ("Differences", 34)]
        names += [(f"{t.label}\n{name}", width) for t in targets for name, width, _ in fields]
        for index, (_, width) in enumerate(names, start=1):
            sheet.column_dimensions[get_column_letter(index)].width = width
        sheet.row_dimensions[1].height = 32
        sheet.freeze_panes = "C2"
        sheet.auto_filter.ref = f"A1:{get_column_letter(len(names))}{len(rows) + 1}"
        sheet.append([_header(sheet, name) for name, _ in names])
        for row in rows:
            sheet.append(self._comparison_cells(sheet, row, [value for _, _, value in fields]))

    @staticmethod
    def _comparison_cells(
        sheet: Worksheet, row: DomainComparison, values: Sequence[Callable[[LookupResult], str]]
    ) -> list[WriteOnlyCell]:
        cells = [_cell(sheet, row.domain), _cell(sheet, row.text)]
        if row.differences:
            cells[1].font = Font(bold=True, color="92400E")
        for result in row.results:
            block = [_cell(sheet, value(result) if result else "") for value in values]
            if result and (colors := _STATUS_COLORS.get(result.waf_status.label)):
                block[0].fill = PatternFill("solid", fgColor=colors[0])
                block[0].font = Font(bold=True, color=colors[1])
            cells += block
        return cells

    def _result_sheet(self, sheet: Worksheet, results: Sequence[LookupResult]) -> None:
        for index, (_, width, _) in enumerate(COLUMNS, start=1):
            sheet.column_dimensions[get_column_letter(index)].width = width
        sheet.freeze_panes = "C2"
        sheet.auto_filter.ref = f"A1:{get_column_letter(len(COLUMNS))}{len(results) + 1}"
        sheet.append([_header(sheet, name) for name, _, _ in COLUMNS])
        for result in results:
            cells = [_cell(sheet, value(result)) for _, _, value in COLUMNS]
            if colors := _STATUS_COLORS.get(result.waf_status.label):
                cells[_STATUS_INDEX].fill = PatternFill("solid", fgColor=colors[0])
                cells[_STATUS_INDEX].font = Font(bold=True, color=colors[1])
            sheet.append(cells)

    def _raw_sheet(
        self, sheet: Worksheet, results: Sequence[LookupResult], companion: Path | None
    ) -> None:
        names = ("No.", "Domain", "DNS Provider", "Command", "Exit Code", "Duration (ms)",
                 "Timestamp", "Output")  # fmt: skip
        for index, width in enumerate((6, 40, 20, 50, 10, 14, 20, 100), start=1):
            sheet.column_dimensions[get_column_letter(index)].width = width
        sheet.freeze_panes = "C2"
        sheet.auto_filter.ref = f"A1:H{len(results) + 1}"
        sheet.append([_header(sheet, name) for name in names])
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


def _note(session: InspectionSession) -> str:
    return DISCLAIMER if session.has_subnets else DNS_ONLY_NOTE


def _header(sheet: Worksheet, text: str) -> WriteOnlyCell:
    cell = WriteOnlyCell(sheet, text)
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
