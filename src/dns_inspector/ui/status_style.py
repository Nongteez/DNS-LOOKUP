"""Icon, colour and wording for every status. Never colour alone."""

from __future__ import annotations

from collections.abc import Sequence

from dns_inspector.analysis.base_analyzer import RuleAnalyzer
from dns_inspector.analysis.side_by_side import ComparisonStatus
from dns_inspector.models.analysis_result import AnalysisSession, AnalysisStatus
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


def analysis_parts(module: RuleAnalyzer, session: AnalysisSession) -> list[Part]:
    return [(s.label, session.count(s), ANALYSIS_STYLE[s][1]) for s in module.statuses]


def parts_text(parts: Sequence[Part]) -> str:
    return " · ".join(f"{count:,} {name.lower()}" for name, count, _ in parts if count)
