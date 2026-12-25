"""The DNS Comparison tab: navigation, table, details, filters, history, exports and layout."""

import csv
import time
from dataclasses import replace

import pytest
from openpyxl import load_workbook
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QLabel

from dns_inspector.analysis.registry import MODULES
from dns_inspector.models.profile import ExecutionSettings
from dns_inspector.models.resolver import (
    PUBLIC_RESOLVERS,
    SYSTEM,
    AddressUse,
    DnsConfig,
    ResolverChoice,
)
from dns_inspector.platform.command_runner import CommandOutput
from dns_inspector.services.export_service import ExportFormat
from dns_inspector.ui.components.facts import ValueText
from dns_inspector.ui.components.provider_logo import ProviderLogo
from dns_inspector.ui.table_models.side_by_side_model import RecordView
from dns_inspector.ui.themes.theme import theme
from dns_inspector.ui.themes.tokens import Size
from tests.fixtures import WIN_HEADER

LAB = "192.0.2.53"
SIX = ["DNS Results", "Internal WAF", "Cloud WAF", "DNS Comparison", "Custom Analysis",
       "Resolver Comparison"]  # fmt: skip
LONG = "a-very-long-service-name.internal-applications.regional-office.example.com"


def alias(domain, target, address):
    text = f"{WIN_HEADER}\nName:    {target}\nAddress:  {address}\nAliases:  {domain}\n"
    return CommandOutput(text, "", 0)


@pytest.fixture
def inspect(qtbot, context, profile, runner):
    """Run a stored inspection with the given resolvers and return it."""
    lab = context.resolvers.save("Lab", LAB, "192.0.2.54")
    runner.answers = {
        ("diff.example.com", LAB): ["203.0.113.20"],
        "same.example.com": ["203.0.113.10", "203.0.113.11"],
        ("same.example.com", LAB): ["203.0.113.11", "203.0.113.10"],
        ("inner.example.com", LAB): "Non-existent domain",
        "none.example.com": "Non-existent domain",
        ("fail.example.com", LAB): "Server failed",
        "www.example.com": alias("www.example.com", "edge.example.net", "192.0.2.9"),
        ("www.example.com", LAB): alias("www.example.com", "other.example.net", "192.0.2.9"),
        ("half.example.com", LAB): alias("half.example.com", "x.example.net", "10.0.14.10"),
        LONG: alias(LONG, "edge-0123456789abcdef.eu-central.long-provider-zone.example.net",
                    "2001:db8:1234:5678:9abc:def0:1234:5678"),
    }  # fmt: skip
    names = ("diff", "same", "inner", "none", "fail", "www", "half")

    def start(*choices, once=False):
        profile.domain_text = "\n".join(
            [f"{n}.example.com" for n in names] + [LONG, "Diff.example.com"]
        )
        profile.settings = ExecutionSettings(0, 5, 2, 0, 0, remove_duplicates=once)
        chosen = choices or (ResolverChoice(SYSTEM), ResolverChoice(lab))
        profile.dns = DnsConfig.of(chosen)
        context.profiles.save(profile)
        with qtbot.waitSignal(context.inspections.finished, timeout=8000):
            session = context.inspections.start(profile, public_confirmed=True)
        return context.history.get(session.id)

    start.lab = lab
    return start


@pytest.fixture
def show(window):
    def opened(session):
        window.open_session(session)
        results = window.workspace.results
        results.show_module("side_by_side")
        return results.current_view

    return opened


@pytest.fixture
def view(inspect, show):
    return show(inspect())


def column(view, index):
    return [view.filter.index(i, index).data() for i in range(view.filter.rowCount())]


def pick(view, name):
    next(a for a in view.status_group.actions() if a.text() == name).trigger()


def cards(view):
    return {name: int(value.text().replace(",", "")) for name, value in view.metrics.values.items()}


# -- navigation and empty states -------------------------------------------------------


def test_six_tabs_in_order(window):
    results = window.workspace.results
    assert [b.text() for b in results.tabs.buttons] == SIX
    assert [b.text() for b in window.workspace.tabs.buttons] == [
        "Configuration", "Results", "History",
    ]  # fmt: skip


