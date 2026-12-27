"""Backups of the Hosts file: exact bytes, details, and only files in the managed folder."""

import hashlib
import json
import os
from dataclasses import replace

import pytest

from dns_inspector.core.errors import AppError
from dns_inspector.models.hosts_backup import BackupKind, Integrity
from dns_inspector.platform import hosts_file, hosts_writer
from dns_inspector.platform.hosts_writer import WriteResult
from dns_inspector.services.hosts_service import HostsService, version_of

DATA = (
    "\ufeff192.0.2.1 a.example.com # ทดสอบ\r\n# 192.0.2.2 b.example.com\n\nnonsense x\r\n".encode()
)


@pytest.fixture
def service(tmp_path, hosts_path):
    hosts_path.write_bytes(DATA)
    return HostsService(lambda: tmp_path / "Sicherung ü" / "backups")


def details(service, backup):
    return service.backups.path(backup).with_suffix(".json")


def test_a_backup_is_exact_and_described(service, hosts_path):
    made = service.backup()
    path = service.backups.path(made)
    assert path.read_bytes() == DATA and path.parent.name == "hosts"
    assert (made.total, made.active, made.commented, made.size) == (2, 1, 1, len(DATA))
    assert made.kind is BackupKind.MANUAL and made.integrity is Integrity.VERIFIED
    assert made.source == str(hosts_path) and made.system == "Test system"
    assert made.checksum == hashlib.sha256(DATA).hexdigest()
    again = HostsService(lambda: service.backups.folder.parent)  # a new start of the application
    assert again.backups.list() == [made]


def test_names_are_unique_and_the_newest_comes_first(service):
    made = [service.backup(kind) for kind in (BackupKind.MANUAL, BackupKind.AUTO) * 4]
    assert len({b.name for b in made}) == 8
    names = [b.name for b in service.backups.list()]
    assert names == sorted(names, reverse=True) and names[0] == made[-1].name


def test_nothing_is_invented_for_older_backups(service):
    made = service.backup()
    details(service, made).unlink()
    old = service.backups.list()[0]
    assert old.kind is BackupKind.UNKNOWN and old.integrity is Integrity.UNRECORDED
    assert (old.source, old.system) == ("", "") and old.total == 2
    assert old.created[:19] == made.created[:19]  # from the name of the file
    other = service.backups.folder / "copy.txt"
    other.write_bytes(DATA)
    unknown = service.backups.list()[-1]
    assert unknown.name == "copy.txt" and unknown.created == ""


@pytest.mark.parametrize("text", ["", "{", "[]", '{"type": 5, "created": "x", "sha256": 1}'])
def test_damaged_details_do_not_hide_a_backup(service, text):
    made = service.backup()
    details(service, made).write_text(text, "utf-8")
    assert [b.kind for b in service.backups.list()] == [BackupKind.UNKNOWN]


def test_a_changed_backup_is_not_restored(service, hosts_path):
    made = service.backup()
    service.backups.path(made).write_bytes(b"192.0.2.66 evil.example.com\n")
    assert service.backups.list()[0].integrity is Integrity.CHANGED
    with pytest.raises(AppError, match="changed after"):
        service.restore(made, version_of(service.read()))
    assert hosts_path.read_bytes() == DATA
    assert "evil" in service.backups.content(made)[0].text  # but it can be looked at


def test_missing_and_unreadable_backups(service, monkeypatch):
    made = service.backup()
    service.backups.path(made).unlink()
    for action in (service.backups.content, service.backups.verified, service.reveal):
        with pytest.raises(AppError, match="no longer exists"):
            action(made)
    assert service.backups.list() == []
    monkeypatch.setattr("dns_inspector.services.hosts_backups.MAX_BYTES", 5)
    (service.backups.folder / "large.txt").write_bytes(DATA)
    large = service.backups.list()[0]
    assert large.integrity is Integrity.UNREADABLE and large.total is None


