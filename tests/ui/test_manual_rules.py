"""The selection "Not used", unsaved references and the filters of an analysis."""

import csv

import pytest
from PySide6.QtCore import QPoint

from dns_inspector.analysis.result_filter import NO_PROVIDER, PROVIDER
from dns_inspector.app import AppContext
from dns_inspector.models.analysis_profile import AnalysisConfiguration
from dns_inspector.models.analysis_result import AnalysisStatus
from dns_inspector.models.lookup_result import DnsStatus
from dns_inspector.services.export_service import ExportFormat
from dns_inspector.services.reports import AnalysisData, analysis_report
from dns_inspector.services.settings_service import SettingsService
from dns_inspector.services.storage_service import StorageService
from dns_inspector.ui.main_window import HISTORY, PROFILES
from tests.ui.test_analysis_workspace import apply, enter
from tests.ui.test_app import answer_dialog, press, texts_in
from tests.ui.test_providers import custom, picture, results, shown  # noqa: F401  fixtures

AWS = ("aws", "AWS")
MODULES = ("radware_cwaf", "custom_cidr")


def visible(view):
    return [r.lookup.domain[:2] for r in view.filter.visible_rows()]


def items(selector):
    return [selector.itemText(i) for i in range(selector.count())]


def test_custom_analysis_offers_everything(results, context, profile):  # noqa: F811
    own = context.analyses.create_configuration("custom_cidr", profile.id, "Partner", {})
    old = context.analyses.create_configuration("radware_cwaf", profile.id, "Our sites", {})
    results.show_module("custom_cidr")
    panel = results.current_view.panel
    assert items(panel.selector) == [
        "Not used", "Built-in Presets", "Radware Cloud WAF", "Cloudflare", "AWS",
        "Microsoft Azure", "Custom Profiles", "Our sites", "Partner",
        "Create Reference Profile…",
    ]  # fmt: skip
    assert own.id and old.id and panel.current.is_manual  # nothing is chosen for the user
    assert panel.selector.currentText() == "Not used"
    assert panel.selector.iconSize().width() == 20 and panel.selector.height() == 32


def test_equal_names_of_earlier_data_are_told_apart(custom, context, profile):  # noqa: F811
    for module in MODULES:
        config = AnalysisConfiguration(module, module, "Partner", profile.id, {"addresses": "::1"})
        context.analyses.save_configuration(config)
    custom.panel.sync()
    expected = {"Partner (Cloud WAF)", "Partner (Custom Analysis)"}
    assert expected <= set(items(custom.panel.selector))
    custom.panel._build_more_menu()
    assert expected <= {a.text() for a in custom.panel._more_menu.actions()}
    custom.panel.choose("radware_cwaf")
    enter(custom, "192.0.2.10")
    custom.panel.save_changes()
    stored = context.analyses.configurations("custom_cidr", profile.id)
    assert {c.id: c.values["addresses"] for c in stored} == {
        "radware_cwaf": "192.0.2.10", "custom_cidr": "::1",
    }  # fmt: skip


def test_manual_rules_match_without_a_provider(qtbot, results, runner):  # noqa: F811
    calls = len(runner.calls)
    results.show_module("custom_cidr")
    view = results.current_view
    assert view.panel.selector.currentText() == "Not used"
    assert view.panel.origin.isVisible() and not view.panel.apply_button.isEnabled()
    enter(view, "*.radwarecloud.net  Typed by hand", "cnames")
    assert view.panel.apply_button.isEnabled()
    apply(qtbot, view)
    row = view.filter.row_at(0)
    assert row.analysis.status is AnalysisStatus.MATCHED and shown(view)["h0.example.com"] == []
    assert view.analysis.title == "Manual rules"
    view.table.selectRow(0)
    view.open_details()
    said = texts_in(view.details)
    assert "Reference profile" not in said and any("Typed by hand" in t for t in said)

    for text, expected in (
        ("192.0.2.10", "matched"),
        ("192.0.2.0/24", "matched"),
        ("2001:db8::/32", "not_matched"),
        ("# nothing", None),
    ):
        enter(view, "", "cnames")
        enter(view, text)
        if expected is None:
            assert not view.panel.apply_button.isEnabled()
            continue
        apply(qtbot, view)
        assert view.filter.row_at(0).analysis.status.value == expected
        assert not any(shown(view).values())
    assert len(runner.calls) == calls


