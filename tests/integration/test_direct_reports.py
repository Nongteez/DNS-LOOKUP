"""Customer reports and evidence files, read back from disk. All data is synthetic."""

import csv
import hashlib
import io
import json
import re
import zipfile
from dataclasses import replace
from xml.etree.ElementTree import fromstring

import pytest
from openpyxl import load_workbook

from dns_inspector.core.direct_filter import COMBINED, EXPECTED, ResultQuery
from dns_inspector.core.errors import ValidationError
from dns_inspector.models.direct_access import (
    APP_LEVEL,
    Application,
    Assessment,
    Combined,
    RouteStatus,
)
from dns_inspector.services import direct_inspector
from dns_inspector.services.direct_export import DirectFormat, ExportRequest, Scope
from dns_inspector.services.direct_pptx import _split, line_count
from dns_inspector.services.direct_text import LABELS, TEXTS
from tests.direct_sample import SECRETS, run_plan, sample_context, sample_inspection, sample_profile

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


@pytest.fixture(scope="module")
def sample(qapp, tmp_path_factory):
    folder = tmp_path_factory.mktemp("sample")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("dns_inspector.app.configured_proxy", lambda: "")
        patch.setattr(direct_inspector, "_RETRY_WAIT_S", 0.01)
        context = sample_context(folder)
        profile = sample_profile(context)
        full, retest = sample_inspection(context, profile)
        yield context, profile, full, retest
        context.close()


@pytest.fixture
def export(sample, tmp_path):
    context, profile, full, _ = sample

    def run(kind, inspection=full, settings=None, **more):
        request = ExportRequest(inspection.id, kind, settings or profile.report, **more)
        return context.direct_exports.export(tmp_path, request)

    return run


def slide_texts(path):
    with zipfile.ZipFile(path) as package:
        names = [n for n in package.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]
        names.sort(key=lambda n: int(re.search(r"\d+", n).group()))
        return [" ".join(t.text or "" for t in fromstring(package.read(n)).iter(f"{A}t"))
                for n in names]  # fmt: skip


def table(sheet):
    rows = list(sheet.iter_rows(values_only=True))
    return [dict(zip(rows[0], r, strict=True)) for r in rows[1:]]


def test_the_workbook_has_the_requested_sheets(export):
    path = export(DirectFormat.XLSX)
    book = load_workbook(path)
    assert book.sheetnames == [
        "Summary", "Application Results", "DNS Evidence", "Origin Details", "Action Required",
        "Response Evidence", "Retest Comparison", "Methodology",
    ]  # fmt: skip
    assert len(book["Summary"]._charts) == 4
    with zipfile.ZipFile(path) as package:  # openpyxl cannot read images without Pillow
        assert sum(n.startswith("xl/media/") for n in package.namelist()) == 2
    for sheet in book.worksheets[1:]:
        assert sheet.freeze_panes and sheet.auto_filter.ref
        assert sheet.print_title_rows == "$1:$1"
    assert book["Application Results"].max_row == 13
    assert book["Origin Details"].max_row == 18  # 16 origins and one row without


def test_totals_are_formulas_with_stored_results(export, sample):
    context, _, full, _ = sample
    totals = context.direct.load(full.id).totals
    path = export(DirectFormat.XLSX)
    formulas, values = (
        load_workbook(path)["Summary"],
        load_workbook(path, data_only=True)["Summary"],
    )
    found = {}
    for row in range(1, values.max_row + 1):
        if str(formulas.cell(row, 3).value).startswith("="):
            found.setdefault(values.cell(row, 2).value, []).append(values.cell(row, 3).value)
    assert found["Total applications"] == [totals.applications] == [12]
    assert found["Total configured origins"] == [totals.origins] == [16]
    assert found["Direct Access Confirmed"] == [1, 1]
    assert found["Not Tested"] == [0, 1, 0]  # routes, applications, origins
    assert found["Routed"] == [7] and found["Other Provider"] == [2, 2]
    assert found["Routed — Direct Access Exposed"] == [1] and found["Radware"] == [1]


