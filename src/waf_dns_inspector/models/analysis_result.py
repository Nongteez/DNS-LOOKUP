"""What an analysis module found in stored DNS results."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum

from waf_dns_inspector.models.lookup_result import LookupResult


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


@dataclass(frozen=True, slots=True)
class RuleMatch:
    """One value from the DNS answer and the rule it matched, if any."""

    value: str
    rule: str | None = None
    label: str = ""
    kind: EvidenceKind = EvidenceKind.IP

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
        return sum(
            m.kind is EvidenceKind.IP and (m.rule is not None) is matched for m in self.matches
        )


@dataclass(frozen=True, slots=True)
class AnalysisRow:
    """A DNS result together with what one analysis says about it."""

    lookup: LookupResult
    analysis: AnalysisResult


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

    @property
    def total(self) -> int:
        return sum(self.counts.values())

    def count(self, status: AnalysisStatus) -> int:
        return self.counts.get(status.value, 0)

    @staticmethod
    def count_all(results: Iterable[AnalysisResult]) -> dict[str, int]:
        return dict(Counter(r.status.value for r in results))
