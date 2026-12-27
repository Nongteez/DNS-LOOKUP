"""Hosts File page, monitoring, and the comparison with DNS results."""

import os
from itertools import groupby

import pytest
from PySide6.QtWidgets import QApplication

from dns_inspector.models.hosts import HostsAvailability, SystemAnswer
from dns_inspector.models.profile import ExecutionSettings
from dns_inspector.models.resolver import PUBLIC_RESOLVERS, SYSTEM, DnsConfig, ResolverChoice
from dns_inspector.platform import hosts_file
from dns_inspector.platform.hosts_file import EditStart
from dns_inspector.ui.components.hosts_sheet import HOSTNAMES
from dns_inspector.ui.main_window import HOSTS, SETTINGS
from dns_inspector.ui.pages.hosts_page import ENTRIES, RAW
from dns_inspector.ui.table_models.results_model import COLUMN_INDEX
from tests.ui.hosts_text import MAP, save
from tests.ui.test_app import answer_dialog, press, run_all, texts_in


def fact(facts, name):
    return next(f.value for f in facts if f.name.startswith(name))


def test_page_shows_state_and_counts(window, page, hosts_path):
    assert window.nav[HOSTS].isChecked() and page.isVisible()
    assert fact(page.facts, "Operating system") == "Test system"
    assert fact(page.facts, "Hosts file") == str(hosts_path)
    assert fact(page.facts, "Availability") == "Available"
    assert fact(page.facts, "Write permission") == "Yes"
    assert fact(page.facts, "Last modified") != "Unknown"
    counts = {name: value.text() for name, value in page.metrics.values.items()}
    assert (counts["Total Entries"], counts["Active"], counts["Commented"]) == ("3", "2", "1")
    assert page.table.model().index(0, HOSTNAMES).data() == "h0.example.com"


def test_physical_path_only_when_it_differs(qtbot, window, context, page, hosts_path, monkeypatch):
    assert not any(f.name == "Physical path" for f in page.facts)
    kind = type(context.hosts.location)
    monkeypatch.setattr(kind, "resolved", property(lambda _: hosts_path.parent / "private"))
    page.read_again()
    qtbot.waitUntil(lambda: any(f.name == "Physical path" for f in page.facts))


def test_search_and_raw_view(qtbot, page):
    page.search.setText("H1.")
    qtbot.waitUntil(lambda: page.shown.text() == "1 of 3")
    page.search.setText("zzz")
    qtbot.waitUntil(lambda: page.entries_stack.currentIndex() == 2)
    page.search.clear()
    qtbot.waitUntil(lambda: page.entries_stack.currentIndex() == 0)
    page.show_view(RAW)
    assert page.raw.toPlainText() == MAP
    page.focus_search()
    assert page._views.currentIndex() == ENTRIES


def test_saved_changes_appear_by_themselves(qtbot, page, hosts_path):
    page.show_view(RAW)
    before = fact(page.facts, "Last modified")
    save(hosts_path, "192.0.2.77 new.example.com\n")
    os.utime(hosts_path, (1_700_000_000, 1_700_000_000))
    qtbot.waitUntil(lambda: page.metrics.values["Total Entries"].text() == "1")
    qtbot.waitUntil(lambda: fact(page.facts, "Last modified") != before)
    assert page.raw.toPlainText() == "192.0.2.77 new.example.com\n"


def when_free(qtbot, change):
    """Windows refuses to replace a file in the moment in which the monitor reads it."""

    def attempt():
        try:
            change()
        except PermissionError:
            return False
        return True

    qtbot.waitUntil(attempt)


