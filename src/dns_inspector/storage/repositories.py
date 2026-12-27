"""Translate between database rows and models. All SQL lives here."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict
from functools import wraps

from dns_inspector.core.clock import utc_now
from dns_inspector.core.errors import StorageError, ValidationError
from dns_inspector.models.analysis_profile import AnalysisConfiguration
from dns_inspector.models.analysis_result import (
    AnalysisResult,
    AnalysisSession,
    AnalysisStatus,
    EvidenceKind,
    Reference,
    RuleMatch,
)
from dns_inspector.models.inspection import (
    DomainEntry,
    InspectionSession,
    SessionStatus,
    Summary,
)
from dns_inspector.models.lookup_result import DnsStatus, LookupResult, number_occurrences
from dns_inspector.models.profile import ExecutionSettings, Profile
from dns_inspector.models.resolver import DnsConfig, Resolver
from dns_inspector.storage.database import Database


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
                    """INSERT INTO profiles (id, name, name_key, domain_text, dns_json,
                           settings_json, domain_count, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT(id) DO UPDATE SET name = excluded.name,
                           name_key = excluded.name_key, domain_text = excluded.domain_text,
                           dns_json = excluded.dns_json,
                           settings_json = excluded.settings_json,
                           domain_count = excluded.domain_count,
                           updated_at = excluded.updated_at""",
                    (
                        profile.id,
                        profile.name,
                        profile.name.casefold(),
                        profile.domain_text,
                        _dump(profile.dns.to_dict()),
                        _dump(profile.settings.to_dict()),
                        profile.domain_count,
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
            dns=DnsConfig.from_dict(json.loads(row["dns_json"])),
            settings=ExecutionSettings(**json.loads(row["settings_json"])),
            domain_count=row["domain_count"],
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


MORE = "more_references"  # in the snapshot of an analysis
_RESULT_COLUMNS = (
    "position", "original", "domain", "dns_status", "server_name", "server_ip",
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
                       ended_at, status, domains_json, dns_json, settings_json,
                       summary_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    session.id,
                    session.profile_id,
                    session.profile_name,
                    session.parent_id,
                    session.started_at,
                    session.ended_at,
                    session.status.value,
                    _dump([asdict(d) for d in session.domains]),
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
                      '[]' AS domains_json, dns_json, settings_json, summary_json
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
        number_occurrences(results)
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
            r.dns_status.value,
            r.server_name,
            r.server_ip,
            _dump(r.ips),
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
        values["ips"] = json.loads(values.pop("ips_json"))
        values["cname_chain"] = json.loads(values.pop("cname_json"))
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
            dns=DnsConfig.from_dict(json.loads(row["dns_json"])),
            settings=ExecutionSettings(**json.loads(row["settings_json"])),
            summary=Summary(**json.loads(row["summary_json"])),
        )


class AnalysisRepository:
    """Saved rule sets and finished analyses. An analysis is written once."""

    def __init__(self, db: Database) -> None:
        self._db = db

    # -- configurations --------------------------------------------------------

    def configurations(self, module_id: str, profile_id: str) -> list[AnalysisConfiguration]:
        """The configurations of a profile and the shared ones, last edited first."""
        rows = self._db.query(
            """SELECT * FROM analysis_configs WHERE module_id = ?
                   AND (profile_id = ? OR profile_id IS NULL)
               ORDER BY updated_at DESC, name_key""",
            (module_id, profile_id),
        )
        return [self._config_from_row(r) for r in rows]

    def all_configurations(self, module_ids: Sequence[str]) -> list[AnalysisConfiguration]:
        """Those of every profile, for a module that belongs to none."""
        marks = ", ".join("?" * len(module_ids))
        rows = self._db.query(
            f"SELECT * FROM analysis_configs WHERE module_id IN ({marks}) "  # noqa: S608
            "ORDER BY name_key, updated_at DESC",
            tuple(module_ids),
        )
        return [self._config_from_row(r) for r in rows]

    def configuration(self, config_id: str) -> AnalysisConfiguration | None:
        rows = self._db.query("SELECT * FROM analysis_configs WHERE id = ?", (config_id,))
        return self._config_from_row(rows[0]) if rows else None

    def owned_by(self, profile_id: str) -> list[AnalysisConfiguration]:
        rows = self._db.query("SELECT * FROM analysis_configs WHERE profile_id = ?", (profile_id,))
        return [self._config_from_row(r) for r in rows]

    def save_configuration(self, config: AnalysisConfiguration) -> None:
        config.updated_at = utc_now()
        config.created_at = config.created_at or config.updated_at
        try:
            with self._db.transaction() as tx:
                tx.execute(
                    """INSERT INTO analysis_configs (id, module_id, profile_id, name, name_key,
                           values_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT(id) DO UPDATE SET profile_id = excluded.profile_id,
                           name = excluded.name, name_key = excluded.name_key,
                           values_json = excluded.values_json, updated_at = excluded.updated_at""",
                    (
                        config.id,
                        config.module_id,
                        config.profile_id,
                        config.name,
                        config.name.casefold(),
                        _dump(config.values),
                        config.created_at,
                        config.updated_at,
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise ValidationError(
                f"A configuration named “{config.name}” already exists here"
            ) from exc

    def delete_configuration(self, config_id: str) -> None:
        with self._db.transaction() as tx:
            tx.execute("DELETE FROM analysis_configs WHERE id = ?", (config_id,))

    # -- analyses --------------------------------------------------------------

    def create(self, session: AnalysisSession, results: Iterable[AnalysisResult]) -> None:
        with self._db.transaction() as tx:
            tx.execute(
                """INSERT INTO analysis_sessions (id, inspection_id, module_id, config_id,
                       config_name, values_json, counts_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    session.id,
                    session.inspection_id,
                    session.module_id,
                    session.config_id,
                    session.config_name,
                    # Additional references are part of the same snapshot.
                    _dump(session.values | ({MORE: _references(session)} if session.more else {})),
                    _dump(session.counts),
                    session.created_at,
                ),
            )
            tx.executemany(
                """INSERT INTO analysis_results (analysis_id, position, status, matches_json,
                       message) VALUES (?, ?, ?, ?, ?)""",
                [
                    (
                        session.id,
                        r.position,
                        r.status.value,
                        _dump([asdict(m) for m in r.matches]),
                        r.message,
                    )
                    for r in results
                ],
            )

    def list(self, inspection_ids: Iterable[str]) -> list[AnalysisSession]:
        """Analyses of the given inspections, newest first."""
        ids = _dump([*inspection_ids])
        rows = self._db.query(
            """SELECT * FROM analysis_sessions WHERE inspection_id IN
                   (SELECT value FROM json_each(?)) ORDER BY created_at DESC, rowid DESC""",
            (ids,),
        )
        return [self._session_from_row(r) for r in rows]

    def get(self, analysis_id: str) -> AnalysisSession | None:
        rows = self._db.query("SELECT * FROM analysis_sessions WHERE id = ?", (analysis_id,))
        return self._session_from_row(rows[0]) if rows else None

    def results(self, analysis_id: str) -> list[AnalysisResult]:
        rows = self._db.query(
            "SELECT * FROM analysis_results WHERE analysis_id = ? ORDER BY position",
            (analysis_id,),
        )
        return [self._result_from_row(r) for r in rows]

    def count_by_inspection(self) -> dict[str, int]:
        rows = self._db.query(
            "SELECT inspection_id, COUNT(*) AS number FROM analysis_sessions GROUP BY inspection_id"
        )
        return {r["inspection_id"]: r["number"] for r in rows}

    def count_not_used(self, analysis_ids: Iterable[str]) -> dict[str, int]:
        """Domains whose every lookup was resolved and matched nothing, by analysis."""
        rows = self._db.query(
            """SELECT id, COUNT(*) AS number FROM (
                   SELECT a.analysis_id AS id FROM analysis_results a
                   JOIN analysis_sessions s ON s.id = a.analysis_id
                   JOIN results r ON r.session_id = s.inspection_id AND r.position = a.position
                   WHERE a.analysis_id IN (SELECT value FROM json_each(?))
                   GROUP BY a.analysis_id, r.domain
                   HAVING SUM(a.status <> 'not_matched' OR r.dns_status <> 'resolved') = 0)
               GROUP BY id""",
            (_dump([*analysis_ids]),),
        )
        return {r["id"]: r["number"] for r in rows}

    def delete(self, analysis_id: str) -> None:
        with self._db.transaction() as tx:
            tx.execute("DELETE FROM analysis_sessions WHERE id = ?", (analysis_id,))

    @staticmethod
    @_checked
    def _config_from_row(row: sqlite3.Row) -> AnalysisConfiguration:
        return AnalysisConfiguration(
            id=row["id"],
            module_id=row["module_id"],
            name=row["name"],
            profile_id=row["profile_id"],
            values=_text_values(json.loads(row["values_json"])),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    @_checked
    def _session_from_row(row: sqlite3.Row) -> AnalysisSession:
        values = json.loads(row["values_json"])
        more = tuple(
            Reference(str(r["id"]), str(r["name"]), _text_values(r["values"]))
            for r in values.pop(MORE, [])
        )
        return AnalysisSession(
            id=row["id"],
            inspection_id=row["inspection_id"],
            module_id=row["module_id"],
            config_id=row["config_id"],
            config_name=row["config_name"],
            values=_text_values(values),
            created_at=row["created_at"],
            counts={str(k): int(v) for k, v in json.loads(row["counts_json"]).items()},
            more=more,
        )

    @staticmethod
    @_checked
    def _result_from_row(row: sqlite3.Row) -> AnalysisResult:
        matches = tuple(
            RuleMatch(
                m["value"], m["rule"], m["label"], EvidenceKind(m["kind"]), m.get("reference", "")
            )
            for m in json.loads(row["matches_json"])
        )
        return AnalysisResult(
            row["position"], AnalysisStatus(row["status"]), matches, row["message"]
        )


def _text_values(values: dict[str, object]) -> dict[str, str]:
    return {str(key): str(value or "") for key, value in values.items()}


def _references(session: AnalysisSession) -> list[dict[str, object]]:
    return [{"id": r.id, "name": r.name, "values": r.values} for r in session.more]
