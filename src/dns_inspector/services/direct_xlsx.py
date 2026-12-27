"""The customer workbook of a Direct Access inspection."""

from __future__ import annotations

import re
import struct
import zipfile
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE, Cell
from openpyxl.chart import BarChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.series import DataPoint
from openpyxl.drawing.image import Image
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.styles.differential import DifferentialStyle
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.pagebreak import Break
from openpyxl.worksheet.worksheet import Worksheet

from dns_inspector.models.direct_access import Assessment, Combined
from dns_inspector.services.direct_report import (
    ASSESSMENT_COLORS,
    CHART_COLORS,
    CLASS_COLORS,
    COMBINED_COLORS,
    RESULT_COLORS,
    ROUTE_COLORS,
    DirectReport,
    Sheet,
)
from dns_inspector.services.export_service import EXCEL_CELL_LIMIT

_INK, _MUTED, _LINE = "1F2937", "64748B", "D9DEE5"
_HEAD = PatternFill("solid", fgColor=_INK)
_BAND = PatternFill("solid", fgColor="F1F4F8")
_BOTTOM = Border(bottom=Side(style="thin", color=_LINE))
_ORDER = (
    Assessment.CONFIRMED, Assessment.OBSERVED, Assessment.REVIEW, Assessment.INCONCLUSIVE,
    Assessment.UNREACHABLE, Assessment.NOT_TESTED,
)  # fmt: skip
_CUT = " […]"


class _Png(Image):
    """openpyxl needs Pillow only to measure an image. A PNG says its size at a fixed place."""

    def __init__(self, data: bytes, box: tuple[int, int]) -> None:
        width, height = png_size(data)
        scale = min(box[0] / width, box[1] / height)
        self.ref = data
        self.width, self.height = round(width * scale), round(height * scale)
        self.format = "png"

    def _data(self) -> bytes:
        return self.ref


def png_size(data: bytes) -> tuple[int, int]:
    width, height = struct.unpack(">II", data[16:24])
    return max(1, width), max(1, height)


def write_workbook(path: Path, report: DirectReport) -> None:
    writer = _Writer(report)
    writer.book.save(path)
    _store_results(path, writer.results)


