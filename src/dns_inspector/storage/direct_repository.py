"""Direct Access in the database: profiles, inspections, evidence and assessments."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from dataclasses import asdict

from dns_inspector.core.clock import utc_now
from dns_inspector.core.errors import ValidationError
from dns_inspector.models.analysis_result import Reference
from dns_inspector.models.direct_access import (
    AppEvidence,
    Assessment,
    AssessmentRecord,
    DirectInspection,
    DirectProfile,
    DirectSettings,
    DnsEvidence,
    Exchange,
    ExportRecord,
    InspectionKind,
    LogEntry,
    Remediation,
    ReportSettings,
    Stage,
    Target,
)
from dns_inspector.models.inspection import SessionStatus
from dns_inspector.storage.database import Database
from dns_inspector.storage.repositories import _checked, _dump

_META = ("engine", "system", "proxy", "excluded", "planned")


class DirectRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    # -- profiles ------------------------------------------------------------------------

    def profiles(self) -> list[DirectProfile]:
        rows = self._db.query("SELECT * FROM direct_profiles ORDER BY name_key")
        return [self._profile(r) for r in rows]

    def profile(self, profile_id: str) -> DirectProfile | None:
        rows = self._db.query("SELECT * FROM direct_profiles WHERE id = ?", (profile_id,))
        return self._profile(rows[0]) if rows else None

    def save_profile(self, profile: DirectProfile) -> None:
        profile.updated_at = utc_now()
        profile.created_at = profile.created_at or profile.updated_at
        try:
            with self._db.transaction() as tx:
                tx.execute(
                    """INSERT INTO direct_profiles (id, name, name_key, data_json, created_at,
                           updated_at) VALUES (?, ?, ?, ?, ?, ?)
                       ON CONFLICT(id) DO UPDATE SET name = excluded.name,
                           name_key = excluded.name_key, data_json = excluded.data_json,
                           updated_at = excluded.updated_at""",
                    (
                        profile.id,
                        profile.name,
                        profile.name.casefold(),
                        _dump(profile.to_dict()),
                        profile.created_at,
                        profile.updated_at,
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise ValidationError(f"A profile named “{profile.name}” already exists") from exc

    def delete_profile(self, profile_id: str) -> None:
        with self._db.transaction() as tx:
            tx.execute("DELETE FROM direct_profiles WHERE id = ?", (profile_id,))

    @staticmethod
    @_checked
    def _profile(row: sqlite3.Row) -> DirectProfile:
        profile = DirectProfile.from_dict(row["name"], row["id"], json.loads(row["data_json"]))
        profile.created_at, profile.updated_at = row["created_at"], row["updated_at"]
        return profile

    # -- inspections -----------------------------------------------------------------------

    def create(self, inspection: DirectInspection) -> None:
        with self._db.transaction() as tx:
            tx.execute(
                """INSERT INTO direct_inspections (id, profile_id, profile_name, kind, parent_id,
                       started_at, ended_at, status, targets_json, settings_json, report_json,
                       meta_json, done) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    inspection.id,
                    inspection.profile_id,
                    inspection.profile_name,
                    inspection.kind.value,
                    inspection.parent_id,
                    inspection.started_at,
                    inspection.ended_at,
                    inspection.status.value,
                    _dump([asdict(t) for t in inspection.targets]),
                    _dump(inspection.settings.to_dict()),
                    _dump(asdict(inspection.report)),
                    _dump(
                        {name: getattr(inspection, name) for name in _META}
                        | {"mapping": [asdict(r) for r in inspection.mapping]}
                    ),
                    inspection.done,
                ),
            )

    def finish(self, inspection: DirectInspection) -> None:
        with self._db.transaction() as tx:
            tx.execute(
                "UPDATE direct_inspections SET ended_at = ?, status = ?, done = ? WHERE id = ?",
                (
                    inspection.ended_at,
                    inspection.status.value,
                    inspection.done,
                    inspection.id,
                ),
            )

    def inspections(self, profile_id: str = "") -> list[DirectInspection]:
        """Newest first."""
        where, values = ("WHERE profile_id = ?", (profile_id,)) if profile_id else ("", ())
        rows = self._db.query(
            f"SELECT * FROM direct_inspections {where} ORDER BY started_at DESC, rowid DESC",  # noqa: S608
            values,
        )
        return [self._inspection(r) for r in rows]

    def inspection(self, inspection_id: str) -> DirectInspection | None:
        rows = self._db.query("SELECT * FROM direct_inspections WHERE id = ?", (inspection_id,))
        return self._inspection(rows[0]) if rows else None

    def delete(self, inspection_id: str) -> None:
        """Retests of a deleted inspection go with it: alone they would have no meaning."""
        with self._db.transaction() as tx:
            tx.execute(
                "DELETE FROM direct_inspections WHERE id = ? OR parent_id = ?",
                (inspection_id, inspection_id),
            )

    @staticmethod
    @_checked
    def _inspection(row: sqlite3.Row) -> DirectInspection:
        meta = json.loads(row["meta_json"])
        return DirectInspection(
            id=row["id"],
            profile_id=row["profile_id"],
            profile_name=row["profile_name"],
            kind=InspectionKind(row["kind"]),
            started_at=row["started_at"],
            targets=[Target.from_dict(t) for t in json.loads(row["targets_json"])],
            settings=DirectSettings.from_dict(json.loads(row["settings_json"])),
            report=ReportSettings(**json.loads(row["report_json"])),
            parent_id=row["parent_id"],
            status=SessionStatus(row["status"]),
            ended_at=row["ended_at"],
            done=row["done"],
            mapping=[Reference(**r) for r in meta.get("mapping", ())],  # none before DAC-002
            **{name: meta[name] for name in _META},
        )

    # -- evidence and logs ---------------------------------------------------------------------

    def save_step(
        self,
        inspection_id: str,
        app: int,
        stage: Stage,
        origin: int,
        evidence: DnsEvidence | Exchange,
        text: str,
        done: int,
    ) -> None:
        """Evidence, its log and the progress belong together, also after a crash."""
        key = (inspection_id, app, stage.value, origin)
        with self._db.transaction() as tx:
            tx.execute(
                "INSERT INTO direct_evidence (inspection_id, app, stage, origin, data_json) "
                "VALUES (?, ?, ?, ?, ?)",
                (*key, _dump(asdict(evidence))),
            )
            tx.execute(
                "INSERT INTO direct_logs (inspection_id, app, stage, origin, text) "
                "VALUES (?, ?, ?, ?, ?)",
                (*key, text),
            )
            tx.execute(
                "UPDATE direct_inspections SET done = MAX(done, ?) WHERE id = ?",
                (done, inspection_id),
            )

    def evidence(self, inspection_id: str) -> dict[int, AppEvidence]:
        rows = self._db.query(
            "SELECT * FROM direct_evidence WHERE inspection_id = ? ORDER BY app, origin",
            (inspection_id,),
        )
        return self._evidence(rows)

    @staticmethod
    @_checked
    def _evidence(rows: Iterable[sqlite3.Row]) -> dict[int, AppEvidence]:
        found: dict[int, AppEvidence] = {}
        for row in rows:
            app = found.setdefault(row["app"], AppEvidence())
            data, stage = json.loads(row["data_json"]), Stage(row["stage"])
            if stage is Stage.DNS:
                app.dns = DnsEvidence.from_dict(data)
            elif stage is Stage.NORMAL:
                app.normal = Exchange.from_dict(data)
            else:
                app.direct[row["origin"]] = Exchange.from_dict(data)
        return found

    def logs(self, inspection_id: str, app: int | None = None) -> list[LogEntry]:
        """Of the whole inspection, or of one application."""
        rows = self._db.query(
            """SELECT * FROM direct_logs WHERE inspection_id = ? AND (? IS NULL OR app = ?)
                   ORDER BY app,
                   CASE stage WHEN 'dns' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END, origin""",
            (inspection_id, app, app),
        )
        return [LogEntry(r["app"], Stage(r["stage"]), r["origin"], r["text"]) for r in rows]

    # -- assessments and exports ---------------------------------------------------------------

    def add_assessments(self, inspection_id: str, records: Iterable[AssessmentRecord]) -> None:
        with self._db.transaction() as tx:
            tx.executemany(
                "INSERT INTO direct_assessments (inspection_id, app, origin, data_json, "
                "created_at) VALUES (?, ?, ?, ?, ?)",
                [(inspection_id, r.app, r.origin, _dump(asdict(r)), r.created_at) for r in records],
            )

    def assessments(self, inspection_id: str) -> list[AssessmentRecord]:
        """Oldest first; the last one for an application or origin applies."""
        rows = self._db.query(
            "SELECT * FROM direct_assessments WHERE inspection_id = ? ORDER BY number",
            (inspection_id,),
        )
        return [self._record(r) for r in rows]

    @staticmethod
    @_checked
    def _record(row: sqlite3.Row) -> AssessmentRecord:
        data = json.loads(row["data_json"])
        chosen = data["assessment"]
        data["assessment"] = Assessment(chosen) if chosen else None
        data["remediation"] = Remediation(data["remediation"])
        return AssessmentRecord(**data)

    def add_export(self, inspection_id: str, record: ExportRecord) -> None:
        with self._db.transaction() as tx:
            tx.execute(
                "INSERT INTO direct_exports (inspection_id, data_json, created_at) "
                "VALUES (?, ?, ?)",
                (inspection_id, _dump(asdict(record)), record.created_at),
            )

    def exports(self, inspection_id: str) -> list[ExportRecord]:
        rows = self._db.query(
            "SELECT data_json FROM direct_exports WHERE inspection_id = ? ORDER BY number DESC",
            (inspection_id,),
        )
        return [ExportRecord(**json.loads(r["data_json"])) for r in rows]
