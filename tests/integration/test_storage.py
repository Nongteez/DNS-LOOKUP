import sqlite3
from contextlib import closing

import pytest

from dns_inspector.analysis.registry import rule_module
from dns_inspector.core.errors import StorageError, ValidationError
from dns_inspector.models.inspection import InspectionSession, SessionStatus
from dns_inspector.models.lookup_result import DnsStatus, LookupResult
from dns_inspector.models.profile import ExecutionSettings
from dns_inspector.models.resolver import (
    AddressUse,
    DnsConfig,
    DnsMode,
    Resolver,
    ResolverChoice,
)
from dns_inspector.services.history_service import HistoryService
from dns_inspector.services.profile_service import ProfileService
from dns_inspector.services.storage_service import StorageService
from dns_inspector.storage.database import Database, load_migrations, needs_upgrade
from dns_inspector.storage.repositories import (
    AnalysisRepository,
    ProfileRepository,
    SessionRepository,
)


def profile_service(db):
    return ProfileService(ProfileRepository(db), SessionRepository(db), AnalysisRepository(db))


def test_profile_survives_restart(tmp_path):
    path = tmp_path / "data" / "i.db"
    first = Database(path, tmp_path / "b")
    service = profile_service(first)
    profile = service.create("Example WAF")
    profile.domain_text = "A.example.com\nbad entry\na.example.com"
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
    assert loaded.domain_count == 1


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
    return InspectionSession(sid, profile_id, "P", started, [], DnsConfig(), ExecutionSettings())


def test_delete_profile_removes_history(service, sessions):
    profile = service.create("P")
    sessions.create(make_session(profile.id), [LookupResult(0, "a", "a.example.com")])
    service.delete(profile.id)
    assert sessions.list() == [] and sessions.results("s1") == []


def test_interrupted_session_is_closed(service, sessions):
    profile = service.create("P")
    done = LookupResult(0, "a", "a.example.com", dns_status=DnsStatus.RESOLVED)
    sessions.create(make_session(profile.id), [done, LookupResult(1, "b", "b.example.com")])
    history = HistoryService(sessions)
    assert history.recover_interrupted() == 1
    session = history.get("s1")
    assert session.status is SessionStatus.INTERRUPTED
    assert (session.summary.resolved, session.summary.cancelled) == (1, 1)
    assert history.recover_interrupted() == 0


def test_migration_keeps_data_and_makes_backup(tmp_path):
    path, backups = tmp_path / "i.db", tmp_path / "b"
    first = Database(path, backups)
    profile_service(first).create("Keep")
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


def write_version_2(path, backups):
    """The rows that version 1.1.0 stored: WAF subnets and WAF status with the DNS data."""
    old = Database(path, backups, load_migrations()[:2])
    subnets = '[{"network":"10.0.14.0/24","label":"Main"},{"network":"2001:db8::/48","label":""}]'
    dns = '{"mode":"single","choices":[]}'
    full = '{"total":4,"matched":1,"not_matched":0,"mixed":1,"unresolved":1,"error":1}'
    only = '{"total":1,"matched":0,"not_evaluated":1}'
    ips = '[{"ip":"10.0.14.1","subnet":"10.0.14.0/24","label":"Main"},{"ip":"192.0.2.9"}]'
    hit, plain = ips.split(",{")[0] + "]", '[{"ip":"192.0.2.9","subnet":null,"label":""}]'
    with old.transaction() as tx:
        for pid, text in (("p", "10.0.14.0/24 Main\nbroken 'line"), ("q", " \n")):
            tx.execute(
                "INSERT INTO profiles VALUES (?,?,?,'a.example.com',?,?,'{}',1,1,'t','t')",
                (pid, pid, pid, text, dns),
            )
        for sid, rules, summary in (("with", subnets, full), ("dns-only", "[]", only)):
            tx.execute(
                "INSERT INTO sessions VALUES (?,'p','P',NULL,?,'t2','completed','[]',?,?,'{}',?)",
                (sid, sid, rules, dns, summary),
            )
        rows = [
            ("with", 0, "matched", "resolved", hit),
            ("with", 1, "mixed", "resolved", ips),
            ("with", 2, "unresolved", "nxdomain", "[]"),
            ("with", 3, "error", "timeout", "[]"),
            ("dns-only", 0, "not_evaluated", "resolved", plain),
        ]
        tx.executemany(
            "INSERT INTO results (session_id, position, original, domain, waf_status, dns_status,"
            " ips_json, stdout) VALUES (?, ?, 'a', 'a.example.com', ?, ?, ?, 'raw output')",
            rows,
        )
    old.close()