def test_every_tab_opens_its_own_view(window, view):
    results = window.workspace.results
    results.tabs.buttons[0].click()
    assert results.current_view is results.dns and results.dns.filter.rowCount() == 18
    for index, module in enumerate(MODULES, start=1):
        results.tabs.buttons[index].click()
        assert results.current_view.module is module
        assert results.current_view.module.name == SIX[index]


def test_empty_states(window, context, inspect, show, runner, profile):
    window.open_profile(profile.id)
    results = window.workspace.results
    results.show_module("side_by_side")
    empty = results.current_view.empty
    assert empty.title.text() == "No inspection results" and "at least two" in empty.text.text()
    view = show(inspect(ResolverChoice(SYSTEM)))
    calls = len(runner.calls)
    assert not view.table.isVisible() and view.empty.isVisible()
    assert view.empty.title.text() == "Multiple DNS resolvers required"
    assert "only one DNS resolver" in view.empty.text.text()
    assert view.report(filtered=False) is None and view.details_facts() == []
    before = context.profiles.get(profile.id).dns
    results.configure_requested.emit()
    assert context.profiles.get(profile.id).dns == before and len(runner.calls) == calls


# -- table -----------------------------------------------------------------------------


def test_two_resolvers(view):
    header = view.filter.headerData
    assert [header(i, Qt.Orientation.Horizontal) for i in range(4)] == [
        "Domain", "System default", f"Lab ({LAB})", "Status",
    ]  # fmt: skip
    assert column(view, 0)[0::8] == ["diff.example.com", "diff.example.com (2)"]
    assert column(view, 3) == [
        "Different", "Identical", "Different", "Unresolved", "Error", "Different",
        "Insufficient Data", "Identical", "Different",
    ]  # fmt: skip
    assert column(view, 1)[:4] == [
        "10.0.14.10", "203.0.113.10, 203.0.113.11", "10.0.14.10", "NXDOMAIN",
    ]  # fmt: skip
    assert column(view, 1)[5].endswith("CNAME differs")  # equal addresses explain nothing


def shown_logos(view):
    return view.resolvers.widget().findChildren(ProviderLogo)


def test_cards_show_the_logo_of_every_resolver(qtbot, window, context, inspect, show, tmp_path):
    image = QImage(64, 64, QImage.Format.Format_ARGB32)
    image.fill(QColor("#d02020"))
    image.save(str(tmp_path / "logo.png"))
    public = [ResolverChoice(r) for r in PUBLIC_RESOLVERS]
    lab = ResolverChoice(inspect.lab, AddressUse.BOTH)
    view = show(inspect(ResolverChoice(SYSTEM), *public, lab))
    images = view.images
    keys = ["system", "cloudflare", "google", "quad9", "opendns", inspect.lab.key, inspect.lab.key]

    def drawn(logo):
        return logo.pixmap().toImage()

    def expected(key, logo_id):
        logo = ProviderLogo(images, fallback="monitor" if key == "system" else "server")
        logo.show_logo(key, logo_id if key == inspect.lab.key else "", "")
        return drawn(logo)

    def same(logo_id):
        return [drawn(w) for w in shown_logos(view)] == [expected(k, logo_id) for k in keys]

    assert same("") and all(images._source(k, "") for k in keys[1:5])
    assert not images._source("system", "") and not images._source(inspect.lab.key, "")
    # The user adds and removes an image; the same inspection follows.
    logo_id = context.logos.save(context.logos.read_file(tmp_path / "logo.png"))
    for chosen in (logo_id, ""):
        context.resolvers.set_logo(inspect.lab.key, chosen)
        window.workspace.results.show_module("internal_waf")
        window.workspace.results.show_module("side_by_side")
        assert same(chosen)
    # Another inspection with other resolvers.
    view = show(inspect(public[1], public[3]))
    assert [logo.accessibleName() for logo in shown_logos(view)] == [
        "Logo of Google Public DNS", "Logo of OpenDNS",
    ]  # fmt: skip


