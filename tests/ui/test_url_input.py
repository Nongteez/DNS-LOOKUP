"""The option, the fourth count and the review of the domain list."""

import pytest
from PySide6.QtCore import QPoint, Qt

from dns_inspector.ui.dialogs.import_dialog import ImportDialog
from dns_inspector.ui.dialogs.review_dialog import ReviewDialog
from dns_inspector.ui.themes.theme import theme
from tests.ui.test_app import run_all
from tests.ui.test_configuration_design import drop, files
from tests.ui.test_resolvers import choose, lab, page, row  # noqa: F401

THREE = "https://example.com/login\nhttps://example.com/admin\nexample.com"


def rows(dialog):
    model = dialog.model
    return [
        tuple(model.index(r, c).data() for c in range(model.columnCount()))
        for r in range(model.rowCount())
    ]


def test_counts_plan_and_preview(page, runner):  # noqa: F811
    choose(page, "System default", "Lab")
    page.domains.setPlainText(THREE)
    assert page.domain_stats.text() == "1 Domain, 2 Duplicates, 0 Invalid, 2 Normalized"
    assert page.overview["Planned lookups"].text() == "2"
    assert page.domains.toPlainText() == THREE
    text = "\n".join(page.preview.commands)
    assert "example.com" in text and "http" not in text and "login" not in text
    page.dedupe.setChecked(False)
    assert page.domain_stats.text() == "1 Domain, 2 Duplicates, 0 Invalid, 2 Normalized"
    assert page.overview["Planned lookups"].text() == "6"
    page.normalize.setChecked(False)
    assert page.domain_stats.text() == "1 Domain, 0 Duplicates, 2 Invalid, 0 Normalized"
    assert "enter only the host name" in page.domain_issue.text()
    assert page.domains.toPlainText() == THREE and runner.calls == []


def test_choice_belongs_to_the_profile(
    qtbot,
    window,
    context,
    runner,
    page,  # noqa: F811
    profile,
    monkeypatch,
):
    questions = []

    def agree(_parent, title, *_args, **_options):
        questions.append(title)
        return True

    monkeypatch.setattr("dns_inspector.ui.pages.workspace_page.confirm", agree)
    assert page.normalize.text() == "Automatically normalize URLs" and page.normalize.isChecked()
    page.domains.setPlainText(THREE)
    page.normalize.setChecked(False)
    run_all(qtbot, window, context)
    assert runner.domains == ["example.com"]
    assert questions == ["Some lines are not valid domains"]
    window.open_profile(context.profiles.create("Other").id)
    assert page.normalize.isChecked()
    window.open_profile(profile.id)
    assert not page.normalize.isChecked() and page.domains.toPlainText() == THREE
    page.normalize.setChecked(True)
    page.dedupe.setChecked(False)
    run_all(qtbot, window, context)
    assert runner.domains == ["example.com"] * 4 and len(questions) == 1
    assert len(window.workspace.results.dns.model.results) == 3


def test_review(qtbot, window, page, monkeypatch):  # noqa: F811
    shown = []
    monkeypatch.setattr(ReviewDialog, "exec", lambda dialog: shown.append(rows(dialog)))
    page.domains.setPlainText("plain.example.com")
    assert page.review_button.isHidden()
    page.domains.setPlainText(f"{THREE}\nftp://example.com\nhttps://api.example.com:8443/users")
    assert not page.review_button.isHidden()
    page.review_button.click()
    assert shown == [[
        ("1", "https://example.com/login", "example.com", "Normalized"),
        ("2", "https://example.com/admin", "example.com", "Duplicate, normalized"),
        ("3", "example.com", "example.com", "Duplicate"),
        ("4", "ftp://example.com", "—", "Only http:// and https:// addresses are supported"),
        ("5", "https://api.example.com:8443/users", "api.example.com", "Normalized"),
    ]]  # fmt: skip


@pytest.mark.parametrize("normalize", [True, False])
@pytest.mark.parametrize("extension", ["csv", "txt"])
def test_dropped_file(qtbot, page, tmp_path, monkeypatch, normalize, extension):  # noqa: F811
    status = []

    def accept(dialog):
        qtbot.waitUntil(dialog.import_button.isEnabled)
        status.append(dialog.status.text())
        return 1

    monkeypatch.setattr(ImportDialog, "exec", accept)
    path = tmp_path / f"hosts.{extension}"
    path.write_text(THREE, "utf-8")
    page.domains.setPlainText("")
    page.normalize.setChecked(normalize)
    drop(page.drop_area, files(path))
    assert page.domains.toPlainText().endswith("example.com")
    assert ("2 duplicates" in status[0]) == normalize
    count = page.domain_stats.chips["normalized"].accessibleName()
    assert count == ("2 Normalized" if normalize else "0 Normalized")


@pytest.mark.parametrize("mode", ["light", "dark"])
@pytest.mark.parametrize("size", [(1000, 640), (1366, 768), (1920, 1040)])
def test_layout(qtbot, window, page, size, mode):  # noqa: F811
    theme().apply(mode)
    window.resize(*size)
    lines = [f"https://h{i}.example.com/x" for i in range(9000)] + ["bad one"] * 1000
    page.domains.setPlainText("\n".join(lines))
    page._analyze()
    chips = list(page.domain_stats.chips.values())
    qtbot.waitUntil(lambda: all(c.width() >= c.sizeHint().width() for c in chips))
    right = page.domains.mapTo(page, QPoint(page.domains.width(), 0)).x()
    for widget in (*chips, page.normalize, page.dedupe):
        assert widget.isVisible() and widget.mapTo(page, QPoint(widget.width(), 0)).x() <= right
    places = [c.mapTo(page, QPoint(0, 0)) for c in chips]
    assert len({(p.x(), p.y()) for p in places}) == 4
    assert page.domains.height() >= 200
    assert chips[3]._number.property("ink") == "info"


def test_reasons_are_not_cut_off(qtbot, window, page):  # noqa: F811
    page.domains.setPlainText(
        "https://a:b@example.com\nexample.com:x\nhttps://a b\nftp://x.example.com"
    )
    dialog = ReviewDialog(window, page.entries, remove_duplicates=True)
    qtbot.addWidget(dialog)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    dialog.show()
    assert dialog.model.rowCount() == 4
    needed = dialog.table.sizeHintForColumn(3)
    qtbot.waitUntil(lambda: dialog.table.columnWidth(3) >= needed)


def test_keyboard(qtbot, page):  # noqa: F811
    page.domains.setPlainText(THREE)
    page.normalize.setFocus()
    qtbot.keyClick(page.normalize, Qt.Key.Key_Space)
    assert not page.normalize.isChecked()
    assert page.normalize.nextInFocusChain() is page.dedupe
