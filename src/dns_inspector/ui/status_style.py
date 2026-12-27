"""Icon, colour and wording for every status. Never colour alone."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from dns_inspector.analysis.base_analyzer import RuleAnalyzer
from dns_inspector.analysis.side_by_side import ComparisonStatus
from dns_inspector.core.direct_filter import response_group
from dns_inspector.core.hosts_compare import Change
from dns_inspector.models.analysis_result import AnalysisStatus
from dns_inspector.models.direct_access import Assessment, Combined, Exchange, RouteStatus
from dns_inspector.models.hosts import EntryStatus
from dns_inspector.models.hosts_backup import Integrity
from dns_inspector.models.inspection import InspectionSession, SessionStatus, Summary
from dns_inspector.models.lookup_result import LookupState

# Lucide renamed "circle-help" to "circle-question-mark"; the drawing is the same.
LOOKUP_STYLE: dict[LookupState, tuple[str, str]] = {
    LookupState.RESOLVED: ("circle-check", "success"),
    LookupState.UNRESOLVED: ("circle-question-mark", "warning"),
    LookupState.ERROR: ("circle-alert", "error"),
    LookupState.CANCELLED: ("ban", "text_muted"),
    LookupState.PENDING: ("clock", "text_muted"),
    LookupState.RUNNING: ("loader-circle", "info"),
}

ANALYSIS_STYLE: dict[AnalysisStatus, tuple[str, str]] = {
    AnalysisStatus.MATCHED: ("circle-check", "success"),
    AnalysisStatus.NOT_MATCHED: ("circle-x", "danger"),
    AnalysisStatus.MIXED: ("triangle-alert", "warning"),
    AnalysisStatus.NOT_EVALUATED: ("circle-minus", "neutral"),
    AnalysisStatus.INSUFFICIENT_DATA: ("circle-dashed", "info"),
}

COMPARISON_STYLE: dict[ComparisonStatus, tuple[str, str]] = {
    ComparisonStatus.IDENTICAL: ("circle-check", "success"),
    ComparisonStatus.DIFFERENT: ("git-compare-arrows", "warning"),
    ComparisonStatus.UNRESOLVED: ("circle-question-mark", "warning"),
    ComparisonStatus.ERROR: ("circle-alert", "error"),
    ComparisonStatus.INSUFFICIENT_DATA: ("circle-dashed", "neutral"),
}

HOSTS_STYLE: dict[EntryStatus, tuple[str, str]] = {
    EntryStatus.ACTIVE: ("circle-check", "success"),
    EntryStatus.COMMENTED: ("circle-minus", "neutral"),
    EntryStatus.INVALID: ("circle-alert", "error"),
    EntryStatus.INCOMPLETE: ("circle-dashed", "info"),
}
CHANGE_STYLE: dict[Change, tuple[str, str]] = {
    Change.SAME: ("minus", "text_muted"),
    Change.ADDED: ("plus", "success"),
    Change.REMOVED: ("trash-2", "danger"),
    Change.MODIFIED: ("pencil", "warning"),
    Change.ENABLED: ("circle-check", "success"),
    Change.DISABLED: ("circle-minus", "neutral"),
}
INTEGRITY_STYLE: dict[Integrity, tuple[str, str]] = {
    Integrity.VERIFIED: ("circle-check", "success"),
    Integrity.CHANGED: ("triangle-alert", "warning"),
    Integrity.UNRECORDED: ("circle-question-mark", "neutral"),
    Integrity.UNREADABLE: ("circle-alert", "error"),
}
OVERRIDE_STYLE = ("file-text", "info")  # information, not a problem

# No green here: an unreachable origin does not prove that a site is protected.
ASSESSMENT_STYLE: dict[Assessment, tuple[str, str]] = {
    Assessment.CONFIRMED: ("circle-alert", "danger"),
    Assessment.OBSERVED: ("globe", "warning"),
    Assessment.REVIEW: ("triangle-alert", "warning"),
    Assessment.INCONCLUSIVE: ("circle-question-mark", "neutral"),
    Assessment.UNREACHABLE: ("circle-minus", "info"),
    Assessment.NOT_TESTED: ("circle-dashed", "text_muted"),
}
# "Routed" is no green here either: it says nothing about the origin.
COMBINED_STYLE: dict[Combined, tuple[str, str]] = {
    Combined.EXPOSED: ("circle-alert", "danger"),
    Combined.POTENTIAL: ("globe", "warning"),
    Combined.UNREACHABLE: ("circle-minus", "info"),
    Combined.REVIEW: ("triangle-alert", "warning"),
    Combined.UNTESTED: ("circle-dashed", "text_muted"),
    Combined.NOT_ROUTED: ("circle-x", "danger"),
    Combined.OTHER: ("arrow-left-right", "warning"),
    Combined.UNVERIFIED: ("circle-question-mark", "neutral"),
    Combined.INCONCLUSIVE: ("circle-question-mark", "neutral"),
}
ROUTE_STYLE: dict[RouteStatus, tuple[str, str]] = {
    RouteStatus.ROUTED: ("circle-check", "success"),
    RouteStatus.OTHER: ("arrow-left-right", "warning"),
    RouteStatus.NOT_ROUTED: ("circle-x", "danger"),
    RouteStatus.UNVERIFIED: ("circle-question-mark", "neutral"),
    RouteStatus.DNS_FAILED: ("circle-alert", "error"),
    RouteStatus.NOT_TESTED: ("circle-dashed", "text_muted"),
}
# Colours of the protocol, by `core.direct_filter.response_group`. They do not judge the security:
# a green direct response means that the origin answered.
RESPONSE_STYLE: dict[str, tuple[str, str]] = {
    "2xx": ("circle-check", "success"),
    "3xx": ("arrow-left-right", "info"),
    "4xx": ("triangle-alert", "warning"),
    "5xx": ("circle-x", "danger"),
    "timeout": ("clock", "neutral"),
    "refused": ("circle-minus", "neutral"),
    "tls": ("triangle-alert", "warning"),
    "dns": ("circle-alert", "error"),
    "network": ("circle-alert", "neutral"),
    "cancelled": ("ban", "text_muted"),
    "untested": ("circle-dashed", "text_muted"),
}


def response_style(exchange: Exchange | None) -> tuple[str, str]:
    return RESPONSE_STYLE.get(response_group(exchange), ("globe", "text_secondary"))


SESSION_STYLE: dict[SessionStatus, tuple[str, str]] = {
    SessionStatus.RUNNING: ("loader-circle", "info"),
    SessionStatus.COMPLETED: ("circle-check", "text_secondary"),
    SessionStatus.CANCELLED: ("ban", "text_muted"),
    SessionStatus.INTERRUPTED: ("triangle-alert", "warning"),
}


def inspection_status(session: InspectionSession, *, paused: bool = False) -> tuple[str, str, str]:
    """Sentence, icon and colour for the state that was recorded."""
    match session.status:
        case SessionStatus.RUNNING if paused:
            return "Inspection paused", "pause", "warning"
        case SessionStatus.RUNNING:
            return "Inspection running", "loader-circle", "info"
        case SessionStatus.COMPLETED:
            return "Inspection completed", "circle-check", "success"
        case SessionStatus.CANCELLED:
            return "Inspection cancelled", "ban", "text_muted"
    # The application was closed or stopped during the run; finished lookups were kept.
    kept = session.summary.completed > 0
    text = "Inspection partially completed" if kept else "Inspection interrupted"
    return text, "triangle-alert", "warning"


type Part = tuple[str, int, str]  # (label, count, colour token)


def summary_parts(summary: Summary) -> list[Part]:
    """The counts of an inspection in display order."""
    return [
        ("Resolved", summary.resolved, "success"),
        ("Unresolved", summary.unresolved, "warning"),
        ("Errors", summary.error, "error"),
    ]


def summary_text(summary: Summary) -> str:
    parts = [*summary_parts(summary), ("Cancelled", summary.cancelled, "")]
    return parts_text(parts) or "No results"


def analysis_parts(module: RuleAnalyzer, counts: Mapping[str, int]) -> list[Part]:
    return [(s.label, counts.get(s.value, 0), ANALYSIS_STYLE[s][1]) for s in module.statuses]


def parts_text(parts: Sequence[Part]) -> str:
    return " · ".join(f"{count:,} {name.lower()}" for name, count, _ in parts if count)
