import sqlite3
from contextlib import closing

import pytest

from waf_dns_inspector.core.errors import StorageError, ValidationError
from waf_dns_inspector.models.inspection import InspectionSession, SessionStatus
from waf_dns_inspector.models.lookup_result import LookupResult, WafStatus
from waf_dns_inspector.models.profile import ExecutionSettings
from waf_dns_inspector.models.resolver import (
    AddressUse,
    DnsConfig,
    DnsMode,
    Resolver,
    ResolverChoice,
)
from waf_dns_inspector.services.history_service import HistoryService
from waf_dns_inspector.services.profile_service import ProfileService
from waf_dns_inspector.services.storage_service import StorageService
from waf_dns_inspector.storage.database import Database, load_migrations, needs_upgrade
from waf_dns_inspector.storage.repositories import ProfileRepository, SessionRepository


@pytest.fixture
def service(profiles, sessions):
    return ProfileService(profiles, sessions)


def test_profile_survives_restart(tmp_path):
    path = tmp_path / "data" / "i.db"
    first = Database(path, tmp_path / "b")
    service = ProfileService(ProfileRepository(first), SessionRepository(first))
    profile = service.create("Example WAF")
    profile.domain_text = "A.example.com\nbad entry\na.example.com"
    profile.subnet_text = "10.0.14.0/24 Main\nbroken"
    profile.dns = DnsConfig(
        DnsMode.COMPARE,
        (
            ResolverChoice(),
            ResolverChoice(
                Resolver("custom:1", "Lab", "192.0.2.53", "192.0.2.54"), AddressUse.BOTH
            ),
        ),
    )
    profile.settings = ExecutionSettings(250, 9, 4, 2, 500)
    service.save(profile)
    first.close()
    second = Database(path, tmp_path / "b")
    loaded = ProfileRepository(second).get(profile.id)
    second.close()
    assert loaded == profile
    assert (loaded.domain_count, loaded.subnet_count) == (1, 1)


def test_names_are_unique_ignoring_case(service):
    one = service.create("Alpha")
    two = service.create("Beta")
    with pytest.raises(ValidationError):
        service.create("ALPHA")
    with pytest.raises(ValidationError):
        service.rename(two.id, "alpha")
    assert service.rename(one.id, "ALPHA").name == "ALPHA"
    assert [service.duplicate(one.id).name for _ in range(2)] == ["ALPHA copy", "ALPHA copy 2"]


def test_search_sort_and_sql_text(service):
    for name in ("b", "A", "Robert'); DROP TABLE profiles;--"):
        service.create(name)
    assert [o.profile.name for o in service.overview(sort="Name")][:2] == ["A", "b"]
    assert len(service.overview("robert')")) == 1


def make_session(profile_id, sid="s1", started="2026-01-01T00:00:00+00:00"):
    return InspectionSession(
        sid, profile_id, "P", started, [], [], DnsConfig(), ExecutionSettings()
    )


def test_delete_profile_removes_history(service, sessions):
    profile = service.create("P")
    sessions.create(make_session(profile.id), [LookupResult(0, "a", "a.example.com")])
    service.delete(profile.id)
    assert sessions.list() == [] and sessions.results("s1") == []


def test_interrupted_session_is_closed(service, sessions):
    profile = service.create("P")
    done = LookupResult(0, "a", "a.example.com", waf_status=WafStatus.MATCHED)
    sessions.create(make_session(profile.id), [done, LookupResult(1, "b", "b.example.com")])
    history = HistoryService(sessions)
    assert history.recover_interrupted() == 1
    session = history.get("s1")
    assert session.status is SessionStatus.INTERRUPTED
    assert (session.summary.matched, session.summary.cancelled) == (1, 1)
    assert history.recover_interrupted() == 0


def test_migration_keeps_data_and_makes_backup(tmp_path):
    path, backups = tmp_path / "i.db", tmp_path / "b"
    first = Database(path, backups)
    ProfileService(ProfileRepository(first), SessionRepository(first)).create("Keep")
    first.close()
    newer = [*load_migrations(), (99, "ALTER TABLE profiles ADD COLUMN extra TEXT;")]
    second = Database(path, backups, newer)
    assert second.version == 99
    assert second.query("SELECT name, extra FROM profiles")[0]["name"] == "Keep"
    second.close()
    assert len(list(backups.glob("*before-migration.db"))) == 1
    with pytest.raises(StorageError, match="newer version"):
        Database(path, backups)


