"""First launch, remembered location, data updates, menus and the remaining page actions."""

from datetime import datetime

import pytest
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QAction, QDropEvent
from PySide6.QtWidgets import QApplication, QFileDialog, QWidget

from dns_inspector import main as app_main
from dns_inspector.core.errors import StorageError
from dns_inspector.platform import desktop_path
from dns_inspector.services.storage_service import StorageService
from dns_inspector.storage.database import Database, load_migrations
from dns_inspector.ui import commands
from dns_inspector.ui.dialogs.import_dialog import ImportDialog
from dns_inspector.ui.dialogs.storage_dialog import StorageDialog
from dns_inspector.ui.main_window import HISTORY
from dns_inspector.ui.themes.tokens import Size
from tests.ui.test_app import answer_dialog, press, run_all


@pytest.fixture
def desktop(tmp_path):
    return tmp_path / "Desktop" / "DNS Inspector"


def test_first_launch_asks_and_remembers(qapp, desktop, pointer_file):
    said = answer_dialog(press("Use this folder"))
    storage = app_main.open_storage(None)
    storage.close()
    assert any(str(desktop) in text for text in said)
    assert (desktop / "data" / "inspector.db").exists()
    assert desktop_path.load_storage_choice() == desktop
    again = app_main.open_storage(None)  # would hang on a dialog if it asked again
    assert again.layout.root == desktop
    again.close()


def test_first_launch_cancelled_creates_nothing(qapp, desktop, pointer_file):
    answer_dialog(lambda dialog: dialog.reject())
    assert app_main.open_storage(None) is None
    assert not desktop.exists() and not pointer_file.exists()


def test_first_launch_with_another_folder(qapp, desktop, tmp_path, monkeypatch):
    other = tmp_path / "elsewhere"
    other.mkdir()
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: str(other))

    def act(dialog):
        press("Choose another folder…")(dialog)
        assert dialog.path == other / "DNS Inspector"
        press("Use this folder")(dialog)

    answer_dialog(act)
    storage = app_main.open_storage(None)
    assert storage.layout.root == other / "DNS Inspector"
    storage.close()
    assert not desktop.exists()