@pytest.mark.parametrize("mode", ["light", "dark"])
@pytest.mark.parametrize("width", [1000, 1366])
def test_logos_and_names_are_not_cut_off(qtbot, window, inspect, show, mode, width):
    theme().apply(mode)
    window.resize(width, 640)
    view = show(inspect())
    qtbot.wait(50)
    for logo in shown_logos(view):
        card = logo.parentWidget()
        assert logo.size().width() == logo.size().height() == Size.LOGO
        assert card.rect().contains(logo.geometry())
        assert abs(logo.geometry().center().y() - card.rect().center().y()) <= 1
        for text in card.findChildren(QLabel):
            assert card.rect().contains(text.geometry())
            assert text is logo or text.width() >= text.sizeHint().width()
            assert text is logo or text.x() > logo.geometry().right()


def test_counts_reconcile_and_stay_with_a_filter(view):
    expected = {"Total Domains": 9, "Identical": 2, "Different": 4, "Unresolved": 1, "Errors": 1,
                "Insufficient Data": 1}  # fmt: skip
    assert cards(view) == expected
    assert sum(expected.values()) == 2 * expected["Total Domains"]
    pick(view, "Different")
    assert cards(view) == expected and view.shown.text() == "4 of 9"


def test_only_what_differs_is_highlighted(view):
    amber = theme().color("warning")
    colour = [view.model.index(0, c).data(Qt.ItemDataRole.ForegroundRole) for c in (1, 2)]
    assert colour == [amber, amber]
    assert view.model.index(1, 1).data(Qt.ItemDataRole.ForegroundRole) is None
    assert "different" in view.model.index(0, 1).data(Qt.ItemDataRole.AccessibleTextRole)


def test_many_resolvers_get_a_column_each(inspect, show, window):
    _, cloudflare, google, quad9, opendns = (SYSTEM, *PUBLIC_RESOLVERS)
    session = inspect(
        ResolverChoice(SYSTEM), *(ResolverChoice(r) for r in (cloudflare, google, quad9, opendns)),
        ResolverChoice(inspect.lab, AddressUse.BOTH),
    )  # fmt: skip
    window.resize(1000, 640)
    view = show(session)
    assert view.filter.columnCount() == 9
    names = [view.filter.headerData(i, Qt.Orientation.Horizontal) for i in (6, 7)]
    assert names == [f"Lab ({LAB})", "Lab (192.0.2.54)"]
    assert len(view.resolvers.resolvers) == 7 and "Quad9" in view.resolvers.text()
    odd = [c for c in range(1, 8) if "different" in view.model.index(0, c).data(
        Qt.ItemDataRole.AccessibleTextRole)]  # fmt: skip
    assert odd == [6]  # only the resolver that is not like the others
    QApplication.processEvents()
    table = view.table
    bar = table.horizontalScrollBar()
    assert bar.maximum() > 0 and not table.pinned.isVisible()
    bar.setValue(bar.maximum())
    assert table.pinned.isVisible() and table.pinned.width() == table.columnWidth(0)
    assert not table.pinned.isColumnHidden(0) and table.pinned.isColumnHidden(1)
    kept = bar.value()
    table.setCurrentIndex(view.filter.index(2, 0))
    assert table.pinned.selectionModel() is table.selectionModel()
    assert bar.value() == kept
    table.setCurrentIndex(view.filter.index(2, 1))  # not below the fixed column
    assert table.visualRect(view.filter.index(2, 1)).left() >= table.columnWidth(0) - 1
    show(inspect())  # fewer columns afterwards
    assert view.filter.columnCount() == 4


# -- choosing the resolvers to compare ---------------------------------------------------


@pytest.fixture
def three(inspect, show):
    """System default and Google agree; Lab differs."""
    return show(
        inspect(
            ResolverChoice(SYSTEM), ResolverChoice(PUBLIC_RESOLVERS[1]), ResolverChoice(inspect.lab)
        )
    )


def headers(view):
    count = view.filter.columnCount()
    return [view.filter.headerData(i, Qt.Orientation.Horizontal) for i in range(count)]


def click(qtbot, view, index):
    qtbot.mouseClick(view.resolvers.cards[index], Qt.MouseButton.LeftButton, pos=QPoint(100, 20))


def chosen(view):
    return [c.check.isChecked() for c in view.resolvers.cards]


GOOGLE = "Google Public DNS (8.8.8.8)"


