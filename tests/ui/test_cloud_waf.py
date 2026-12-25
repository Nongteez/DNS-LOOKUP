"""The Cloud WAF tab: several providers at once, their statistics, filters, history, exports."""

import csv

import pytest
from openpyxl import load_workbook
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QLabel

from dns_inspector.analysis.result_filter import NO_MATCH, NO_PROVIDER, PROVIDER
from dns_inspector.models.analysis_result import AnalysisStatus
from dns_inspector.models.lookup_result import DnsStatus
from dns_inspector.services.export_service import ExportFormat
from dns_inspector.services.reports import AnalysisData, analysis_report
from dns_inspector.services.settings_service import SettingsService
from dns_inspector.ui.components.provider_breakdown import ProviderChip
from dns_inspector.ui.main_window import HISTORY
from dns_inspector.ui.table_models.list_model import LOGO_ROLE
from dns_inspector.ui.themes.theme import theme
from tests.ui.test_analysis_workspace import apply, counts
from tests.ui.test_app import answer_dialog, press, run_all, texts_in
from tests.ui.test_providers import CHAINS, answer, shown

FOUR = ("preset:radware", "preset:cloudflare", "preset:aws", "preset:azure")


@pytest.fixture
def cloud(qtbot, window, context, runner, profile):
    """h0 Radware, h1 AWS, h2 both, h3 all four, h4 another service, h5 does not answer."""
    runner.answers |= {d: answer(d, chain) for d, chain in CHAINS.items()}
    runner.answers["h5.example.com"] = "Server failed"
    window.resize(1366, 768)
    window.open_profile(profile.id)
    run_all(qtbot, window, context)
    page = window.workspace.results
    page.show_module("radware_cwaf")
    return page.current_view


def breakdown(view):
    return {c.name.text(): (c.domains.text(), c.share.text()) for c in view.breakdown.chips}


def visible(view):
    return [r.lookup.domain[:2] for r in view.filter.visible_rows()]


def provider_cells(view):
    return [view.filter.index(r, 1).data() for r in range(view.filter.rowCount())]


def test_the_tab_has_a_general_name(window, cloud):
    names = [b.text() for b in window.workspace.results.tabs.buttons]
    assert "Cloud WAF" in names and "Radware Cloud WAF" not in names


def test_nothing_is_selected_for_the_user(cloud):
    panel = cloud.panel
    assert [r.name.text() for r in panel.rows.values()] == [
        "Radware Cloud WAF", "Cloudflare", "AWS", "Microsoft Azure",
    ]  # fmt: skip
    assert panel.selection() == [] and not panel.apply_button.isEnabled()
    assert panel.count.text() == "0 providers selected"
    assert cloud.empty.title.text() == "No provider selected"
    assert not cloud.breakdown.isVisible() and "Not used" not in texts_in(panel)


def test_several_providers_in_one_analysis(qtbot, cloud, runner):
    calls, panel = len(runner.calls), cloud.panel
    for key in FOUR:
        qtbot.mouseClick(panel.rows[key].check, Qt.MouseButton.LeftButton)
    assert panel.count.text() == "4 providers selected" and cloud.analysis is None
    apply(qtbot, cloud)
    found = shown(cloud)
    assert found["h2.example.com"] == ["Radware", "AWS"]
    assert found["h3.example.com"] == ["Radware", "Cloudflare", "AWS", "Microsoft Azure"]
    assert counts(cloud) == {
        "Total Domains": "6", "Matched": "4", "Not Matched": "1", "Mixed": "0",
        "Not Evaluated": "0", "Insufficient Data": "1",
    }  # fmt: skip
    assert breakdown(cloud) == {
        "Radware": ("3", "50%"), "Cloudflare": ("1", "16.7%"), "AWS": ("3", "50%"),
        "Microsoft Azure": ("1", "16.7%"), "Not used": ("1", "16.7%"),
    }  # fmt: skip
    assert provider_cells(cloud)[4:] == ["Not used", ""]
    assert cloud.model.index(4, 1).data(LOGO_ROLE) == []
    assert "none of the selected" in cloud.filter.index(4, 1).data(Qt.ItemDataRole.ToolTipRole)
    assert len(runner.calls) == calls

    # Another selection changes nothing until it is applied.
    qtbot.mouseClick(panel.rows["preset:aws"].check, Qt.MouseButton.LeftButton)
    assert panel.stale.isVisible() and breakdown(cloud)["AWS"] == ("3", "50%")
    apply(qtbot, cloud)
    assert "AWS" not in breakdown(cloud) and breakdown(cloud)["Not used"] == ("2", "33.3%")
    assert counts(cloud)["Matched"] == "3" and not panel.stale.isVisible()
    panel.choose()
    assert not panel.apply_button.isEnabled() and panel.stale.isVisible()


