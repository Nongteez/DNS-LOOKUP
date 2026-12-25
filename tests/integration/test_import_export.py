import csv
import zipfile

import pytest
from openpyxl import Workbook, load_workbook

from waf_dns_inspector.core.errors import ExportError, ImportFileError
from waf_dns_inspector.models.inspection import InspectionSession, SessionStatus
from waf_dns_inspector.models.lookup_result import DnsStatus, LookupResult
from waf_dns_inspector.models.profile import ExecutionSettings
from waf_dns_inspector.models.resolver import DnsConfig
from waf_dns_inspector.services import import_service
from waf_dns_inspector.services.export_service import ExportFormat, ExportService, csv_safe
from waf_dns_inspector.services.import_service import is_domain, read_table
from waf_dns_inspector.services.reports import LOOKUP_FIELDS, dns_report


def test_txt(tmp_path):
    path = tmp_path / "d.txt"
    path.write_text("a.example.com\n\n  b.example.com \nbad entry\n", "utf-8-sig")
    table = read_table(path)
    assert table.values(0, table.guess_header(0, is_domain)) == [
        "a.example.com",
        "  b.example.com ",
        "bad entry",
    ]


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16"])
@pytest.mark.parametrize("sep", [",", ";", "\t"])
def test_csv(tmp_path, encoding, sep):
    path = tmp_path / "d.csv"
    rows = [["id", "host", "owner"], ["1", "a.example.com", "Jo"], ["2", "b.example.com", "Al"]]
    path.write_text("\n".join(sep.join(r) for r in rows), encoding)
    table = read_table(path)
    column = table.guess_column(is_domain)
    assert column == 1 and table.guess_header(column, is_domain)
    assert table.values(column, True) == ["a.example.com", "b.example.com"]


def test_single_column_csv_without_header(tmp_path):
    path = tmp_path / "d.csv"
    path.write_text("a.example.com\nb.example.com\n")
    table = read_table(path)
    assert table.values(0, table.guess_header(0, is_domain)) == ["a.example.com", "b.example.com"]


def test_xlsx_sheets(tmp_path):
    path = tmp_path / "d.xlsx"
    book = Workbook()
    book.active.title = "Info"
    book.active["A1"] = "nothing here"
    sheet = book.create_sheet("Hosts")
    for row in (["No", "Domain"], [1, "a.example.com"], [None, None], [2, "b.example\n.com"]):
        sheet.append(row)
    book.save(path)
    assert read_table(path).sheets == ["Info", "Hosts"]
    table = read_table(path, "Hosts")
    assert table.guess_column(is_domain) == 1
    assert table.values(1, True) == ["a.example.com", "b.example .com"]


def test_hostile_files(tmp_path, monkeypatch):
    fake = tmp_path / "x.xlsx"
    fake.write_bytes(b"not a zip")
    binary = tmp_path / "x.txt"
    binary.write_bytes(b"MZ\x00\x01\x00")
    for path in (fake, binary, tmp_path / "x.exe", tmp_path / "missing.csv", tmp_path):
        with pytest.raises(ImportFileError):
            read_table(path)
    bomb = tmp_path / "bomb.xlsx"
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/worksheets/sheet1.xml", b"0" * 3_000_000)
    monkeypatch.setattr(import_service, "MAX_UNPACKED_BYTES", 1_000_000)
    with pytest.raises(ImportFileError, match="unsafe size"):
        read_table(bomb)
    monkeypatch.setattr(import_service, "MAX_FILE_BYTES", 5)
    with pytest.raises(ImportFileError, match="larger than"):
        read_table(fake)


@pytest.fixture
def session():
    return InspectionSession(
        "s", "p", "=Example / IWAF", "2026-01-01T00:00:00+00:00", [],
        DnsConfig(), ExecutionSettings(),
        "2026-01-01T00:01:00+00:00", SessionStatus.COMPLETED,
    )  # fmt: skip


@pytest.fixture
def results():
    base = {"command": "nslookup x", "server_ip": "10.9.9.9", "exit_code": 0}
    return [
        LookupResult(0, "A.example.com", "a.example.com", DnsStatus.RESOLVED,
                     ips=["10.0.14.1"], stdout="Server: x\n", **base),
        LookupResult(1, "=cmd|'/c calc'!A1", "b.example.com", DnsStatus.RESOLVED,
                     ips=["10.0.14.1", "2001:db8::1"],
                     cname_chain=["b.example.com", "c.example.net"], stdout="=1+1\x07", **base),
        LookupResult(2, "d.example.com", "d.example.com", DnsStatus.TIMEOUT,
                     message="@late", **base),
    ]  # fmt: skip


def test_xlsx_export(tmp_path, session, results):
    (path,) = ExportService().export(tmp_path, ExportFormat.XLSX, dns_report(session, results))
    assert path.parent == tmp_path / "Example_IWAF"
    assert path.name.startswith("Example_IWAF_DNS_Report_")
    book = load_workbook(path)
    assert book.sheetnames == ["Summary", "DNS Results", "Raw Output"]
    summary = {r[0].value: r[1].value for r in book["Summary"].iter_rows()}
    assert (summary["Total Domains"], summary["Resolved Count"]) == (3, 2)
    assert summary["Reported DNS Server"] == "10.9.9.9"
    sheet = book["DNS Results"]
    assert sheet.max_row == 4 and sheet.freeze_panes == "C2" and sheet.auto_filter.ref
    cells = [c for ws in book for row in ws.iter_rows() for c in row]
    assert not [c.coordinate for c in cells if c.data_type == "f"]
    assert sheet["C3"].value == "=cmd|'/c calc'!A1"


def test_xlsx_large_output_goes_to_companion(tmp_path, session, results):
    results[0].stdout = "x" * 40_000 + "THE END"
    book_path, raw = ExportService().export(
        tmp_path, ExportFormat.XLSX, dns_report(session, results)
    )
    assert "THE END" in raw.read_text("utf-8")
    text = load_workbook(book_path)["Raw Output"]["H2"].value
    assert len(text) <= 32_767 and raw.name in text


def test_csv_export(tmp_path, session, results):
    (path,) = ExportService().export(tmp_path, ExportFormat.CSV, dns_report(session, results))
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.reader(stream))
    assert rows[0] == [*(f[0] for f in LOOKUP_FIELDS), "Inspection Date"]
    assert rows[2][2] == "'=cmd|'/c calc'!A1"
    assert rows[3][-2] == "'@late"
    assert csv_safe(5) == 5


def test_txt_export(tmp_path, session, results):
    (path,) = ExportService().export(
        tmp_path, ExportFormat.TXT, dns_report(session, results, "Filtered")
    )
    text = path.read_text("utf-8")
    for part in ("=Example / IWAF", "System default", "[2] b.example.com",
                 "2001:db8::1", "Server: x", "Filtered"):  # fmt: skip
        assert part in text
    assert path.name.startswith("Example_IWAF_NSLookup_Raw_")


def test_exports_never_overwrite(tmp_path, session, results):
    service = ExportService()
    paths = {
        service.export(tmp_path, ExportFormat.CSV, dns_report(session, results))[0]
        for _ in range(4)
    }
    assert len(paths) == 4


def test_export_to_unwritable_place(tmp_path, session, results):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    with pytest.raises(ExportError):
        ExportService().export(blocker, ExportFormat.CSV, dns_report(session, results))