def test_every_resolver_is_selected_at_first(three):
    assert chosen(three) == [True] * 3
    assert headers(three) == ["Domain", "System default", GOOGLE, f"Lab ({LAB})", "Status"]
    for card, logo in zip(three.resolvers.cards, shown_logos(three), strict=True):
        assert card.property("on") and card.check.isEnabled()
        assert card.check.geometry().right() < logo.x()


def test_selection_changes_columns_and_verdicts(qtbot, three, runner):
    calls, before = len(runner.calls), cards(three)
    bar = list(three.metrics.bar._parts)
    click(qtbot, three, 2)
    assert headers(three) == ["Domain", "System default", GOOGLE, "Status"]
    assert column(three, 3)[0] == "Identical" and "Error" not in column(three, 3)
    assert cards(three) != before and cards(three)["Different"] == 0
    assert sum(cards(three).values()) == 2 * cards(three)["Total Domains"] == 18
    assert list(three.metrics.bar._parts) != bar
    card = three.resolvers.cards[2]
    assert card.isVisible() and not card.property("on")
    three.search.setText("203.0.113.20")  # an answer of the resolver that is left out
    assert three.filter.rowCount() == 0
    three.search.clear()
    qtbot.mouseClick(card.check, Qt.MouseButton.LeftButton)
    assert cards(three) == before and list(three.metrics.bar._parts) == bar
    assert headers(three)[3] == f"Lab ({LAB})" and len(runner.calls) == calls


def test_two_resolvers_always_stay(qtbot, three):
    said = []
    three._notify = said.append
    click(qtbot, three, 0)
    assert chosen(three) == [False, True, True]
    assert [c.check.isEnabled() for c in three.resolvers.cards] == [True, False, False]
    assert "at least 2" in three.resolvers.cards[1].toolTip()
    click(qtbot, three, 1)
    qtbot.mouseClick(three.resolvers.cards[2].check, Qt.MouseButton.LeftButton)
    assert chosen(three) == [False, True, True]
    assert said == ["Select at least 2 resolvers to compare"] * len(said) and said
    click(qtbot, three, 0)
    assert all(c.check.isEnabled() for c in three.resolvers.cards)
    assert "at least 2" not in three.resolvers.cards[1].toolTip()


def test_selection_with_the_keyboard(qtbot, three):
    box = three.resolvers.cards[1].check
    box.setFocus(Qt.FocusReason.TabFocusReason)
    qtbot.keyClick(box, Qt.Key.Key_Space)
    assert chosen(three) == [True, False, True] and three.model.targets[1].name == "Lab"


def test_view_filter_and_sorting_stay(qtbot, three):
    three.record_view.setCurrentIndex(1)
    pick(three, "Different")
    header = three.table.horizontalHeader()
    three.table.sortByColumn(3, Qt.SortOrder.DescendingOrder)  # Lab
    order = column(three, 0)
    click(qtbot, three, 1)
    assert header.sortIndicatorSection() == 2 and column(three, 0) == order
    assert three.model.view is RecordView.IPV4 and three.status_button.text() == "Different"
    click(qtbot, three, 1)
    assert header.sortIndicatorSection() == 3
    three.table.sortByColumn(4, Qt.SortOrder.AscendingOrder)
    click(qtbot, three, 2)
    assert header.sortIndicatorSection() == 3  # still the status
    click(qtbot, three, 2)
    three.table.sortByColumn(3, Qt.SortOrder.AscendingOrder)
    click(qtbot, three, 2)
    assert header.sortIndicatorSection() == -1


def test_open_details_follow_the_selection(qtbot, window, three):
    window.resize(1920, 1040)
    three.table.setCurrentIndex(three.filter.index(0, 3))
    three.open_details()
    details = three.details
    assert details.raw_target.currentText() == f"Lab ({LAB})"
    click(qtbot, three, 1)
    assert details.isVisible() and details.domain.text() == "diff.example.com"
    assert details.raw_target.count() == 2
    assert details.raw_target.currentText() == f"Lab ({LAB})"
    assert details.cells["IPv4 (A)", 1].text() == "203.0.113.20"
    assert three.table.selected_rows() == [0]
    click(qtbot, three, 1)
    pick(three, "Different")
    three.table.setCurrentIndex(three.filter.index(0, 0))
    click(qtbot, three, 2)  # nothing differs any more
    assert not details.isVisible()


