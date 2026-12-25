"""Analyse stored DNS results. Nothing in this module can start a DNS lookup."""

from __future__ import annotations

import uuid
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field

from dns_inspector.analysis.providers import PRESETS, analyze_references
from dns_inspector.analysis.registry import rule_module
from dns_inspector.core.clock import utc_now
from dns_inspector.core.errors import StorageError, ValidationError
from dns_inspector.core.validators import MAX_PROFILE_NAME, validate_name
from dns_inspector.models.analysis_profile import PRESET_PREFIX, AnalysisConfiguration
from dns_inspector.models.analysis_result import AnalysisRow, AnalysisSession, Reference
from dns_inspector.models.inspection import InspectionSession, SessionStatus
from dns_inspector.models.lookup_result import LookupResult
from dns_inspector.storage.repositories import AnalysisRepository, SessionRepository

CONFIG_NAME = "a configuration name"


@dataclass(frozen=True, slots=True)
class AnalysisChange:
    """One lookup that two analyses judge differently, or that only one of them has."""

    domain: str
    resolver: str
    old: AnalysisRow | None
    new: AnalysisRow | None


@dataclass(frozen=True, slots=True)
class AnalysisComparison:
    older: AnalysisSession
    newer: AnalysisSession
    rows: list[AnalysisChange] = field(default_factory=list)
    unchanged: int = 0

    @property
    def rules_differ(self) -> bool:
        return not self.older.has_rules_of(self.newer.all_references)

    @property
    def lookups_differ(self) -> bool:
        return self.older.inspection_id != self.newer.inspection_id