def test_replaced_deleted_and_created_again(qtbot, page, context, hosts_path):
    def names():
        return set(context.hosts_monitor.snapshot.content.mappings)

    # Same size and time as before, like an editor that writes a new file and renames it.
    old = hosts_path.stat()
    other = hosts_path.with_name("new")
    save(other, MAP.replace("h0", "h9"))
    os.utime(other, ns=(old.st_atime_ns, old.st_mtime_ns))
    when_free(qtbot, lambda: other.replace(hosts_path))
    qtbot.waitUntil(lambda: "h9.example.com" in names())
    when_free(qtbot, hosts_path.unlink)
    qtbot.waitUntil(lambda: fact(page.facts, "Availability") == "File not found")
    assert names() == set() and not page.edit_button.isEnabled()
    assert page.problem.isVisible()
    save(hosts_path, MAP)
    qtbot.waitUntil(lambda: "h0.example.com" in names())
    assert page.edit_button.isEnabled() and not page.problem.isVisible()


def test_a_short_lock_changes_nothing_but_a_long_one_is_shown(
    qtbot, page, context, hosts_path, monkeypatch
):
    monitor, real, failures = context.hosts_monitor, hosts_file.read_bytes, [0]
    shown = []
    monitor.changed.connect(lambda: shown.append(monitor.snapshot.availability))

    def locked(path, limit=-1):
        if failures[0] > 0:
            failures[0] -= 1
            raise PermissionError(13, "Locked")
        return real(path, limit)

    monkeypatch.setattr(hosts_file, "read_bytes", locked)
    failures[0] = 2
    save(hosts_path, MAP + "192.0.2.5 h5.example.com\n")
    qtbot.waitUntil(lambda: bool(monitor.snapshot.mappings_of("h5.example.com")))
    assert set(shown) == {HostsAvailability.AVAILABLE}
    failures[0] = 10
    save(hosts_path, MAP)
    qtbot.waitUntil(lambda: HostsAvailability.DENIED in shown)
    qtbot.waitUntil(lambda: monitor.snapshot.raw == MAP)
    # The file can also be read between emptying and writing it, so states may repeat.
    order = [state.value for state, _ in groupby(shown)]
    assert order == ["available", "denied", "available"]


def test_the_application_never_changes_the_file(qtbot, window, page, hosts_path):
    before = hosts_path.stat()
    page.read_again()
    page.backup()
    window.navigate(SETTINGS)
    qtbot.wait(80)
    after = hosts_path.stat()
    assert (after.st_mtime_ns, after.st_ino) == (before.st_mtime_ns, before.st_ino)


def test_copy_path_reveal_and_backup(qtbot, page, context, hosts_path, clipboard, monkeypatch):
    page.copy_path()
    assert clipboard.text() == str(hosts_path)
    shown = []
    monkeypatch.setattr(hosts_file, "reveal", shown.append)
    page.reveal()
    assert shown == [hosts_path.resolve()]
    page.backup()
    qtbot.waitUntil(lambda: len(page.history.model.rows) == 1)  # the history shows it at once
    copies = list((context.storage.layout.backups / "hosts").glob("*.txt"))
    assert [c.read_bytes() for c in copies] == [hosts_path.read_bytes()]


@pytest.mark.parametrize(
    ("outcome", "text"),
    [(EditStart.STARTED, "by themselves"), (EditStart.CANCELLED, "was not opened")],
)
def test_edit_reports_the_outcome(qtbot, window, page, monkeypatch, outcome, text):
    monkeypatch.setattr(hosts_file, "edit_as_admin", lambda *_: outcome)
    page.edit()
    assert not page.edit_button.isEnabled()
    qtbot.waitUntil(lambda: text in window._toast._text.toolTip())
    assert page.edit_button.isEnabled()
    assert QApplication.activeModalWidget() is None


def test_a_refused_edit_is_explained(qtbot, page, monkeypatch):
    def refuse(*_):
        raise OSError(5, "Windows error 5")

    monkeypatch.setattr(hosts_file, "edit_as_admin", refuse)
    said = answer_dialog(press("Close"))
    page.edit()
    qtbot.waitUntil(lambda: any("administrator rights" in s for s in said))
    qtbot.waitUntil(page.edit_button.isEnabled)


# -- comparison with DNS -----------------------------------------------------------------