def test_selection_lasts_while_the_inspection_is_shown(qtbot, window, inspect, show, three):
    session = three.session
    click(qtbot, three, 1)
    results = window.workspace.results
    results.show_module("internal_waf")
    results.show_module("side_by_side")
    assert chosen(three) == [True, False, True]
    assert "2 of 3 DNS servers" in str(three.details_facts())
    show(session)
    assert chosen(three) == [True] * 3 and len(three.model.targets) == 3


def test_export_has_only_the_selected_resolvers(qtbot, context, three, tmp_path):
    click(qtbot, three, 1)
    build = three.report(filtered=False)
    click(qtbot, three, 1)  # the export keeps what was selected when it started
    report = build()
    titles = [c.title for c in report.tables[0].columns]
    assert not any("Google" in t for t in titles) and any("Lab" in t for t in titles)
    assert [r[0] for r in report.tables[1].rows] == ["System default", "Lab"]
    facts = dict(report.facts)
    assert facts["Compared Resolvers"] == f"System default\nLab ({LAB})"
    assert facts["Total Lookups"] == 18 and facts["Different Count"] == 4
    for fmt in ExportFormat:
        context.exports.export(tmp_path, fmt, report)
    (path,) = tmp_path.rglob("*.csv")
    text = path.read_text("utf-8-sig")
    assert "8.8.8.8" not in text and LAB in text


def test_a_new_reported_server_during_a_click(qtbot, three):
    """The cards are built again while one of them handles the click."""
    three.results[0] = replace(three.results[0], server_ip="192.0.2.99")
    qtbot.mouseClick(three.resolvers.cards[1].check, Qt.MouseButton.LeftButton)
    qtbot.wait(20)
    assert chosen(three) == [True, False, True] and "192.0.2.99" in three.resolvers.text()


# -- record views, search, filter and sorting ------------------------------------------


def test_record_views(view, runner):
    calls = len(runner.calls)
    seen = {}
    for index, name in enumerate(RecordView):
        view.record_view.setCurrentIndex(index)
        seen[name] = column(view, 2)
    assert seen[RecordView.IPV4][:4] == [
        "203.0.113.20", "203.0.113.11, 203.0.113.10", "NXDOMAIN", "NXDOMAIN",
    ]  # fmt: skip
    assert seen[RecordView.IPV4][4] == "SERVFAIL" and seen[RecordView.IPV4][7] == "No record"
    assert seen[RecordView.IPV6][0] == "No record"
    assert seen[RecordView.IPV6][7] == "2001:db8:1234:5678:9abc:def0:1234:5678"
    assert seen[RecordView.CNAME][5] == "other.example.net"
    assert seen[RecordView.CNAME][0] == "Not reported"
    assert seen[RecordView.STATUS][:3] == ["Resolved", "Resolved", "NXDOMAIN"]
    assert all(text.endswith(" ms") for text in seen[RecordView.TIME])
    last = view.model.index(0, 1).data(Qt.ItemDataRole.AccessibleTextRole)
    assert "different" not in last  # a time is never a difference
    assert cards(view)["Different"] == 4 and len(runner.calls) == calls


@pytest.mark.parametrize(
    ("text", "names"),
    [
        ("INNER", ["inner.example.com"]),
        ("203.0.113.20", ["diff.example.com", "diff.example.com (2)"]),
        ("other.example", ["www.example.com"]),
        (LAB, []),  # the address of a resolver would match every row
    ],
)
def test_search(view, text, names):
    view.search.setText(text)
    assert column(view, 0) == names
    assert view.clear_button.isVisibleTo(view)
    view.clear_button.click()
    assert view.filter.rowCount() == 9 and view.clear_button.isHidden()


def test_status_filters(view):
    assert [a.text() for a in view.status_group.actions()] == [
        "All", "Identical", "Different", "Unresolved", "Errors", "Insufficient Data",
    ]  # fmt: skip
    stored = [(r.position, r.dns_status, list(r.ips)) for r in view.results]
    found = {}
    for action in view.status_group.actions():
        action.trigger()
        found[action.text()] = view.filter.rowCount()
    assert found == {"All": 9} | {k: v for k, v in cards(view).items() if k != "Total Domains"}
    assert [(r.position, r.dns_status, list(r.ips)) for r in view.results] == stored