def test_delete_removes_one_backup_and_its_details(service, hosts_path):
    first, second = service.backup(), service.backup()
    service.backups.delete(first)
    assert service.backups.list() == [second] and details(service, second).exists()
    assert not details(service, first).exists() and hosts_path.read_bytes() == DATA
    service.backups.delete(first)  # it is gone already


@pytest.mark.parametrize("name", ["../../etc/hosts", "..\\x.txt", "hosts", "sub/a.txt", "a.json"])
def test_only_files_in_the_backup_folder_are_touched(service, hosts_path, name):
    made = replace(service.backup(), name=name)
    for action in (service.backups.delete, service.backups.verified, service.reveal):
        with pytest.raises(AppError, match="not a backup"):
            action(made)
    absolute = replace(made, name=str(hosts_path))
    with pytest.raises(AppError, match="not a backup"):
        service.backups.delete(absolute)
    assert hosts_path.read_bytes() == DATA


def test_a_link_to_the_hosts_file_is_not_a_backup(service, hosts_path):
    made = service.backup()
    path = service.backups.path(made)
    path.unlink()
    os.link(hosts_path, path)
    with pytest.raises(AppError, match="not a backup"):
        service.backups.delete(made)
    assert hosts_path.read_bytes() == DATA


def test_export(service, tmp_path, hosts_path):
    made = service.backup()
    target = service.backups.export(made, tmp_path / "ส่งออก.txt")
    assert target.read_bytes() == DATA
    with pytest.raises(AppError, match="outside"):
        service.backups.export(made, service.backups.folder / "x.txt")
    with pytest.raises(AppError, match="Restore"):
        service.backups.export(made, hosts_path)
    with pytest.raises(AppError, match="exported"):
        service.backups.export(made, tmp_path / "missing" / "x.txt")


def test_restore_writes_exact_bytes_after_a_backup(service, hosts_path):
    made = service.backup()
    hosts_path.write_bytes(b"new\n")
    done = service.restore(made, version_of(service.read()))
    assert hosts_path.read_bytes() == DATA == done.snapshot.source.data
    assert done.backup.kind is BackupKind.PRE_RESTORE
    assert service.backups.verified(done.backup) == b"new\n"
    assert service.backups.verified(made) == DATA


def test_restore_stops_after_an_external_change(service, hosts_path):
    made, version = service.backup(), version_of(service.read())
    hosts_path.write_bytes(b"theirs\n")
    with pytest.raises(AppError, match="not restored"):
        service.restore(made, version)
    assert hosts_path.read_bytes() == b"theirs\n" and service.backups.list() == [made]


@pytest.mark.parametrize("result", [WriteResult.CANCELLED, WriteResult.DENIED])
def test_a_restore_without_rights(service, hosts_path, monkeypatch, result):
    made = service.backup()
    hosts_path.write_bytes(b"new\n")
    monkeypatch.setattr(hosts_file, "is_writable", lambda _: False)
    monkeypatch.setattr(hosts_writer, "write_elevated", lambda *_: result)
    if result is WriteResult.CANCELLED:
        assert service.restore(made, version_of(service.read())) is None
        assert service.backups.list() == [made]
    else:
        with pytest.raises(AppError, match="not restored"):
            service.restore(made, version_of(service.read()))
    assert hosts_path.read_bytes() == b"new\n"


def test_a_backup_without_details_is_not_kept(service, monkeypatch):
    def fail(*_, **__):
        raise OSError(28, "No space left")

    monkeypatch.setattr(json, "dumps", fail)
    with pytest.raises(AppError, match="No space left"):
        service.backup()
    assert list(service.backups.folder.iterdir()) == []


def test_reveal_selects_the_backup(service, monkeypatch):
    shown = []
    monkeypatch.setattr(hosts_file, "reveal", shown.append)
    made = service.backup()
    service.reveal(made)
    assert shown == [service.backups.path(made)]