@pytest.fixture
def results(qtbot, window, context, page, runner, profile):
    google = next(r for r in PUBLIC_RESOLVERS if r.key == "google")
    lab = context.resolvers.save("Branch", "192.0.2.53", "")
    profile.domain_text = "h0.example.com\nh1.example.com"
    profile.settings = ExecutionSettings(0, 5, 1, 0, 0)
    profile.dns = DnsConfig.of([ResolverChoice(r) for r in (SYSTEM, google, lab)])
    context.profiles.save(profile)
    runner.answers = {
        ("h0.example.com", "8.8.8.8"): ["198.51.100.8"],
        ("h0.example.com", "192.0.2.53"): "Non-existent domain",
    }
    with qtbot.waitSignal(context.inspections.finished, timeout=10_000):
        session = context.inspections.start(profile, public_confirmed=True)
    window.open_session(context.history.get(session.id))
    return window.workspace.results.dns


def column(view, row, key="hosts"):
    return view.table.model().index(row, COLUMN_INDEX[key]).data()


def test_override_only_for_active_entries(qtbot, results, hosts_path):
    assert [column(results, row) for row in range(6)] == ["Hosts Override"] * 3 + [""] * 3
    save(hosts_path, MAP.replace("# 192.0.2.11", "192.0.2.11"))
    qtbot.waitUntil(lambda: column(results, 5) == "Hosts Override")


def test_origins_stay_apart(qtbot, context, results, runner, monkeypatch):
    stored = [list(r.ips) for r in results.results]
    results.table.selectRow(0)
    results.open_details()
    sources = results.sources
    assert [f.name.split("\n")[0] for f in sources.facts] == [
        "Hosts File Mapping",
        "System Resolution",
        "Local DNS Lookup",
        "Google DNS Lookup",
        "Custom DNS Lookup",
    ]
    assert fact(sources.facts, "Hosts File Mapping") == "192.0.2.10 (line 1)"
    assert fact(sources.facts, "System Resolution") == "Not checked"
    assert fact(sources.facts, "Local") == "10.0.14.10"
    assert fact(sources.facts, "Google") == "198.51.100.8"
    assert fact(sources.facts, "Custom") == "NXDOMAIN"
    assert sources.has_override and "Hosts Override" in texts_in(sources.mark)
    assert sources.mark.isVisible()
    asked, queries = [], len(runner.calls)
    monkeypatch.setattr(
        context.hosts, "ask_system", lambda d: asked.append(d) or SystemAnswer(("192.0.2.10",))
    )
    sources.check_button.click()
    qtbot.waitUntil(lambda: fact(sources.facts, "System Resolution") == "192.0.2.10")
    assert asked == ["h0.example.com"] and len(runner.calls) == queries
    results.table.selectRow(3)  # another name forgets the answer
    assert fact(sources.facts, "System Resolution") == "Not checked"
    assert fact(sources.facts, "Hosts File Mapping") == "No active entry"
    assert not sources.has_override and sources.mark.isHidden()
    assert [list(r.ips) for r in results.results] == stored


def test_a_late_answer_is_not_shown_for_another_name(qtbot, context, results, monkeypatch):
    monkeypatch.setattr(context.hosts, "ask_system", lambda d: SystemAnswer((f"for {d}",)))
    results.table.selectRow(0)
    results.open_details()
    results.sources.check_system()
    results.table.selectRow(3)
    qtbot.wait(100)
    assert fact(results.sources.facts, "System Resolution") == "Not checked"


def test_an_unreadable_file_is_not_reported_as_no_entry(qtbot, results, hosts_path):
    results.table.selectRow(0)
    results.open_details()
    hosts_path.unlink()
    qtbot.waitUntil(lambda: fact(results.sources.facts, "Hosts File") == "Unknown: file not found")
    assert column(results, 0) == ""


def test_a_run_never_asks_the_system_resolver(qtbot, window, context, profile):
    """The fixture in conftest.py fails the test if it is asked."""
    window.open_profile(profile.id)
    run_all(qtbot, window, context)
    assert all(r.ips == ["10.0.14.10"] for r in window.workspace.results.results)