def test_sorting(view):
    view.table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
    assert column(view, 0) == sorted(column(view, 0))
    view.table.sortByColumn(3, Qt.SortOrder.DescendingOrder)
    assert column(view, 3)[0] == "Insufficient Data" and column(view, 3)[-1] == "Identical"
    header = view.table.pinned.horizontalHeader()
    assert header.sortIndicatorSection() == 3


def test_copy(view, clipboard):
    view.table.selectRow(0)
    view.copy_rows()
    assert clipboard.text() == "diff.example.com\t10.0.14.10\t203.0.113.20\tDifferent"


# -- details ---------------------------------------------------------------------------


def test_details_side_by_side(qtbot, view):
    view.table.setCurrentIndex(view.filter.index(0, 2))
    qtbot.keyClick(view.table, Qt.Key.Key_Return)
    details = view.details
    cells = {key: value.text() for key, value in details.cells.items()}
    assert details.isVisible() and details.status.text() == "Different"
    assert cells["IPv4 (A)", 0] == "10.0.14.10" and cells["IPv4 (A)", 1] == "203.0.113.20"
    assert cells["IPv6 (AAAA)", 0] == "No record" and cells["CNAME target", 0] == "Not reported"
    assert cells["Response time", 0].endswith(" ms")
    differs = {k for k, v in details.cells.items() if v.parentWidget().property("differs")}
    assert differs == {("IPv4 (A)", 0), ("IPv4 (A)", 1)}
    assert details.raw_target.currentText() == f"Lab ({LAB})"  # the column that was chosen
    assert details.raw.edit.toPlainText().split() == view.results[1].raw_output.split()
    details.raw_target.setCurrentIndex(0)
    assert details.raw.edit.toPlainText().split() == view.results[0].raw_output.split()
    view.table.selectRow(8)
    assert details.domain.text() == "diff.example.com (2)"
    view.table.selectRow(4)
    assert details.cells["Status", 1].text() == "SERVFAIL"
    assert "SERVFAIL" in details.cells["Message", 1].text()
    view.table.selectRow(7)
    assert LONG in details.cells["CNAME chain", 0].text()


# -- history, live and exports ---------------------------------------------------------


def test_history_uses_what_was_stored(context, inspect, show, runner, profile):
    old = inspect()

    view = show(old)
    expected, compared = column(view, 3), view.resolvers.resolvers
    runner.answers = {}
    inspect(ResolverChoice(SYSTEM), ResolverChoice(PUBLIC_RESOLVERS[2]))
    calls = len(runner.calls)
    view = show(old)
    assert column(view, 3) == expected and view.resolvers.resolvers == compared
    assert view.filter.headerData(2, Qt.Orientation.Horizontal) == f"Lab ({LAB})"
    assert column(view, 0)[-1] == "diff.example.com (2)"
    assert len(runner.calls) == calls


def test_during_a_run(qtbot, window, context, inspect, runner):
    inspect()
    profile = context.profiles.overview()[0].profile
    runner.delay = 0.03
    window.open_profile(profile.id)
    window.workspace.run()
    results = window.workspace.results
    results.show_module("side_by_side")
    view = results.current_view
    assert cards(view)["Insufficient Data"] > 0
    view.table.selectRow(0)
    view.open_details()
    qtbot.waitUntil(lambda: not results._live, timeout=10_000)
    assert cards(view)["Different"] == 4 and view.table.selected_rows() == [0]
    assert view.details.status.text() == "Different"


