"""Import row, counts, duplicates, command preview and overview of the configuration."""

import sys
from pathlib import Path

import pytest
from openpyxl import Workbook
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDropEvent
from PySide6.QtWidgets import QApplication

from dns_inspector.core.dns_resolver import NslookupResolver
from dns_inspector.ui.components.command_preview import CommandPreview
from dns_inspector.ui.dialogs.import_dialog import ImportDialog
from dns_inspector.ui.themes.theme import theme
from tests.ui.test_app import run_all
from tests.ui.test_resolvers import choose, lab, page, row  # noqa: F401

COPY = Qt.DropAction.CopyAction
LEFT, NONE = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier


def files(*paths):
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
    return mime


def drag(area, mime):
    event = QDragEnterEvent(QPointF(5, 5), COPY, mime, LEFT, NONE)
    event.ignore()
    area.dragEnterEvent(event)
    return event.isAccepted()


def drop(area, mime):
    area.dropEvent(QDropEvent(QPointF(5, 5), COPY, mime, LEFT, NONE))


def sample(folder, name):
    path = folder / name
    if name.endswith(".xlsx"):
        book = Workbook()
        for value in ("Host", "a.example.com", "b.example.com"):
            book.active.append([value])
        book.save(path)
    else:
        path.write_text("a.example.com\nb.example.com\n", "utf-8")
    return path


# -- import row ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["hosts.xlsx", "hosts.csv", "HOSTS.TXT"])
def test_dropped_file_is_imported(qtbot, page, tmp_path, monkeypatch, name):  # noqa: F811
    def accept(dialog):
        qtbot.waitUntil(dialog.import_button.isEnabled)
        return 1

    monkeypatch.setattr(ImportDialog, "exec", accept)
    page.domains.setPlainText("")
    mime = files(sample(tmp_path, name))
    assert drag(page.drop_area, mime) and page.drop_area.property("active")
    drop(page.drop_area, mime)
    assert not page.drop_area.property("active")
    assert page.domains.toPlainText().split() == ["a.example.com", "b.example.com"]
    assert page.domain_stats.text() == "2 Domains, 0 Duplicates, 0 Invalid, 0 Normalized"


def test_other_drags_are_refused(page, tmp_path):  # noqa: F811
    seen = []
    page.drop_area.file_dropped.disconnect()
    page.drop_area.file_dropped.connect(seen.append)
    text = QMimeData()
    text.setText("a.example.com")
    web = QMimeData()
    web.setUrls([QUrl("https://example.com/hosts.csv")])
    two = files(tmp_path / "a.csv", tmp_path / "b.csv")
    for mime in (files(tmp_path / "hosts.pdf"), files(tmp_path / "hosts"), two, text, web):
        assert not drag(page.drop_area, mime) and not page.drop_area.property("active")
        drop(page.drop_area, mime)
    assert seen == []


def test_highlight_ends_when_the_file_leaves(page, tmp_path):  # noqa: F811
    drag(page.drop_area, files(tmp_path / "hosts.csv"))
    page.drop_area.dragLeaveEvent(QDragLeaveEvent())
    assert not page.drop_area.property("active")
    for extension in (".xlsx", ".csv", ".txt"):
        assert extension in page.drop_area.toolTip()


def test_editor_and_button_still_import(page, monkeypatch, tmp_path):  # noqa: F811
    seen = []
    monkeypatch.setattr(ImportDialog, "__init__", lambda _s, _p, path, *_a, **_k: seen.append(path))
    monkeypatch.setattr(ImportDialog, "exec", lambda _: 0)
    path = sample(tmp_path, "hosts.csv")
    drop(page.domains, files(path))
    monkeypatch.setattr(
        "dns_inspector.ui.pages.configuration_page.QFileDialog.getOpenFileName",
        lambda *_: (str(path), ""),
    )
    page.import_button.click()
    assert [Path(p) for p in seen] == [path, path]