def test_unusable_remembered_folder_asks_again(qapp, desktop, tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    desktop_path.save_storage_choice(blocker / "store")
    said = []

    def act(dialog):
        said.append(type(dialog))
        answer_dialog(press("Use this folder"))
        dialog.reject()

    answer_dialog(act)
    storage = app_main.open_storage(None)
    assert storage.layout.root == desktop and said[0] is not StorageDialog
    storage.close()


@pytest.mark.parametrize("text", ["", "{}", "[1]", '{"storage_dir": 5}', '{"storage_dir": "x"}'])
def test_damaged_pointer_file_counts_as_first_launch(pointer_file, text):
    pointer_file.parent.mkdir(parents=True)
    pointer_file.write_text(text)
    assert desktop_path.load_storage_choice() is None


def test_storage_dir_option_is_not_remembered(qapp, tmp_path, pointer_file):
    storage = app_main.open_storage(tmp_path / "given")
    storage.close()
    assert not pointer_file.exists()


def test_old_data_is_only_updated_with_consent(qapp, tmp_path):
    root = tmp_path / "store"
    path = root / "data" / "inspector.db"
    Database(path, root / "backups", load_migrations()[:1]).close()
    before = path.read_bytes()
    said = answer_dialog(press("Cancel"))
    assert app_main.open_storage(root) is None
    assert any("backup is saved" in text for text in said)
    assert not any("WAF" in text for text in said)  # that was about version 1
    assert path.read_bytes() == before and not (root / "backups").exists()
    answer_dialog(press("Update Data"))
    storage = app_main.open_storage(root)
    assert storage.db.version == load_migrations()[-1][0]
    assert len(list((root / "backups").glob("*before-migration.db"))) == 1
    storage.close()


def test_second_instance_is_refused(tmp_path):
    first = StorageService(tmp_path / "s", remember_location=False)
    with pytest.raises(StorageError, match="already open"):
        StorageService(tmp_path / "s", remember_location=False)
    first.close()


def test_daily_backup_once_per_day_and_pruned(tmp_path, context, profile):
    root, backups = context.storage.layout.root, context.storage.layout.backups
    context.storage.close()
    assert not list(backups.glob("*_auto.db"))  # there was no data at the first start
    for number in range(12):
        (backups / f"inspector_2020-01-{number + 1:02}_000000_000_auto.db").write_bytes(b"")
        (backups / f"inspector_2020-01-{number + 1:02}_000000_000_before-restore.db").touch()
    (backups / "inspector_2020-01-01_000000_000_manual.db").touch()
    for _ in range(2):
        storage = StorageService(root, remember_location=False)
        storage.close()
    today = datetime.now().strftime("%Y-%m-%d")
    assert len(list(backups.glob(f"inspector_{today}_*_auto.db"))) == 1
    assert len(list(backups.glob("*_auto.db"))) == 10
    assert len(list(backups.glob("*_before-restore.db"))) == 10
    assert len(list(backups.glob("*_manual.db"))) == 1


# -- page actions -----------------------------------------------------------------------


def test_dropped_file_opens_the_import(window, profile, tmp_path, monkeypatch):
    window.open_profile(profile.id)
    page = window.workspace.configuration
    path = tmp_path / "list.txt"
    path.write_text("new.example.com\n")
    opened = []
    monkeypatch.setattr(ImportDialog, "exec", lambda self: opened.append(self._path) or 0)

    def drop(*urls):
        data = QMimeData()
        data.setUrls([QUrl(u) for u in urls])
        event = QDropEvent(
            QPointF(5, 5), Qt.DropAction.CopyAction, data, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )  # fmt: skip
        page.domains.dropEvent(event)

    before = page.domains.toPlainText()
    drop(QUrl.fromLocalFile(str(path)).toString())
    assert opened == [path] and page.domains.toPlainText() == before
    drop("https://example.com/list.txt")
    assert len(opened) == 1  # a web address is never fetched


def test_copy_actions(qtbot, window, context, runner, profile, clipboard):
    runner.answers["h1.example.com"] = ["10.0.14.43", "10.0.15.21"]
    window.open_profile(profile.id)
    run_all(qtbot, window, context)
    page = window.workspace.results.dns
    page.table.selectRow(1)
    page.copy_ips()
    assert clipboard.text() == "10.0.14.43\n10.0.15.21"
    page.copy_rows()
    cells = clipboard.text().split("\t")
    assert cells[:4] == ["2", "h1.example.com", "System default", "Resolved"]
    page.table.setCurrentIndex(page.filter.index(0, 1))
    page.copy_cell()
    assert clipboard.text() == "h0.example.com"


def test_message_is_at_the_bottom_center(qtbot, window, profile):
    window.open_profile(profile.id)
    toast, root = window._toast, window.centralWidget()
    before = window.pages.geometry()
    window.notify("Saved Example.csv", "Open folder", str)
    for size in ((1000, 640), (1400, 900), (1101, 700)):
        window.resize(*size)
        QApplication.processEvents()
        place = toast.geometry()
        assert abs(place.left() - (root.width() - place.right() - 1)) <= 1
        assert root.height() - place.bottom() - 1 == 24
        assert root.childAt(place.center()) in (toast, *toast.findChildren(QWidget))
    window.resize(before.width() + Size.SIDEBAR, before.height())
    QApplication.processEvents()
    assert window.pages.geometry() == before  # the page does not make room for it


def test_message_is_dismissed(qtbot, window):
    toast = window._toast
    assert toast.DURATION_MS == toast._timer.interval() == 5000
    toast._timer.setInterval(400)
    window.notify("Saved one.csv", "Open folder", str)
    qtbot.wait(250)
    window.notify("Saved two.csv", "Open folder", str)
    assert toast._timer.remainingTime() > 300  # the time starts again
    assert toast._text.text() == "Saved two.csv"
    qtbot.waitUntil(lambda: not toast.isVisible(), timeout=2000)

    opened = []
    window.notify("Saved three.csv", "Open folder", lambda: opened.append(1))
    layout = toast.layout()
    assert layout.itemAt(layout.count() - 1).widget() is toast.close_button
    qtbot.mouseClick(toast.close_button, Qt.MouseButton.LeftButton)
    assert not toast.isVisible() and not toast._timer.isActive() and not opened
    window.notify("Saved four.csv", "Open folder", lambda: opened.append(1))
    toast._action.click()
    assert not toast.isVisible() and opened == [1]


# -- commands ---------------------------------------------------------------------------


def test_menu_bar_for_macos(window, profile):
    """The native menu bar only exists on macOS; here its content is checked."""
    bar = commands.build_menu_bar(window.commands())
    actions = {a.text(): a for m in bar.actions() for a in m.menu().actions()}
    assert [m.text() for m in bar.actions()] == ["File", "View", "Inspection"]
    roles = {text: a.menuRole() for text, a in actions.items()}
    assert roles["Settings…"] is QAction.MenuRole.PreferencesRole
    assert roles["Quit DNS Inspector"] is QAction.MenuRole.QuitRole
    assert roles["About DNS Inspector"] is QAction.MenuRole.AboutRole
    assert roles["New Profile"] is QAction.MenuRole.NoRole
    actions["Inspection History"].trigger()
    assert window.pages.currentIndex() == HISTORY
    said = answer_dialog(press("Close"))
    actions["About DNS Inspector"].trigger()
    assert any("Version" in text for text in said)


def test_shortcuts_are_unique(window):
    keys = [k for c in window.commands() for k in c.keys]
    assert len(keys) == len(set(keys))
