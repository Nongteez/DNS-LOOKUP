"""Resolver selection, consent for public DNS and the comparison view."""

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QGuiApplication, QWheelEvent
from PySide6.QtWidgets import QApplication

from dns_inspector.analysis.dns_comparison import Difference
from dns_inspector.models.lookup_result import LookupState
from dns_inspector.models.resolver import AddressUse, DnsMode
from dns_inspector.ui.dialogs.resolver_dialog import CustomDnsDialog, ResolverForm
from dns_inspector.ui.pages.workspace_page import CONFIGURATION, RESULTS
from dns_inspector.ui.table_models.comparison_model import FIRST_TARGET
from tests.ui.test_app import answer_dialog, press, run_all


@pytest.fixture
def lab(context):
    return context.resolvers.save("Lab", "192.0.2.53", "192.0.2.54")


@pytest.fixture
def page(window, lab, profile):
    window.open_profile(profile.id)
    return window.workspace.configuration


def choose(page, name):
    page.resolvers.resolver.setCurrentIndex(page.resolvers.resolver.findText(name))


def compare_with_lab(page):
    page.resolvers.compare.setChecked(True)
    for check, _ in page.resolvers.rows.values():
        check.setChecked(check.text() in ("System default", "Lab"))


def test_resolver_choice_is_saved_per_profile(window, context, page, profile):
    assert page.resolvers.resolver.currentText() == "System default"
    assert page.public_note.isHidden()
    choose(page, "Quad9")
    page.resolvers.address.setCurrentIndex(1)
    assert "149.112.112.112" in page.preview.text() and page.preview.text().startswith("nslookup ")
    assert not page.public_note.isHidden() and "Quad9" in page.public_note.text.text()
    other = context.profiles.create("Other")
    window.open_profile(other.id)
    assert page.resolvers.resolver.currentText() == "System default"
    window.open_profile(profile.id)
    assert page.resolvers.resolver.currentText() == "Quad9"
    assert page.resolvers.address.use is AddressUse.SECONDARY


def test_compare_selection(window, context, page, profile):
    choose(page, "Lab")
    page.resolvers.compare.setChecked(True)
    config = page.resolvers.config()
    assert config.mode is DnsMode.COMPARE  # starts with the system and the chosen resolver
    assert [t.server for t in config.targets] == ["", "192.0.2.53"]
    check, address = next(r for r in page.resolvers.rows.values() if r[0].text() == "Lab")
    address.set_use(AddressUse.BOTH)
    assert len(page.resolvers.config().targets) == 3
    assert "18 lookups" in page.estimate.text() or "No query delay" in page.estimate.text()
    assert "2 more for each domain" in page.preview.text()
    check.setChecked(False)
    assert "at least two" in page.dns_error.text()
    said = answer_dialog(press("Close"))
    window.workspace.run()
    assert any("at least two" in text for text in said)
    assert not context.inspections.is_running


def test_public_dns_needs_consent_for_every_run(qtbot, window, context, runner, page):
    choose(page, "Cloudflare")
    said = answer_dialog(press("Cancel"))
    window.workspace.run()
    assert any("6 domain names" in t and "Cloudflare (1.1.1.1)" in t for t in said)
    assert runner.calls == [] and context.history.list() == []
    for expected in (6, 12):
        answer_dialog(press("Send to Public DNS"))
        run_all(qtbot, window, context)
        assert len(runner.calls) == expected
    assert {c[-1] for c in runner.calls} == {"1.1.1.1"}


def test_enter_does_not_send_to_public_dns(qtbot, window, runner, page):
    choose(page, "Cloudflare")
    answer_dialog(lambda dialog: qtbot.keyClick(dialog, Qt.Key.Key_Return))
    window.workspace.run()
    assert runner.calls == []


def test_system_and_private_servers_do_not_ask(qtbot, window, context, runner, page):
    choose(page, "Lab")
    run_all(qtbot, window, context)
    assert {c[-1] for c in runner.calls} == {"192.0.2.53"}


def test_scrolling_does_not_change_the_resolver(page):
    box = page.resolvers.resolver
    event = QWheelEvent(
        QPointF(5, 5), QPointF(5, 5), QPoint(), QPoint(0, -120), Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False,
    )  # fmt: skip
    QApplication.sendEvent(box, event)
    assert box.currentText() == "System default"


def test_custom_dns_dialogs(qtbot, window, context):
    form = ResolverForm(window, context.resolvers)
    qtbot.addWidget(form)
    form.name.setText("Branch")
    form.primary.setText("not an address")
    form.submit_button.click()
    assert "Primary server" in form.error.text() and context.resolvers.custom() == []
    form.primary.setText("192.0.2.60")
    form.submit_button.click()
    assert [r.name for r in context.resolvers.custom()] == ["Branch"]
    edit = ResolverForm(window, context.resolvers, context.resolvers.custom()[0])
    qtbot.addWidget(edit)
    assert (edit.name.text(), edit.primary.text()) == ("Branch", "192.0.2.60")
    edit.secondary.setText("192.0.2.61")
    edit.submit_button.click()
    assert [r.secondary for r in context.resolvers.custom()] == ["192.0.2.61"]
    manager = CustomDnsDialog(window, context.resolvers)
    qtbot.addWidget(manager)
    assert not manager.remove.isEnabled()
    manager.table.selectRow(0)
    answer_dialog(press("Delete"))
    manager.remove.click()
    assert context.resolvers.custom() == [] and manager._stack.currentIndex() == 1


