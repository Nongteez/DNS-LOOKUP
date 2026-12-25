"""The analysis tabs as a user drives them. Analysing must never start a lookup."""

import pytest
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QLabel

from dns_inspector.analysis.registry import MODULES, RULE_MODULES
from dns_inspector.models.analysis_result import AnalysisStatus
from dns_inspector.models.lookup_result import DnsStatus, LookupResult
from dns_inspector.services.export_service import ExportFormat
from dns_inspector.ui.dialogs.base import NameDialog
from dns_inspector.ui.dialogs.compare_dialog import AnalysisCompareDialog
from dns_inspector.ui.dialogs.import_dialog import ImportDialog
from dns_inspector.ui.dialogs.reference_dialog import ReferenceDialog
from dns_inspector.ui.main_window import HISTORY, PROFILES
from dns_inspector.ui.pages.workspace_page import RESULTS
from dns_inspector.ui.themes.theme import theme
from tests.ui.test_app import answer_dialog, press, run_all, texts_in


def enter(view, text, field="addresses"):
    view.panel.editors[field].setPlainText(text)
    view.panel._checked()


def apply(qtbot, view):
    with qtbot.waitSignal(view.analysed, timeout=5000):
        view.panel.apply_button.click()


def counts(view):
    return {name: value.text() for name, value in view.metrics.values.items()}


@pytest.fixture
def results(qtbot, window, context, runner, profile):
    """The results page after a finished inspection without any rules."""
    runner.answers |= {
        "h1.example.com": ["10.0.15.21"],
        "h2.example.com": ["10.0.14.43", "10.0.15.21"],
        "h3.example.com": "Server failed",
    }
    window.open_profile(profile.id)
    run_all(qtbot, window, context)
    return window.workspace.results


def test_modules_and_rules_never_start_a_lookup(qtbot, window, context, runner, results):
    calls = len(runner.calls)
    assert calls == 6
    for _ in range(2):
        for button in results.tabs.buttons:
            button.click()
    for module in RULE_MODULES:
        results.show_module(module.id)
        view = results.current_view
        if module.by_provider:
            for provider in ("preset:aws", "preset:azure"):
                view.panel.choose(provider)
                apply(qtbot, view)
            continue
        key = "cnames" if module.uses_cname else "addresses"
        for rules in (
            ("*.example.net", "*.example.org")
            if module.uses_cname
            else ("10.0.14.0/24", "10.0.0.0/8")
        ):
            enter(view, rules, key)
            apply(qtbot, view)
            assert view.model.rowCount() == 6
        view.show_analysis(view.analyses[-1].id)
    theme().apply("dark")
    window.navigate(HISTORY)
    window.navigate(PROFILES)
    assert len(runner.calls) == calls and not context.inspections.is_running
    assert len(context.history.list()) == 1
    assert context.analyses.counts() == {context.history.list()[0].id: 6}


def test_internal_waf_workflow(qtbot, context, results):
    results.show_module("internal_waf")
    view = results.current_view
    assert view.empty.isVisible() and view.empty.title.text() == "No reference rules yet"
    assert not view.panel.apply_button.isEnabled()
    enter(view, "10.0.14.0/24 Main")
    assert view.empty.title.text() == "Not analysed yet" and view.model.rowCount() == 0
    apply(qtbot, view)
    assert counts(view) == {
        "Total Domains": "6", "Matched": "3", "Not Matched": "1", "Mixed": "1",
        "Not Evaluated": "1",
    }  # fmt: skip
    assert not view.panel.stale.text()

    # Change the rules and apply again: the earlier analysis stays available.
    enter(view, "10.0.14.0/24 Main\n10.0.15.0/24 Backup")
    assert "changed" in view.panel.stale.text()
    apply(qtbot, view)
    assert counts(view)["Matched"] == "5" and view.analysis_box.count() == 2
    view.analysis_box.setCurrentIndex(1)
    view.analysis_box.activated.emit(1)
    assert counts(view)["Mixed"] == "1" and "changed" in view.panel.stale.text()

    view.search.setText("h2")
    assert view.filter.rowCount() == 1
    view.table.selectRow(0)
    view.open_details()
    assert view.details.isVisible()
    texts = " ".join(texts_in(view.details))
    assert "10.0.14.0/24 (Main)" in texts and "No matching rule" in texts
    view.clear_filters()
    view.filters.box("status", AnalysisStatus.NOT_EVALUATED).setChecked(True)
    assert [r.lookup.domain for r in view.filter.visible_rows()] == ["h3.example.com"]


