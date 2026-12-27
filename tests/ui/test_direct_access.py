"""The Direct Access pages, with synthetic data and answers from fakes."""

import shutil
import threading
import time
from pathlib import Path

import openpyxl
import pytest
from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtWidgets import QApplication, QFileDialog, QLabel

from dns_inspector.core import direct_filter as f
from dns_inspector.core.log_sections import read_log
from dns_inspector.models.direct_access import (
    Application,
    Assessment,
    Combined,
    InspectionKind,
    Remediation,
    Stage,
)
from dns_inspector.models.inspection import SessionStatus
from dns_inspector.models.resolver import PUBLIC_RESOLVERS, DnsConfig, ResolverChoice
from dns_inspector.services.direct_export import DirectFormat, Scope
from dns_inspector.services.direct_inspector import DirectPlanner
from dns_inspector.ui.components.basic import Button
from dns_inspector.ui.components.provider_breakdown import ProviderChip
from dns_inspector.ui.direct import assess_dialog
from dns_inspector.ui.direct.details import ASSESSMENT, NORMAL
from dns_inspector.ui.direct.details import DIRECT as DIRECT_TOOL
from dns_inspector.ui.direct.page import (
    CONFIGURATION,
    HISTORY,
    LOGS,
    OVERVIEW,
    REPORTS,
    RESULTS,
    RETEST,
)
from dns_inspector.ui.direct.run_dialog import RunDialog
from dns_inspector.ui.main_window import DIRECT, HOSTS, PROFILES, MainWindow
from dns_inspector.ui.themes.theme import theme
from tests.direct_sample import (
    CUSTOM,
    SECRETS,
    fake_curl,
    sample_context,
    sample_inspection,
    sample_profile,
)
from tests.ui import test_app
from tests.ui.test_app import press, texts_in

A = Assessment
EDGE = "edge.radwarecloud.net"
FLAG = QItemSelectionModel.SelectionFlag


def answer_dialog(action):
    """A failed check closes the dialog, or the test would wait for an answer for ever."""

    def act(dialog):
        try:
            action(dialog)
        except BaseException:
            dialog.reject()
            raise

    return test_app.answer_dialog(act)


@pytest.fixture
def curl():
    return fake_curl()


@pytest.fixture(scope="session")
def finished(qapp, tmp_path_factory):
    """A store with an inspection and a retest, made once; every test gets a copy."""
    folder = tmp_path_factory.mktemp("direct")
    context = sample_context(folder)
    profile = sample_profile(context)
    full, retest = sample_inspection(context, profile)
    context.close()
    return folder, profile.id, full, retest


@pytest.fixture
def context(qapp, tmp_path, curl, monkeypatch, request):
    qapp.setStyle("Fusion")
    if theme().is_dark:
        theme().apply("light")
    monkeypatch.setattr(assess_dialog.AssessDialog, "last_reviewer", "")
    if "inspected" in request.fixturenames:
        folder = request.getfixturevalue("finished")[0]
        shutil.copytree(folder, tmp_path, dirs_exist_ok=True)
    context = sample_context(tmp_path, curl)
    yield context
    curl.gate = None
    context.close()


@pytest.fixture
def profile(context, request):
    if "inspected" in request.fixturenames:
        return context.direct.get(request.getfixturevalue("finished")[1])
    return sample_profile(context)


@pytest.fixture
def space(qtbot, window, profile):
    window.navigate(DIRECT)
    window.direct.open(profile.id)
    return window.direct.workspace


@pytest.fixture
def inspected(qtbot, window, context, profile, finished):
    """A profile with an inspection and a reviewed retest, opened."""
    window.navigate(DIRECT)
    window.direct.open(profile.id)
    space = window.direct.workspace
    qtbot.waitUntil(lambda: space.loaded is not None and not space._reading)
    space.full, space.retested = finished[2:]
    return space


def start(qtbot, *, leave_out=False):
    """Answer the preflight dialog like a user who read it."""

    def act(dialog):
        assert isinstance(dialog, RunDialog)
        qtbot.waitUntil(lambda: dialog.plan is not None)
        assert not dialog.start.isEnabled()  # not before the authorization is confirmed
        if leave_out:
            dialog.authorized.setChecked(True)
            assert not dialog.start.isEnabled()  # nor before invalid entries are left out
            dialog.exclude.setChecked(True)
        dialog.authorized.setChecked(True)
        dialog.start.click()

    return answer_dialog(act)


def inventory(space):
    return space.configuration.inventory


def row_of(space, name):
    return next(r for r in space.results.model.rows if r.target.name == name)


# -- navigation and profiles -------------------------------------------------------------------


def test_navigation(window, context):
    names = [b.text().strip() for b in window.nav]
    assert names == ["Profiles", "Inspection History", "Direct Access", "Hosts File", "Settings"]
    window.nav[DIRECT].click()
    assert window.pages.currentWidget() is window.direct
    assert window.direct._workspace is None  # built with the first profile, not at the start
    assert window.direct.flush()
    assert window.direct.list.view == 1  # needs neither a DNS profile nor an inspection
    window.nav[HOSTS].click()
    assert window.pages.currentWidget() is window.hosts


