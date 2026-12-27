"""Direct Access profiles, stored inspections and the assessments of engineers."""

from __future__ import annotations

import copy
import uuid
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace

from dns_inspector.analysis.providers import PRESETS
from dns_inspector.core.clock import utc_now
from dns_inspector.core.direct_assessment import AppRow, OriginRow, Totals, build_rows, count
from dns_inspector.core.direct_inventory import check_inventory
from dns_inspector.core.errors import StorageError, ValidationError
from dns_inspector.core.validators import MAX_PROFILE_NAME, validate_name
from dns_inspector.models.direct_access import (
    APP_LEVEL,
    Assessment,
    AssessmentRecord,
    DirectInspection,
    DirectProfile,
    ExportRecord,
    InspectionKind,
    LogEntry,
    Remediation,
    RouteProvider,
    Target,
)
from dns_inspector.models.inspection import SessionStatus
from dns_inspector.services.direct_route import edge_finder
from dns_inspector.storage.direct_repository import DirectRepository

MAX_TEXT = 4_000


@dataclass(frozen=True, slots=True)
class DirectOverview:
    profile: DirectProfile
    applications: int
    last: DirectInspection | None


@dataclass(frozen=True, slots=True)
class Loaded:
    """An inspection with its evidence, read once for the whole page."""

    inspection: DirectInspection
    rows: list[AppRow]
    records: list[AssessmentRecord]
    totals: Totals
    retests: list[DirectInspection] = field(default_factory=list)  # newest first
    included: tuple[DirectInspection, ...] = ()  # reviewed retests in a report

    def row(self, app: int) -> AppRow | None:
        return next((r for r in self.rows if r.target.index == app), None)


@dataclass(frozen=True, slots=True)
class RetestRow:
    """One application before and after."""

    original: AppRow
    latest: AppRow | None
    inspection: DirectInspection | None  # the retest that holds `latest`

    @property
    def changed(self) -> bool:
        return self.latest is not None and self.latest.final is not self.original.final


@dataclass(frozen=True, slots=True)
class ChangedApp:
    name: str
    domain: str
    before: AppRow | None
    after: AppRow | None
    changes: tuple[str, ...]


