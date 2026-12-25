"""Summary cards, status row and Inspection Details, which every results tab shares."""

from dataclasses import replace

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QWidget

from dns_inspector.analysis.registry import MODULES, RULE_MODULES
from dns_inspector.models.analysis_result import AnalysisStatus
from dns_inspector.models.inspection import SessionStatus, Summary
from dns_inspector.models.lookup_result import DnsStatus, LookupResult
from dns_inspector.models.resolver import SYSTEM, DnsConfig, DnsMode, ResolverChoice
from dns_inspector.ui.components.facts import ValueText
from dns_inspector.ui.components.inspection_status import DetailsPopover
from dns_inspector.ui.components.summary import Metric, SummaryCards
from dns_inspector.ui.inspection_facts import inspection_facts
from dns_inspector.ui.status_style import ANALYSIS_STYLE, inspection_status
from dns_inspector.ui.themes.theme import theme
from tests.ui.test_analysis_workspace import apply, counts, enter
from tests.ui.test_app import run_all

IDS = [m.id for m in MODULES]


@pytest.fixture
def results(qtbot, window, context, runner, profile):
    """Two DNS servers, so that every module has something to show."""
    lab = context.resolvers.save("Lab", "192.0.2.53", "")
    profile.dns = DnsConfig(DnsMode.COMPARE, (ResolverChoice(SYSTEM), ResolverChoice(lab)))
    context.profiles.save(profile)
    runner.answers |= {
        "h1.example.com": ["10.0.15.21"],
        "h2.example.com": ["10.0.14.43", "10.0.15.21"],
        "h3.example.com": "Server failed",
        "h4.example.com": "Non-existent domain",
    }
    window.open_profile(profile.id)
    run_all(qtbot, window, context)
    page = window.workspace.results
    for module in RULE_MODULES:
        page.show_module(module.id)
        if module.by_provider:
            own = context.analyses.create_configuration(
                module.id, profile.id, "Partner", {"addresses": "10.0.14.0/24"}
            )
            page.current_view.panel.sync()
            page.current_view.panel.choose(own.id)
        else:
            enter(page.current_view, "10.0.14.0/24")
        apply(qtbot, page.current_view)
    page.show_view(0)
    return page


def popover(page):
    page.status_row.details_button.click()
    return page.findChild(DetailsPopover)


def facts(groups):
    return {f.name: f.value for g in groups for f in g.facts}


# -- summary cards ------------------------------------------------------------------------


def test_cards_show_the_stored_counts(results):
    summary = results.session.summary
    assert counts(results.dns) == {
        "Total Domains": str(summary.total), "Completed": str(summary.completed),
        "Resolved": "8", "Unresolved": "2", "Errors": "2",
    }  # fmt: skip
    assert results.dns.metrics.titles["Total Domains"].text() == "Total Lookups"
    for module in RULE_MODULES:
        results.show_module(module.id)
        view = results.current_view
        expected = {s.label: str(view.analysis.count(s)) for s in module.statuses}
        total = 6 if module.by_provider else 12  # domains there, lookups elsewhere
        assert counts(view) == {"Total Domains": str(total)} | expected
        assert sum(int(v) for v in expected.values()) == total
    results.show_module("dns_comparison")
    shown = counts(results.current_view)
    assert shown["Total Domains"] == "6" and shown["DNS Resolvers"] == "2"


def test_the_bar_counts_every_result_once(results):
    for index in range(len(results.tabs.buttons)):
        results.show_view(index)
        bar = results.current_view.metrics.bar
        assert sum(count for _, count, _ in bar._parts) == bar._total
        assert "Completed" not in [name for name, *_ in bar._parts]


def test_card_colours_follow_status_and_theme(qapp):
    cards = SummaryCards([Metric("Total", "globe"), Metric("Matched", "circle-check", "success")])
    cards.resize(500, cards.sizeHint().height())
    cards.set_values({"Total": 1200, "Matched": 0}, [("Matched", 0, "success")], 1200)
    value = cards.values["Matched"]
    assert cards.values["Total"].text() == "1,200"
    assert value.accessibleName() == "Matched: 0" and value.property("ink") == "zero"
    cards.set_values({"Matched": 5}, [("Matched", 5, "success")], 5)
    for mode in ("dark", "light"):
        theme().apply(mode)
        cards.ensurePolished()
        cards.grab()
        assert value.palette().color(value.foregroundRole()) == theme().color("success")