def test_the_selection_is_kept_for_each_profile(window, cloud, context, profile):
    cloud.panel.choose("preset:aws", "preset:azure")
    other = context.profiles.create("Other")
    window.open_profile(other.id)
    assert cloud.panel.selection() == []
    cloud.panel.choose("preset:radware")
    window.open_profile(profile.id)
    assert [c.id for c in cloud.panel.selection()] == ["preset:aws", "preset:azure"]
    stored = SettingsService(context.storage.layout.root / "settings.json").values
    assert stored.cloud_providers == {
        profile.id: ["preset:aws", "preset:azure"], other.id: ["preset:radware"],
    }  # fmt: skip


def test_an_earlier_single_choice_stays_selected(cloud, context, profile):
    settings = context.settings.values
    settings.references[f"radware_cwaf/{profile.id}"] = "preset:cloudflare"
    cloud.panel.load(profile.id)
    assert [c.id for c in cloud.panel.selection()] == ["preset:cloudflare"]
    settings.cloud_providers[profile.id] = []  # the user removed it on purpose
    cloud.panel.load(profile.id)
    assert cloud.panel.selection() == []


def test_each_provider_is_edited_on_its_own(qtbot, cloud, context, profile):
    panel, service = cloud.panel, context.analyses
    panel.choose("preset:aws", "preset:radware")
    before = [c.values for c in service.presets("radware_cwaf")]

    def change(dialog):
        assert dialog.name.text() == "AWS (custom)"
        assert dialog.editors["source"].text() and dialog.editors["updated"].text()
        dialog.editors["cnames"].setPlainText("d1.cloudfront.net")
        dialog.save_button.click()

    answer_dialog(change)
    panel.edit(panel.rows["preset:aws"].config)
    (own,) = service.configurations("radware_cwaf", profile.id)
    assert {c.id for c in panel.selection()} == {"preset:radware", own.id}
    assert own.values["provider"] == "aws" and own.values["cnames"] == "d1.cloudfront.net"
    assert [c.values for c in service.presets("radware_cwaf")] == before

    def rename(dialog):
        dialog.name.setText("Our AWS")
        dialog.save_button.click()

    answer_dialog(rename)
    panel.edit(own)
    assert panel.rows[own.id].name.text() == "Our AWS" and len(panel.selection()) == 2
    apply(qtbot, cloud)
    assert breakdown(cloud)["AWS"][0] == "2"  # h1 leads to another name of CloudFront
    answer_dialog(press("Delete"))
    panel.delete(panel.rows[own.id].config)
    assert [c.id for c in panel.selection()] == ["preset:radware"] and panel.stale.isVisible()