def test_profiles_are_created_renamed_duplicated_and_deleted(qtbot, window, context):
    window.navigate(DIRECT)
    listing = window.direct.list

    def fill(dialog):
        dialog.input.setText("Rollout")
        press("Create Profile")(dialog)

    answer_dialog(fill)
    window._new_profile()
    assert window.direct.is_open and window.direct.workspace.title.text() == "Rollout"
    window.direct.show_list()
    first = listing.rows[0]
    assert "Rollout, 0 applications, last inspection Never" in first.accessibleName()
    listing.duplicate(context.direct.overview()[0].profile)
    assert {o.profile.name for o in context.direct.overview()} == {"Rollout", "Rollout copy"}
    copy = next(o.profile for o in context.direct.overview() if "copy" in o.profile.name)

    def rename(dialog):
        dialog.input.setText("Second")
        press("Rename")(dialog)

    answer_dialog(rename)
    listing.rename(copy)
    assert len(listing.rows) == 2
    answer_dialog(press("Cancel"))
    listing.delete(copy)
    assert len(listing.rows) == 2
    answer_dialog(press("Delete Profile"))
    listing.delete(copy)
    assert [o.profile.name for o in context.direct.overview()] == ["Rollout"]
    listing.search.setText("nothing")
    assert listing.view == 2


def test_deleting_a_profile_names_what_is_lost(inspected, window, context, profile):
    seen = answer_dialog(press("Cancel"))
    window.direct.list.delete(profile)
    assert any("2 saved inspections" in text for text in seen)
    assert len(context.direct.inspections()) == 2


def test_dns_profiles_stay_apart(window, context, profile):
    window.navigate(PROFILES)
    names = [o.profile.name for o in context.profiles.overview()]
    assert names == [CUSTOM] and profile.name not in names  # only the one with the reference


# -- inventory ---------------------------------------------------------------------------------


def test_editing_is_stored_with_the_profile(space, context, profile):
    table = inventory(space)
    assert table.summary.text().startswith("12 applications, 16 origins")
    index = table.model.index(0, 4)
    table.model.setData(index, "192.0.2.10, not/an/ip")
    assert table.model.rows[0].state[0] == "Invalid"
    assert "1 with errors" in table.summary.text()
    assert space.flush()
    assert context.direct.get(profile.id).applications[0].origins == "192.0.2.10, not/an/ip"
    table.undo()
    space.flush()
    assert context.direct.get(profile.id).applications[0].origins.count(",") == 2
    table.redo()
    assert "not/an/ip" in table.applications[0].origins


def test_rows_are_added_changed_together_and_deleted(space):
    table = inventory(space)
    table.add_row()
    assert len(table.applications) == 13 and table.table.currentIndex().row() == 12
    model = table.table.selectionModel()
    model.clearSelection()
    for row in (0, 1):
        model.select(table.filter.index(row, 2), FLAG.Select)

    def fill(dialog):
        dialog.field.setCurrentIndex(dialog.field.findData("environment"))
        dialog.value.setText("Staging")
        press("Set Value")(dialog)

    answer_dialog(fill)
    table.set_value()
    assert [a.environment for a in table.applications[:3]] == ["Staging", "Staging", "Production"]
    table.delete_rows()
    assert table.applications[0].name == "Partner API" and len(table.applications) == 11


def test_pasting_cells_and_whole_tables(space, clipboard):
    table = inventory(space)
    table.table.go_to(0, 2)
    clipboard.setText("New Portal\tnew.example.com\t192.0.2.77\n")
    table.paste()
    first = table.applications[0]
    assert (first.name, first.domain, first.origins) == (
        "New Portal", "new.example.com", "192.0.2.77",
    )  # fmt: skip
    clipboard.setText(
        "Application Name\tHostname\tOrigin IPs\tOwner\n"
        "Extra\textra.example.com\t192.0.2.78\tIT\nExtra\textra.example.com\t192.0.2.79\tIT\n"
    )
    table.paste()
    assert len(table.applications) == 13
    assert table.applications[-1].origins == "192.0.2.78, 192.0.2.79"
    wide = "\t".join("abcdefghijklmnop")
    clipboard.setText(wide)
    seen = answer_dialog(press("Close"))
    table.paste()
    assert any("16 columns" in text for text in seen)


def test_duplicates_are_found_and_combined(space):
    table = inventory(space)
    table._store([Application("A", "a.example.com", "192.0.2.1"),
                  Application("A", "a.example.com", "192.0.2.2")])  # fmt: skip
    assert table.combine_button.isVisibleTo(table)
    table.combine()
    assert [a.origins for a in table.applications] == ["192.0.2.1, 192.0.2.2"]
    assert not table.combine_button.isVisibleTo(table)


def test_filters_show_what_must_be_corrected(space):
    table = inventory(space)
    table._store([*table.applications, Application("Broken", "no domain")])
    table.show_errors()
    assert [r.app.name for r in table.filter.visible_rows()] == ["Broken"]
    table.show_box.setCurrentIndex(table.show_box.findData("missing"))
    assert [r.app.name for r in table.filter.visible_rows()] == ["Reports"]
    table.show_box.setCurrentIndex(0)
    table.search.setText("198.51.100.70")
    assert [r.app.name for r in table.filter.visible_rows()] == ["Billing"]