def test_stored_totals_match_the_cells_they_count(export):
    book = load_workbook(export(DirectFormat.XLSX), data_only=True)
    rows = table(book["Application Results"])
    found = {}
    for name, value in book["Summary"].iter_rows(min_col=2, max_col=3, values_only=True):
        found.setdefault(name, []).append(value)
    for assessment in Assessment:
        count = sum(r["Final Assessment"] == assessment.label for r in rows)
        # "Not Tested" is a route status too, and that section is before this one.
        assert found[assessment.label][-2] == count
    for combined in Combined:
        assert found[combined.label][0] == sum(r["Combined Result"] == combined.label for r in rows)
    for status in RouteStatus:
        assert found[status.label][0] == sum(r["Route Status"] == status.label for r in rows)


def test_routed_but_directly_accessible_applications_stand_out(export, sample):
    book = load_workbook(export(DirectFormat.XLSX), data_only=True)
    results = {r["Application Name"]: r for r in table(book["Application Results"])}
    assert results["Customer Portal"]["Combined Result"] == Combined.EXPOSED.label
    assert results["Billing"]["Combined Result"] == Combined.UNREACHABLE.label
    assert results["Legacy Intranet"]["Combined Result"] == Combined.UNVERIFIED.label
    origins = [r for r in table(book["Origin Details"]) if r["Domain"] == "portal.example.com"]
    assert [r["Combined Result of the Origin"] for r in origins] == [
        Combined.EXPOSED.label, Combined.UNREACHABLE.label, Combined.UNREACHABLE.label,
    ]  # fmt: skip
    assert table(book["Action Required"])[0]["Combined Result"] == Combined.EXPOSED.label
    everything = " ".join(slide_texts(export(DirectFormat.PPTX)))
    assert "1 of 7 applications that DNS leads to the expected provider" in everything
    assert "Routed to the provider, but directly accessible" in everything
    data = json.loads(export(DirectFormat.JSON).read_text("utf-8"))
    portal = data["applications"][0]
    assert portal["combined_result"] == "routed_exposed"
    assert [o["combined_result"] for o in portal["origins"]][1:] == [Combined.UNREACHABLE] * 2

    chosen = {COMBINED: frozenset({Combined.EXPOSED}), EXPECTED: frozenset({"radware"})}
    path = export(DirectFormat.CSV, scope=Scope.FILTERED, query=ResultQuery("", chosen))
    rows = list(csv.DictReader(io.StringIO(path.read_text("utf-8-sig"))))
    assert {r["Application Name"] for r in rows} == {"Customer Portal"} and len(rows) == 3
    assert {r["Combined Result"] for r in rows} == {Combined.EXPOSED.label}


def test_facts_and_the_opinion_are_apart(export):
    sheet = load_workbook(export(DirectFormat.XLSX))["Application Results"]
    shop = next(r for r in table(sheet) if r["Application Name"] == "Online Shop")
    assert shop["Automatic Result"] == "HTTP Response Observed"
    assert shop["Final Assessment"] == "Review Required"
    assert "load balancer" in shop["Remarks"]


def test_text_never_becomes_a_formula(qapp, tmp_path):
    context = sample_context(tmp_path)
    profile = sample_profile(context)
    profile.applications = [Application('=HYPERLINK("x")', "a.example.com", "192.0.2.10")]
    profile.report.title = "=1+1"
    context.direct.save(profile)
    full = run_plan(context, context.direct_planner.plan(profile))
    out = tmp_path / "out"
    request = ExportRequest(full.id, DirectFormat.XLSX, profile.report)
    book = load_workbook(context.direct_exports.export(out, request))
    cell = book["Application Results"]["A2"]
    assert (cell.value, cell.data_type, cell.quotePrefix) == ('=HYPERLINK("x")', "s", True)
    path = context.direct_exports.export(out, replace(request, format=DirectFormat.CSV))
    assert "'=HYPERLINK" in path.read_text("utf-8-sig")
    context.close()


@pytest.mark.parametrize("kind", list(DirectFormat))
def test_no_file_holds_a_secret(export, kind):
    path = export(kind)
    parts = [path.read_bytes()]
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as outer:
            for name in outer.namelist():
                parts.append(outer.read(name))
                if name.endswith(("xlsx", "pptx")):
                    with zipfile.ZipFile(io.BytesIO(parts[-1])) as inner:
                        parts += [inner.read(n) for n in inner.namelist()]
    assert not any(secret.encode() in part for secret in SECRETS for part in parts)