def test_menus_fit_the_kind_of_provider(cloud, context, profile):
    own = context.analyses.create_configuration(
        "custom_cidr", profile.id, "Partner", {"cnames": "edge.example.net"}
    )
    cloud.panel.sync()

    def texts(key):
        menu = cloud.panel.rows[key].settings.menu()
        menu.aboutToShow.emit()
        return [a.text() for a in menu.actions() if a.text()]

    assert texts("preset:aws") == ["Edit Settings…"]
    assert texts(own.id) == ["Edit Settings…", "Duplicate…", "Available in all profiles", "Delete…"]
    cloud.panel._set_shared(cloud.panel.rows[own.id].config, True)
    assert cloud.panel.rows[own.id].name.text() == "Partner (all profiles)"


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_spacing_of_the_fields(qtbot, window, cloud, mode):
    theme().apply(mode)
    window.resize(1366, 1000)
    qtbot.wait(50)
    panel = cloud.panel

    def edges(widget):
        top = widget.mapTo(panel, QPoint(0, 0)).y()
        return top, top + widget.height()

    names, addresses = panel.editors.values()
    headings = [
        w for w in panel._fields.findChildren(QLabel)
        if w.text() in ("Expected CNAME Patterns", "Reference IP Addresses / CIDR")
    ]  # fmt: skip
    assert edges(headings[0])[0] - edges(panel._list)[1] == 16
    assert edges(names)[0] - edges(headings[0])[1] == 6
    assert edges(headings[1])[0] - edges(names)[1] == 16
    assert edges(addresses)[0] - edges(headings[1])[1] == 6
    assert names.height() == addresses.height() == 100
    assert edges(panel.apply_button)[0] - edges(panel._area)[1] >= 16
    assert panel.height() - edges(panel.apply_button)[1] <= 16
    names.setPlainText("\n".join(f"edge{i}.example.net" for i in range(40)))
    panel.flush()
    assert names.height() == 100 and names.verticalScrollBar().maximum() > 0


def click_row(qtbot, panel, key):
    qtbot.mouseClick(panel.rows[key], Qt.MouseButton.LeftButton, pos=QPoint(120, 20))


def fields(panel):
    return {key: editor.toPlainText() for key, editor in panel.editors.items()}


def highlighted(panel):
    return [key for key, row in panel.rows.items() if row.property("on")]


def preset_rules(context, key):
    (found,) = [c for c in context.analyses.presets("radware_cwaf") if c.id == key]
    return {k: found.values.get(k, "") for k in ("cnames", "addresses")}


def test_a_click_on_a_provider_shows_its_rules(qtbot, cloud, context):
    panel = cloud.panel
    assert list(panel.editors) == ["cnames", "addresses"]
    assert all(e.isVisible() for e in panel.editors.values())
    for key in (*FOUR, FOUR[0]):
        click_row(qtbot, panel, key)
        assert fields(panel) == preset_rules(context, key) and highlighted(panel) == [key]
    assert "*.radwarecloud.net" in fields(panel)["cnames"]
    assert panel.selection() == [] and panel.drafts == {}
    # A check box changes the selection only.
    qtbot.mouseClick(panel.rows["preset:aws"].check, Qt.MouseButton.LeftButton)
    assert highlighted(panel) == ["preset:radware"]
    assert [c.id for c in panel.selection()] == ["preset:aws"]
    row = panel.rows["preset:azure"]
    qtbot.keyClick(row, Qt.Key.Key_Return)
    assert highlighted(panel) == ["preset:azure"] and not row.check.isChecked()


def test_the_first_selected_provider_is_shown(cloud, context, profile):
    cloud.panel.choose("preset:aws", "preset:azure")
    cloud.panel.load(profile.id)
    assert highlighted(cloud.panel) == ["preset:aws"]
    assert fields(cloud.panel) == preset_rules(context, "preset:aws")