def test_version_2_waf_data_becomes_an_analysis(tmp_path):
    path, backups = tmp_path / "i.db", tmp_path / "b"
    write_version_2(path, backups)
    db = Database(path, backups)
    analyses, sessions = AnalysisRepository(db), SessionRepository(db)
    (config,) = analyses.configurations("internal_waf", "p")
    assert config.values == {"addresses": "10.0.14.0/24 Main\nbroken 'line"}  # as typed
    assert analyses.configurations("internal_waf", "q") == []  # there was nothing to keep

    (analysis,) = analyses.list(["with"])
    assert analyses.list(["dns-only"]) == []  # it was never evaluated
    assert (analysis.config_id, analysis.created_at) == (config.id, "t2")
    assert analysis.values == {"addresses": "10.0.14.0/24  Main\n2001:db8::/48"}
    assert analysis.counts == {"matched": 1, "mixed": 1, "not_evaluated": 2}
    results = analyses.results(analysis.id)
    assert [r.status.value for r in results] == ["matched", "mixed", *["not_evaluated"] * 2]
    assert [(m.value, m.rule, m.label) for m in results[1].matches] == [
        ("10.0.14.1", "10.0.14.0/24", "Main"),
        ("192.0.2.9", None, ""),
    ]
    # The new engine comes to the same conclusion from the stored DNS answers.
    lookups = sessions.results("with")
    again = rule_module("internal_waf").analyze(lookups, analysis.values)
    assert [(r.status, r.matches) for r in again] == [(r.status, r.matches) for r in results]

    assert [r.ips for r in lookups] == [["10.0.14.1"], ["10.0.14.1", "192.0.2.9"], [], []]
    assert {r.stdout for r in lookups} == {"raw output"}
    summary = sessions.get("with").summary
    assert (summary.total, summary.resolved, summary.unresolved, summary.error) == (4, 2, 1, 1)
    assert sessions.get("dns-only").summary.resolved == 1
    assert db.query("PRAGMA foreign_key_check") == []
    db.close()
    (backup,) = backups.glob("*before-migration.db")
    with closing(sqlite3.connect(backup)) as c:  # the old data can always be restored
        assert c.execute("SELECT COUNT(*) FROM results WHERE waf_status = 'mixed'").fetchone()[0]


def contents(path):
    """Every row of every table, and how the tables were made."""
    with closing(sqlite3.connect(path)) as db:
        tables = dict(db.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table'"))
        return {
            n: (sql, db.execute(f'SELECT * FROM "{n}"').fetchall()) for n, sql in tables.items()
        }


@pytest.fixture
def version_3(tmp_path):
    """What the 1.2.0 test build stored: inspections, analyses, a logo and a resolver."""
    path, backups = tmp_path / "i.db", tmp_path / "b"
    write_version_2(path, backups)
    old = Database(path, backups, load_migrations()[:3])
    with old.transaction() as tx:
        values = '{"cnames":"*.waf.example.net","provider":"custom","logo":"0123456789abcdef"}'
        tx.execute(
            "INSERT INTO analysis_configs VALUES"
            " ('c','cloud_waf',NULL,'Mine','mine',?,'2026-12-25','2026-12-25')",
            (values,),
        )
        tx.execute(
            "INSERT INTO dns_presets VALUES ('custom:1','Lab','lab','192.0.2.53','192.0.2.54')"
        )
    old.close()
    for backup in backups.glob("*.db"):
        backup.unlink()
    return path, backups


def test_version_3_data_is_kept_exactly(version_3):
    path, backups = version_3
    before = contents(path)
    assert needs_upgrade(path) and all(before[n][1] for n in ("results", "analysis_results"))
    db = Database(path, backups)
    assert db.version == 4 and db.query("PRAGMA foreign_key_check") == []
    assert db.query("PRAGMA integrity_check")[0][0] == "ok"
    names = {c.name: c.values for c in AnalysisRepository(db).configurations("cloud_waf", None)}
    assert names["Mine"]["logo"] == "0123456789abcdef"
    db.close()
    after = contents(path)
    assert {name: after[name] for name in before if name != "sqlite_sequence"} == {
        name: rows for name, rows in before.items() if name != "sqlite_sequence"
    }
    assert all(not after[name][1] for name in after.keys() - before.keys())
    (backup,) = backups.glob("*before-migration.db")
    assert contents(backup) == before
    # The earlier application refuses the updated file, and can use the backup again.
    with pytest.raises(StorageError, match="newer version"):
        Database(path, backups, load_migrations()[:3])
    restored = Database(backup, backups, load_migrations()[:3])
    assert restored.version == 3
    restored.close()


def test_a_failed_update_of_version_3_can_be_repeated(version_3, tmp_path):
    path, backups = version_3
    before = contents(path)
    broken = [*load_migrations()[:3], (4, "CREATE TABLE direct_profiles (id); NOT SQL;")]
    with pytest.raises(StorageError):
        Database(path, backups, broken)
    assert contents(path) == before and needs_upgrade(path)

    blocked = tmp_path / "file"
    blocked.write_text("not a folder")
    with pytest.raises(StorageError, match="backup"):  # no backup, no update
        Database(path, blocked)
    assert contents(path) == before

    db = Database(path, backups)
    assert db.version == 4 and len(db.query("SELECT * FROM results")) == len(before["results"][1])
    db.close()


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
        tx.execute("INSERT INTO profiles VALUES ('x', 'x', 'x', '', '{}', '{}', 0, '', '')")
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
    root = tmp_path / "DNS Inspector"
    storage = StorageService(root, remember_location=False)
    assert {p.name for p in root.iterdir()} >= {"data", "exports", "logs", "backups"}
    with pytest.raises(StorageError, match="already open"):
        StorageService(root, remember_location=False)
    service = profile_service(storage.db)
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
    profile = profile_service(db).create("Example")
    with db.transaction() as tx:
        tx.execute("UPDATE profiles SET dns_json = ?", (dns_json,))
    with pytest.raises(StorageError, match="Restore a backup"):
        repository.get(profile.id)
    db.close()