def test_switching_keeps_manual_rules_and_no_provider(qtbot, custom, context):  # noqa: F811
    panel = custom.panel
    enter(custom, "*.cloudfront.net", "cnames")
    panel.editors["source"].setText("Ticket")
    for other in ("preset:aws", "preset:radware"):
        panel.choose(other)
        assert "Ticket" not in panel.values()["source"]
    panel.choose("")
    assert panel.values()["cnames"] == "*.cloudfront.net" and panel.values()["source"] == "Ticket"
    assert "provider" not in panel.values()
    apply(qtbot, custom)
    assert custom.filter.row_at(1).analysis.status is AnalysisStatus.MATCHED
    assert not any(shown(custom).values())
    assert context.analyses.configurations("custom_cidr", custom.session.profile_id) == []


def test_more_references_name_only_themselves(qtbot, custom):  # noqa: F811
    enter(custom, "*.radwarecloud.net\n*.cloudfront.net", "cnames")
    custom.panel.set_more(["preset:aws"])
    apply(qtbot, custom)
    assert shown(custom)["h0.example.com"] == [] and shown(custom)["h2.example.com"] == ["AWS"]
    custom.filters.box("reference", "").setChecked(True)
    assert visible(custom) == ["h0", "h1", "h2", "h3"]
    custom.filters.box(PROVIDER, NO_PROVIDER).setChecked(True)
    assert visible(custom) == ["h0"]


def test_history_of_manual_rules_stays_neutral(qtbot, custom, window, context):  # noqa: F811
    enter(custom, "*.cloudfront.net", "cnames")
    apply(qtbot, custom)
    manual = custom.analysis
    twin = {"cnames": "*.cloudfront.net", "provider": "aws"}
    context.analyses.create_configuration("custom_cidr", custom.session.profile_id, "Twin", twin)
    custom.panel.choose("preset:aws")
    assert not any(shown(custom).values())  # the selection changes no finished analysis
    assert custom.panel.stale.isVisible()
    apply(qtbot, custom)
    assert shown(custom)["h1.example.com"] == ["AWS"]
    window.open_session(context.history.list()[0], manual)
    assert custom.analysis.id == manual.id and not any(shown(custom).values())
    assert custom.panel.selector.currentText() == "Not used"
    assert not custom.panel.stale.isVisible()
    report = analysis_report(
        custom.session, AnalysisData(custom.analysis, custom.filter.visible_rows())
    )
    titles = [c.title for c in report.tables[0].columns]
    assert {row[titles.index("Matched Provider")] for row in report.tables[0].rows} == {""}
    assert ("Reference Configuration", "Manual rules") in report.facts


def test_a_saved_profile_changes_only_when_saved(qtbot, custom, context, window):  # noqa: F811
    panel, service = custom.panel, context.analyses
    config = service.create_configuration(
        "custom_cidr", custom.session.profile_id, "Partner", {"cnames": "edge.example.net"}
    )

    def stored():
        return service.configurations("custom_cidr", custom.session.profile_id)[0].values["cnames"]

    panel.sync()
    panel.choose(config.id)
    enter(custom, "*.cloudfront.net", "cnames")
    qtbot.wait(700)  # longer than the automatic saving of manual rules
    assert stored() == "edge.example.net" and panel.unsaved.isVisible()
    panel.choose("")
    assert not panel.unsaved.isVisible()
    panel.choose(config.id)
    assert panel.values()["cnames"] == "*.cloudfront.net" and panel.unsaved.isVisible()
    apply(qtbot, custom)
    assert custom.analysis.title == "Partner (edited)" and stored() == "edge.example.net"
    assert shown(custom)["h1.example.com"] == ["Partner"]  # the provider keeps its name
    assert not custom.panel.stale.isVisible()

    said = answer_dialog(press("Cancel"))
    window.close()
    assert window.isVisible() and any("“Partner”" in t for t in said)

    panel.discard_changes()
    assert panel.values()["cnames"] == "edge.example.net" and not panel.has_changes
    enter(custom, "*.example.net", "cnames")
    panel.save_button.click()
    assert stored() == "*.example.net" and not panel.unsaved.isVisible()
    assert window.workspace.results.unsaved_references() == []

    enter(custom, "a.example.net", "cnames")
    assert panel.flush() and window.workspace.results.unsaved_references() == ["“Partner”"]
    window.workspace.close_profile()  # a backup replaced the data
    assert window.workspace.results.unsaved_references() == []


