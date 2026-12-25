"""What an analysis module found in stored DNS results."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from dns_inspector.models.lookup_result import LookupResult


class AnalysisStatus(StrEnum):
    MATCHED = "matched"
    NOT_MATCHED = "not_matched"
    MIXED = "mixed"
    NOT_EVALUATED = "not_evaluated"  # there was nothing to compare, or no rule
    INSUFFICIENT_DATA = "insufficient_data"  # the DNS answer lacks what the rules need

    @property
    def label(self) -> str:
        return self.value.replace("_", " ").title()


class EvidenceKind(StrEnum):
    IP = "ip"
    CNAME = "cname"

    @property
    def label(self) -> str:
        return self.value.upper()


@dataclass(frozen=True, slots=True)
class RuleMatch:
    """One value from the DNS answer and the rule it matched, if any."""

    value: str
    rule: str | None = None
    label: str = ""
    kind: EvidenceKind = EvidenceKind.IP
    reference: str = ""  # ID of an additional reference; empty for the main one

    @property
    def text(self) -> str:
        if self.rule is None:
            return "no matching rule"
        return f"{self.rule} ({self.label})" if self.label else self.rule


@dataclass(frozen=True, slots=True)
class AnalysisResult:
    position: int  # of the DNS result
    status: AnalysisStatus
    matches: tuple[RuleMatch, ...] = ()
    message: str = ""

    @property
    def matched_rules(self) -> list[str]:
        return list(dict.fromkeys(m.rule for m in self.matches if m.rule))

    def count_ips(self, *, matched: bool) -> int:
        return len(
            {
                m.value
                for m in self.matches
                if m.kind is EvidenceKind.IP and (m.rule is not None) is matched
            }
        )


@dataclass(frozen=True, slots=True)
class AnalysisRow:
    """A DNS result together with what one analysis says about it."""

    lookup: LookupResult
    analysis: AnalysisResult


@dataclass(frozen=True, slots=True)
class Reference:
    """Reference data as it was when an analysis used it."""

    id: str
    name: str
    values: dict[str, str]


def same_rules(first: dict[str, str], second: dict[str, str]) -> bool:
    """An empty field is the same as a missing one; logo and provider are no rules.

    Manual rules are never the same as a reference profile, because they name no provider.
    """
    no_rule = ("logo", "provider", "edited")
    one, two = ({k: v for k, v in d.items() if v and k not in no_rule} for d in (first, second))
    return one == two


@dataclass(slots=True)
class AnalysisSession:
    """One finished analysis. It never changes; applying rules again adds a new one."""

    id: str
    inspection_id: str
    module_id: str
    config_id: str
    config_name: str
    values: dict[str, str]  # the rules that were used, not the current ones
    created_at: str
    counts: dict[str, int] = field(default_factory=dict)  # by AnalysisStatus value
    more: tuple[Reference, ...] = ()  # references that the user added to this analysis

    @property
    def all_references(self) -> tuple[Reference, ...]:
        return (Reference(self.config_id, self.config_name, self.values), *self.more)

    @property
    def title(self) -> str:
        return " + ".join(r.name for r in self.all_references)

    def has_rules_of(self, references: Sequence[Reference]) -> bool:
        """Whether an analysis with these references would use the same rules."""
        mine = self.all_references
        return len(mine) == len(references) and all(
            same_rules(a.values, b.values) for a, b in zip(mine, references, strict=True)
        )

    @property
    def total(self) -> int:
        return sum(self.counts.values())

    def count(self, status: AnalysisStatus) -> int:
        return self.counts.get(status.value, 0)

    @staticmethod
    def count_all(results: Iterable[AnalysisResult]) -> dict[str, int]:
        return dict(Counter(r.status.value for r in results))
