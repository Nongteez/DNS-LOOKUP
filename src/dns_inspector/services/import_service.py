"""Read lists from xlsx, csv and txt files with strict limits."""

from __future__ import annotations

import csv
import io
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from openpyxl import load_workbook

from dns_inspector.core.errors import ImportFileError, ValidationError
from dns_inspector.core.validators import domain_from_input

EXTENSIONS = (".xlsx", ".csv", ".txt")
MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_UNPACKED_BYTES = 200 * 1024 * 1024
MAX_ROWS = 50_000
MAX_COLUMNS = 100
MAX_CELL = 1_000


@dataclass(slots=True)
class ImportTable:
    path: Path
    rows: list[list[str]]
    sheets: list[str] = field(default_factory=list)
    sheet: str = ""
    truncated: bool = False

    @property
    def column_count(self) -> int:
        return max((len(r) for r in self.rows), default=0)

    def guess_column(self, is_value: Callable[[str], bool]) -> int:
        """The column with the most valid values in the first rows."""
        sample = self.rows[:200]
        scores = [
            sum(is_value(r[c]) for r in sample if c < len(r)) for c in range(self.column_count)
        ]
        return scores.index(max(scores)) if scores else 0

    def guess_header(self, column: int, is_value: Callable[[str], bool]) -> bool:
        """An invalid first cell above valid ones is a header."""
        values = [r[column] for r in self.rows[:50] if column < len(r) and r[column].strip()]
        return len(values) > 1 and not is_value(values[0]) and any(map(is_value, values[1:]))

    def values(self, column: int, has_header: bool) -> list[str]:
        return [value for value, _ in self.pairs(column, None, has_header)]

    def pairs(self, column: int, second: int | None, has_header: bool) -> list[tuple[str, str]]:
        """Values of a column, each with the text of a second column in the same row."""
        rows = self.rows[1:] if has_header else self.rows
        return [
            (r[column], r[second] if second is not None and second < len(r) else "")
            for r in rows
            if column < len(r) and r[column].strip()
        ]


def is_domain(text: str, *, normalize_urls: bool = True) -> bool:
    try:
        domain_from_input(text, normalize_urls=normalize_urls)
    except ValidationError:
        return False
    return True


def read_table(path: Path, sheet: str | None = None) -> ImportTable:
    """Read a file into rows of text. Formulas are never evaluated."""
    suffix = path.suffix.lower()
    if suffix not in EXTENSIONS:
        raise ImportFileError("Choose an .xlsx, .csv or .txt file.")
    try:
        if not path.is_file():
            raise ImportFileError("This file does not exist.")
        if path.stat().st_size > MAX_FILE_BYTES:
            raise ImportFileError(
                f"This file is larger than {MAX_FILE_BYTES // 1024**2} MB and was not opened."
            )
        if suffix == ".xlsx":
            return _read_xlsx(path, sheet)
        return _read_text(path, is_csv=suffix == ".csv")
    except OSError as exc:
        raise ImportFileError(f"This file cannot be read: {exc.strerror or exc}") from exc


def _cell(value: object) -> str:
    # One cell is one entry, so line breaks inside it become spaces.
    return " ".join(str(value).splitlines())[:MAX_CELL] if value is not None else ""


def _read_xlsx(path: Path, sheet: str | None) -> ImportTable:
    try:
        with zipfile.ZipFile(path) as archive:
            if sum(info.file_size for info in archive.infolist()) > MAX_UNPACKED_BYTES:
                raise ImportFileError("This workbook unpacks to an unsafe size.")
        workbook = load_workbook(path, read_only=True, data_only=True, keep_links=False)
    except ImportFileError:
        raise
    except Exception as exc:  # openpyxl raises many types for damaged files
        raise ImportFileError("This workbook is damaged, encrypted or not an .xlsx file.") from exc
    try:
        names = [ws.title for ws in workbook.worksheets]
        if not names:
            raise ImportFileError("This workbook has no worksheets.")
        name = sheet if sheet in names else names[0]
        worksheet = workbook[name]
        worksheet.reset_dimensions()  # the stored size can be wrong or hostile
        rows: list[list[str]] = []
        truncated = False
        for row in worksheet.iter_rows(max_col=MAX_COLUMNS, values_only=True):
            if len(rows) >= MAX_ROWS:
                truncated = True
                break
            rows.append([_cell(v) for v in row])
    except ImportFileError:
        raise
    except Exception as exc:
        raise ImportFileError("This worksheet could not be read.") from exc
    finally:
        workbook.close()
    return ImportTable(path, _trim(rows), names, name, truncated)


def _read_text(path: Path, *, is_csv: bool) -> ImportTable:
    data = path.read_bytes()
    encoding = "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    try:
        text = data.decode(encoding)
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
    if "\x00" in text:
        raise ImportFileError("This looks like a binary file, not text.")
    if is_csv:
        try:
            reader = csv.reader(io.StringIO(text, newline=""), _dialect(text))
            rows = [[_cell(v) for v in row[:MAX_COLUMNS]] for _, row in _limited(reader)]
        except csv.Error as exc:
            raise ImportFileError(f"This CSV file is not valid: {exc}") from exc
    else:
        rows = [[_cell(line)] for _, line in _limited(text.splitlines())]
    return ImportTable(path, _trim(rows), truncated=len(rows) >= MAX_ROWS)


def _limited(items):
    return zip(range(MAX_ROWS), items, strict=False)


def _dialect(text: str) -> type[csv.Dialect]:
    """Pick the delimiter; a single-column list has none and uses the default."""
    try:
        return csv.Sniffer().sniff(text[:8192], delimiters=",;\t|")
    except csv.Error:
        return csv.excel


def _trim(rows: list[list[str]]) -> list[list[str]]:
    return [r for r in rows if any(c.strip() for c in r)]