def test_references_need_rules_and_evidence(qtbot, results):
    results.show_module("custom_cidr")
    view = results.current_view
    assert not view.panel.apply_button.isEnabled()
    assert all(not editor.toPlainText() for editor in list(view.panel.editors.values())[:2])
    enter(view, "*.edge.example.net Edge", "cnames")
    view.panel.editors["source"].setText("Onboarding note")
    view.panel.editors["updated"].setText("yesterday")
    view.panel._checked()
    assert "YYYY-MM-DD" in view.panel.messages["updated"].text()
    said = answer_dialog(press("Close"))
    view.panel.apply_button.click()
    qtbot.waitUntil(lambda: any("YYYY-MM-DD" in t for t in said))
    qtbot.waitUntil(lambda: not view._applying)
    assert view.analysis is None
    view.panel.editors["updated"].setText("2026-01-31")
    apply(qtbot, view)
    assert counts(view)["Insufficient Data"] == "6" and counts(view)["Matched"] == "0"
    assert view.analysis.values["source"] == "Onboarding note"


def test_invalid_rules_are_explained_and_kept(qtbot, window, context, profile, results):
    results.show_module("custom_cidr")
    view = results.current_view
    enter(view, "10.0.14.0/24\n10.0.14.5/24")
    assert "Line 2" in view.panel.messages["addresses"].text()
    said = answer_dialog(press("Close"))
    view.panel.apply_button.click()
    qtbot.waitUntil(lambda: any("line 2" in t for t in said))
    qtbot.waitUntil(lambda: not view._applying)
    assert context.analyses.counts() == {}
    window.navigate(PROFILES)
    window.open_profile(profile.id)
    assert view.panel.values()["addresses"].endswith("10.0.14.5/24")


def test_configurations_can_be_saved_and_selected(qtbot, window, context, profile, results):
    results.show_module("custom_cidr")
    panel = results.current_view.panel
    enter(results.current_view, "10.0.14.0/24")

    def name(text):
        def fill(dialog):
            if isinstance(dialog, ReferenceDialog):
                dialog.name.setText(text)
                dialog.save_button.click()
                return
            assert isinstance(dialog, NameDialog)
            dialog.input.setText(text)
            dialog.submit_button.click()

        answer_dialog(fill)

    name("Partner network")
    panel.create()
    assert not any(panel.values().values()) and panel.current.name == "Partner network"
    enter(results.current_view, "192.0.2.0/24")
    panel.save_changes()
    panel.set_shared(True)
    names = [panel.selector.itemText(i) for i in range(panel.selector.count())]
    own = names[names.index("Custom Profiles") + 1 : -1]
    assert own == ["Partner network (all profiles)"]
    panel.choose("")  # the manual rules are still there
    assert panel.values()["addresses"] == "10.0.14.0/24"
    assert panel.current.is_manual and panel.selector.currentText() == "Not used"

    other = context.profiles.create("Other")
    window.open_profile(other.id)
    results.show_module("custom_cidr")
    panel.choose(next(c.id for c in panel.configurations if "Partner" in c.name))
    assert panel.values()["addresses"] == "192.0.2.0/24"  # shared with every profile
    panel._build_menu()
    assert [a.isChecked() for a in panel._menu.actions() if a.isCheckable()] == [True]


def test_edits_of_rules_do_not_leak_between_profiles(window, context, profile, results):
    other = context.profiles.create("Other")
    results.show_module("internal_waf")
    results.current_view.panel.editors["addresses"].setPlainText("10.0.14.0/24")
    window.open_profile(other.id)
    results.show_module("internal_waf")
    assert results.current_view.panel.values() == {"addresses": ""}
    (config,) = context.analyses.configurations("internal_waf", profile.id)
    assert config.values == {"addresses": "10.0.14.0/24"}
    assert context.analyses.configurations("internal_waf", other.id) == []


def test_import_rules_with_labels(qtbot, results, tmp_path, monkeypatch):
    results.show_module("custom_cidr")
    panel = results.current_view.panel
    path = tmp_path / "rules.csv"
    path.write_text("Network,Site\n10.0.14.0/24,Main\n10.0.15.7,Backup\nnope,Bad\n")

    def accept(dialog):
        qtbot.waitUntil(dialog.import_button.isEnabled)
        dialog.labels.setCurrentIndex(2)
        dialog._update()
        assert "2 unique rules, 1 invalid" in dialog.status.text()
        return 1

    monkeypatch.setattr(ImportDialog, "exec", accept)
    field = next(f for f in panel._module.fields if f.key == "addresses")
    panel.import_file(field, path)
    assert panel.values()["addresses"] == "10.0.14.0/24  Main\n10.0.15.7  Backup\nnope  Bad"
    assert "Line 3" in panel.messages["addresses"].text() and panel.count.text() == "2 rules"