def test_the_tabs_share_changes(results, context, profile):  # noqa: F811
    results.show_module("custom_cidr")
    first = results.current_view.panel
    config = context.analyses.create_configuration("custom_cidr", profile.id, "Partner", {})
    first.sync()
    first.choose(config.id)
    results.show_module("radware_cwaf")
    second = results.current_view.panel
    row = second.rows[config.id]
    assert not row.check.isEnabled() and row.caption.text() == "No rules yet"

    def fill(dialog):
        dialog.editors["cnames"].setPlainText("a.example.net")
        dialog.save_button.click()

    answer_dialog(fill)
    second.edit(row.config)
    second.choose(config.id)
    results.show_module("custom_cidr")
    assert first.values()["cnames"] == "a.example.net"
    answer_dialog(press("Delete"))
    first.delete()
    assert first.selector.currentText() == "Not used"
    results.show_module("radware_cwaf")
    assert config.id not in second.rows and second.selection() == []


def test_a_new_profile_is_not_named_after_the_tab(qtbot, results, picture):  # noqa: F811
    results.show_module("custom_cidr")
    view = results.current_view
    enter(view, "*.cloudfront.net", "cnames")
    view.panel._build_menu()
    texts = [a.text() for a in view.panel._menu.actions()]
    assert "Save as Reference Profile…" in texts and "Duplicate…" not in texts

    def fill(dialog):
        assert dialog.editors["cnames"].toPlainText() == "*.cloudfront.net"
        dialog.name.setText("Partner")
        dialog.use_image(picture)
        dialog.save_button.click()

    answer_dialog(fill)
    view.panel.duplicate()
    apply(qtbot, view)
    ((provider,),) = [view._providers_in(view.filter.row_at(1))]
    assert (provider.name, provider.provider_id) == ("Partner", "") and provider.logo


def test_the_choice_survives_a_restart(custom, context, profile, tmp_path):  # noqa: F811
    config = context.analyses.create_configuration("custom_cidr", profile.id, "Partner", {})
    panel = custom.panel
    panel.sync()
    for choice in (config.id, "preset:aws", ""):
        panel.choose(choice)
        again = SettingsService(context.storage.layout.root / "settings.json").values
        assert again.references[f"custom_cidr/{profile.id}"] == choice
        panel.load(profile.id)
        assert ("" if panel.current.is_manual else panel.current.id) == choice
    context.settings.values.references.clear()  # nothing was chosen
    panel.load(profile.id)
    assert panel.current.is_manual


def test_manual_rules_are_stored_and_copied(qapp, tmp_path, resolver):
    context = AppContext(StorageService(tmp_path / "x", remember_location=False), lambda: resolver)
    service, profile = context.analyses, context.profiles.create("One")
    service.create_configuration("custom_cidr", profile.id, "Manual rules", {"cnames": "x.example"})
    manual = service.manual("custom_cidr", profile.id)
    manual.values["cnames"] = "a.example.net"
    service.save_manual(manual)
    service.save_manual(manual)
    copy = context.profiles.duplicate(profile.id)
    for owner in (profile.id, copy.id):
        found = service.manual("custom_cidr", owner)
        assert (found.name, found.values["cnames"]) == ("Manual rules", "a.example.net")
        assert len(service.configurations("custom_cidr", owner)) == 1
    assert context.storage.db.version == 3
    context.close()


# -- filters -----------------------------------------------------------------------------------


@pytest.fixture
def judged(qtbot, custom):  # noqa: F811
    custom.panel.choose("preset:radware")
    custom.panel.set_more(["preset:aws", "preset:azure", "preset:cloudflare"])
    apply(qtbot, custom)
    return custom