def test_changed_and_deleted_presets(window, context, page, profile, lab, monkeypatch):
    choose(page, "Lab")
    page.flush()
    monkeypatch.setattr(
        CustomDnsDialog, "exec", lambda _: context.resolvers.save("Lab", "192.0.2.99", key=lab.key)
    )
    page._manage_custom()
    assert "192.0.2.99" in page.preview.text()
    monkeypatch.setattr(CustomDnsDialog, "exec", lambda _: context.resolvers.delete(lab.key))
    page._manage_custom()
    assert page.resolvers.resolver.currentText() == "Lab"  # the profile keeps its server
    assert page.resolvers.config().targets[0].server == "192.0.2.99"


def test_comparison_view(qtbot, window, context, runner, page):
    runner.answers["h1.example.com", "192.0.2.53"] = ["10.0.15.21"]
    runner.answers["h2.example.com", "192.0.2.53"] = "Server failed"
    compare_with_lab(page)
    run_all(qtbot, window, context)
    results = window.workspace.results
    dns, view = results.dns, results.view_of("dns_comparison")
    assert window.workspace.current_tab == RESULTS and results.current_view is dns
    assert dns.metrics.values["Total Domains"].text() == "12"
    calls = len(runner.calls)
    results.show_module("dns_comparison")
    assert len(runner.calls) == calls
    values = view.metrics.values
    assert [values[k].text() for k in ("Total Domains", "Same Answer", "With Differences")] == [
        "6", "4", "2",
    ]  # fmt: skip
    table = view.table
    header = [table.model().headerData(i, Qt.Orientation.Horizontal) for i in range(4)]
    assert header == ["Domain", "Differences", "System default", "Lab (192.0.2.53)"]
    assert table.model().index(1, FIRST_TARGET + 1).data() == "10.0.15.21"

    pick = {a.text(): a for a in view.difference_group.actions()}
    pick[Difference.DNS.value].trigger()
    assert view.status_button.text() == Difference.DNS.value
    assert [r.domain for r in view.filter.visible_rows()] == ["h2.example.com"]
    pick["Any difference"].trigger()
    assert table.model().rowCount() == 2
    view.search.setText("SERVFAIL")
    assert table.model().rowCount() == 1
    view.clear_filters()
    assert table.model().rowCount() == 6

    table.setCurrentIndex(table.model().index(1, FIRST_TARGET + 1))
    qtbot.keyClick(table, Qt.Key.Key_Return)
    details = view.details
    assert details.isVisible() and details.result.requested_server == "192.0.2.53"
    details.target_chosen.emit(0)
    assert details.result.requested_server == "" and details.result.domain == "h1.example.com"
    assert details.target.currentText() == "System default"
    table.selectRow(1)
    view.copy_domains()
    assert QGuiApplication.clipboard().text() == "h1.example.com"

    results.show_view(0)
    assert dns.filter.rowCount() == 12
    dns.target_group.actions()[2].trigger()
    assert dns.filter.rowCount() == 6 and dns.status_button.text() == "1 resolver"
    dns.status_actions[LookupState.ERROR].setChecked(True)
    assert [r.domain for r in dns.filter.visible_rows()] == ["h2.example.com"]
    dns.clear_filters()
    assert dns.filter.rowCount() == 12

    # With one resolver the comparison explains what it needs.
    window.workspace.show_tab(CONFIGURATION)
    page.resolvers.single.setChecked(True)
    choose(page, "Lab")
    run_all(qtbot, window, context)
    results.show_module("dns_comparison")
    assert view.empty.isVisible() and not view.table.isVisible()
    assert "asked only Lab (192.0.2.53)" in view.empty.text.text()
    assert not details._targets
    results.configure_requested.emit()
    assert window.workspace.current_tab == CONFIGURATION
    assert context.history.list()[0].dns.describe() == "Lab (192.0.2.53)"


def test_live_comparison_keeps_the_selection(qtbot, window, context, runner, page):
    runner.delay = 0.03
    compare_with_lab(page)
    window.workspace.run()
    results = window.workspace.results
    results.show_module("dns_comparison")
    view = results.current_view
    view.table.selectRow(3)
    qtbot.waitUntil(lambda: not context.inspections.is_running, timeout=10_000)
    qtbot.waitUntil(lambda: not results._live)
    assert view.table.selected_rows() == [3]
    assert view.model.rows[5].text == "Same answer"


def test_comparison_fits_the_smallest_window(qtbot, window, context, page):
    compare_with_lab(page)
    run_all(qtbot, window, context)
    window.resize(1000, 640)
    for button in window.workspace.results.tabs.buttons:
        button.click()
        assert window.minimumSizeHint().width() <= 1000, button.text()