def test_cards_wrap_and_never_cut_a_name(qtbot):
    names = ["Total Domains", *(s.label for s in AnalysisStatus)]
    page = QWidget()  # a window of its own would not become narrower than its content
    qtbot.addWidget(page)
    cards = SummaryCards([Metric(n, "globe") for n in names])
    cards.setParent(page)
    page.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    page.show()
    rows = {}
    for width in (1400, 740, 420, 260):
        cards.resize(width, 400)
        QApplication.processEvents()
        rows[width] = cards.columns
        for title in cards.titles.values():
            assert title.width() >= title.sizeHint().width(), (width, title.text())
            assert title.mapTo(cards, QPoint(title.width(), 0)).x() <= width
    assert rows == {1400: 6, 740: 6, 420: 3, 260: 2}


# -- status row -----------------------------------------------------------------------------


def test_status_row_names_the_recorded_state(results):
    session = results.session
    assert results.status_row.text.text() == "Inspection completed"
    some, none = Summary(3, resolved=1, cancelled=2), Summary(3, cancelled=3)
    for status, summary, text in (
        (SessionStatus.RUNNING, none, "Inspection running"),
        (SessionStatus.CANCELLED, some, "Inspection cancelled"),
        (SessionStatus.INTERRUPTED, some, "Inspection partially completed"),
        (SessionStatus.INTERRUPTED, none, "Inspection interrupted"),
    ):
        assert inspection_status(replace(session, status=status, summary=summary))[0] == text
    assert inspection_status(replace(session, status=SessionStatus.RUNNING), paused=True)[
        0
    ].endswith("paused")


def test_status_row_during_a_run(qtbot, window, context, runner, profile):
    runner.delay = 0.05
    window.open_profile(profile.id)
    window.workspace.run()
    row = window.workspace.results.status_row
    assert row.text.text() == "Inspection running"
    context.inspections.pause()
    qtbot.waitUntil(lambda: row.text.text() == "Inspection paused")
    context.inspections.resume()
    with qtbot.waitSignal(context.inspections.finished, timeout=5000):
        context.inspections.cancel()
    assert row.text.text() == "Inspection cancelled"


def test_the_saved_analysis_is_chosen_only_in_its_own_tab(results):
    for index in range(len(results.tabs.buttons)):
        results.show_view(index)
        shown = [v.module.id for v in results.rule_views if v.analysis_box.isVisible()]
        assert shown == [
            i for i in IDS[index - 1 : index] if i not in ("dns_comparison", "side_by_side")
        ]


def test_cards_and_toolbar_keep_their_place_between_tabs(results):
    cards, toolbars = set(), set()
    for index in range(len(results.tabs.buttons)):
        results.show_view(index)
        QApplication.processEvents()
        view = results.current_view
        cards.add(view.metrics.mapTo(results, QPoint(0, 0)).toTuple())
        # The provider breakdown of the Cloud WAF tab stands between the two.
        if not (hasattr(view, "breakdown") and view.breakdown.isVisible()):
            toolbars.add(view.search.mapTo(results, QPoint(0, 0)).toTuple())
    assert len(cards) == len(toolbars) == 1


# -- inspection details -----------------------------------------------------------------------


def test_details_name_requested_and_reported_servers(results):
    found = facts(inspection_facts(results.session, results.results))
    assert found["Inspection ID"] == results.session.id
    assert found["Resolver mode"] == "Compare resolvers"
    assert found["Requested resolver"].splitlines() == ["System default", "Lab"]
    assert found["Requested server"].splitlines() == [
        "System default: Set by the operating system", "Lab: 192.0.2.53",
    ]  # fmt: skip
    assert found["Reported server"].splitlines()[0].startswith("System default: ")
    assert found["Execution duration"] and "Cancelled lookups" not in found


def test_details_never_invent_a_value(results):
    session = replace(results.session, ended_at="", status=SessionStatus.INTERRUPTED)
    silent = [LookupResult(0, "a", "a.example.com", dns_status=DnsStatus.CANCELLED)]
    session.dns = DnsConfig()
    found = facts(inspection_facts(session, silent))
    assert found["Ended"] == found["Execution duration"] == "Not recorded"
    assert found["Reported server"] == "Not reported" and found["Cancelled lookups"] == "1"
    live = facts(inspection_facts(replace(session, status=SessionStatus.RUNNING), silent))
    assert live["Execution duration"] == "Still running"
    assert live["Reported server"] == "Not known yet"


