"""Translate between database rows and models. All SQL lives here."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Iterable
from dataclasses import asdict
from functools import wraps

from waf_dns_inspector.core.clock import utc_now
from waf_dns_inspector.core.errors import StorageError, ValidationError
from waf_dns_inspector.models.inspection import (
    DomainEntry,
    InspectionSession,
    SessionStatus,
    Summary,
)
from waf_dns_inspector.models.lookup_result import DnsStatus, IpMatch, LookupResult, WafStatus
from waf_dns_inspector.models.profile import ExecutionSettings, Profile
from waf_dns_inspector.models.resolver import DnsConfig, Resolver
from waf_dns_inspector.models.subnet import SubnetRule
from waf_dns_inspector.storage.database import Database


def _dump(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _checked[T](read: Callable[..., T]) -> Callable[..., T]:
    """Report a row that cannot be understood instead of failing with a technical error."""

    @wraps(read)
    def wrapper(*args: object) -> T:
        try:
            return read(*args)
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise StorageError(
                "Some saved data is damaged and cannot be read. Restore a backup in Settings, or "
                "from the backups folder."
            ) from exc

    return wrapper


class ProfileRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def list(self) -> list[Profile]:
        return [self._from_row(r) for r in self._db.query("SELECT * FROM profiles")]

    def get(self, profile_id: str) -> Profile | None:
        rows = self._db.query("SELECT * FROM profiles WHERE id = ?", (profile_id,))
        return self._from_row(rows[0]) if rows else None

    def save(self, profile: Profile) -> None:
        profile.updated_at = utc_now()
        profile.created_at = profile.created_at or profile.updated_at
        try:
            with self._db.transaction() as tx:
                tx.execute(
                    """INSERT INTO profiles (id, name, name_key, domain_text, subnet_text, dns_json,
                           settings_json, domain_count, subnet_count, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT(id) DO UPDATE SET name = excluded.name,
                           name_key = excluded.name_key, domain_text = excluded.domain_text,
                           subnet_text = excluded.subnet_text, dns_json = excluded.dns_json,
                           settings_json = excluded.settings_json,
                           domain_count = excluded.domain_count,
                           subnet_count = excluded.subnet_count,
                           updated_at = excluded.updated_at""",
                    (
                        profile.id,
                        profile.name,
                        profile.name.casefold(),
                        profile.domain_text,
                        profile.subnet_text,
                        _dump(profile.dns.to_dict()),
                        _dump(profile.settings.to_dict()),
                        profile.domain_count,
                        profile.subnet_count,
                        profile.created_at,
                        profile.updated_at,
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise ValidationError(f"A profile named “{profile.name}” already exists") from exc

    def delete(self, profile_id: str) -> None:
        with self._db.transaction() as tx:
            tx.execute("DELETE FROM profiles WHERE id = ?", (profile_id,))

    @staticmethod
    @_checked
    def _from_row(row: sqlite3.Row) -> Profile:
        return Profile(
            id=row["id"],
            name=row["name"],
            domain_text=row["domain_text"],
            subnet_text=row["subnet_text"],
            dns=DnsConfig.from_dict(json.loads(row["dns_json"])),
            settings=ExecutionSettings(**json.loads(row["settings_json"])),
            domain_count=row["domain_count"],
            subnet_count=row["subnet_count"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


class PresetRepository:
    """Custom DNS resolvers. The key is the primary key of the row."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def list(self) -> list[Resolver]:
        rows = self._db.query("SELECT * FROM dns_presets ORDER BY name_key")
        return [
            Resolver(r["id"], r["name"], r["primary_server"], r["secondary_server"]) for r in rows
        ]

    def save(self, resolver: Resolver) -> None:
        try:
            with self._db.transaction() as tx:
                tx.execute(
                    """INSERT INTO dns_presets (id, name, name_key, primary_server,
                           secondary_server) VALUES (?, ?, ?, ?, ?)
                       ON CONFLICT(id) DO UPDATE SET name = excluded.name,
                           name_key = excluded.name_key, primary_server = excluded.primary_server,
                           secondary_server = excluded.secondary_server""",
                    (
                        resolver.key,
                        resolver.name,
                        resolver.name.casefold(),
                        resolver.primary,
                        resolver.secondary,
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise ValidationError(f"A resolver named “{resolver.name}” already exists") from exc

    def delete(self, key: str) -> None:
        with self._db.transaction() as tx:
            tx.execute("DELETE FROM dns_presets WHERE id = ?", (key,))


_RESULT_COLUMNS = (
    "position", "original", "domain", "waf_status", "dns_status", "server_name", "server_ip",
    "ips_json", "cname_json", "command", "stdout", "stderr", "exit_code", "duration_ms",
    "timestamp", "retry_count", "message", "resolver", "requested_server", "earlier_output",
)  # fmt: skip
_SAVE_RESULT = (
    f"INSERT OR REPLACE INTO results (session_id, {', '.join(_RESULT_COLUMNS)}) "  # noqa: S608
    f"VALUES (?{', ?' * len(_RESULT_COLUMNS)})"
)


class SessionRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def create(self, session: InspectionSession, results: Iterable[LookupResult]) -> None:
        with self._db.transaction() as tx:
            tx.execute(
                """INSERT INTO sessions (id, profile_id, profile_name, parent_id, started_at,
                       ended_at, status, domains_json, subnets_json, dns_json, settings_json,
                       summary_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    session.id,
                    session.profile_id,
                    session.profile_name,
                    session.parent_id,
                    session.started_at,
                    session.ended_at,
                    session.status.value,
                    _dump([asdict(d) for d in session.domains]),
                    _dump([s.to_dict() for s in session.subnets]),
                    _dump(session.dns.to_dict()),
                    _dump(session.settings.to_dict()),
                    _dump(asdict(session.summary)),
                ),
            )
            tx.executemany(_SAVE_RESULT, [self._result_values(session.id, r) for r in results])

    def save_results(self, session_id: str, results: Iterable[LookupResult]) -> None:
        with self._db.transaction() as tx:
            tx.executemany(_SAVE_RESULT, [self._result_values(session_id, r) for r in results])

    def finish(self, session: InspectionSession) -> None:
        with self._db.transaction() as tx:
            tx.execute(
                "UPDATE sessions SET ended_at = ?, status = ?, summary_json = ? WHERE id = ?",
                (
                    session.ended_at,
                    session.status.value,
                    _dump(asdict(session.summary)),
                    session.id,
                ),
            )

    def list(self, profile_id: str | None = None) -> list[InspectionSession]:
        """Newest first. `domains` is left empty because it can be very large;
        use get() for a complete session."""
        rows = self._db.query(
            """SELECT id, profile_id, profile_name, parent_id, started_at, ended_at, status,
                      '[]' AS domains_json, subnets_json, dns_json, settings_json, summary_json
               FROM sessions WHERE ?1 IS NULL OR profile_id = ?1 ORDER BY started_at DESC""",
            (profile_id,),
        )
        return [self._from_row(r) for r in rows]

    def get(self, session_id: str) -> InspectionSession | None:
        rows = self._db.query("SELECT * FROM sessions WHERE id = ?", (session_id,))
        return self._from_row(rows[0]) if rows else None

    def latest_summaries(self) -> dict[str, tuple[str, SessionStatus, Summary]]:
        """Start time, status and summary of the newest session of every profile."""
        rows = self._db.query(
            """SELECT s.profile_id, s.started_at, s.status, s.summary_json FROM sessions s
               WHERE s.started_at = (SELECT MAX(started_at) FROM sessions
                                     WHERE profile_id = s.profile_id)"""
        )
        return {
            r["profile_id"]: (
                r["started_at"],
                SessionStatus(r["status"]),
                Summary(**json.loads(r["summary_json"])),
            )
            for r in rows
        }

    def results(self, session_id: str) -> list[LookupResult]:
        rows = self._db.query(
            "SELECT * FROM results WHERE session_id = ? ORDER BY position", (session_id,)
        )
        results = [self._result_from_row(r) for r in rows]
        if any(not r.resolver for r in results):  # written by version 1.0
            stored = self._db.query("SELECT dns_json FROM sessions WHERE id = ?", (session_id,))
            target = DnsConfig.from_dict(json.loads(stored[0]["dns_json"])).targets[0]
            for result in results:
                result.resolver, result.requested_server = target.name, target.server
        return results

    def delete(self, session_id: str) -> None:
        with self._db.transaction() as tx:
            tx.execute("DELETE FROM sessions WHERE id = ?", (session_id,))

    def unfinished(self) -> list[InspectionSession]:
        rows = self._db.query("SELECT * FROM sessions WHERE status = 'running'")
        return [self._from_row(r) for r in rows]

    @staticmethod
    def _result_values(session_id: str, r: LookupResult) -> tuple:
        return (
            session_id,
            r.position,
            r.original,
            r.domain,
            r.waf_status.value,
            r.dns_status.value,
            r.server_name,
            r.server_ip,
            _dump([asdict(m) for m in r.ips]),
            _dump(r.cname_chain),
            r.command,
            r.stdout,
            r.stderr,
            r.exit_code,
            r.duration_ms,
            r.timestamp,
            r.retry_count,
            r.message,
            r.resolver,
            r.requested_server,
            r.earlier_output,
        )

    @staticmethod
    @_checked
    def _result_from_row(row: sqlite3.Row) -> LookupResult:
        values = {name: row[name] for name in _RESULT_COLUMNS}
        values["ips"] = [IpMatch(**m) for m in json.loads(values.pop("ips_json"))]
        values["cname_chain"] = json.loads(values.pop("cname_json"))
        values["waf_status"] = WafStatus(values["waf_status"])
        values["dns_status"] = DnsStatus(values["dns_status"])
        return LookupResult(**values)

    @staticmethod
    @_checked
    def _from_row(row: sqlite3.Row) -> InspectionSession:
        return InspectionSession(
            id=row["id"],
            profile_id=row["profile_id"],
            profile_name=row["profile_name"],
            parent_id=row["parent_id"],
            started_at=row["started_at"],
            ended_at=row["ended_at"],
            status=SessionStatus(row["status"]),
            domains=[DomainEntry(**d) for d in json.loads(row["domains_json"])],
            subnets=[SubnetRule.from_dict(s) for s in json.loads(row["subnets_json"])],
            dns=DnsConfig.from_dict(json.loads(row["dns_json"])),
            settings=ExecutionSettings(**json.loads(row["settings_json"])),
            summary=Summary(**json.loads(row["summary_json"])),
        )