def test_version_1_data_is_read_correctly(tmp_path):
    """A 1.0 database: one optional server per profile and no resolver per result."""
    path, backups = tmp_path / "i.db", tmp_path / "b"
    old = Database(path, backups, load_migrations()[:1])
    custom = '{"mode":"custom","server":"192.0.2.53"}'
    settings = '{"query_delay_ms":0,"timeout_s":5,"workers":1,"retries":0,"retry_delay_ms":0}'
    summary = '{"total":1,"matched":1}'
    with old.transaction() as tx:
        tx.execute(
            "INSERT INTO profiles VALUES ('p','P','p','a.example.com','',?,?,1,0,'t','t')",
            (custom, settings),
        )
        for sid, dns in (("s1", custom), ("s2", '{"mode":"system","server":""}')):
            tx.execute(
                "INSERT INTO sessions VALUES (?,'p','P',NULL,?,'t','completed','[]','[]',?,?,?)",
                (sid, sid, dns, settings, summary),
            )
            tx.execute(
                "INSERT INTO results (session_id, position, original, domain, waf_status,"
                " dns_status) VALUES (?, 0, 'a', 'a.example.com', 'matched', 'resolved')",
                (sid,),
            )
    old.close()
    assert needs_upgrade(path)
    db = Database(path, backups)
    assert not needs_upgrade(path)
    assert ProfileRepository(db).get("p").dns.describe() == "Custom DNS (192.0.2.53)"
    sessions = SessionRepository(db)
    (first,), (second,) = sessions.results("s1"), sessions.results("s2")
    assert (first.resolver, first.requested_server) == ("Custom DNS", "192.0.2.53")
    assert (second.resolver, second.requested_server) == ("System default", "")
    assert [s.domain_count for s in sessions.list()] == [1, 1]
    db.close()
    assert len(list(backups.glob("*before-migration.db"))) == 1


def test_needs_upgrade_ignores_missing_and_foreign_files(tmp_path):
    assert not needs_upgrade(tmp_path / "none.db")
    (tmp_path / "x.db").write_text("no database")
    assert not needs_upgrade(tmp_path / "x.db")


def test_failed_migration_changes_nothing(tmp_path):
    path = tmp_path / "i.db"
    Database(path, tmp_path / "b").close()
    broken = [*load_migrations(), (99, "CREATE TABLE half (id); THIS IS NOT SQL;")]
    with pytest.raises(StorageError):
        Database(path, tmp_path / "b", broken)
    db = Database(path, tmp_path / "b")
    assert db.version == load_migrations()[-1][0]
    assert db.query("SELECT * FROM sqlite_master WHERE name = 'half'") == []
    db.close()


def test_transaction_rolls_back(db):
    with pytest.raises(RuntimeError), db.transaction() as tx:
        tx.execute("INSERT INTO profiles VALUES ('x', 'x', 'x', '', '', '{}', '{}', 0, 0, '', '')")
        raise RuntimeError
    assert db.query("SELECT * FROM profiles") == []


def test_backup_and_restore(db, service):
    service.create("Before")
    backup = db.backup()
    service.create("After")
    safety = db.restore(backup)
    assert [o.profile.name for o in service.overview()] == ["Before"]
    db.restore(safety)
    assert len(service.overview()) == 2


def test_restore_rejects_foreign_files(db, service, tmp_path):
    service.create("Keep")
    text = tmp_path / "x.db"
    text.write_text("hello " * 500)
    other = tmp_path / "other.db"
    with closing(sqlite3.connect(other)) as c:
        c.execute("CREATE TABLE t (id)")
    for bad in (text, other, tmp_path / "missing.db"):
        with pytest.raises(StorageError):
            db.restore(bad)
    assert len(service.overview()) == 1


def test_storage_folder_layout_lock_and_move(tmp_path):
    root = tmp_path / "WAF DNS Inspector"
    storage = StorageService(root, remember_location=False)
    assert {p.name for p in root.iterdir()} >= {"data", "exports", "logs", "backups"}
    with pytest.raises(StorageError, match="already open"):
        StorageService(root, remember_location=False)
    service = ProfileService(ProfileRepository(storage.db), SessionRepository(storage.db))
    service.create("Moves along")
    target = tmp_path / "elsewhere"
    storage.move_to(target)
    assert [o.profile.name for o in service.overview()] == ["Moves along"]
    service.create("Only new")
    storage.move_to(root)  # opens the untouched original
    assert [o.profile.name for o in service.overview()] == ["Moves along"]
    storage.close()


def test_unusable_storage_folder(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    with pytest.raises(StorageError, match="cannot be used"):
        StorageService(blocker / "sub", remember_location=False)


def test_damaged_settings_fall_back(tmp_path):
    storage = StorageService(tmp_path / "a", remember_location=False)
    storage.close()
    (tmp_path / "a" / "settings.json").write_text('{"theme": "pink", "hidden_columns": 4}')
    storage = StorageService(tmp_path / "a", remember_location=False)
    assert storage.settings.values.theme == "system"
    assert storage.settings.values.hidden_columns == []
    storage.close()


@pytest.mark.parametrize("dns_json", ["{}", "[]", "null", "{", '{"mode":"compare","choices":[{}]}'])
def test_damaged_row_gives_a_clear_error(tmp_path, dns_json):
    db = Database(tmp_path / "i.db", tmp_path / "b")
    repository = ProfileRepository(db)
    profile = ProfileService(repository, SessionRepository(db)).create("Example")
    with db.transaction() as tx:
        tx.execute("UPDATE profiles SET dns_json = ?", (dns_json,))
    with pytest.raises(StorageError, match="Restore a backup"):
        repository.get(profile.id)
    db.close()
