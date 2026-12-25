"""Several analyses of one stored inspection: saving, comparing and reporting them."""

import csv

import pytest
from openpyxl import load_workbook

from dns_inspector.analysis.registry import rule_module
from dns_inspector.core.errors import StorageError, ValidationError
from dns_inspector.models.analysis_profile import AnalysisConfiguration
from dns_inspector.models.inspection import SessionStatus
from dns_inspector.models.profile import ExecutionSettings
from dns_inspector.services.analysis_service import AnalysisService
from dns_inspector.services.export_service import ExportFormat, ExportService
from dns_inspector.services.reports import (
    AnalysisData,
    analysis_report,
    combined_report,
    dns_report,
)
from dns_inspector.workers.worker_manager import InspectionController


@pytest.fixture
def engine(analyses, sessions):
    return AnalysisService(analyses, sessions)


@pytest.fixture
def controller(qapp, sessions, resolver):
    c = InspectionController(sessions, lambda: resolver)
    yield c
    c.shutdown()


@pytest.fixture
def profile(service):
    p = service.create("Example")
    p.domain_text = "\n".join(f"h{i}.example.com" for i in range(4))
    p.settings = ExecutionSettings(0, 5, 2, 0, 0)
    service.save(p)
    return p


@pytest.fixture
def inspect(qtbot, controller, profile):
    def run():
        with qtbot.waitSignal(controller.finished, timeout=10_000) as done:
            controller.start(profile)
        return done.args[0]

    return run


@pytest.fixture
def inspection(inspect, runner):
    runner.answers |= {"h1.example.com": ["10.0.15.1"], "h2.example.com": "Non-existent domain"}
    return inspect()


def rules(engine, profile, text, module="internal_waf", name="Main", key="addresses"):
    if name == "Main" and module != "internal_waf":
        name = f"Main {module}"  # the reference modules share their names
    return engine.create_configuration(module, profile.id, name, {key: text})


def test_many_analyses_from_one_inspection(engine, sessions, runner, profile, inspection):
    calls, before = len(runner.calls), sessions.results(inspection.id)
    config = rules(engine, profile, "10.0.14.0/24")
    first = engine.apply(inspection.id, config)
    config.values = {"addresses": "10.0.0.0/8"}
    engine.save_configuration(config)
    second = engine.apply(inspection.id, config)
    other = engine.apply(inspection.id, rules(engine, profile, "10.0.15.1", "custom_cidr"))
    radware = engine.apply(
        inspection.id, rules(engine, profile, "*.example.net", "radware_cwaf", key="cnames")
    )
    assert len(runner.calls) == calls == 4, "an analysis started a lookup"
    assert sessions.results(inspection.id) == before

    # Every analysis stays, with the rules that were used for it.
    assert {a.id for a in engine.list(inspection.id)} == {
        s.id for s in (first, second, other, radware)
    }
    stored = {a.id: a for a in engine.list(inspection.id, module_id="internal_waf")}
    assert stored == {first.id: first, second.id: second}
    assert stored[first.id].values == {"addresses": "10.0.14.0/24"}
    assert first.counts == {"matched": 2, "not_matched": 1, "not_evaluated": 1}
    assert second.counts == {"matched": 3, "not_evaluated": 1}
    assert radware.counts == {"insufficient_data": 4}
    newest = {a.module_id: a.id for a in engine.latest(inspection.id)}
    assert newest == {s.module_id: s.id for s in (second, other, radware)}
    assert engine.counts() == {inspection.id: 4}

    engine.delete(first.id)
    engine.delete_configuration(config.id)
    assert engine.rows(second)[1].analysis.matched_rules == ["10.0.0.0/8"]


def test_analysis_needs_a_finished_inspection(engine, db, profile, inspection):
    config = rules(engine, profile, "10.0.14.0/24")
    with db.transaction() as tx:
        tx.execute("UPDATE sessions SET status = ?", (SessionStatus.RUNNING.value,))
    with pytest.raises(ValidationError, match="finished"):
        engine.apply(inspection.id, config)
    with pytest.raises(StorageError):
        engine.apply("gone", config)