def test_the_presentation_is_complete_and_valid(export):
    path = export(DirectFormat.PPTX)
    texts = slide_texts(path)
    everything = " ".join(texts)
    for expected in ("Example Corporation", "Alex Sample", "Findings", "Limitations",
                     "Applications requiring action", "ระบบจองคิวออนไลน์"):  # fmt: skip
        assert expected in everything
    with zipfile.ZipFile(path) as package:
        names = set(package.namelist())
        types = package.read("[Content_Types].xml").decode()
        for name in names:
            if name.endswith((".xml", ".rels")):
                fromstring(package.read(name))
            if name.endswith(".rels"):
                folder = name.split("_rels/")[0]
                for target in re.findall(r'Target="([^"]+)"', package.read(name).decode()):
                    parts = (folder + target).split("/")
                    while ".." in parts:
                        at = parts.index("..")
                        del parts[at - 1 : at + 1]
                    assert "/".join(parts) in names
        assert all(f"/{n}" in types for n in names if n.startswith("ppt/slides/slide"))
        assert (
            sum(n.startswith("ppt/media/") for n in names) == 6
        )  # each logo once: two of the report and four providers


def test_long_results_get_more_slides_and_lose_nothing(qapp, tmp_path):
    context = sample_context(tmp_path)
    profile = sample_profile(context, more=60)
    full = run_plan(context, context.direct_planner.plan(profile))
    remark = " ".join(f"word{n}" for n in range(450))
    context.direct.assess(full.id, [(2, APP_LEVEL)], None, remarks=remark, reviewer="Alex")
    path = context.direct_exports.export(
        tmp_path / "out", ExportRequest(full.id, DirectFormat.PPTX, profile.report)
    )
    everything = " ".join(slide_texts(path))
    assert all(f"service{n:03d}.example.com" in everything for n in range(1, 61))
    assert all(re.search(rf"\bword{n}\b", everything) for n in range(450))
    assert "(continued)" in everything
    context.close()


def test_no_all_clear_when_nothing_needs_action(sample, export):
    context, profile, _, _ = sample
    chosen = [a for a in profile.applications if a.name == "Billing"]
    quiet = run_plan(context, context.direct_planner.plan(replace(profile, applications=chosen)))
    everything = " ".join(slide_texts(export(DirectFormat.PPTX, quiet)))
    assert "not a confirmation that direct access is blocked" in everything
    assert "no proof of an allowlist" in everything
    book = load_workbook(export(DirectFormat.XLSX, quiet))
    assert "not a confirmation" in book["Action Required"]["A2"].value
    assert "No retest" in book["Retest Comparison"]["A2"].value


def test_the_evidence_zip_proves_its_files(export):
    with zipfile.ZipFile(export(DirectFormat.ZIP)) as bundle:
        names = bundle.namelist()
        assert len(names) == len(set(names))
        assert not any(n.startswith("/") or ".." in n or "\\" in n for n in names)
        for folder in ("Reports/", "Raw Logs/DNS/", "Raw Logs/Normal Access/",
                       "Raw Logs/Direct Access/", "Raw Logs/Retest/", "Data/"):  # fmt: skip
            assert any(n.startswith(folder) for n in names), folder
        sums = dict(
            reversed(line.split("  ", 1))
            for line in bundle.read("SHA256SUMS.txt").decode().splitlines()
        )
        assert set(sums) == set(names) - {"SHA256SUMS.txt"}
        assert all(hashlib.sha256(bundle.read(n)).hexdigest() == d for n, d in sums.items())
        manifest = json.loads(bundle.read("Manifest.json"))
        assert {f["path"] for f in manifest["files"]} == set(sums) - {"Manifest.json"}
        assert all(i.date_time[0] >= 2026 for i in bundle.infolist())


def test_json_and_csv_hold_every_origin(export):
    data = json.loads(export(DirectFormat.JSON).read_text("utf-8"))
    assert len(data["applications"]) == 12 and len(data["retests"]) == 1
    portal = data["applications"][0]
    assert [o["observed"]["result"] for o in portal["origins"]] == [
        "http_response", "timeout", "refused",
    ]  # fmt: skip
    assert len(data["assessment_history"]) == 2
    rows = list(csv.reader(io.StringIO(export(DirectFormat.CSV).read_text("utf-8-sig"))))
    assert len(rows) == 18 and rows[0][2] == "Configured Origin"