def test_edits_are_kept_and_saved_with_the_analysis(qtbot, cloud, context, profile, runner):
    panel, service, calls = cloud.panel, context.analyses, len(runner.calls)
    own = service.create_configuration(
        "radware_cwaf", profile.id, "Partner",
        {"cnames": "old.example.net", "provider": "", "source": "Contract",
         "updated": "2026-01-15"},
    )  # fmt: skip
    panel.sync()
    panel.choose("preset:aws", own.id)
    apply(qtbot, cloud)
    first, before = cloud.analysis, breakdown(cloud)

    click_row(qtbot, panel, own.id)
    panel.editors["cnames"].setPlainText("edge.example.net")
    click_row(qtbot, panel, "preset:aws")
    panel.editors["cnames"].setPlainText("d1.cloudfront.net")
    assert panel.saving.isVisible() is False  # checked after a short pause
    click_row(qtbot, panel, own.id)
    assert fields(panel)["cnames"] == "edge.example.net" and not panel.saving.isVisible()
    assert "Edited" in panel.rows["preset:aws"].caption.text()
    assert panel.stale.isVisible() and len(panel.unsaved_names()) == 2
    assert service.configurations("radware_cwaf", profile.id)[0].values["cnames"] == (
        "old.example.net"
    )
    click_row(qtbot, panel, "preset:aws")
    assert fields(panel)["cnames"] == "d1.cloudfront.net" and panel.saving.isVisible()

    apply(qtbot, cloud)
    stored = {c.name: c for c in service.configurations("radware_cwaf", profile.id)}
    assert stored["Partner"].values == {
        "cnames": "edge.example.net", "addresses": "", "provider": "", "source": "Contract",
        "updated": "2026-01-15",
    }  # fmt: skip
    copy = stored["AWS (custom)"]
    assert copy.values["provider"] == "aws" and copy.values["cnames"] == "d1.cloudfront.net"
    assert "*.cloudfront.net" in preset_rules(context, "preset:aws")["cnames"]
    assert (
        {c.id for c in panel.selection()}
        == {own.id, copy.id}
        == set(context.settings.values.cloud_providers[profile.id])
    )
    qtbot.wait(50)
    row, view = panel.rows[copy.id], panel._list.viewport()
    assert view.rect().contains(row.rect().translated(row.mapTo(view, QPoint(0, 0))))
    assert highlighted(panel) == [copy.id] and panel.drafts == {} and panel.unsaved_names() == []
    assert not panel.stale.isVisible() and breakdown(cloud)["Partner"][0] == "1"
    assert len(runner.calls) == calls
    cloud._reload(first.id)
    assert cloud.analysis.id == first.id and breakdown(cloud) == before


def test_invalid_rules_stop_the_analysis_at_the_field(qtbot, cloud, context):
    panel = cloud.panel
    panel.choose("preset:radware", "preset:cloudflare")
    click_row(qtbot, panel, "preset:cloudflare")
    panel.editors["addresses"].setPlainText("192.0.2.0/24\n2001:db8::/32\n192.0.2.999")
    click_row(qtbot, panel, "preset:radware")
    cloud.apply()
    assert highlighted(panel) == ["preset:cloudflare"] and cloud.analysis is None
    assert panel.messages["addresses"].text().startswith("Line 3:")
    assert context.analyses.configurations("radware_cwaf", panel._profile_id) == []
    # An invalid provider that is not selected does not matter.
    qtbot.mouseClick(panel.rows["preset:cloudflare"].check, Qt.MouseButton.LeftButton)
    apply(qtbot, cloud)
    assert fields(panel)["addresses"].endswith("192.0.2.999")
    panel.choose("preset:radware", "preset:cloudflare")
    for editor in panel.editors.values():
        editor.clear()
    panel.flush()
    cloud.apply()
    assert "at least one rule" in panel.messages["cnames"].text()
    panel.rows["preset:cloudflare"].check.click()
    assert [c.id for c in panel.selection()] == ["preset:radware"]


def test_an_edit_that_is_taken_back_is_no_edit(qtbot, cloud):
    panel = cloud.panel
    editor = panel.editors["cnames"]
    text = editor.toPlainText()
    editor.setPlainText("edge.example.net")
    editor.setPlainText(text)
    assert panel.drafts == {}


def test_closing_asks_about_edits(window, cloud):
    cloud.panel.editors["cnames"].setPlainText("edge.example.net")
    seen = answer_dialog(press("Cancel"))
    assert not window.close() and seen


def test_a_profile_of_the_other_tab_stays_a_cloud_analysis(qtbot, cloud, context, profile):
    own = context.analyses.create_configuration(
        "custom_cidr", profile.id, "Partner", {"cnames": "edge.example.net", "provider": ""}
    )
    cloud.panel.sync()
    cloud.panel.choose(own.id)
    apply(qtbot, cloud)
    assert cloud.analysis.module_id == "radware_cwaf"


def test_a_new_provider_is_selected(cloud):
    cloud.panel.choose("preset:aws")

    def fill(dialog):
        dialog.name.setText("Partner")
        dialog.editors["cnames"].setPlainText("edge.example.net")
        dialog.save_button.click()

    answer_dialog(fill)
    cloud.panel.create()
    assert [c.name for c in cloud.panel.selection()] == ["AWS", "Partner"]
    assert cloud.panel.selection()[1].values["provider"] == ""  # it stands for itself