def test_invalid_configuration_saves_no_analysis(engine, profile, inspection):
    config = rules(engine, profile, "10.0.14.0/24\n10.0.14.5/24")
    with pytest.raises(ValidationError, match="line 2"):
        engine.apply(inspection.id, config)
    assert engine.list(inspection.id) == []
    # The text is kept so that it can be corrected.
    assert engine.configurations("internal_waf", profile.id) == [config]


def test_module_with_network_access_needs_consent(engine, profile, inspection, monkeypatch):
    from dns_inspector.analysis.internal_waf import InternalWafAnalyzer

    monkeypatch.setattr(InternalWafAnalyzer, "requires_network", True)
    config = rules(engine, profile, "10.0.14.0/24")
    with pytest.raises(ValidationError, match="network"):
        engine.apply(inspection.id, config)
    assert engine.apply(inspection.id, config, network_confirmed=True)


def test_configurations_are_stored_per_profile_or_shared(engine, service, profile):
    other = service.create("Other")
    own = rules(engine, profile, "10.0.14.0/24", name="Own")
    shared = engine.create_configuration("internal_waf", None, "Shared", {"addresses": "192.0.2.1"})
    names = {c.name for c in engine.configurations("internal_waf", profile.id)}
    assert names == {"Own", "Shared"}
    assert [c.name for c in engine.configurations("internal_waf", other.id)] == ["Shared"]
    assert engine.configurations("custom_cidr", profile.id) == []
    assert engine.rename_configuration(own.id, " Site A ").name == "Site A"
    with pytest.raises(ValidationError):
        engine.rename_configuration(own.id, "  ")
    assert engine.free_name("internal_waf", profile.id, "site a") == "site a 2"
    with pytest.raises(ValidationError, match="already exists"):
        engine.save_configuration(AnalysisConfiguration("x", "internal_waf", "SHARED", None))

    copy = service.duplicate(profile.id)
    copied = engine.configurations("internal_waf", copy.id)
    assert {c.name for c in copied} == {"Site A", "Shared"}
    service.delete(profile.id)
    assert engine.configurations("internal_waf", other.id)[0].id == shared.id
    assert {c.name for c in engine.configurations("internal_waf", copy.id)} == {"Site A", "Shared"}


def test_deleting_an_inspection_removes_its_analyses(engine, sessions, db, profile, inspection):
    engine.apply(inspection.id, rules(engine, profile, "10.0.14.0/24"))
    sessions.delete(inspection.id)
    assert engine.counts() == {}
    assert db.query("SELECT COUNT(*) FROM analysis_results")[0][0] == 0


def test_compare_analyses(engine, runner, profile, inspect, inspection):
    config = rules(engine, profile, "10.0.14.0/24")
    first = engine.apply(inspection.id, config)
    config.values = {"addresses": "10.0.14.0/24\n10.0.15.0/24"}
    second = engine.apply(inspection.id, config)
    found = engine.compare(second, first)
    assert (found.older.id, found.rules_differ, found.lookups_differ) == (first.id, True, False)
    assert [r.domain for r in found.rows] == ["h1.example.com"] and found.unchanged == 3

    runner.answers["h0.example.com"] = ["10.0.99.1"]
    third = engine.apply(inspect().id, config)
    later = engine.compare(second, third)
    assert (later.rules_differ, later.lookups_differ) == (False, True)
    assert [r.domain for r in later.rows] == ["h0.example.com"]
    custom = engine.apply(inspection.id, rules(engine, profile, "10.0.0.0/8", "custom_cidr"))
    for a, b in ((first, first), (first, custom)):
        with pytest.raises(ValidationError):
            engine.compare(a, b)