@pytest.mark.parametrize("size", [(1000, 640), (1366, 768), (1920, 1040)])
@pytest.mark.parametrize("mode", ["light", "dark"])
def test_layout(qtbot, window, page, size, mode):  # noqa: F811
    theme().apply(mode)
    page.domains.setPlainText("\n".join(["a.example.com"] * 9000 + ["bad one"] * 1000))
    page._analyze()
    choose(page, *(r.resolver.name for r in page.resolvers.rows.values()))
    window.resize(*size)
    chips = page.domain_stats.chips.values()
    # Nested layouts settle over several rounds of events. Text that stays cut never passes.
    qtbot.waitUntil(lambda: all(c.width() >= c.sizeHint().width() for c in chips))
    assert window.minimumSizeHint().width() <= 1000 and window.width() == size[0]
    area, button, editor = page.drop_area, page.import_button, page.domains

    def span(w):
        left = w.mapTo(page, QPoint(0, 0)).x()
        return left, left + w.width()

    assert area.height() == button.height() and area.y() == button.y()
    assert span(area)[0] == span(editor)[0] and span(button)[1] == span(editor)[1]
    assert span(button)[0] - span(area)[1] == 8 and button.width() == button.sizeHint().width()
    assert area.width() > button.width() and editor.height() >= 200
    for chip in chips:
        assert span(chip)[1] <= span(editor)[1]
    for widget in (page.normalize, page.dedupe, page.review_button, page.clear_button):
        assert widget.width() >= widget.sizeHint().width()
    for item in page.resolvers.rows.values():
        assert item.height() == 44 and "…" not in item.name.text()
    assert window.workspace.run_button.isVisible()


# -- duplicates --------------------------------------------------------------------------------


def test_counts_and_marks_follow_the_input(page):  # noqa: F811
    text = "example.com\nportal.example.com\nEXAMPLE.com\nbad entry"
    page.domains.setPlainText(text)
    assert page.domain_stats.text() == "2 Domains, 1 Duplicate, 1 Invalid, 1 Normalized"
    assert page.domains._marks == [(4, "danger_soft"), (3, "warning_soft")]
    assert page.ready.text() == "2 domains ready to inspect"
    page.dedupe.setChecked(False)
    assert page.ready.text() == "3 domains ready to inspect, including 1 duplicate"
    assert page.domain_stats.text() == "2 Domains, 1 Duplicate, 1 Invalid, 1 Normalized"
    assert page.domains._marks == [(4, "danger_soft"), (3, "warning_soft")]
    assert page.domains.toPlainText() == text
    page.domains.setPlainText("")
    assert page.ready.text() == "No valid domain yet"


def test_choice_is_saved_and_used(qtbot, window, context, runner, page, profile):  # noqa: F811
    assert page.dedupe.isChecked()
    page.domains.setPlainText("a.example.com\nb.example.com\na.example.com")
    page.dedupe.setChecked(False)
    run_all(qtbot, window, context)
    assert len(runner.calls) == 3
    other = context.profiles.create("Other")
    window.open_profile(other.id)
    assert page.dedupe.isChecked()
    window.open_profile(profile.id)
    assert not page.dedupe.isChecked()
    assert page.domains.toPlainText() == "a.example.com\nb.example.com\na.example.com"
    page.dedupe.setChecked(True)
    run_all(qtbot, window, context)
    assert len(runner.calls) == 5


def test_repeated_domains_in_the_results(qtbot, window, context, page):  # noqa: F811
    page.domains.setPlainText("a.example.com\nb.example.com\na.example.com")
    page.dedupe.setChecked(False)
    choose(page, "System default", "Lab")
    run_all(qtbot, window, context)
    results = window.workspace.results
    results.show_module("dns_comparison")
    view = results.current_view
    assert view.metrics.values["Total Domains"].text() == "3"
    names = [view.table.model().index(i, 0).data() for i in range(3)]
    assert names == ["a.example.com", "b.example.com", "a.example.com (2)"]
    view.table.setCurrentIndex(view.table.model().index(2, 2))
    view.open_details()
    view.details.target_chosen.emit(1)
    shown = view.details.result  # the same occurrence, not the first one
    assert (shown.occurrence, shown.requested_server) == (2, "192.0.2.53")
    view.table.selectRow(2)
    view.copy_domains()
    assert QApplication.clipboard().text() == "a.example.com"  # without the number


@pytest.mark.parametrize(
    ("names", "once", "planned"),
    [
        (["System default"], True, 7),
        (["System default", "Lab"], True, 14),
        (["System default", "Lab"], False, 16),
        (["System default", "Lab", "Quad9", "OpenDNS", "Cloudflare"], True, 35),
    ],
)
def test_planned_lookups(page, names, once, planned):  # noqa: F811
    lines = [f"h{i}.example.com" for i in range(7)] + ["h0.example.com"]
    page.domains.setPlainText("\n".join(lines))
    page.dedupe.setChecked(once)
    choose(page, *names)
    values = {name: value.text() for name, value in page.overview.items()}
    expected = {"Domains": str(7 if once else 8), "DNS servers": str(len(names))}
    assert values == expected | {"Planned lookups": str(planned)}
    page.spins["query_delay_ms"].setValue(1000)
    page.spins["workers"].setValue(5)  # more workers do not shorten the delay
    assert f"at least {planned - 1}s" in page.estimate.text()
    page.spins["retries"].setValue(1)
    assert "Retries can add" in page.estimate.text()