@pytest.mark.parametrize("kind", ["csv", "xlsx"])
def test_import_with_changed_columns(qtbot, space, tmp_path, kind):
    rows = [["App", "Site", "Origin IPs", "Comment"],
            ["Wiki", "wiki.example.com", "192.0.2.61", "x"],
            ["Customer Portal", "portal.example.com", "192.0.2.62", "known"]]  # fmt: skip
    path = tmp_path / f"list.{kind}"
    if kind == "csv":
        path.write_text("\n".join(",".join(r) for r in rows), "utf-8")
    else:
        book = openpyxl.Workbook()
        for row in rows:
            book.active.append(row)
        book.save(path)

    def act(dialog):
        qtbot.waitUntil(lambda: dialog._table is not None)
        boxes = dialog.boxes
        for box, key in zip(boxes, ("name", "domain", "origins", ""), strict=True):
            box.setCurrentIndex(box.findData(key))
        assert "1 application with 1 valid origin" in dialog.status.text()
        assert "Already in the inventory: 1, skipped" in dialog.status.text()
        boxes[3].setCurrentIndex(boxes[3].findData("domain"))
        assert not dialog.import_button.isEnabled()  # two columns for one field
        boxes[3].setCurrentIndex(boxes[3].findData("notes"))
        dialog.import_button.click()

    answer_dialog(act)
    inventory(space).import_file(path)
    added = inventory(space).applications
    assert len(added) == 13 and added[-1].notes == "x"


def test_the_template_can_be_imported(qtbot, space, tmp_path, monkeypatch):
    path = tmp_path / "template.xlsx"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(path), ""))
    inventory(space).save_template()
    inventory(space)._store([])

    def act(dialog):
        qtbot.waitUntil(lambda: dialog._table is not None)
        dialog.import_button.click()

    answer_dialog(act)
    inventory(space).import_file(path)
    assert inventory(space).applications
    assert all(not c.errors for c in inventory(space).checks)


def test_settings_are_stored(space, context, profile):
    page = space.configuration
    page.show_part(1)
    page.spins["timeout_s"].setValue(30)
    page.network.setText("Branch office")
    page.texts["name"].setText("Renamed")
    page.resolver.setCurrentIndex(1)
    assert page.public_note.isVisibleTo(page)
    space.flush()
    stored = context.direct.get(profile.id)
    assert (stored.name, stored.settings.timeout_s) == ("Renamed", 30)
    assert stored.settings.network == "Branch office"
    assert stored.settings.target.is_public
    page.texts["name"].setText("")
    page.texts["description"].setText("kept")
    space.flush()
    stored = context.direct.get(profile.id)
    assert (stored.name, stored.description) == ("Renamed", "kept")
    assert page.name_error.text()


# -- running -----------------------------------------------------------------------------------


def test_running_shows_the_plan_and_the_results(qtbot, window, space, context, curl):
    table = inventory(space)
    table._store([*table.applications, Application("Broken", "no domain", "192.0.2.1")])
    start(qtbot, leave_out=True)
    with qtbot.waitSignal(context.direct_runs.finished, timeout=20_000):
        space.run()
    qtbot.waitUntil(lambda: space.loaded and bool(space.loaded.inspection.ended_at))
    assert space.current_tab == OVERVIEW
    cards = {n: v.text() for n, v in space.overview.routes.values.items()}
    assert cards == {
        "Total Applications": "12", "Routed": "7", "Other Provider": "2", "Not Routed": "1",
        "Unverified": "1", "DNS Failed": "1", "Not Tested": "0",
    }  # fmt: skip
    assert "12 applications with 16 origins, 4 answered" in space.overview.scope.text()
    assert "1 invalid inventory entry was left out" in space.overview.notice.text.text()
    assert not space.progress_row.isVisibleTo(space)
    assert all("/" in url for url in curl.urls)


def test_nothing_is_sent_without_authorization(qtbot, space, context, curl):
    def act(dialog):
        qtbot.waitUntil(lambda: dialog.plan is not None)
        dialog.start.click()  # disabled
        press("Cancel")(dialog)

    answer_dialog(act)
    space.run()
    assert not context.direct_runs.is_running and not curl.calls
    assert context.direct.inspections() == []


def test_only_the_selected_rows(qtbot, space, context):
    table = inventory(space)
    table.table.go_to(3, 2)
    assert space.run_selected_button.isEnabled()
    start(qtbot)
    with qtbot.waitSignal(context.direct_runs.finished, timeout=20_000):
        space.run_selected()
    assert [t.name for t in context.direct.inspections()[0].targets] == ["Careers"]


def test_a_public_dns_server_needs_a_second_yes(qtbot, space, context, profile):
    option = ResolverChoice(PUBLIC_RESOLVERS[0])
    space.profile.settings.dns = DnsConfig(choices=(option,))
    space.configuration.load(space.profile)
    asked = []

    def refuse(dialog):
        qtbot.waitUntil(lambda: dialog.plan is not None)
        dialog.authorized.setChecked(True)
        asked.extend(answer_dialog(press("Cancel")) or [])
        dialog.start.click()

    answer_dialog(refuse)
    space.run()
    qtbot.wait(50)
    assert not context.direct_runs.is_running and context.direct.inspections() == []