def test_rows_survive_a_restart(engine, analyses, sessions, profile, inspection):
    done = engine.apply(inspection.id, rules(engine, profile, "10.0.14.0/24 Main"))
    again = AnalysisService(analyses, sessions)
    (stored,) = again.list(inspection.id)
    assert stored == done
    row = again.rows(stored)[0]
    assert (row.lookup.domain, row.analysis.matches[0].label) == ("h0.example.com", "Main")


@pytest.mark.parametrize(
    ("module", "key", "text", "kind"),
    [
        ("internal_waf", "addresses", "10.0.14.0/24 =1+1", "Internal_WAF"),
        ("custom_cidr", "addresses", "10.0.14.0/24", "Custom"),
        ("radware_cwaf", "cnames", "*.example.net", "Radware_Cloud_WAF"),
    ],
)
def test_analysis_exports(engine, tmp_path, profile, inspection, module, key, text, kind):
    done = engine.apply(inspection.id, rules(engine, profile, text, module, "=Ref", key))
    report = analysis_report(inspection, AnalysisData(done, engine.rows(done)))
    export = ExportService().export
    (book_path,) = export(tmp_path, ExportFormat.XLSX, report)
    assert f"{kind}_Analysis" in book_path.name
    book = load_workbook(book_path)
    summary = {r[0].value: r[1].value for r in book["Summary"].iter_rows()}
    assert summary["Reference Configuration"] == "=Ref"
    assert summary["Inspection Date"] and summary["Analysis Date"] and summary["Analysis Module"]
    assert text in [r[3] for r in book["Reference Rules"].iter_rows(values_only=True)]
    cells = [c for sheet in book for row in sheet.iter_rows() for c in row]
    assert not [c for c in cells if c.data_type == "f"]
    (path,) = export(tmp_path, ExportFormat.CSV, report)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 4 and rows[0]["Reference Configuration"] == "'=Ref"
    assert rows[0]["Analysis Date"] and rows[0]["Inspection Date"] and rows[0]["Analysis Status"]
    (path,) = export(tmp_path, ExportFormat.TXT, report)
    text_report = path.read_text("utf-8")
    assert "=Ref" in text_report and rule_module(module).note[:40] in text_report


def test_dns_and_combined_exports(engine, sessions, tmp_path, profile, inspection):
    results = sessions.results(inspection.id)
    export = ExportService().export
    plain = load_workbook(export(tmp_path, ExportFormat.XLSX, dns_report(inspection, results))[0])
    assert plain.sheetnames == ["Summary", "DNS Results", "Raw Output"]
    data = []
    for module, key, text in (
        ("internal_waf", "addresses", "10.0.14.0/24"),
        ("radware_cwaf", "cnames", "*.example.net"),
    ):
        done = engine.apply(inspection.id, rules(engine, profile, text, module, key=key))
        data.append(AnalysisData(done, engine.rows(done)))
    report = combined_report(inspection, results, data)
    book = load_workbook(export(tmp_path, ExportFormat.XLSX, report)[0])
    assert book.sheetnames == [
        "Summary", "DNS Results", "Internal WAF", "Radware Cloud WAF", "Reference Rules",
        "Raw Output",
    ]  # fmt: skip
    # Raw DNS output does not depend on any analysis.
    raw = [[c.value for c in row] for row in book["Raw Output"].iter_rows()]
    assert raw == [[c.value for c in row] for row in plain["Raw Output"].iter_rows()]
    (path,) = export(tmp_path, ExportFormat.CSV, report)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert [r["Internal WAF: Status"] for r in rows] == [
        "Matched", "Not Matched", "Not Evaluated", "Matched",
    ]  # fmt: skip
    assert rows[0]["Radware Cloud WAF: Status"] == "Insufficient Data"
    text = export(tmp_path, ExportFormat.TXT, report)[0].read_text("utf-8")
    assert "Internal WAF" in text and results[0].stdout.splitlines()[0] in text