class DirectService:
    def __init__(self, repository: DirectRepository) -> None:
        self._repository = repository
        self._edge_finders: dict[str, Callable[[Target, str], str]] = {}

    # -- profiles --------------------------------------------------------------------------

    def overview(self, search: str = "") -> list[DirectOverview]:
        latest: dict[str, DirectInspection] = {}
        for inspection in self._repository.inspections():
            latest.setdefault(inspection.profile_id, inspection)
        needle = search.strip().casefold()
        return [
            DirectOverview(p, sum(not a.is_empty for a in p.applications), latest.get(p.id))
            for p in self._repository.profiles()
            if needle in f"{p.name}\n{p.report.customer}".casefold()
        ]

    def get(self, profile_id: str) -> DirectProfile:
        profile = self._repository.profile(profile_id)
        if profile is None:
            raise StorageError("This profile no longer exists.")
        return profile

    def create(self, name: str) -> DirectProfile:
        profile = DirectProfile(validate_name(name))
        profile.report.title = "Direct Access Assessment"
        profile.report.provider = "Radware Cloud WAF"
        self._repository.save_profile(profile)
        return profile

    def save(self, profile: DirectProfile) -> None:
        profile.name = validate_name(profile.name)
        self._repository.save_profile(profile)

    def rename(self, profile_id: str, name: str) -> DirectProfile:
        profile = self.get(profile_id)
        profile.name = name
        self.save(profile)
        return profile

    def duplicate(self, profile_id: str) -> DirectProfile:
        """The configuration only. Inspections belong to the profile that made them."""
        source = self.get(profile_id)
        taken = {p.name.casefold() for p in self._repository.profiles()}
        number, name = 1, ""
        while not name or name.casefold() in taken:
            suffix = " copy" if number == 1 else f" copy {number}"
            name = source.name[: MAX_PROFILE_NAME - len(suffix)].rstrip() + suffix
            number += 1
        twin = copy.deepcopy(source)
        twin.id, twin.name, twin.created_at = uuid.uuid4().hex, name, ""
        self._repository.save_profile(twin)
        return twin

    def delete(self, profile_id: str) -> None:
        self._repository.delete_profile(profile_id)

    # -- inspections ------------------------------------------------------------------------

    def inspections(self, profile_id: str = "") -> list[DirectInspection]:
        return self._repository.inspections(profile_id)

    def inspection(self, inspection_id: str) -> DirectInspection:
        found = self._repository.inspection(inspection_id)
        if found is None:
            raise StorageError("This inspection no longer exists.")
        return found

    def latest(self, profile_id: str) -> DirectInspection | None:
        """The newest full inspection. A retest never takes its place."""
        full = InspectionKind.FULL
        return next((i for i in self.inspections(profile_id) if i.kind is full), None)

    def delete_inspection(self, inspection_id: str) -> None:
        self._repository.delete(inspection_id)

    def load(self, inspection_id: str) -> Loaded:
        inspection = self.inspection(inspection_id)
        records = self._repository.assessments(inspection_id)
        evidence = self._repository.evidence(inspection_id)
        for app in evidence.values():
            if app.dns and app.dns.earlier_route:
                app.dns.detected = [_with_id(p) for p in app.dns.detected]
        rows = build_rows(inspection.targets, evidence, records, self._edges(inspection))
        return Loaded(
            inspection, rows, records, count(rows), self.retests(inspection)
        )  # fmt: skip

    def _edges(self, inspection: DirectInspection) -> Callable[[Target, str], str]:
        """The page reads an inspection again after every change, and its rules never change."""
        finder = self._edge_finders.pop(inspection.id, None) or edge_finder(inspection.mapping)
        self._edge_finders[inspection.id] = finder
        if len(self._edge_finders) > 8:  # the oldest one; retests are read with their original
            del self._edge_finders[next(iter(self._edge_finders))]
        return finder

    def logs(self, inspection_id: str, app: int | None = None) -> list[LogEntry]:
        """Of the whole inspection, or of one application."""
        return self._repository.logs(inspection_id, app)

    def recover_interrupted(self) -> int:
        """Close inspections that were running when the application stopped."""
        running = [i for i in self.inspections() if i.status is SessionStatus.RUNNING]
        for inspection in running:
            inspection.status = SessionStatus.INTERRUPTED
            inspection.ended_at = utc_now()
            self._repository.finish(inspection)
        return len(running)

    # -- assessments ----------------------------------------------------------------------------

    def assess(
        self,
        inspection_id: str,
        places: Iterable[tuple[int, int]],
        assessment: Assessment | None,
        remediation: Remediation = Remediation.NONE,
        remarks: str = "",
        evidence: str = "",
        recommendation: str = "",
        reviewer: str = "",
    ) -> None:
        """Add a decision for each application or origin. Earlier ones stay in the history."""
        loaded = self.load(inspection_id)
        if loaded.inspection.status is SessionStatus.RUNNING:
            raise ValidationError("Wait until the inspection has ended.")
        name = " ".join(reviewer.split())
        if not name:
            raise ValidationError("Enter the name of the reviewer.")
        texts = [t.strip() for t in (remarks, evidence, recommendation)]
        if any(len(t) > MAX_TEXT for t in texts):
            raise ValidationError(f"Use at most {MAX_TEXT:,} characters in each field.")
        chosen = list(places)
        for app, origin in chosen:
            row = loaded.row(app)
            if row is None or not -1 <= origin < max(1, len(row.target.origins)):
                raise ValidationError("This application is not part of the inspection.")
            if (
                origin == APP_LEVEL
                and assessment not in (None, Assessment.CONFIRMED)
                and row.from_origins is Assessment.CONFIRMED
            ):
                raise ValidationError(
                    f"Direct access to an origin of “{row.target.name}” is confirmed. Change the "
                    "assessment of that origin first; the application cannot hide it."
                )
        if assessment is not None and not texts[0]:
            raise ValidationError("Explain the assessment in the remarks.")
        now = utc_now()
        self._repository.add_assessments(
            inspection_id,
            [AssessmentRecord(a, o, assessment, remediation, *texts, name[:200], now)
             for a, o in chosen],
        )  # fmt: skip

    # -- retests --------------------------------------------------------------------------------

    def retests(self, inspection: DirectInspection) -> list[DirectInspection]:
        if inspection.kind is InspectionKind.RETEST:
            return []
        return [i for i in self.inspections(inspection.profile_id) if i.parent_id == inspection.id]

    def retest_rows(self, loaded: Loaded) -> list[RetestRow]:
        """Each application of the original with its newest retest."""
        newest: dict[int, tuple[AppRow, DirectInspection]] = {}
        for inspection in loaded.retests:  # newest first
            for row in self.load(inspection.id).rows:
                if row.evidence.dns:  # not reached before it was cancelled
                    newest.setdefault(row.target.index, (row, inspection))
        return [RetestRow(row, *newest.get(row.target.index, (None, None))) for row in loaded.rows]

    def with_reviewed_retests(self, loaded: Loaded) -> Loaded:
        """For a new report only: retested applications replace the original ones, if a person
        reviewed the retest. Nothing that is stored changes."""
        rows, used = [], {}
        for pair in self.retest_rows(loaded):
            if pair.latest and pair.inspection and pair.latest.is_reviewed:
                rows.append(pair.latest)
                used[pair.inspection.id] = pair.inspection
            else:
                rows.append(pair.original)
        if not used:
            raise ValidationError("Review a retest first. Only reviewed retests can be included.")
        return replace(loaded, rows=rows, totals=count(rows), included=tuple(used.values()))

    # -- comparing ------------------------------------------------------------------------------

    def compare(self, first_id: str, second_id: str) -> tuple[Loaded, Loaded, list[ChangedApp]]:
        if first_id == second_id:
            raise ValidationError("Choose two different inspections.")
        older, newer = sorted(
            (self.load(first_id), self.load(second_id)), key=lambda x: x.inspection.started_at
        )
        if older.inspection.profile_id != newer.inspection.profile_id:
            raise ValidationError("Choose two inspections of the same profile.")

        def index(loaded: Loaded) -> Mapping[tuple, AppRow]:
            return {
                (r.target.domain, r.target.protocol, r.target.port, r.target.path): r
                for r in loaded.rows
            }

        before, after = index(older), index(newer)
        rows = []
        # A retest holds only some applications. The others were not tested, so they are no change.
        partly = InspectionKind.RETEST in (older.inspection.kind, newer.inspection.kind)
        for key in dict.fromkeys([*after, *before]):
            old, new = before.get(key), after.get(key)
            if partly and (old is None or new is None):
                continue
            shown = new or old
            assert shown is not None
            rows.append(
                ChangedApp(shown.target.name, shown.target.domain, old, new, _changes(old, new))
            )
        return older, newer, rows

    # -- exports --------------------------------------------------------------------------------

    def record_export(self, inspection_id: str, record: ExportRecord) -> None:
        self._repository.add_export(inspection_id, record)

    def exports(self, inspection_id: str) -> list[ExportRecord]:
        return self._repository.exports(inspection_id)

    # -- inventory ------------------------------------------------------------------------------

    @staticmethod
    def problems(profile: DirectProfile) -> int:
        checks = check_inventory(profile.applications)
        return sum(
            c.target is None and not a.is_empty
            for c, a in zip(checks, profile.applications, strict=True)
        )


def _with_id(provider: RouteProvider) -> RouteProvider:
    """The first version stored only the name of a built-in provider. It is needed for the logo;
    the stored result is not judged again."""
    preset = next((p for p in PRESETS if p.name == provider.name), None)
    return replace(provider, provider_id=preset.id) if preset else provider


def _changes(old: AppRow | None, new: AppRow | None) -> tuple[str, ...]:
    if old is None:
        return ("New application",)
    if new is None:
        return ("Not in the newer inspection",)
    found = []
    if old.route is not new.route:
        found.append("Route status")
    if {p.key for p in old.detected} != {p.key for p in new.detected}:
        found.append("Detected provider")
    if _status(old.evidence.normal) != _status(new.evidence.normal):
        found.append("Normal response")
    if _origins(old.origins) != _origins(new.origins):
        found.append("Direct response")
    if old.final is not new.final:
        found.append("Final assessment")
    return tuple(found)


def _status(exchange) -> tuple:
    return (exchange.result, exchange.status) if exchange else ()


def _origins(rows: Sequence[OriginRow]) -> dict[str, tuple]:
    return {o.label: _status(o.exchange) for o in rows}