def test_cancelling_keeps_what_was_done(qtbot, window, space, context, curl):
    curl.gate = threading.Event()
    start(qtbot)
    space.run()
    qtbot.waitUntil(lambda: bool(context.direct_runs.active))
    assert space.cancel_button.isVisibleTo(space) and not space.run_button.isVisibleTo(space)
    assert window.running_direct.isVisibleTo(window)
    qtbot.waitUntil(lambda: "steps" in space.progress_text.text())
    with qtbot.waitSignal(context.direct_runs.finished, timeout=20_000):
        space.cancel_button.click()
    qtbot.waitUntil(lambda: space.loaded and bool(space.loaded.inspection.ended_at))
    assert space.loaded.inspection.status is SessionStatus.CANCELLED
    assert "did not finish" in space.overview.notice.text.text()
    assert not window.running_direct.isVisibleTo(window)
    assert len(space.loaded.rows) == 12


def test_closing_asks_during_an_inspection(qtbot, window, space, context, curl):
    curl.gate = threading.Event()
    start(qtbot)
    space.run()
    seen = answer_dialog(press("Cancel"))
    assert not window.close()
    assert "An inspection is still running" in seen
    context.direct_runs.cancel()
    qtbot.waitUntil(lambda: not context.direct_runs.is_running, timeout=20_000)


def test_the_plan_is_made_in_the_background(qtbot, space, monkeypatch):
    from PySide6.QtCore import QThread

    threads = []
    plan = DirectPlanner.plan
    monkeypatch.setattr(
        DirectPlanner, "plan",
        lambda *a: (threads.append(QThread.currentThread()), plan(*a))[1],
    )  # fmt: skip
    answer_dialog(lambda d: (qtbot.waitUntil(lambda: d.plan is not None), d.reject()))
    space.run()
    assert threads and threads[0] is not QApplication.instance().thread()


# -- results -----------------------------------------------------------------------------------


def test_results_show_origins_below_their_application(inspected):
    results = inspected.results
    model = results.filter
    assert model.rowCount() == 12
    head = [model.headerData(c, Qt.Orientation.Horizontal) or "" for c in range(11)]
    assert head[1:] == [
        "Application Name", "Domain", "Combined Result", "Detected Provider", "Route Status",
        "Origin IP",
        "Normal Response", "Direct Response", "Assessment", "Remarks",
    ]  # fmt: skip
    portal = model.index(0, 0)
    assert model.rowCount(portal) == 3
    assert [model.index(0, c).data() for c in range(1, 11)] == [
        "Customer Portal", "portal.example.com", Combined.EXPOSED.label, "Radware", "Routed",
        "3 origins", "200 OK",
        "1 of 3 origins answered", A.CONFIRMED.label,
        "The first origin serves the same page as the public address.",
    ]  # fmt: skip
    assert model.index(1, 8, portal).data() == "Connection Timeout"
    assert model.rowCount(model.index(3, 0)) == 0  # one origin stands on the row itself
    assert model.index(1, 8).data() == "403 Forbidden"
    results.tree.sortByColumn(1, Qt.SortOrder.DescendingOrder)
    top = next(i for i in range(12) if model.index(i, 1).data() == "Customer Portal")
    parent = model.index(top, 0)
    assert [model.index(i, 1, parent).data() for i in range(3)] == [
        "Origin 1", "Origin 2", "Origin 3",
    ]  # fmt: skip


def shown(results):
    return [results.filter.index(i, 1).data() for i in range(results.filter.rowCount())]


def test_filters(inspected):
    results = inspected.results
    inspected.show_tab(RESULTS)
    assert not results.clear_button.isVisibleTo(results)
    results.show_filter(f.FINAL, A.CONFIRMED.value)
    assert shown(results) == ["Customer Portal"]
    results.show_filter(f.FINAL, f.ACTION)
    assert len(shown(results)) == 9
    results.show_filter(f.FINAL, f.REVIEWED)
    assert len(shown(results)) == 2
    results.filters.choose({f.ROUTE: {"other_provider"}, f.NORMAL: {"4xx"}})
    assert shown(results) == ["Media Library"]
    assert "Other Provider" in results.filter_text.toolTip() + results.filter_text.text()
    assert results.clear_button.isVisibleTo(results)
    results.clear_button.click()
    assert len(shown(results)) == 12 and not results.query.is_active
    results.search.setText("welcome to nginx")  # the title of a page
    results.apply_filter()
    assert "1 of 12 applications" in results.count.text()


def test_routed_but_directly_accessible_in_two_clicks(inspected, context):
    overview, results = inspected.overview, inspected.results
    inspected.show_tab(OVERVIEW)
    assert overview.exposed_title.text() == "Routed — Direct Access Exposed: 1"
    (chip,) = overview.exposed.chips
    assert (chip.count.name, chip.count.domains) == ("Radware", 1)
    chip.clicked.emit()
    assert inspected.current_tab == RESULTS and shown(results) == ["Customer Portal"]
    assert results.query.chosen == {
        f.COMBINED: frozenset({"routed_exposed"}), f.EXPECTED: frozenset({"radware"}),
    }  # fmt: skip
    overview.export_button.click()
    assert inspected.current_tab == REPORTS
    assert inspected.reports.scope_box.currentIndex() == list(Scope).index(Scope.FILTERED)
    assert shown(results) == ["Customer Portal"]


