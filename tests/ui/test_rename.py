"""Data and shortcuts from before the application was renamed from WAF DNS Inspector."""

import json
import re
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest
from PySide6.QtWidgets import QLabel

from dns_inspector import APP_NAME, FORMER_NAME, TAGLINE
from dns_inspector import main as app_main
from dns_inspector.app import AppContext
from dns_inspector.core.errors import StorageError
from dns_inspector.platform import desktop_path
from dns_inspector.services import storage_migration
from dns_inspector.services.storage_migration import copy_storage
from dns_inspector.services.storage_service import StorageService
from tests.ui.test_app import answer_dialog, press

ROOT = Path(__file__).resolve().parents[2]


def fill(root, name="Example"):
    storage = StorageService(root, remember_location=False)
    AppContext(storage).profiles.create(name)
    storage.settings.values.theme = "dark"
    storage.settings.save()
    storage.db.backup()
    storage.close()
    (root / "exports" / "Example").mkdir()
    (root / "exports" / "Example" / "report.txt").write_text("report", "utf-8")
    (root / "notes.txt").write_text("the user's own file", "utf-8")
    return root


def snapshot(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def names(root):
    with closing(sqlite3.connect(root / "data" / "inspector.db")) as db:
        return [name for (name,) in db.execute("SELECT name FROM profiles")]


@pytest.fixture
def former(tmp_path):
    return fill(tmp_path / "Desktop" / FORMER_NAME)


@pytest.fixture
def target(tmp_path):
    return tmp_path / "Desktop" / APP_NAME


def write_former_pointer(folder):
    pointer = desktop_path._pointer_file(FORMER_NAME)
    pointer.parent.mkdir(parents=True)
    pointer.write_text(json.dumps({"storage_dir": str(folder)}), "utf-8")
    return pointer


def copy_and_wait(dialog):
    press("Copy to New Folder")(dialog)
    dialog.reject()  # closing the window does not stop a copy halfway
    assert dialog.isVisible()


# -- the choice at the start --------------------------------------------------------------


def test_copy_keeps_everything_and_the_earlier_folder(qapp, former, target, pointer_file):
    before = snapshot(former)
    old_pointer = write_former_pointer(former)
    pointer_before = old_pointer.read_bytes()
    said = answer_dialog(copy_and_wait)
    storage = app_main.open_storage(None)
    assert storage.layout.root == target
    assert storage.settings.values.theme == "dark"
    storage.close()
    assert any(str(former) in text for text in said) and any(str(target) in text for text in said)
    assert snapshot(former) == before
    assert old_pointer.read_bytes() == pointer_before
    copied = snapshot(target)
    kept = {p for p in before if p.parts[0] in ("exports", "backups") or len(p.parts) == 1}
    assert len(kept) >= 4
    assert all(copied[p] == before[p] for p in kept)
    assert names(target) == ["Example"]
    assert len(list((target / "backups").glob("*_before-rename.db"))) == 1
    assert desktop_path.load_storage_choice() == target
    assert [p.name for p in target.parent.iterdir() if "copying" in p.name] == []
    app_main.open_storage(None).close()  # would hang on a dialog if it asked again


def test_keep_the_earlier_folder(qapp, former, target, pointer_file):
    answer_dialog(press("Use Earlier Folder"))
    storage = app_main.open_storage(None)
    assert storage.layout.root == former
    storage.close()
    assert not target.exists()
    app_main.open_storage(None).close()
    assert desktop_path.load_storage_choice() == former


def test_closing_the_question_changes_nothing(qapp, former, target, pointer_file):
    before = snapshot(former)
    answer_dialog(lambda dialog: dialog.reject())
    assert app_main.open_storage(None) is None
    assert snapshot(former) == before
    assert not target.exists() and not pointer_file.exists()


def test_two_folders_with_data_are_never_merged(qapp, former, target, pointer_file):
    fill(target, "Newer")
    before = snapshot(former)
    said = answer_dialog(press("Use New Folder"))
    storage = app_main.open_storage(None)
    assert storage.layout.root == target
    storage.close()
    assert any("Nothing is copied" in text for text in said)
    assert names(target) == ["Newer"] and snapshot(former) == before


def test_folder_with_the_users_own_name_is_used_without_copying(qapp, tmp_path, pointer_file):
    own = fill(tmp_path / "Customer data")
    write_former_pointer(own)
    storage = app_main.open_storage(None)
    assert storage.layout.root == own
    storage.close()
    assert desktop_path.load_storage_choice() == own


def test_missing_earlier_folder_is_reported(qapp, tmp_path, pointer_file):
    write_former_pointer(tmp_path / "unplugged" / FORMER_NAME)
    said = answer_dialog(press("Cancel"))
    assert app_main.open_storage(None) is None
    assert any("not connected" in text for text in said)
    assert not pointer_file.exists()


def test_failed_copy_offers_the_earlier_folder(qapp, qtbot, former, target, pointer_file):
    target.mkdir()
    (target / "mine.txt").write_text("keep", "utf-8")

    def act(dialog):
        press("Copy to New Folder")(dialog)
        qtbot.waitUntil(lambda: dialog._message.isVisible())
        assert "already contains files" in dialog._message.text.text()
        press("Use Earlier Folder")(dialog)

    answer_dialog(act)
    storage = app_main.open_storage(None)
    assert storage.layout.root == former
    storage.close()
    assert [p.name for p in target.iterdir()] == ["mine.txt"]


# -- the copy -------------------------------------------------------------------------------


def test_copy_is_refused_while_the_earlier_version_is_open(former, target):
    running = StorageService(former, remember_location=False)
    with pytest.raises(StorageError, match="already open"):
        copy_storage(former, target)
    running.close()
    assert not target.exists()


@pytest.mark.parametrize("fault", ["disk full", "changed file", "damaged database"])
def test_failed_copy_leaves_nothing_behind(former, target, monkeypatch, fault):
    if fault == "disk full":

        def fail(*_, **__):
            raise OSError(28, "No space left on device")

        monkeypatch.setattr(storage_migration.shutil, "copytree", fail)
    elif fault == "changed file":
        real = shutil.copytree

        def spoil(source, copy, *args, **options):  # copytree calls itself for each folder
            real(source, copy, *args, **options)
            if (copied := Path(copy) / "notes.txt").exists():
                copied.write_text("spoiled", "utf-8")

        monkeypatch.setattr(storage_migration.shutil, "copytree", spoil)
    else:
        (former / "data" / "inspector.db").write_bytes(b"not a database" * 100)
    before = snapshot(former)
    with pytest.raises(StorageError):
        copy_storage(former, target)
    assert snapshot(former) == before
    assert [p.name for p in former.parent.iterdir()] == [FORMER_NAME]


# -- name and launchers -----------------------------------------------------------------------


def test_name_in_the_window(window):
    texts = {w.text() for w in window.findChildren(QLabel)}
    assert window.windowTitle() == APP_NAME == "DNS Inspector"
    assert TAGLINE in texts and not any(FORMER_NAME in text for text in texts)


def test_former_package_still_starts_the_application():
    done = subprocess.run(
        [sys.executable, "-m", "waf_dns_inspector", "--version"],
        capture_output=True, text=True, timeout=60, cwd=ROOT / "src",
    )  # fmt: skip
    assert done.returncode == 0, done.stderr


def test_former_name_is_only_used_for_compatibility():
    allowed = {
        "src/dns_inspector/__init__.py",
        "scripts/windows/build.ps1",
        "scripts/install_shortcut.ps1",
    }
    allowed |= {"scripts/macos/common.sh"}
    found = set()
    for folder in ("src", "scripts", "packaging"):
        for path in (ROOT / folder).rglob("*"):
            if path.suffix in {".py", ".ps1", ".sh", ".command", ".iss", ".spec"}:
                text = path.read_text("utf-8")
                if re.search(r"WAF.DNS.Inspector", text, re.IGNORECASE):
                    found.add(path.relative_to(ROOT).as_posix())
    assert found == allowed