def test_filters_combine_with_search_and_reset(judged, runner):
    calls, before = len(runner.calls), [judged.analysis, list(judged.model.rows)]
    cards = {k: v.text() for k, v in judged.metrics.values.items()}
    box = judged.filters.box
    box(PROVIDER, AWS).setChecked(True)
    assert visible(judged) == ["h1", "h2", "h3"] and judged.status_button.text() == "AWS"
    box(PROVIDER, ("azure", "Microsoft Azure")).setChecked(True)
    assert visible(judged) == ["h1", "h2", "h3"] and judged.status_button.text() == "2 filters"
    box("status", AnalysisStatus.NOT_MATCHED).setChecked(True)
    assert judged.table_stack.currentIndex() == 1  # says that nothing matches
    judged.clear_filters()
    assert len(visible(judged)) == 6 and judged.status_button.text() == "Filter"
    box(PROVIDER, NO_PROVIDER).setChecked(True)
    assert visible(judged) == ["h4", "h5"]
    judged.search.setText("h4")
    assert visible(judged) == ["h4"] and judged.shown.text() == "1 of 6"
    judged.filters.clear()
    assert judged.search.text() == "h4"  # "Show all" belongs to the filter only
    judged.search.clear()
    judged.table.sortByColumn(0, judged.table.horizontalHeader().sortIndicatorOrder().__class__(1))
    box(PROVIDER, AWS).setChecked(True)
    assert visible(judged) == ["h3", "h2", "h1"]
    judged.table.selectRow(0)
    judged.open_details()
    assert "h3.example.com" in texts_in(judged.details)
    assert cards == {k: v.text() for k, v in judged.metrics.values.items()}
    assert before == [judged.analysis, judged.model.rows] and len(runner.calls) == calls


def test_filtered_exports(judged, context, qtbot, runner):
    calls = len(runner.calls)
    judged.filters.box(PROVIDER, AWS).setChecked(True)
    for fmt in ExportFormat:
        judged.export(fmt, filtered=True)
    folder = context.storage.layout.exports / "Example"
    qtbot.waitUntil(lambda: folder.is_dir() and len(list(folder.iterdir())) == 3, timeout=8000)
    qtbot.wait(200)
    (path,) = folder.glob("*.csv")
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    assert [r["Domain"][:2] for r in rows] == ["h1", "h2", "h3"]
    assert rows[1]["Matched Provider"].split() == ["Radware", "AWS"]
    assert len(runner.calls) == calls


def test_filters_do_not_leak(qtbot, judged, window, context, monkeypatch):
    judged.filters.box(PROVIDER, AWS).setChecked(True)
    judged.filters.box("status", AnalysisStatus.MATCHED).setChecked(True)
    judged.panel.choose("preset:cloudflare")
    judged.panel.set_more([])
    apply(qtbot, judged)  # AWS is no option any more, Matched still is
    assert judged.filters.chosen() == {"status": {AnalysisStatus.MATCHED}}
    window.navigate(HISTORY)
    window.navigate(PROFILES)
    window.open_session(context.history.list()[0], judged.analysis)
    assert judged.filters.chosen() == {} and len(visible(judged)) == 6


def test_missing_logo_files_keep_the_provider(qtbot, judged, monkeypatch):
    monkeypatch.setattr("dns_inspector.ui.components.provider_logo._packaged", lambda _file: None)
    judged.images._images.clear()
    judged.images._pixmaps.clear()
    judged._show_analysis(judged.analysis)
    box = judged.filters.box(PROVIDER, AWS)
    assert box.text() == "AWS" and not box.icon().isNull()
    box.setChecked(True)
    assert visible(judged) == ["h1", "h2", "h3"]


def test_filters_of_the_internal_waf(qtbot, results, runner):  # noqa: F811
    results.show_module("internal_waf")
    view = results.current_view
    enter(view, "10.0.14.0/24")
    apply(qtbot, view)
    keys = [c.key for c in view._options.categories]
    assert keys[0] == "status" and PROVIDER not in keys and "reference" not in keys
    view.filters.box("match", "CIDR").setChecked(True)
    assert visible(view) == ["h5"]
    assert ("dns", DnsStatus.RESOLVED) not in view.filters._boxes  # every row is resolved


@pytest.mark.parametrize("size", [(1000, 640), (1366, 768), (1920, 1040)])
def test_the_filter_menu_fits(qtbot, window, judged, size):
    window.resize(*size)
    qtbot.wait(30)
    judged.filters._fit()
    judged.filters.grab()  # lays it out
    assert 200 <= judged.filters.height() <= size[1] - 360
    area = judged.filters._area
    assert area.widget().width() <= area.viewport().width()
    if size[1] == 640:
        assert area.verticalScrollBar().maximum() >= 0
    for panel_part in (judged.panel.selector, judged.panel.apply_button, judged.panel.more_button):
        corner = panel_part.mapTo(judged.panel, QPoint(0, 0))
        assert judged.panel.rect().contains(panel_part.rect().translated(corner))