def test_every_combined_result_opens_what_it_counts(inspected):
    overview, results = inspected.overview, inspected.results
    totals = inspected.loaded.totals
    assert sum(totals.combined.values()) == totals.applications == 12
    for result, count in totals.combined.items():
        overview.combined_chart.chosen.emit(result.value)
        assert len(shown(results)) == count, result
        if count:
            assert results.filter.index(0, 3).data() == result.label


def test_matching_origins_are_marked(inspected):
    results = inspected.results
    inspected.show_tab(RESULTS)
    results.show_filter(f.DIRECT, "timeout")
    portal = results.filter.index(0, 0)
    assert [results.filter.index(i, 1, portal).data() for i in range(3)] == [
        "Origin 1", "Origin 2, matches", "Origin 3",
    ]  # fmt: skip
    results.open_application(0)
    assert results.details.origin.index == 1  # the first one that matches


def test_the_selection_follows_the_filter(inspected):
    results = inspected.results
    inspected.show_tab(RESULTS)
    results.show_filter(f.ROUTE, "other_provider")
    results.select_shown()
    assert results.selected_apps() == {3, 11}
    results.clear_filters()
    assert results.selected_apps() == {3, 11}
    results.unselect_button.click()
    assert results.selected_apps() == frozenset()
    box = results.filter.index(0, 0)
    results.filter.setData(box, Qt.CheckState.Checked.value, Qt.ItemDataRole.CheckStateRole)
    assert results.selected_apps() == {0}


def test_logos_are_those_of_cloud_waf_analysis(inspected, context):
    model = inspected.results.model
    billing = next(r for r in model.rows if r.target.name == "Billing")
    assert context.logos.load(billing.detected[0].logo) is not None
    row = billing.detected[0]
    assert not inspected.results.images.pixmap(row.provider_id, row.logo, 24, "").isNull()


def test_the_overview_opens_what_it_counts(inspected):
    overview, results = inspected.overview, inspected.results
    for name, count in (("Routed", 7), ("Other Provider", 2), ("Total Applications", 12)):
        inspected.show_tab(OVERVIEW)
        card = overview.routes.cards[name]
        assert overview.routes.values[name].text() == str(count)
        card.clicked.emit()
        assert inspected.current_tab == RESULTS and len(shown(results)) == count
    for chart, category in ((overview.normal_chart, f.NORMAL), (overview.direct_chart, f.DIRECT)):
        chart.chosen.emit("2xx")
        assert results.query.chosen == {category: frozenset({"2xx"})}
    chips = {c.count.name: c for c in overview.providers.findChildren(ProviderChip)}
    assert chips["Radware"].count.domains == 6 and chips["Not detected"].count.domains == 3
    overview.providers.chosen.emit(chips["Not detected"].count)
    assert shown(results) == ["Document Service", "Legacy Intranet", "Status Page"]


# -- the evidence of one application -----------------------------------------------------------


@pytest.fixture
def details(qtbot, inspected):
    inspected.show_tab(RESULTS)
    inspected.results.open_application(0)
    panel = inspected.results.details
    qtbot.waitUntil(lambda: panel._logs is not None)
    return panel


def said(panel):
    return "\n".join(texts_in(panel._content))


def test_details_of_every_tool(details, curl):
    calls = len(curl.calls)
    buttons = {b.accessibleName(): b for b in details._content.findChildren(Button)}
    opened = {n.split(":")[0]: b for n, b in buttons.items()}
    assert list(opened) == [
        "DNS Lookup", "Normal Access", "Direct, origin 1", "Direct, origin 2", "Direct, origin 3",
        "Final Assessment", "Combined Result",
    ]  # fmt: skip
    assert "Expected Provider" in said(details) and "Inspection of" in said(details)
    opened["DNS Lookup"].click()
    for text in ("nslookup", "portal.example.com", EDGE, "203.0.113.10", "*.radwarecloud.net",
                 "Radware Cloud WAF", "Routed", "192.0.2.10:443", "203.0.113.10:443"):  # fmt: skip
        assert text in said(details), text
    details.show_tab(NORMAL)
    for text in ("curl", "https://portal.example.com/", "GET", "Host: portal.example.com",
                 "200 OK", "Customer Portal", "text/html", "Total: ", "Verified",
                 "Set-Cookie: session=[redacted]", "Not reported by curl"):  # fmt: skip
        assert text in said(details), text
    details.show_tab(DIRECT_TOOL)
    for text in ("--resolve portal.example.com:443:192.0.2.10", "Configured origin",
                 "The connection went to the configured origin", "SNI"):  # fmt: skip
        assert text in said(details), text
    details.show_tab(ASSESSMENT)
    assert "Assessment history" in said(details) and "203.0.113.10:443" in said(details)
    assert len(curl.calls) == calls  # opening evidence sends nothing


def test_origins_are_never_mixed(details):
    details.show_tab(DIRECT_TOOL)
    details.origin_box.setCurrentIndex(1)
    assert "192.0.2.11" in said(details) and "Connection Timeout" in said(details)
    assert "192.0.2.10" not in said(details)
    details.show_raw(True)
    raw = details.log.viewer.content
    assert "192.0.2.11" in raw and "192.0.2.10" not in raw