class _Writer:
    def __init__(self, report: DirectReport) -> None:
        self.report = report
        self.words = report.words
        self.font = "Tahoma" if self.words.language == "th" else "Calibri"
        self.book = Workbook()
        self.results: dict[str, int] = {}  # of the formulas on the first sheet
        self.book.properties.title = _clean(report.title)
        self.book.properties.creator = _clean(report.settings.prepared_by) or "DNS Inspector"
        summary = self.book.active
        summary.title = "Summary"
        self._sheets = {s.name: s for s in report.sheets()}
        for sheet in self._sheets.values():
            self._table(self.book.create_sheet(sheet.name), sheet)
        self._summary(summary)

    # -- cells ----------------------------------------------------------------------------------

    def put(self, sheet: Worksheet, row: int, column: int, value: object, **font: object) -> Cell:
        """Text is always stored as text, never as a formula."""
        cell = sheet.cell(row, column)
        if isinstance(value, str):
            cell.value = _clean(value)
            if value:
                cell.data_type = "s"
                cell.quotePrefix = value.startswith(("=", "+", "-", "@"))
        else:
            cell.value = value
            if isinstance(value, datetime):
                cell.number_format = "yyyy-mm-dd hh:mm"
        cell.font = Font(name=self.font, **{"size": 10, "color": _INK, **font})
        cell.alignment = Alignment(vertical="top", wrap_text=True)
        return cell

    # -- tables ---------------------------------------------------------------------------------

    def _table(self, sheet: Worksheet, table: Sheet) -> None:
        last = get_column_letter(len(table.columns))
        for index, (title, width) in enumerate(table.columns, start=1):
            sheet.column_dimensions[get_column_letter(index)].width = width
            cell = self.put(sheet, 1, index, title, bold=True, color="FFFFFF")
            cell.fill = _HEAD
            cell.alignment = Alignment(vertical="center", wrap_text=True)
        sheet.row_dimensions[1].height = 34
        for number, row in enumerate(table.rows, start=2):
            for index, value in enumerate(row, start=1):
                cell = self.put(sheet, number, index, value)
                cell.border = _BOTTOM
                cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
            sheet.row_dimensions[number].height = self._height(table, row)
        if not table.rows and table.empty:
            sheet.merge_cells(f"A2:{last}2")
            self.put(sheet, 2, 1, table.empty, italic=True, color=_MUTED)
            sheet.row_dimensions[2].height = 32
        end = max(2, len(table.rows) + 1)
        sheet.freeze_panes = "B2" if len(table.columns) > 3 else "A2"
        sheet.auto_filter.ref = f"A1:{last}{end}"
        for kind in ("combined", "assessment", "route", "response"):
            for index in table.of_kind(kind):
                letter = get_column_letter(index + 1)
                self._colour(sheet, f"{letter}2:{letter}{end}", kind)
        self._page(sheet)

    @staticmethod
    def _height(table: Sheet, row: tuple[object, ...]) -> float:
        """Excel does not adjust the height of rows that a program wrote."""
        lines = 1
        for value, (_, width) in zip(row, table.columns, strict=True):
            if isinstance(value, str):
                parts = value.splitlines() or [""]
                lines = max(lines, sum(1 + int(len(p) * 1.05) // max(1, width) for p in parts))
        return min(409, 14 * lines + 4)

    def _colour(self, sheet: Worksheet, area: str, kind: str) -> None:
        """A rule instead of a fixed fill, so that the colour follows a corrected value."""
        colors = {"combined": COMBINED_COLORS, "assessment": ASSESSMENT_COLORS,
                  "route": ROUTE_COLORS, "response": RESULT_COLORS}[kind]  # fmt: skip
        rules = [
            (CellIsRule(operator="equal", formula=[_quoted(self.words.label(value))]), color)
            for value, color in colors.items()
        ]
        if kind == "response":
            first = area.split(":")[0]
            rules += [
                # "200 OK": three digits, then nothing or a space.
                (FormulaRule(formula=[
                    f'AND(LEFT({first},1)="{digit}",ISNUMBER(--LEFT({first},3)),'
                    f'TRIM(MID({first},4,1))="")'
                ]), color)
                for digit, color in CLASS_COLORS.items()
            ]  # fmt: skip
        for rule, (fill, ink) in rules:
            rule.dxf = DifferentialStyle(
                font=Font(bold=True, color=ink), fill=PatternFill(bgColor=fill, fill_type="solid")
            )
            sheet.conditional_formatting.add(area, rule)

    def _page(self, sheet: Worksheet) -> None:
        sheet.sheet_view.showGridLines = False
        is_summary = sheet.title == "Summary"
        width = sum(d.width for d in sheet.column_dimensions.values())
        sheet.page_setup.orientation = "portrait" if is_summary else "landscape"
        # On A4 the text of the widest tables would be too small to read.
        sheet.page_setup.paperSize = sheet.PAPERSIZE_A3 if width > 200 else sheet.PAPERSIZE_A4
        sheet.page_setup.fitToWidth, sheet.page_setup.fitToHeight = 1, 0
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
        sheet.page_margins.left = sheet.page_margins.right = 0.4
        sheet.page_margins.top, sheet.page_margins.bottom = 0.6, 0.8
        sheet.page_margins.footer = 0.35
        if not is_summary:
            sheet.print_title_rows = "1:1"
        name = _clean(self.report.title).replace("&", "&&")[:100]
        sheet.oddFooter.left.text = name
        sheet.oddFooter.right.text = "&P / &N"

    # -- summary --------------------------------------------------------------------------------

    def _summary(self, sheet: Worksheet) -> None:
        w, report = self.words, self.report
        for letter, width in zip("ABCDEFGHI", (2, 42, 13, 3, 24, 16, 16, 16, 16), strict=True):
            sheet.column_dimensions[letter].width = width
        sheet.row_dimensions[1].height = 8
        sheet.row_dimensions[2].height = 54
        for data, place in ((report.customer_logo, "B2"), (report.provider_logo, "H2")):
            if data:
                image = _Png(data, (220, 66))
                image.anchor = place
                sheet.add_image(image)
        sheet.merge_cells("B3:I3")
        self.put(sheet, 3, 2, report.title, bold=True, size=20)
        sheet.row_dimensions[3].height = 34
        row = 4
        for name, value in report.facts():
            self.put(sheet, row, 2, name, color=_MUTED)
            sheet.merge_cells(f"C{row}:I{row}")
            self.put(sheet, row, 3, value)
            sheet.row_dimensions[row].height = 15 * _lines(value, 95) + 2
            row += 1
        row = self._figures(sheet, row + 1)
        for title, lines in (
            (w("findings"), report.findings()),
            (w("actions"), [f"{t} ({names})" for t, names in report.recommendations()]
             or [w("no_action")]),
            (w("limitations"), report.limitations()),
        ):  # fmt: skip
            self._heading(sheet, row, title)
            row += 1
            for text in lines:
                sheet.merge_cells(f"B{row}:I{row}")
                self.put(sheet, row, 2, f"•  {text}")
                sheet.row_dimensions[row].height = min(409, 15 * _lines(text, 150) + 3)
                row += 1
            row += 1
        sheet.print_area = f"A1:I{row}"
        self._page(sheet)

    def _heading(self, sheet: Worksheet, row: int, text: str) -> None:
        for column in range(2, 10):
            sheet.cell(row, column).border = _BOTTOM
        self.put(sheet, row, 2, text, bold=True, size=13).border = _BOTTOM
        sheet.row_dimensions[row].height = 22

    def _figures(self, sheet: Worksheet, row: int) -> int:
        """Formulas over the other sheets, so that a corrected cell changes the totals too."""
        w, report, t = self.words, self.report, self.report.totals
        apps, origins = "Application Results", "Origin Details"

        def area(name: str, key: str) -> str:
            letter = get_column_letter(self._sheets[name].column(key) + 1)
            return f"'{name}'!${letter}$2:${letter}$100000"

        def matching(name: str, key: str, label: str) -> str:
            return f"=COUNTIF({area(name, key)},{_quoted(label)})"

        def responses(name: str, key: str, items: list[tuple[str, int, str]]) -> list:
            # Only a status starts with a digit, so "4*" counts all of its class.
            return [
                (label, matching(name, key, f"{label[0]}*" if label[1:3] == "xx" else label), n)
                for label, n, _ in items
            ]  # fmt: skip

        listed = f"COUNTA({area(origins, 'c_origin')})"
        missing = matching(origins, "c_origin", w("none_configured"))
        top = row
        self._heading(sheet, row, w("applications"))
        row = self._numbers(sheet, row + 1, [
            (w("total_apps"), f"=COUNTA({area(apps, 'c_app')})", t.applications),
            (w("no_origin"), missing, t.missing_origins),
        ])  # fmt: skip
        first_combined = row + 1
        joined = report.combined()
        self._subheading(sheet, row, w("by_combined"))
        row = self._numbers(
            sheet, row + 1, [(name, matching(apps, "c_combined", name), n) for name, n, _ in joined]
        )
        if exposed := report.exposed_providers():
            self._subheading(sheet, row, w("exposed"))
            hit = _quoted(w.label(Combined.EXPOSED))
            row = self._numbers(sheet, row + 1, [
                (name, f"=COUNTIFS({area(apps, 'c_combined')},{hit},"
                 f"{area(apps, 'c_expected')},{_quoted(_literal(name))})", n)
                for name, n in exposed
            ])  # fmt: skip
        first_route = row + 1
        routes = report.routes()
        self._subheading(sheet, row, w("by_route"))
        row = self._numbers(
            sheet, row + 1, [(name, matching(apps, "c_route", name), n) for name, n, _ in routes]
        )
        self._subheading(sheet, row, w("by_provider"))
        # Plain numbers: one cell can name several providers.
        row = self._numbers(sheet, row + 1, [(name, n, n) for name, n, _ in report.providers()])
        first_app = row + 1
        self._subheading(sheet, row, w("by_app"))
        finals = [(w.label(a), t.app_finals[a], CHART_COLORS[a]) for a in _ORDER]
        row = self._numbers(
            sheet, row + 1, [(name, matching(apps, "c_final", name), n) for name, n, _ in finals]
        )
        self._subheading(sheet, row, w("by_normal"))
        row = self._numbers(sheet, row + 1, responses(apps, "c_normal", report.normal_responses()))
        row += 1
        sheet.row_breaks.append(Break(id=row - 1))  # keeps their chart on one page
        self._heading(sheet, row, w("origins"))
        row = self._numbers(sheet, row + 1, [
            (w("total_origins"), f"={listed}-{missing[1:]}", t.origins),
            (w("responding"), f"=COUNT({area(origins, 'c_status')})", t.responding),
        ])  # fmt: skip
        first_origin = row + 1
        self._subheading(sheet, row, w("by_origin"))
        # Applications without an origin have a row there too, which is no origin.
        origin_finals = [(w.label(a), t.origin_finals[a], CHART_COLORS[a]) for a in _ORDER]
        row = self._numbers(sheet, row + 1, [
            (w.label(a),
             matching(origins, "c_assessment", w.label(a))
             + (f"-{missing[1:]}" if a is Assessment.NOT_TESTED else ""),
             t.origin_finals[a])
            for a in _ORDER
        ])  # fmt: skip
        self._subheading(sheet, row, w("by_direct"))
        row = self._numbers(
            sheet, row + 1, responses(origins, "c_response", report.direct_responses())
        )
        self._chart(sheet, w("by_combined"), first_combined, f"E{top + 1}", joined)
        second = max(first_route - 1, top + 15)
        self._chart(sheet, w("by_route"), first_route, f"E{second}", routes)
        self._chart(sheet, w("by_app"), first_app, f"E{max(first_app - 1, second + 12)}", finals)
        self._chart(sheet, w("by_origin"), first_origin, f"E{first_origin - 2}", origin_finals)
        return row + 1

    def _subheading(self, sheet: Worksheet, row: int, text: str) -> None:
        cell = self.put(sheet, row, 2, text, bold=True, color=_MUTED)
        cell.alignment = Alignment(vertical="bottom")
        sheet.row_dimensions[row].height = 22

    def _numbers(self, sheet: Worksheet, row: int, items: list[tuple[str, str | int, int]]) -> int:
        for name, formula, value in items:  # a formula, or the number itself
            label = self.put(sheet, row, 2, name)
            label.border, label.alignment = _BOTTOM, Alignment(vertical="center")
            cell = sheet.cell(row, 3, formula)
            cell.font = Font(name=self.font, size=11, bold=True, color=_INK)
            cell.alignment = Alignment(horizontal="right", vertical="center")
            cell.border = _BOTTOM
            if isinstance(formula, str):
                self.results[cell.coordinate] = value
            sheet.row_dimensions[row].height = 18
            row += 1
        return row

    def _chart(
        self, sheet: Worksheet, title: str, first: int, place: str,
        items: list[tuple[str, int, str]],
    ) -> None:  # fmt: skip
        chart = BarChart()
        chart.type, chart.style, chart.gapWidth = "bar", 2, 60
        chart.title, chart.legend = title, None
        chart.title.overlay = False  # otherwise the title covers the first bar
        chart.roundedCorners = False
        chart.width, chart.height = 16.5, max(6.6, 0.9 * len(items))
        chart.x_axis.scaling.orientation = "maxMin"
        chart.x_axis.delete = False
        chart.y_axis.delete = True
        chart.y_axis.majorGridlines = None
        chart.y_axis.scaling.min = 0
        chart.add_data(Reference(sheet, min_col=3, min_row=first, max_row=first + len(items) - 1))
        chart.set_categories(
            Reference(sheet, min_col=2, min_row=first, max_row=first + len(items) - 1)
        )
        series = chart.series[0]
        series.invertIfNegative = False
        for index, (_, _, color) in enumerate(items):
            point = DataPoint(idx=index, invertIfNegative=False)
            point.graphicalProperties.solidFill = color
            point.graphicalProperties.line.noFill = True
            series.dPt.append(point)
        series.dLbls = DataLabelList(
            showVal=True, showSerName=False, showCatName=False, showLegendKey=False,
            showPercent=False,
        )  # fmt: skip
        sheet.add_chart(chart, place)


def _lines(text: str, width: int) -> int:
    return sum(1 + len(part) // width for part in (text.splitlines() or [""]))


def _quoted(text: str) -> str:
    return '"' + text.replace('"', '""') + '"'


def _literal(text: str) -> str:
    """For a condition of COUNTIF, where these characters have a meaning."""
    return re.sub(r"([~*?])", r"~\1", text)


def _clean(text: str) -> str:
    """Excel refuses longer cells. A cut is always visible."""
    text = ILLEGAL_CHARACTERS_RE.sub("", text)
    return text if len(text) <= EXCEL_CELL_LIMIT else text[: EXCEL_CELL_LIMIT - 5] + _CUT


def _store_results(path: Path, results: dict[str, int]) -> None:
    """Add the results of the formulas. Excel shows no numbers in Protected View without them."""
    part = path.with_name(path.name + ".part")
    try:
        with zipfile.ZipFile(path) as source, zipfile.ZipFile(
            part, "w", zipfile.ZIP_DEFLATED
        ) as target:  # fmt: skip
            for info in source.infolist():
                data = source.read(info)
                if info.filename == "xl/worksheets/sheet1.xml":
                    text = data.decode("utf-8")
                    for place, value in results.items():
                        text, found = re.subn(
                            rf'(<c r="{place}"[^>]*>\s*<f>[^<]*</f>)<v\s*/?>(?:</v>)?',
                            rf"\g<1><v>{value}</v>",
                            text,
                        )
                        assert found == 1, place
                    data = text.encode("utf-8")
                target.writestr(info.filename, data)
        part.replace(path)
    finally:
        part.unlink(missing_ok=True)