def test_details_include_the_analysis_of_the_tab(results):
    opened = popover(results)
    assert [g.title for g in opened.groups] == ["Inspection", "DNS servers"]
    opened.close()
    results.show_module("internal_waf")
    found = facts(results.current_view.details_facts())
    assert found["Analysis module"] == "Internal WAF" and found["Reference rules"] == "1"
    assert found["Configuration"] == results.current_view.analysis.config_name
    results.show_module("dns_comparison")
    assert "Analysed" not in facts(results.current_view.details_facts())  # it is not stored


def test_details_close_like_a_menu_and_can_be_copied(qtbot, results, clipboard):
    opened = popover(results)
    assert opened.isVisible() and opened.windowType() is Qt.WindowType.Popup
    qtbot.keyClick(opened, Qt.Key.Key_Escape)
    assert not opened.isVisible()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    opened = popover(results)
    outside = QPointF(-50, -50)
    left = Qt.MouseButton.LeftButton
    press = QMouseEvent(
        QEvent.Type.MouseButtonPress, outside, opened.mapToGlobal(outside), left, left,
        Qt.KeyboardModifier.NoModifier,
    )  # fmt: skip
    QApplication.sendEvent(opened, press)
    assert not opened.isVisible()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    popover(results).copy_button.click()
    assert f"Inspection ID: {results.session.id}" in clipboard.text()


def test_long_values_are_shown_in_full(qtbot):
    name = "a-very-long-service-name.regional-office.internal-applications.example.com"
    for text in (name, "2001:db8:1234:5678:9abc:def0:1234:5678", "x" * 200):
        value = ValueText(text, "mono")
        qtbot.addWidget(value)
        value.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        value.resize(150, value.heightForWidth(150))
        value.show()
        QApplication.processEvents()
        assert value.document().size().height() <= value.height() + 1
        assert value.document().size().width() <= 151
        assert value.text() == text


# -- layout and existing actions ----------------------------------------------------------------


@pytest.mark.parametrize("size", [(1000, 640), (1366, 768), (1920, 1040)])
def test_every_tab_fits_the_window(window, results, size):
    window.resize(*size)
    for index in range(len(results.tabs.buttons)):
        results.show_view(index)
        QApplication.processEvents()
        view = results.current_view
        assert window.minimumSizeHint().width() <= 1000
        assert view.table.height() >= 120, index
        for widget in (results.status_row.details_button, view.export_button, view.status_button):
            right = widget.mapTo(results, QPoint(widget.width(), 0)).x()
            assert right <= results.width()
            assert widget.width() >= widget.sizeHint().width()
        for title in view.metrics.titles.values():
            assert title.width() >= title.sizeHint().width(), title.text()


def test_actions_are_kept_in_the_same_order(results):
    def order(view, *buttons):
        found = [b.mapTo(view, QPoint(0, 0)).x() for b in (view.search, *buttons)]
        assert found == sorted(found)

    dns = results.dns
    order(dns, dns.status_button, dns.retry_button, dns.columns_button, dns.export_button)
    assert dns.retry_button.isEnabled()
    for module_id in IDS:
        results.show_module(module_id)
        view = results.current_view
        order(view, view.status_button, view.export_button)
        assert view.filter_menu.actions() and view.export_button.menu()


def test_status_styles_have_an_icon_and_colour(results):
    for module in RULE_MODULES:
        for status in module.statuses:
            icon, token = ANALYSIS_STYLE[status]
            assert not theme().icon(icon, token).isNull()


def test_looking_and_switching_starts_no_lookup(results, runner):
    calls = len(runner.calls)
    for mode in ("dark", "light"):
        theme().apply(mode)
        for index in range(len(results.tabs.buttons)):
            results.show_view(index)
            popover(results).close()
            QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert len(runner.calls) == calls


def test_hovered_row_is_marked(qtbot, results):
    table = results.dns.table
    table.mouseMoveEvent(
        QMouseEvent(
            QEvent.Type.MouseMove, QPointF(20, 50), QPointF(20, 50), Qt.MouseButton.NoButton,
            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
        )
    )  # fmt: skip
    assert table._hover.row == 1
    table.leaveEvent(QEvent(QEvent.Type.Leave))
    assert table._hover.row == -1