@pytest.mark.parametrize("fmt", list(ExportFormat))
def test_exports(context, view, runner, tmp_path, fmt):
    calls = len(runner.calls)
    report = view.report(filtered=False)()
    (path,) = context.exports.export(tmp_path, fmt, report)
    assert "DNS_Comparison" in path.name and len(runner.calls) == calls
    if fmt is ExportFormat.XLSX:
        book = load_workbook(path)
        assert book.sheetnames == ["Summary", "DNS Comparison", "DNS Resolvers"]
        rows = [list(r) for r in book["DNS Comparison"].iter_rows(values_only=True)]
        assert [c.value for c in book["DNS Resolvers"][3]][:2] == ["Lab", LAB]
        facts = {r[0]: r[1] for r in book["Summary"].iter_rows(values_only=True)}
        assert facts["Different Count"] == 4 and facts["Total Domains"] == 9
        assert facts["Inspection ID"] == view.session.id
    elif fmt is ExportFormat.CSV:
        rows = list(csv.reader(path.open(encoding="utf-8-sig")))
        assert view.session.id in rows[1]
    else:
        text = path.read_text("utf-8")
        for part in (
            LONG,
            "edge-0123456789abcdef.eu-central.long-provider-zone.example.net",
            "2001:db8:1234:5678:9abc:def0:1234:5678",
            "Only some resolvers",
            LAB,
        ):
            assert part in text
        return
    head = [str(c).replace("\n", ": ") for c in rows[0]]
    first, last = (dict(zip(head, map(str, r), strict=True)) for r in (rows[1], rows[9]))
    assert first["Comparison Status"] == "Different" and "IPv4" in first["Difference Details"]
    assert first["IPv4: System default"] == "10.0.14.10"
    assert first[f"IPv4: Lab ({LAB})"] == "203.0.113.20"
    assert head.index(f"IPv4: Lab ({LAB})") == head.index("IPv4: System default") + 1
    assert (last["Occurrence"], last["Original Input"]) == ("2", "Diff.example.com")
    assert dict(zip(head, map(str, rows[2]), strict=True))["IPv4: System default"].split() == [
        "203.0.113.10", "203.0.113.11",
    ]  # fmt: skip


def test_filtered_export(view):
    pick(view, "Errors")
    report = view.report(filtered=True)()
    assert [r[0] for r in report.tables[0].rows] == ["fail.example.com"]
    assert ("Scope", "Filtered rows (1 of 9)") in report.facts


# -- layout ----------------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["light", "dark"])
@pytest.mark.parametrize("size", [(1000, 640), (1366, 768), (1920, 1040)])
def test_layout(qtbot, window, view, size, mode):
    theme().apply(mode)
    window.resize(*size)
    results = window.workspace.results
    tabs = results.tabs
    qtbot.waitUntil(lambda: tabs.buttons[-1].geometry().right() <= tabs.width())
    assert window.width() == size[0] and window.minimumSizeHint().width() <= 1000
    for button in tabs.buttons:
        assert button.isVisible() and button.width() >= button.sizeHint().width(), button.text()
    if size[0] >= 1920:
        assert not tabs.buttons[3].icon().isNull()
    for title in view.metrics.titles.values():
        assert title.width() >= title.sizeHint().width()
    for widget in (view.export_button, view.record_view, view.status_button):
        assert widget.mapTo(results, QPoint(widget.width(), 0)).x() <= results.width()
    assert view.table.height() >= 120
    assert all(view.table.columnWidth(c) >= 190 for c in (1, 2))
    view.table.selectRow(7)
    view.open_details()
    qtbot.waitUntil(lambda: view.details.area.viewport().height() >= 150)
    # With its close button. The splitter places the panel a moment after it is shown.
    qtbot.waitUntil(
        lambda: view.details.mapTo(results, QPoint(view.details.width(), 0)).x() <= results.width()
    )
    assert view.details.area.horizontalScrollBar().maximum() == 0
    assert view.table.isVisible()
    for value in view.details.findChildren(ValueText):
        assert value.document().size().height() <= value.height() + 1, value.text()
    view.close_details()
    assert view.metrics.isVisible() and view.resolvers.isVisible()


def test_ten_thousand_domains(show, context, inspect):
    """Comparing, filtering and changing the view of 20,000 results stays quick."""
    session = inspect()
    view = show(session)
    rows = [
        replace(old, position=2 * i + j, original=f"h{i}", domain=f"h{i}.example.com", occurrence=1)
        for i in range(10_000)
        for j, old in enumerate(view.results[:2])
    ]
    view.results = rows
    for action in (
        view.refresh,
        lambda: view.search.setText("h99"),
        lambda: view.search.clear(),
        lambda: view.table.sortByColumn(1, Qt.SortOrder.AscendingOrder),
        lambda: view.record_view.setCurrentIndex(1),
    ):
        began = time.perf_counter()
        action()
        assert time.perf_counter() - began < 3.0  # generous: the suite runs in parallel
    assert cards(view)["Total Domains"] == 10_000