def test_earlier_manual_rules_are_not_lost(qtbot, cloud, context, profile):
    service = context.analyses
    manual = service.manual("radware_cwaf", profile.id)
    manual.values["cnames"] = "edge.example.net"
    service.save_manual(manual)
    old = service.apply(cloud.session.id, manual)
    cloud.panel.sync()
    assert cloud.panel.manual_button.isVisible()
    cloud.show_analysis(old.id)
    assert provider_cells(cloud) == [""] * 6 and not cloud.breakdown.isVisible()
    assert counts(cloud)["Matched"] == "1" and cloud.panel.selection() == []

    def fill(dialog):
        assert dialog.editors["cnames"].toPlainText() == "edge.example.net"
        dialog.name.setText("Partner")
        dialog.save_button.click()

    answer_dialog(fill)
    cloud.panel.manual_button.click()
    assert not cloud.panel.manual_button.isVisible()
    assert [c.name for c in cloud.panel.selection()] == ["Partner"]
    assert service.manual("radware_cwaf", profile.id).values["cnames"] == "edge.example.net"


def test_filter_search_and_sort(qtbot, cloud):
    cloud.panel.choose(*FOUR)
    apply(qtbot, cloud)
    box = cloud.filters.box
    box(PROVIDER, ("aws", "AWS")).setChecked(True)
    assert visible(cloud) == ["h1", "h2", "h3"]
    box(PROVIDER, NO_MATCH).setChecked(True)
    assert visible(cloud) == ["h1", "h2", "h3", "h4"]
    cloud.filters.clear()
    assert box(PROVIDER, NO_MATCH).text() == "Not used"
    assert not box(PROVIDER, NO_MATCH).icon().isNull()
    box(PROVIDER, NO_PROVIDER).setChecked(True)
    assert visible(cloud) == ["h5"]
    cloud.filters.clear()
    box("status", AnalysisStatus.INSUFFICIENT_DATA).setChecked(True)
    assert visible(cloud) == ["h5"]
    cloud.clear_filters()
    assert "reference" not in [c.key for c in cloud._options.categories]
    cloud.search.setText("not used")
    assert visible(cloud) == ["h4"]
    cloud.search.setText("azure")
    assert visible(cloud) == ["h3"]
    cloud.clear_filters()
    cloud.table.sortByColumn(1, Qt.SortOrder.AscendingOrder)
    assert provider_cells(cloud)[:2] == ["", "AWS"]


def test_history_keeps_and_reopens_the_providers(qtbot, window, cloud, context, profile):
    cloud.panel.choose("preset:radware", "preset:aws")
    apply(qtbot, cloud)
    first, before = cloud.analysis, breakdown(cloud)
    cloud.panel.choose("preset:azure")
    apply(qtbot, cloud)
    window.navigate(HISTORY)
    page = window.history
    page.table.selectRow(0)
    titles = [c.title for c in page.analysis_model.columns]
    rows = [[page.analysis_model.index(r, c).data() for c in range(len(titles))] for r in range(2)]
    assert [row[titles.index("Module")] for row in rows] == ["Cloud WAF"] * 2
    assert [row[titles.index("Not used")] for row in rows] == ["4", "1"]
    page.analysis_table.selectRow(1)
    page.open_analysis_button.click()
    assert cloud.analysis.id == first.id and breakdown(cloud) == before
    assert {c.id for c in cloud.panel.selection()} == {"preset:radware", "preset:aws"}
    assert not cloud.panel.stale.isVisible()
    # Looking at an old analysis is no new choice.
    assert context.settings.values.cloud_providers[profile.id] == ["preset:azure"]
    seen = answer_dialog(press("Close"))
    cloud.show_rules()
    assert seen


def test_an_analysis_of_one_provider_from_before(cloud, context):
    service = context.analyses
    old = service.apply(cloud.session.id, service.presets("radware_cwaf")[0])
    with context.storage.db.transaction() as tx:  # as stored before providers had a name
        tx.execute(
            "UPDATE analysis_sessions SET config_name = 'Radware reference', config_id = 'gone', "
            """values_json = '{"cnames": "*.radwarecloud.net"}' WHERE id = ?""",
            (old.id,),
        )
    cloud.show_analysis(old.id)
    assert shown(cloud)["h0.example.com"] == ["Radware"]
    assert breakdown(cloud) == {"Radware": ("3", "50%"), "Not used": ("2", "33.3%")}
    report = analysis_report(cloud.session, AnalysisData(cloud.analysis, cloud.model.rows))
    assert "Radware: 3 (50%)" in str(report.facts)


