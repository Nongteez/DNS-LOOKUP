"""Startup problems, the diagnostic log and the self-check of packaged builds."""

import os
import subprocess
import sys

import pytest

from dns_inspector import __version__
from dns_inspector import main as app_main
from dns_inspector.core.errors import StorageError
from dns_inspector.platform import desktop_path, system_info
from dns_inspector.services.export_service import ExportFormat, ExportService
from dns_inspector.services.reports import dns_report
from dns_inspector.services.storage_service import StorageService
from dns_inspector.storage.database import Database, load_migrations, needs_upgrade
from dns_inspector.storage.layout import StorageLayout
from dns_inspector.ui.dialogs.storage_dialog import StorageDialog
from tests.ui.test_app import answer_dialog, press, run_all


@pytest.fixture
def denied(tmp_path, monkeypatch):
    """The Desktop refuses access, as macOS does when the user declines."""
    desktop = tmp_path / "Desktop"
    real_mkdir, real_is_file = type(desktop).mkdir, type(desktop).is_file

    def refuse(real):
        def call(path, *args, **options):
            if path.is_relative_to(desktop):
                raise PermissionError(1, "Operation not permitted")
            return real(path, *args, **options)

        return call

    monkeypatch.setattr(type(desktop), "mkdir", refuse(real_mkdir))
    monkeypatch.setattr(type(desktop), "is_file", refuse(real_is_file))
    fallback = tmp_path / "Application Support" / "DNS Inspector"
    monkeypatch.setattr(app_main, "fallback_storage_dir", lambda: fallback)
    return desktop, fallback


def test_refused_desktop_offers_another_folder(qapp, denied, monkeypatch):
    desktop, fallback = denied
    monkeypatch.setattr(sys, "platform", "darwin")
    seen = []

    def second(dialog):
        assert isinstance(dialog, StorageDialog) and dialog.path == fallback
        press("Use this folder")(dialog)

    def problem(dialog):
        answer_dialog(second)
        press("Close")(dialog)

    def first(dialog):
        assert dialog.path == desktop / "DNS Inspector"
        seen.append(answer_dialog(problem))
        press("Use this folder")(dialog)

    answer_dialog(first)
    storage = app_main.open_storage(None)
    storage.close()
    assert any("System Settings" in text for text in seen[0])
    assert StorageLayout(fallback).has_data() and not desktop.exists()
    assert desktop_path.load_storage_choice() == fallback


def test_no_access_counts_as_no_data(denied):
    desktop, _ = denied
    layout = StorageLayout(desktop / "DNS Inspector")
    assert not layout.has_data() and not needs_upgrade(layout.database)


def test_storage_opens_when_the_choice_cannot_be_remembered(qapp, tmp_path, monkeypatch):
    def fail(path):
        raise PermissionError(13, "denied")

    monkeypatch.setattr(app_main, "save_storage_choice", fail)
    answer_dialog(press("Use this folder"))
    storage = app_main.open_storage(None)
    assert storage is not None
    storage.close()


def test_startup_failure_is_written_and_explained(qapp, pointer_file):
    said = answer_dialog(press("Close"))
    app_main._startup_failed(RuntimeError("no display"), quiet=False)
    path = desktop_path.startup_log()
    assert path.parent == pointer_file.parent and any(str(path) in text for text in said)
    first = path.read_text("utf-8")
    assert __version__ in first and "no display" in first
    app_main._startup_failed(RuntimeError("no display"), quiet=True)
    assert path.stat().st_size == len(path.read_bytes()) and path.read_text("utf-8") == first


def test_log_tells_the_story_without_customer_data(qtbot, window, context, profile, tmp_path):
    window.open_profile(profile.id)
    run_all(qtbot, window, context)
    session = context.history.list(profile.id)[0]
    config = context.analyses.presets("radware_cwaf")[0]
    context.analyses.apply(session.id, config)
    blocked = tmp_path / "file"
    blocked.write_text("")
    report = dns_report(session, context.history.results(session.id))
    with pytest.raises(Exception, match="could not be written"):
        ExportService().export(blocked, ExportFormat.CSV, report)
    text = (context.storage.layout.logs / "app.log").read_text("utf-8")
    for part in (
        f"DNS Inspector {__version__} (source)", "Database created, version 3",
        "Inspection started: 6 lookups", "Inspection ended: COMPLETED, 6 results",
        "Analysis radware_cwaf stored for 6 lookups", "Export to csv failed",
    ):  # fmt: skip
        assert part in text
    for private in ("example.com", "10.0.14", profile.name):
        assert private not in text


def test_database_update_and_failure_are_logged(tmp_path):
    layout = StorageLayout(tmp_path / "store")
    Database(layout.database, layout.backups, load_migrations()[:1]).close()
    StorageService(layout.root, remember_location=False).close()
    log = layout.logs / "app.log"
    assert "Updating the database from version 1" in log.read_text("utf-8")
    assert "Database updated, version 3" in log.read_text("utf-8")
    layout.database.write_bytes(b"not a database" * 100)
    with pytest.raises(StorageError):
        StorageService(layout.root, remember_location=False)
    assert "could not be opened" in log.read_text("utf-8")


def test_log_is_limited(tmp_path):
    storage = StorageService(tmp_path / "store", remember_location=False)
    handler = storage._log_handler
    assert handler.maxBytes == 1_000_000 and handler.backupCount == 3
    storage.close()


def test_package_names_its_revision(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert "unknown origin" in system_info.describe()
    (tmp_path / "build-info.json").write_text('{"revision": "abc1234"}')
    assert "(package abc1234)" in system_info.describe()


def test_self_check(tmp_path):
    """A process of its own, with a folder name that is neither short nor English."""
    root = tmp_path / "ข้อมูล DNS ทดสอบ é"
    environment = os.environ | {"QT_QPA_PLATFORM": "offscreen"}
    command = [sys.executable, "-m", "dns_inspector", "--self-check"]
    done = subprocess.run([*command, "--storage-dir", str(root)], env=environment, timeout=60)
    assert done.returncode == 0
    assert "Self-check passed" in (root / "logs" / "app.log").read_text("utf-8")
    refused = subprocess.run(command, env=environment, capture_output=True, timeout=60)
    assert refused.returncode == 2 and b"--storage-dir" in refused.stderr