def test_an_origin_row_opens_its_own_evidence(inspected, details):
    tree, model = inspected.results.tree, inspected.results.filter
    parent = model.index(0, 0)
    tree.setCurrentIndex(model.index(2, 1, parent))
    assert details.tab == DIRECT_TOOL and details.origin.index == 2
    assert "198.51.100.10" in said(details)


def test_raw_output_copy_and_export(inspected, details, context, clipboard, tmp_path, monkeypatch):
    stored = {(e.stage, e.origin): e.text for e in context.direct.logs(inspected.full.id, 0)}
    details.show_tab(DIRECT_TOOL)
    details.show_raw(True)
    assert details.log.viewer.content == stored[Stage.DIRECT, 0]
    assert details.log.viewer.isReadOnly()
    details.log.find.setText("resolve")
    assert details.log.found.text() == "1 found"
    details.command_button.click()
    assert clipboard.text() == read_log(stored[Stage.DIRECT, 0])[0].get("Command")
    details.output_button.click()
    assert "* Trying 192.0.2.10" in clipboard.text() and "[Command]" not in clipboard.text()
    target = tmp_path / "one.log"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(target), ""))
    details.export_button.click()
    assert target.read_text("utf-8") == stored[Stage.DIRECT, 0]
    details.copy_button.click()
    text = clipboard.text()
    parts = text.split("=== Direct access, ")
    assert len(parts) == 4
    assert "192.0.2.11" in parts[2] and "192.0.2.10:443" not in parts[2]
    assert "Set-Cookie: session=[redacted]" in text
    assert not any(secret in text for secret in SECRETS)


def test_missing_evidence_is_named(qtbot, inspected, details, monkeypatch, context):
    results = inspected.results
    results.open_application(7)  # without an origin
    details.show_tab(DIRECT_TOOL)
    assert "No request was sent" in said(details) and not details.command_button.isEnabled()
    monkeypatch.setattr(context.direct, "logs", lambda *_: [])  # as if a log was lost
    results.open_application(1)
    qtbot.waitUntil(lambda: details._logs == {})
    details.show_tab(NORMAL)
    assert "Not recorded" in said(details) and "200 OK" in said(details)
    details.show_raw(True)
    assert "no log of this step" in details.log.viewer.content
    assert not details.output_button.isEnabled()


def test_details_of_a_retest(qtbot, inspected, context):
    inspected.show_tab(RETEST)
    inspected.retest.table.selectRow(0)
    inspected.retest.open_button.click()
    qtbot.waitUntil(lambda: inspected.loaded.inspection.id == inspected.retested.id)
    inspected.show_tab(RESULTS)
    details = inspected.results.details
    inspected.results.open_application(inspected.loaded.rows[0].target.index)
    qtbot.waitUntil(lambda: bool(details._logs))
    assert "Retest of" in said(details)
    details.show_tab(NORMAL)
    own = context.direct.logs(inspected.retested.id, inspected.loaded.rows[0].target.index)
    command = read_log(next(e.text for e in own if e.stage is Stage.NORMAL))[0].get("Command")
    assert command in said(details)


def test_closing_and_widening_the_details(inspected, details, clipboard):
    results = inspected.results
    results.tree.copy()
    assert "Customer Portal" in clipboard.text()
    details.set_wide(True)
    assert not results.tree.isVisibleTo(results)
    results.close_details()
    assert results.tree.isVisibleTo(results)
    assert details.isHidden() and not results.selected_apps()


def test_a_manual_assessment_is_added(qtbot, inspected, context):
    results = inspected.results
    inspected.show_tab(RESULTS)
    results.open_application(3)

    def fill(dialog):
        dialog.assessment.setCurrentIndex(dialog.assessment.findData(A.REVIEW))
        press("Save Assessment")(dialog)
        assert "remarks" in dialog.error.text()
        dialog.remarks.setPlainText("Ask the owner")
        dialog.reviewer.setText("Alex")
        dialog.remediation.setCurrentIndex(dialog.remediation.findData(Remediation.OPEN))
        press("Save Assessment")(dialog)

    answer_dialog(fill)
    results.assess()
    qtbot.waitUntil(lambda: row_of(inspected, "Careers").final is A.REVIEW)
    row = row_of(inspected, "Careers")
    assert row.automatic is A.UNREACHABLE and row.remediation is Remediation.OPEN
    assert row.origins[0].exchange.result.label == "Connection Timeout"


def test_a_confirmed_origin_cannot_be_hidden(inspected):
    results = inspected.results
    inspected.show_tab(RESULTS)
    results.open_application(0)
    errors = []

    def fill(dialog):
        dialog.assessment.setCurrentIndex(dialog.assessment.findData(A.UNREACHABLE))
        dialog.remarks.setPlainText("no")
        press("Save Assessment")(dialog)
        errors.append(dialog.error.text())
        dialog.reject()

    answer_dialog(fill)
    results.assess()
    assert "cannot hide it" in errors[0]


# -- retest ------------------------------------------------------------------------------------