def test_exports_name_providers_and_evidence(qtbot, cloud, context, runner):
    calls = len(runner.calls)
    cloud.panel.choose(*FOUR)
    apply(qtbot, cloud)
    for fmt in ExportFormat:
        cloud.export(fmt, filtered=False)
    folder = context.storage.layout.exports / "Example"
    qtbot.waitUntil(
        lambda: folder.is_dir() and len(list(folder.glob("*Cloud_WAF*"))) == 3, timeout=8000
    )
    qtbot.wait(200)
    (path,) = folder.glob("*.csv")
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    assert [r["Matched Provider"].split("\n") for r in rows[2:]] == [
        ["Radware", "AWS"], ["Radware", "Cloudflare", "AWS", "Microsoft Azure"],
        ["Not used"], [""],
    ]  # fmt: skip
    assert "d1.cloudfront.net -> *.cloudfront.net (CloudFront) [AWS]" in rows[2]["Match Details"]
    assert "Microsoft Azure" in rows[0]["Reference Configuration"]
    (path,) = folder.glob("*.xlsx")
    book = load_workbook(path)
    table = list(book["Provider Breakdown"].iter_rows(values_only=True))
    assert table[1] == ("Radware", 3, "50%") and table[-1] == ("Not used", 1, "16.7%")
    names = {r[1] for r in book["Reference Rules"].iter_rows(values_only=True)}
    assert {"Radware Cloud WAF", "Cloudflare", "AWS", "Microsoft Azure"} <= names
    (path,) = folder.glob("*.txt")
    assert "Not used: 1 (16.7%)" in path.read_text("utf-8")
    assert len(runner.calls) == calls


def test_failed_lookups_are_never_not_used(qtbot, cloud):
    cloud.panel.choose("preset:azure")
    apply(qtbot, cloud)
    for row, text in zip(cloud.filter.visible_rows(), provider_cells(cloud), strict=True):
        assert row.lookup.dns_status is DnsStatus.RESOLVED or text == ""


@pytest.mark.parametrize("mode", ["light", "dark"])
@pytest.mark.parametrize("size", [(1000, 640), (1366, 768), (1920, 1040)])
def test_layout_fits(qtbot, window, cloud, context, profile, size, mode):
    theme().apply(mode)
    for number in range(6):
        context.analyses.create_configuration(
            "radware_cwaf", profile.id, f"Partner network with a long name {number}",
            {"cnames": f"edge{number}.example.net", "provider": ""},
        )  # fmt: skip
    cloud.panel.sync()
    cloud.panel.choose(*cloud.panel.rows)
    apply(qtbot, cloud)
    window.resize(*size)
    qtbot.wait(50)
    assert (window.width(), window.height()) == size
    chips = cloud.breakdown.findChildren(ProviderChip)
    assert len(chips) == 11 and all(c.width() >= 150 for c in chips)
    panel = cloud.panel
    for widget in (panel.apply_button, panel.count):
        area = widget.rect().translated(widget.mapTo(panel, QPoint(0, 0)))
        assert widget.isVisible() and panel.rect().contains(area)
    # Both fields are visible at once, in a lower window after a click on a provider.
    click_row(qtbot, panel, "preset:cloudflare")
    room = panel._area.viewport()
    first, second = (
        e.rect().translated(e.mapTo(room, QPoint(0, 0))) for e in panel.editors.values()
    )
    assert room.rect().contains(first) and 46 <= first.height() == second.height() <= 100
    if size[1] > 700:
        assert room.rect().contains(second)
    if size[1] > 1000:
        assert first.height() == 100
    row = panel.rows["preset:azure"]
    assert row.settings.geometry().right() < row.width() and row.name.width() >= 90
    assert cloud.table.viewport().height() >= 60