class AnalysisService:
    def __init__(self, analyses: AnalysisRepository, sessions: SessionRepository) -> None:
        self._analyses = analyses
        self._sessions = sessions

    # -- configurations --------------------------------------------------------

    def configurations(self, module_id: str, profile_id: str) -> list[AnalysisConfiguration]:
        return self._analyses.configurations(module_id, profile_id)

    def presets(self, module_id: str) -> list[AnalysisConfiguration]:
        """The built-in references of a module. They are templates and never stored."""
        ids = rule_module(module_id).provider_ids
        return [
            AnalysisConfiguration(f"{PRESET_PREFIX}{p.id}", module_id, p.title, None, p.values)
            for p in PRESETS
            if p.id in ids
        ]

    def create_configuration(
        self,
        module_id: str,
        profile_id: str | None,
        name: str,
        values: dict[str, str] | None = None,
    ) -> AnalysisConfiguration:
        config = AnalysisConfiguration(
            uuid.uuid4().hex,
            rule_module(module_id).id,
            validate_name(name, CONFIG_NAME),
            profile_id,
            dict(values or {}),
        )
        self._analyses.save_configuration(config)
        return config

    def free_name(self, module_id: str, profile_id: str, wanted: str) -> str:
        """`wanted`, or the same with a number when it is taken."""
        found = [*self.presets(module_id), *self.configurations(module_id, profile_id)]
        taken = {c.name.casefold() for c in found}
        name, number = wanted, 1
        while name.casefold() in taken:
            number += 1
            suffix = f" {number}"
            name = wanted[: MAX_PROFILE_NAME - len(suffix)].rstrip() + suffix
        return name

    def save_configuration(self, config: AnalysisConfiguration) -> None:
        """Text is kept exactly as entered, including invalid lines."""
        if config.is_preset:
            raise ValidationError("A built-in reference cannot be changed. Edit a copy of it.")
        self._analyses.save_configuration(config)

    def rename_configuration(self, config_id: str, name: str) -> AnalysisConfiguration:
        config = self._configuration(config_id)
        config.name = validate_name(name, CONFIG_NAME)
        self._analyses.save_configuration(config)
        return config

    def update_configuration(
        self, config_id: str, name: str, values: dict[str, str]
    ) -> AnalysisConfiguration:
        config = self._configuration(config_id)
        config.name, config.values = validate_name(name, CONFIG_NAME), dict(values)
        self._analyses.save_configuration(config)
        return config

    def delete_configuration(self, config_id: str) -> None:
        """Finished analyses keep their own copy of the rules."""
        self._analyses.delete_configuration(config_id)

    def _configuration(self, config_id: str) -> AnalysisConfiguration:
        config = self._analyses.configuration(config_id)
        if config is None:
            raise StorageError("This configuration no longer exists.")
        return config

    # -- analyses --------------------------------------------------------------

    def apply(
        self,
        inspection_id: str,
        config: AnalysisConfiguration,
        more: Sequence[AnalysisConfiguration] = (),
        *,
        network_confirmed: bool = False,
    ) -> AnalysisSession:
        """Judge the stored results of a finished inspection and save the outcome.

        `more` holds references that the user added to the first one.
        """
        module = rule_module(config.module_id)
        if more and not module.combines:
            raise ValidationError("This analysis uses one reference at a time.")
        references = [Reference(c.id, c.name, dict(c.values)) for c in (config, *more)]
        if module.requires_network and not network_confirmed:
            raise ValidationError("Confirm first that this analysis may use the network.")
        inspection = self._sessions.get(inspection_id)
        if inspection is None:
            raise StorageError("This inspection no longer exists.")
        if inspection.status is SessionStatus.RUNNING:
            raise ValidationError("Wait until the lookups are finished.")
        results = analyze_references(module, self._sessions.results(inspection_id), references)
        session = AnalysisSession(
            id=uuid.uuid4().hex,
            inspection_id=inspection_id,
            module_id=module.id,
            config_id=config.id,
            config_name=config.name,
            values=dict(config.values),
            created_at=utc_now(),
            counts=AnalysisSession.count_all(results),
            more=tuple(references[1:]),
        )
        self._analyses.create(session, results)
        return session

    def list(self, *inspection_ids: str, module_id: str = "") -> list[AnalysisSession]:
        found = self._analyses.list(inspection_ids)
        return [a for a in found if not module_id or a.module_id == module_id]

    def latest(self, inspection_id: str) -> list[AnalysisSession]:
        """The newest analysis of every module."""
        newest: dict[str, AnalysisSession] = {}
        for session in self.list(inspection_id):
            newest.setdefault(session.module_id, session)
        return list(newest.values())

    def counts(self) -> dict[str, int]:
        """Number of analyses for every inspection that has any."""
        return self._analyses.count_by_inspection()

    def rows(
        self, session: AnalysisSession, lookups: Sequence[LookupResult] | None = None
    ) -> list[AnalysisRow]:
        """Results with the DNS answers they are about."""
        if lookups is None:
            lookups = self._sessions.results(session.inspection_id)
        by_position = {r.position: r for r in lookups}
        return [
            AnalysisRow(by_position[r.position], r)
            for r in self._analyses.results(session.id)
            if r.position in by_position
        ]

    def delete(self, analysis_id: str) -> None:
        self._analyses.delete(analysis_id)

    def compare(self, first: AnalysisSession, second: AnalysisSession) -> AnalysisComparison:
        if first.id == second.id or first.module_id != second.module_id:
            raise ValidationError("Choose two different analyses of the same module.")
        older, newer = sorted((first, second), key=lambda s: s.created_at)
        inspections = [self._inspection(s) for s in (older, newer)]
        if inspections[0].profile_id != inspections[1].profile_id:
            raise ValidationError("Choose two analyses of the same profile.")
        # Two inspections with one server each are compared even if the server changed.
        by_server = any(i.dns.is_compare for i in inspections)
        old, new = (self._by_lookup(s, by_server=by_server) for s in (older, newer))
        rows: list[AnalysisChange] = []
        for key in dict.fromkeys([*new, *old]):
            before, after = old.get(key), new.get(key)
            if before is None or after is None or _verdict(before) != _verdict(after):
                rows.append(AnalysisChange(key[0], key[1], before, after))
        keys: Collection[tuple[str, str]] = {*old, *new}
        return AnalysisComparison(older, newer, rows, len(keys) - len(rows))

    def _inspection(self, session: AnalysisSession) -> InspectionSession:
        inspection = self._sessions.get(session.inspection_id)
        if inspection is None:
            raise StorageError("This inspection no longer exists.")
        return inspection

    def _by_lookup(
        self, session: AnalysisSession, *, by_server: bool
    ) -> dict[tuple[str, str], AnalysisRow]:
        return {
            (r.lookup.domain_label, r.lookup.target.label if by_server else ""): r
            for r in self.rows(session)
        }


def _verdict(row: AnalysisRow) -> tuple[object, ...]:
    return row.analysis.status, frozenset(row.analysis.matched_rules)