def test_a_retest_is_stored_apart(qtbot, inspected, context, curl):
    before = inspected.loaded.totals
    tab = inspected.retest
    inspected.show_tab(RETEST)
    box = tab.result_box
    box.setCurrentIndex(box.findData("timeout"))
    shown = [r.original.target.name for r in tab.filter.visible_rows()]
    assert "Careers" in shown and "Online Shop" not in shown
    tab.search.setText("careers")
    tab.all_button.click()
    assert tab.test_button.text() == "Test 1 Selected…"
    curl.replies["192.0.2.40"] = curl.replies["careers.example.com"]
    inventory(inspected)._store([])  # the retest uses the stored copy, not this inventory
    start(qtbot)
    with qtbot.waitSignal(context.direct_runs.finished, timeout=20_000):
        tab.test_button.click()
    qtbot.waitUntil(lambda: len(inspected.loaded.retests) == 2)
    assert inspected.loaded.inspection.id == inspected.full.id
    assert inspected.loaded.totals == before
    newest = context.direct.inspections()[0]
    assert newest.kind is InspectionKind.RETEST and newest.parent_id == inspected.full.id
    pair = next(r for r in tab.model.rows if r.original.target.name == "Careers")
    assert pair.changed
    tab.none_button.click()
    assert not tab.test_button.isEnabled()


def test_origins_before_and_after(qtbot, inspected):
    tab = inspected.retest
    inspected.show_tab(RETEST)
    tab.table.selectRow(0)
    assert tab.origins_title.text() == "Origins of Customer Portal"
    assert tab.origin_model.rowCount() == 3
    tab.open_button.click()
    qtbot.waitUntil(lambda: inspected.loaded.inspection.id == inspected.retested.id)
    assert inspected.latest_button.isVisibleTo(inspected)
    assert "This is a retest" in inspected.overview.notice.text.text()
    inspected.latest_button.click()
    qtbot.waitUntil(lambda: inspected.loaded.inspection.id == inspected.full.id)


# -- logs, history, reports --------------------------------------------------------------------


def test_raw_logs(qtbot, inspected, clipboard, tmp_path, monkeypatch):
    logs = inspected.logs
    inspected.show_tab(LOGS)
    qtbot.waitUntil(lambda: logs.filter.rowCount() > 0)
    total = logs.filter.rowCount()
    assert total == 1 + 40 + 8  # the summary, every step, and the retest
    assert "Direct Access Assessment" in logs.viewer.toPlainText()
    counts = {}
    for index in range(1, logs.category.count()):
        logs.category.setCurrentIndex(index)
        counts[logs.category.currentText()] = logs.filter.rowCount()
    assert counts["Inspection Summary"] == 1 and counts["Retest"] == 8
    assert counts["DNS Verification"] == counts["Normal Access"] == 12
    assert counts["Direct Access"] == 16 and 0 < counts["Errors"] < total
    inspected._open_log(0, 0)
    qtbot.waitUntil(lambda: "192.0.2.10" in logs.title.text())
    text = logs.viewer.toPlainText()
    assert "[Exit code]" in text and "[redacted]" in text and "not-for-reports" not in text
    assert logs.viewer.isReadOnly()
    logs.find.setText("exit code")
    assert logs.found.text() == "1 found"
    logs.copy_button.click()
    assert clipboard.text() == logs._shown.text
    target = tmp_path / "one.log"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(target), ""))
    logs.export_button.click()
    assert target.read_text("utf-8") == logs._shown.text


def test_history(qtbot, inspected, window, context):
    history = inspected.history
    inspected.show_tab(HISTORY)
    assert history.filter.rowCount() == 2
    history.kind_box.setCurrentIndex(history.kind_box.findData("retest"))
    assert history.filter.rowCount() == 1
    history.table.selectRow(0)
    assert any("Retest of the inspection" in t for t in texts_in(history.facts))
    history.kind_box.setCurrentIndex(0)
    history.table.selectAll()
    assert history.compare_button.isEnabled() and not history.open_button.isEnabled()
    seen = answer_dialog(press("Close"))
    history.compare()
    qtbot.waitUntil(lambda: bool(seen))
    assert "1 of 2 applications differ" in seen
    history.status_box.setCurrentIndex(history.status_box.findData("cancelled"))
    assert history.filter.rowCount() == 0
    history.status_box.setCurrentIndex(0)
    history.table.clearSelection()
    row = next(i for i in range(2) if history.filter.row_at(i).id == inspected.full.id)
    history.table.selectRow(row)
    seen = answer_dialog(press("Delete"))
    history.delete()
    assert any("1 retest of the original will be deleted too" in t for t in seen)
    qtbot.waitUntil(lambda: inspected.loaded is None)
    assert context.direct.inspections() == []


def test_history_of_another_profile_opens_it(qtbot, inspected, window, context):
    other = context.direct.create("Other")
    window.direct.open(other.id)
    space = window.direct.workspace
    qtbot.waitUntil(lambda: not space._reading)
    assert space.loaded is None
    space.show_tab(HISTORY)
    space.history.profile_box.setCurrentIndex(1)
    assert space.history.filter.rowCount() == 2
    space.history.table.selectRow(1)
    space.history.open()
    qtbot.waitUntil(lambda: space.loaded is not None)
    assert space.profile.name == "Example Rollout 2026"


