"""Analyse stored DNS results. Nothing in this module can start a DNS lookup."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field, replace

from dns_inspector.analysis.cloud_waf import CloudWafAnalyzer
from dns_inspector.analysis.provider_statistics import domain_statistics
from dns_inspector.analysis.providers import PRESETS, analyze_references, names_providers
from dns_inspector.analysis.registry import RULE_MODULES, rule_module
from dns_inspector.core.clock import utc_now
from dns_inspector.core.errors import StorageError, ValidationError
from dns_inspector.core.validators import MAX_PROFILE_NAME, validate_name
from dns_inspector.models.analysis_profile import (
    MANUAL,
    MANUAL_NAME,
    PRESET_PREFIX,
    AnalysisConfiguration,
)
from dns_inspector.models.analysis_result import (
    AnalysisResult,
    AnalysisRow,
    AnalysisSession,
    Reference,
    same_rules,
)
from dns_inspector.models.inspection import InspectionSession, SessionStatus
from dns_inspector.models.lookup_result import LookupResult
from dns_inspector.storage.repositories import AnalysisRepository, SessionRepository

log = logging.getLogger(__name__)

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
        """The user's own configurations, last edited first.

        All modules with provider references have the same fields and share their profiles.
        """
        module = rule_module(module_id)
        ids = [module.id]
        if module.provider_ids:
            ids += [m.id for m in RULE_MODULES if m.provider_ids and m.id != module.id]
        found = []
        for source in map(rule_module, ids):
            for config in self._analyses.configurations(source.id, profile_id):
                if config.is_manual:
                    continue
                if source.provider_ids:
                    config.values.setdefault("provider", source.default_provider)
                found.append(config)
        return sorted(found, key=lambda c: c.updated_at, reverse=True)

    def manual(self, module_id: str, profile_id: str) -> AnalysisConfiguration:
        """The rules entered without a reference profile; without an ID until they are saved."""
        for config in self._analyses.configurations(module_id, profile_id):
            if config.is_manual:
                config.name = MANUAL_NAME
                return config
        return AnalysisConfiguration("", module_id, MANUAL_NAME, profile_id, {MANUAL: "yes"})

    def save_manual(self, config: AnalysisConfiguration) -> None:
        config.id = config.id or uuid.uuid4().hex
        stored = replace(config)
        try:
            self._analyses.save_configuration(stored)
        except ValidationError:  # a reference profile of the user has this name
            stored.name = f"{MANUAL_NAME} {config.id[:8]}"
            self._analyses.save_configuration(stored)
        config.created_at, config.updated_at = stored.created_at, stored.updated_at

    def presets(self, module_id: str) -> list[AnalysisConfiguration]:
        """The built-in references of a module. They are templates and never stored."""
        ids = rule_module(module_id).provider_ids
        return [
            AnalysisConfiguration(f"{PRESET_PREFIX}{p.id}", module_id, p.title, None, p.values)
            for p in PRESETS
            if p.id in ids
        ]

    def provider_references(self) -> tuple[list[Reference], list[str]]:
        """Every rule that names a provider: the built-in ones and those of the user, of all
        profiles. Also the names of the user's references that cannot be used as they are."""
        module = rule_module(CloudWafAnalyzer.id)
        found = [Reference(c.id, c.name, c.values) for c in self.presets(module.id)]
        unusable = []
        ids = [m.id for m in RULE_MODULES if m.provider_ids]
        for config in self._analyses.all_configurations(ids):
            if config.is_manual:
                continue  # rules without a provider
            values = {"provider": rule_module(config.module_id).default_provider, **config.values}
            reference = Reference(config.id, config.name, values)
            try:
                checks = module.validate(values)
            except ValidationError:
                unusable.append(config.name)
                continue
            is_known = any(
                r.name.casefold() == reference.name.casefold()
                and r.values.get("provider") == values["provider"]
                and r.values.get("logo", "") == values.get("logo", "")
                and same_rules(r.values, values)
                for r in found
            )
            if any(c.rules for c in checks.values()) and not is_known:
                found.append(reference)
        return found, unusable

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
            self._new_name(module_id, profile_id, name),
            profile_id,
            dict(values or {}),
        )
        self._analyses.save_configuration(config)
        return config

    def _new_name(self, module_id: str, profile_id: str | None, name: str) -> str:
        """Checks the modules that share their profiles; the database knows only one."""
        name = validate_name(name, CONFIG_NAME)
        if rule_module(module_id).provider_ids and profile_id:
            taken = {c.name.casefold() for c in self.configurations(module_id, profile_id)}
            if name.casefold() in taken:
                raise ValidationError(f"A configuration named “{name}” already exists here")
        return name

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
        if name.strip().casefold() != config.name.casefold():
            name = self._new_name(config.module_id, config.profile_id, name)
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
        lookups = self._sessions.results(inspection_id)
        results = analyze_references(module, lookups, references)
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
        if module.by_provider:
            session.counts = self._domain_counts(session, lookups, results)
        self._analyses.create(session, results)
        log.info("Analysis %s stored for %d lookups", module.id, len(results))
        return session

    @staticmethod
    def _domain_counts(
        session: AnalysisSession, lookups: Sequence[LookupResult], results: Sequence[AnalysisResult]
    ) -> dict[str, int]:
        rows = [AnalysisRow(a, b) for a, b in zip(lookups, results, strict=True)]
        return domain_statistics(rule_module(session.module_id), session, rows).counts

    def not_used_counts(self, sessions: Sequence[AnalysisSession]) -> dict[str, int]:
        """Domains that match no selected provider, by analysis. Others are left out."""
        ids = [
            s.id
            for s in sessions
            if any(m.id == s.module_id and m.by_provider for m in RULE_MODULES)
            and names_providers(s)
        ]
        found = self._analyses.count_not_used(ids) if ids else {}
        return {i: found.get(i, 0) for i in ids}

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
