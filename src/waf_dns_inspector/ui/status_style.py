"""Icon, colour and wording for every status. Never colour alone."""

from __future__ import annotations

from waf_dns_inspector.models.inspection import SessionStatus, Summary
from waf_dns_inspector.models.lookup_result import WafStatus

# Lucide renamed "circle-help" to "circle-question-mark"; the drawing is the same.
WAF_STYLE: dict[WafStatus, tuple[str, str]] = {
    WafStatus.MATCHED: ("circle-check", "success"),
    WafStatus.NOT_MATCHED: ("circle-x", "danger"),
    WafStatus.MIXED: ("triangle-alert", "warning"),
    WafStatus.UNRESOLVED: ("circle-question-mark", "neutral"),
    WafStatus.ERROR: ("circle-alert", "error"),
    WafStatus.NOT_EVALUATED: ("circle-minus", "info"),
    WafStatus.PENDING: ("clock", "text_muted"),
    WafStatus.RUNNING: ("loader-circle", "info"),
    WafStatus.CANCELLED: ("ban", "text_muted"),
}

SESSION_STYLE: dict[SessionStatus, tuple[str, str]] = {
    SessionStatus.RUNNING: ("loader-circle", "info"),
    SessionStatus.COMPLETED: ("circle-check", "text_secondary"),
    SessionStatus.CANCELLED: ("ban", "text_muted"),
    SessionStatus.INTERRUPTED: ("triangle-alert", "warning"),
}


def summary_parts(summary: Summary) -> list[tuple[str, int, str]]:
    """(label, count, colour token) in display order."""
    return [
        ("Matched", summary.matched, "success"),
        ("Not Matched", summary.not_matched, "danger"),
        ("Mixed", summary.mixed, "warning"),
        ("Resolved", summary.not_evaluated, "info"),  # DNS-only inspections
        ("Unresolved", summary.unresolved, "neutral"),
        ("Errors", summary.error, "error"),
    ]


def summary_text(summary: Summary) -> str:
    parts = [f"{count} {label.lower()}" for label, count, _ in summary_parts(summary) if count]
    if summary.cancelled:
        parts.append(f"{summary.cancelled} cancelled")
    return " · ".join(parts) or "No results"