# -- command preview -------------------------------------------------------------------------------


def test_preview_follows_the_configuration(qtbot, page, runner, clipboard):  # noqa: F811
    page.domains.setPlainText("bad entry\nfirst.example.com\nsecond.example.com")
    choose(page, "System default", "Google Public DNS")
    page.spins["timeout_s"].setValue(30)
    types = [""] if sys.platform == "win32" else [" -type=A", " -type=AAAA"]
    assert page.preview.commands == [
        f"nslookup -timeout=10 -retry=1{kind} first.example.com.{server}"
        for server in ("", " 8.8.8.8")
        for kind in types
    ]
    text = page.preview.text()
    assert "System default" in text and "Google Public DNS (8.8.8.8)" in text
    assert "second" not in text
    page.preview.copy_button.click()
    assert clipboard.text().split("\n") == page.preview.commands
    assert runner.calls == []


def test_preview_empty_states(page):  # noqa: F811
    page.domains.setPlainText("bad entry")
    assert "Add a valid domain" in page.preview.text()
    assert not page.preview.copy_button.isEnabled() and page.preview.commands == []
    page.domains.setPlainText("a.example.com")
    assert page.preview.copy_button.isEnabled()
    choose(page)
    assert "Select a DNS resolver" in page.preview.text()
    assert not page.preview.copy_button.isEnabled()


def test_preview_looks_like_the_platform(qtbot):
    looks = {}
    for system in ("win32", "darwin"):
        resolver = NslookupResolver(system=system, executable="nslookup", scoped_reader=list)
        shown = CommandPreview(windows=resolver.is_windows)
        qtbot.addWidget(shown)
        shown.show_commands([("Lab", resolver.preview("a.example.com", "192.0.2.53", 5))])
        looks[system] = shown.text().split("\n")
        assert all(c.startswith("nslookup ") for c in shown.commands)
    assert looks["win32"] == ["Lab", "nslookup -timeout=1 -retry=1 a.example.com. 192.0.2.53"]
    assert looks["darwin"][0] == "Lab" and len(looks["darwin"]) == 3
    assert looks["darwin"][1].startswith("nslookup ") and "-type=A " in looks["darwin"][1]


def test_long_preview_scrolls_and_short_one_does_not(window, page):  # noqa: F811
    screen = page.preview.screen_text
    QApplication.processEvents()
    assert screen.verticalScrollBar().maximum() == 0
    choose(page, *(r.resolver.name for r in page.resolvers.rows.values()))
    QApplication.processEvents()
    assert screen.height() == screen.MAX_HEIGHT and screen.verticalScrollBar().maximum() > 0


# -- query delay -----------------------------------------------------------------------------------


def test_query_delay_is_optional(window, context, page, profile):  # noqa: F811
    other = context.profiles.create("Other")
    assert other.settings.use_query_delay and other.settings.query_delay_ms == 1000
    page.domains.setPlainText("a.example.com\nb.example.com")
    spin, (title, _) = page.spins["query_delay_ms"], page._delay_row
    page.spins["query_delay_ms"].setValue(2500)
    assert page.use_delay.isChecked() and spin.isVisibleTo(page) and title.isVisibleTo(page)
    assert "query delay" in page.estimate.text()
    page.use_delay.setChecked(False)
    assert not spin.isVisibleTo(page) and not title.isVisibleTo(page)
    assert "query delay" not in page.estimate.text()
    assert page.flush()
    stored = context.profiles.get(profile.id).settings
    assert (stored.use_query_delay, stored.query_delay_ms) == (False, 2500)
    assert stored.query_interval_s == 0

    window.open_profile(other.id)
    assert page.use_delay.isChecked() and spin.isVisibleTo(page) and spin.value() == 1000
    window.open_profile(profile.id)
    assert not page.use_delay.isChecked() and not spin.isVisibleTo(page)
    page.use_delay.setChecked(True)
    assert spin.isVisibleTo(page) and spin.value() == 2500 and page.flush()
    assert context.profiles.get(profile.id).settings.query_interval_s == 2.5