def test_the_log_has_all_stages_and_the_retest(export):
    text = export(DirectFormat.LOG).read_text("utf-8")
    assert "Customer Portal (portal.example.com) - DNS Verification" in text
    assert "origin https://192.0.2.11:443 - Direct Access" in text
    assert re.search(r"Online Shop .* - Retest .*, Direct Access", text)


def test_scopes(export, sample):
    def names(**more):
        data = json.loads(export(DirectFormat.JSON, **more).read_text("utf-8"))
        return [a["target"]["name"] for a in data["applications"]]

    assert names(scope=Scope.RESPONSES) == [
        "Customer Portal", "Online Shop", "Single Sign-On", "Legacy Intranet",
    ]  # fmt: skip
    errors = names(scope=Scope.ERRORS)
    assert "Partner API" in errors and "Online Shop" not in errors
    assert names(scope=Scope.SELECTED, selected=frozenset({3})) == ["Careers"]
    with pytest.raises(ValidationError):
        names(scope=Scope.SELECTED)


def test_a_reviewed_retest_makes_a_new_report_only(export, sample):
    context, _, full, retest = sample
    before = context.direct.load(full.id).totals
    path = export(DirectFormat.XLSX, include_retests=True)
    book = load_workbook(path)
    rows = {r["Application Name"]: r for r in table(book["Application Results"])}
    shop = rows["Online Shop"]
    assert shop["Final Assessment"] == "HTTP Response Observed"  # reviewed, so it replaces
    assert shop["Remarks"] == "Still answers with 403."
    assert (
        "Restrict 192.0.2.10" in rows["Customer Portal"]["Recommendation"]
    )  # not reviewed, so it stays
    facts = " ".join(str(c) for r in book["Summary"].iter_rows(values_only=True) for c in r if c)
    assert "Includes reviewed retests" in facts
    assert context.direct.load(full.id).totals == before
    own = " ".join(slide_texts(export(DirectFormat.PPTX, retest)))
    assert "Retest of the inspection of" in own


def test_thai_reports(export, sample):
    _, profile, _, _ = sample
    thai = replace(profile.report, language="th", title="")
    everything = " ".join(slide_texts(export(DirectFormat.PPTX, settings=thai)))
    assert "รายงานผลการตรวจสอบการเข้าถึงโดยตรง" in everything and "ข้อจำกัด" in everything
    book = load_workbook(export(DirectFormat.XLSX, settings=thai), data_only=True)
    assert book["Application Results"]["A1"].value == "ชื่อแอปพลิเคชัน"
    values = dict(book["Summary"].iter_rows(min_col=2, max_col=3, values_only=True))
    assert values["แอปพลิเคชันทั้งหมด"] == 12


def test_both_languages_have_the_same_placeholders():
    for key, (english, thai) in TEXTS.items():
        assert english and thai, key
        assert sorted(re.findall(r"{\w+}", english)) == sorted(re.findall(r"{\w+}", thai)), key
    thai_labels = [LABELS[a][1] for a in Assessment]
    assert len(set(thai_labels)) == len(thai_labels)  # the workbook counts these texts


def test_exports_are_recorded_and_never_replace_a_file(export, sample):
    context, _, full, _ = sample
    first, second = export(DirectFormat.TXT), export(DirectFormat.TXT)
    assert first != second and first.exists() and second.exists()
    assert {first.name, second.name} <= {r.file for r in context.direct.exports(full.id)}


def test_a_failed_export_leaves_no_file(export, tmp_path, monkeypatch):
    def fail(*_):
        raise RuntimeError("full")

    monkeypatch.setattr("dns_inspector.services.direct_export.write_workbook", fail)
    with pytest.raises(RuntimeError):
        export(DirectFormat.XLSX)
    assert not [p for p in tmp_path.rglob("*") if p.is_file() and p.name != "hosts"]


def test_splitting_keeps_every_character():
    text = "x" * 500 + " word\nnext line " * 40
    parts = _split(text, 2.0, 10, 8)
    assert "".join("".join(parts).split()) == "".join(text.split())
    assert all(line_count(p, 2.0, 10) <= 8 for p in parts)