def test_history_opens_compares_and_deletes_analyses(
    qtbot, window, context, runner, profile, results, monkeypatch
):
    results.show_module("internal_waf")
    view = results.current_view
    for text in ("10.0.14.0/24", "10.0.0.0/8"):
        enter(view, text)
        apply(qtbot, view)
    run_all(qtbot, window, context)  # a newer inspection without an analysis
    calls = len(runner.calls)
    window.navigate(HISTORY)
    page = window.history
    page.table.selectRow(0)
    assert page.analysis_model.rowCount() == 0 and "No analysis yet" in page.analysis_hint.text()
    page.table.selectRow(1)
    assert page.analysis_model.rowCount() == 2
    page.analysis_table.selectAll()
    opened = []
    monkeypatch.setattr(AnalysisCompareDialog, "exec", lambda self: opened.append(self))
    page.compare_analysis_button.click()
    assert opened and not page.open_analysis_button.isEnabled()

    page.analysis_table.selectRow(1)  # the older one
    page.open_analysis_button.click()
    assert window.workspace.current_tab == RESULTS and results.current_view is view
    assert view.analysis.values == {"addresses": "10.0.14.0/24"}
    # New rules can be applied to the old inspection.
    enter(view, "10.0.15.0/24")
    apply(qtbot, view)
    assert counts(view)["Matched"] == "1" and len(view.analyses) == 3

    window.navigate(HISTORY)
    page.table.selectRow(1)
    page.analysis_table.selectRow(0)
    answer_dialog(press("Delete"))
    page.delete_analysis_button.click()
    assert page.analysis_model.rowCount() == 2
    assert len(runner.calls) == calls


def test_exports_from_a_module(qtbot, window, context, results):
    results.show_module("internal_waf")
    view = results.current_view

    def titles():
        view._build_export_menu(view.export_menu)
        return [a.text() for a in view.export_menu.actions() if a.isSeparator() and a.text()]

    enter(view, "10.0.14.0/24")
    apply(qtbot, view)
    view.search.setText("h1.")
    assert titles() == [
        "This view", "Filtered rows (1)", "Combined report: DNS and latest analyses",
    ]  # fmt: skip
    view.export(ExportFormat.CSV, filtered=True)
    view.export_combined(ExportFormat.CSV)
    folder = context.storage.layout.exports / "Example"
    qtbot.waitUntil(lambda: len(list(folder.glob("*.csv"))) == 2, timeout=5000)
    (single,) = folder.glob("*Internal_WAF*.csv")
    text = single.read_text("utf-8-sig")
    assert "h1.example.com" in text and "h2.example.com" not in text


def test_empty_states_and_running(qtbot, window, context, runner, profile):
    import threading

    window.open_profile(profile.id)
    window.workspace.show_tab(RESULTS)
    results = window.workspace.results
    for module in MODULES:
        results.show_module(module.id)
        assert results.current_view.empty.isVisible(), module.id
        assert results.current_view.empty.title.text()
    results.show_module("internal_waf")
    view = results.current_view
    enter(view, "10.0.14.0/24")
    runner.gate = threading.Event()
    window.workspace.run()
    results.show_module("internal_waf")
    assert "still running" in view.empty.title.text()
    assert not view.panel.apply_button.isEnabled()
    with qtbot.waitSignal(context.inspections.finished, timeout=5000):
        runner.gate.set()
    qtbot.waitUntil(lambda: view.panel.apply_button.isEnabled())
    assert view.empty.title.text() == "Not analysed yet"


def test_theme_switch_reaches_every_view(window, results):
    for module in MODULES:
        results.show_module(module.id)
    for mode in ("dark", "light"):
        theme().apply(mode)
        QApplication.processEvents()
        image = results.current_view.grab().toImage()
        assert (image.pixelColor(4, 4).lightness() < 128) is (mode == "dark")


def test_rules_are_shown_as_plain_text(qtbot, results):
    results.show_module("internal_waf")
    view = results.current_view
    enter(view, "10.0.14.0/24 <img src='//198.51.100.1/x'>")
    apply(qtbot, view)
    view.table.selectRow(0)
    view.open_details()
    for text in view.details.findChildren(QLabel):
        assert "<img" not in text.toolTip()
    assert any("<img" in text for text in texts_in(view.details))  # as typed, not drawn
    assert not any("<img" in a.toolTip() for a in view.findChildren(QAction))


def test_large_analysis_stays_responsive(qtbot, window, context, results):
    import time

    from dns_inspector.analysis.registry import rule_module
    from dns_inspector.models.analysis_result import AnalysisRow

    lookups = [
        LookupResult(i, f"h{i}", f"h{i}.example.com", DnsStatus.RESOLVED, ips=[f"10.0.{i % 250}.1"])
        for i in range(10_000)
    ]
    rules = "\n".join(f"10.{i // 250}.{i % 250}.0/24" for i in range(1000))
    began = time.perf_counter()
    judged = rule_module("internal_waf").analyze(lookups, {"addresses": rules})
    assert time.perf_counter() - began < 2
    results.show_module("internal_waf")
    view = results.current_view
    began = time.perf_counter()
    view.model.set_rows([AnalysisRow(a, b) for a, b in zip(lookups, judged, strict=True)])
    view.search.setText("h99")
    assert time.perf_counter() - began < 1


def test_closing_waits_for_a_running_export(window, context, results, monkeypatch):
    import time

    build = context.exports.export

    def slow(*args):
        time.sleep(0.3)
        return build(*args)

    monkeypatch.setattr(context.exports, "export", slow)
    folder = context.storage.layout.exports / "Example"
    results.dns.export_combined(ExportFormat.XLSX)
    context.close()
    (path,) = folder.glob("*.xlsx")
    assert path.stat().st_size > 0
