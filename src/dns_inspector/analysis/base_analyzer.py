"""What an analysis module is, and the parts that rule-based modules share.

A module reads stored DNS results and never looks anything up. The UI, storage and
exports are built from the declarations here, so a new module needs a class and a
line in `registry.py`.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import ClassVar

from dns_inspector.analysis.cname_rules import parse_cname_rules
from dns_inspector.core.errors import ValidationError
from dns_inspector.core.subnet_matcher import SubnetMatcher, parse_subnets
from dns_inspector.models.analysis_result import (
    AnalysisResult,
    AnalysisStatus,
    RuleMatch,
)
from dns_inspector.models.lookup_result import LookupResult
from dns_inspector.models.subnet import LineIssue

MAX_TEXT = 300


class AnalysisModule:
    """Declarations every module has, whether it uses rules or not."""

    id: ClassVar[str]
    name: ClassVar[str]
    icon: ClassVar[str]
    description: ClassVar[str]
    note: ClassVar[str]  # what the result does not prove
    min_resolvers: ClassVar[int] = 1
    # A module that needs more than stored DNS results must say so here. The analysis
    # service refuses to run it until the user has agreed.
    requires_network: ClassVar[bool] = False


class FieldKind(StrEnum):
    ADDRESSES = "addresses"
    CNAMES = "cnames"
    TEXT = "text"
    DATE = "date"

    @property
    def is_rules(self) -> bool:
        return self in (FieldKind.ADDRESSES, FieldKind.CNAMES)


@dataclass(frozen=True, slots=True)
class ConfigField:
    key: str
    label: str
    kind: FieldKind
    hint: str = ""
    placeholder: str = ""


@dataclass(frozen=True, slots=True)
class FieldCheck:
    """The result of validating one configuration field."""

    rules: tuple = ()
    errors: tuple[LineIssue, ...] = ()
    duplicates: tuple[LineIssue, ...] = ()


def check_field(field: ConfigField, text: str) -> FieldCheck:
    if field.kind is FieldKind.ADDRESSES:
        found = parse_subnets(text)
        return FieldCheck(found.rules, found.errors, found.duplicates)
    if field.kind is FieldKind.CNAMES:
        return FieldCheck(*parse_cname_rules(text))
    message = ""
    if len(text) > MAX_TEXT:
        message = f"Use at most {MAX_TEXT} characters"
    elif field.kind is FieldKind.DATE and text.strip():
        try:
            date.fromisoformat(text.strip())
        except ValueError:
            message = "Enter a date as YYYY-MM-DD"
    return FieldCheck(errors=(LineIssue(1, text, message),) if message else ())


class RuleAnalyzer(AnalysisModule, ABC):
    """Compares every DNS result with rules that the user configured."""

    fields: ClassVar[tuple[ConfigField, ...]]
    statuses: ClassVar[tuple[AnalysisStatus, ...]]  # the summary metrics, in order
    match_title: ClassVar[str]  # column title for the rule that matched
    uses_cname: ClassVar[bool] = False
    action: ClassVar[str] = "Apply Comparison"
    default_name: ClassVar[str]  # of the first configuration
    provider_ids: ClassVar[tuple[str, ...]] = ()  # built-in references; empty: no providers
    # Of references that were stored before they could name a provider or none.
    default_provider: ClassVar[str] = ""
    combines: ClassVar[bool] = False  # one analysis may use several references
    by_provider: ClassVar[bool] = False  # the user selects providers; domains count once
    # Which outcome a domain gets when its references differ, the most telling one first: a
    # domain that lines up with one reference is not "Mixed" because of the others.
    combine_order: ClassVar[tuple[AnalysisStatus, ...]] = (
        AnalysisStatus.MATCHED,
        AnalysisStatus.MIXED,
        AnalysisStatus.NOT_MATCHED,
        AnalysisStatus.INSUFFICIENT_DATA,
        AnalysisStatus.NOT_EVALUATED,
    )

    def check(self, values: dict[str, str]) -> dict[str, FieldCheck]:
        return {f.key: check_field(f, values.get(f.key, "")) for f in self.fields}

    def validate(self, values: dict[str, str]) -> dict[str, FieldCheck]:
        """Like `check`, but refuses invalid input instead of describing it."""
        checks = self.check(values)
        for field in self.fields:
            if errors := checks[field.key].errors:
                where = f", line {errors[0].line}" if field.kind.is_rules else ""
                raise ValidationError(f"{field.label}{where}: {errors[0].message}")
        return checks

    def analyze(
        self, results: Sequence[LookupResult], values: dict[str, str]
    ) -> list[AnalysisResult]:
        checks = self.validate(values)
        if not any(checks[f.key].rules for f in self.fields):
            status = AnalysisStatus.NOT_EVALUATED
            return [
                AnalysisResult(r.position, status, message="No reference rules are configured.")
                for r in results
            ]
        return self.evaluate(results, {key: check.rules for key, check in checks.items()})

    @abstractmethod
    def evaluate(
        self, results: Sequence[LookupResult], rules: dict[str, tuple]
    ) -> list[AnalysisResult]:
        """Judge every result. At least one rule exists and all are valid."""


def match_addresses(matcher: SubnetMatcher, ips: Sequence[str]) -> list[RuleMatch]:
    found = ((ip, matcher.match(ip)) for ip in ips)
    return [RuleMatch(ip, r.text, r.label) if r else RuleMatch(ip) for ip, r in found]


def share_status(hits: int, total: int) -> AnalysisStatus:
    if hits == total:
        return AnalysisStatus.MATCHED
    return AnalysisStatus.MIXED if hits else AnalysisStatus.NOT_MATCHED


def judge_addresses(results: Sequence[LookupResult], rules: tuple) -> list[AnalysisResult]:
    matcher = SubnetMatcher(rules)
    return [_judge_addresses(r, matcher) for r in results]


def _judge_addresses(result: LookupResult, matcher: SubnetMatcher) -> AnalysisResult:
    if not result.ips:
        message = f"No resolved address to compare ({result.dns_status.label})."
        return AnalysisResult(result.position, AnalysisStatus.NOT_EVALUATED, message=message)
    matches = match_addresses(matcher, result.ips)
    status = share_status(sum(m.rule is not None for m in matches), len(matches))
    return AnalysisResult(result.position, status, tuple(matches))


class AddressAnalyzer(RuleAnalyzer):
    """Compares resolved addresses with address and CIDR rules."""

    ADDRESSES = "addresses"
    statuses = (
        AnalysisStatus.MATCHED,
        AnalysisStatus.NOT_MATCHED,
        AnalysisStatus.MIXED,
        AnalysisStatus.NOT_EVALUATED,
    )

    def evaluate(
        self, results: Sequence[LookupResult], rules: dict[str, tuple]
    ) -> list[AnalysisResult]:
        return judge_addresses(results, rules[self.ADDRESSES])