def test_reports(qtbot, inspected, context, profile):
    reports = inspected.reports
    inspected.show_tab(REPORTS)
    qtbot.waitUntil(lambda: "Example Corporation" in reports.preview.toPlainText())
    reports.texts["customer"].setText("New Customer")
    reports.texts["title"].setText("Origin Check")
    reports.zone.setCurrentIndex(reports.zone.findData(0))
    qtbot.waitUntil(lambda: "New Customer" in reports.preview.toPlainText())
    inspected.show_tab(CONFIGURATION)
    assert inspected.configuration.texts["customer"].text() == "New Customer"
    stored = context.direct.get(profile.id).report
    assert (stored.title, stored.utc_offset) == ("Origin Check", 0)
    assert context.direct.inspection(inspected.full.id).report.customer == "Example Corporation"
    inspected.show_tab(REPORTS)
    for fmt in (DirectFormat.XLSX, DirectFormat.ZIP):
        reports.format_box.setCurrentIndex(reports.format_box.findData(fmt))
        reports.export()
        assert not reports.export_button.isEnabled()
        qtbot.waitUntil(lambda: not reports._exporting, timeout=20_000)
    files = [e.file for e in context.direct.exports(inspected.full.id)]
    assert [Path(f).suffix for f in files] == [".zip", ".xlsx"]  # newest first
    found = {p.name for p in context.storage.layout.exports.rglob("*.*") if p.is_file()}
    assert set(files) <= found


def test_selected_results_are_exported(qtbot, inspected, context):
    inspected.show_tab(RESULTS)
    inspected.results.open_application(1)
    inspected.results.export_button.click()
    assert inspected.current_tab == REPORTS
    request = inspected.reports.request()
    assert request.scope is Scope.SELECTED and request.selected == {1}
    inspected.show_tab(RESULTS)
    inspected.results.close_details()
    inspected.results.show_filter(f.ROUTE, "other_provider")
    inspected.results.export_button.click()
    request = inspected.reports.request()
    assert request.scope is Scope.FILTERED and request.query == inspected.results.query
    inspected.results.clear_filters()
    inspected.results.export_button.click()
    assert inspected.reports.request().scope is Scope.ALL


def test_the_expected_provider_is_configured(qtbot, space, context, profile):
    page = space.configuration
    page.show_part(1)
    qtbot.waitUntil(lambda: page.provider.findText(CUSTOM) >= 0)
    assert page.provider.findText("Cloudflare") >= 0
    page.provider.setCurrentText("Cloudflare")
    space.flush()
    assert context.direct.get(profile.id).settings.expected_provider == "Cloudflare"


# -- design and robustness ---------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_everything_fits_the_smallest_window(qtbot, inspected, window, mode):
    theme().apply(mode)
    window.resize(window.minimumSize())
    for tab in range(7):
        inspected.show_tab(tab)
        if tab == RESULTS:
            inspected.results.open_application(0)
            for tool in range(5):  # the tool with the most space needed stays open
                inspected.results.details.show_tab(tool)
                QApplication.processEvents()
                assert window.minimumSizeHint().width() <= window.width(), tool
        QApplication.processEvents()
        # Qt squeezes a page that needs more than the window has, instead of refusing.
        needed = window.minimumSizeHint()
        assert needed.width() <= window.width() and needed.height() <= window.height(), tab
        cut = [
            w.text()
            for w in inspected._pages.currentWidget().findChildren(QLabel)
            if type(w) is QLabel
            and w.isVisible()
            and not w.wordWrap()
            and w.text()
            and w.width() < w.sizeHint().width() - 1
        ]
        assert cut == [], tab


def test_icon_buttons_have_a_tooltip(inspected):
    from dns_inspector.ui.components.basic import Button

    for button in inspected.findChildren(Button):
        assert button.text() or button.toolTip(), button


def test_the_open_profile_is_forgotten_when_data_is_replaced(inspected, window, context, profile):
    inventory(inspected)._store([])
    window._data_replaced()
    assert not window.direct.is_open
    assert window.direct.flush()
    assert len(context.direct.get(profile.id).applications) == 12


def test_an_interrupted_inspection_is_mentioned(qtbot, context, monkeypatch):
    context.direct_recovered = 1
    said = []
    monkeypatch.setattr(MainWindow, "notify", lambda _, text, *a: said.append(text))
    window = MainWindow(context)
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    qtbot.addWidget(window)
    window.show()
    assert "interrupted" in said[0]


def test_a_large_inventory_stays_responsive(qtbot, window, context, profile):
    """300 applications, more than one customer usually has."""
    profile.applications = [
        Application(f"App {n}", f"app{n}.example.com", f"192.0.2.{n % 250 + 1}, 198.51.100.1")
        for n in range(300)
    ]
    context.direct.save(profile)
    window.navigate(DIRECT)
    started = time.perf_counter()
    window.direct.open(profile.id)
    QApplication.processEvents()
    assert time.perf_counter() - started < 1.5
    table = inventory(window.direct.workspace)
    started = time.perf_counter()
    table.model.setData(table.model.index(299, 2), "Renamed")
    QApplication.processEvents()
    assert time.perf_counter() - started < 0.5
