"""The state of one inspection. Applications and origins are always counted apart."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QSizePolicy,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

from dns_inspector.analysis.provider_statistics import ProviderCount
from dns_inspector.core.clock import local_text, plural
from dns_inspector.core.direct_assessment import AppRow
from dns_inspector.core.direct_filter import (
    COMBINED,
    DETECTED,
    DIRECT,
    FINAL,
    NOBODY,
    NORMAL,
    NOT_DETECTED,
    ROUTE,
    distribution,
    exposed_by_provider,
    group_label,
    provider_counts,
)
from dns_inspector.models.direct_access import (
    Assessment,
    Combined,
    Exchange,
    InspectionKind,
    RouteStatus,
)
from dns_inspector.models.inspection import SessionStatus
from dns_inspector.services.direct_service import Loaded
from dns_inspector.ui.components.basic import Banner, Button, EmptyState, IconLabel, label, scroll
from dns_inspector.ui.components.facts import ValueText
from dns_inspector.ui.components.provider_breakdown import ProviderBreakdown
from dns_inspector.ui.components.provider_logo import LogoImages
from dns_inspector.ui.components.summary import Metric, SummaryCards
from dns_inspector.ui.direct.parts import BarChart, bars, lasted, list_table
from dns_inspector.ui.status_style import (
    ASSESSMENT_STYLE,
    COMBINED_STYLE,
    RESPONSE_STYLE,
    ROUTE_STYLE,
    SESSION_STYLE,
)
from dns_inspector.ui.table_models.list_model import ListColumn, ListFilter, ListModel
from dns_inspector.ui.themes.tokens import Size, Space

A = Assessment
ORDER = (A.CONFIRMED, A.OBSERVED, A.REVIEW, A.INCONCLUSIVE, A.UNREACHABLE, A.NOT_TESTED)
ROUTES = (
    Metric("Total Applications", "list-checks"),
    *(Metric(s.label, *ROUTE_STYLE[s]) for s in RouteStatus),
)
_COLUMNS: list[ListColumn[AppRow]] = [
    ListColumn("Application Name", 190, lambda r: r.target.name),
    ListColumn("Domain", 180, lambda r: r.target.domain),
    ListColumn(
        "Route Status",
        132,
        lambda r: r.route.label,
        icon=lambda r: ROUTE_STYLE[r.route],
        token=lambda r: ROUTE_STYLE[r.route][1],
    ),
    ListColumn(
        "Final Assessment",
        212,
        lambda r: r.final.label,
        icon=lambda r: ASSESSMENT_STYLE[r.final],
        token=lambda r: ASSESSMENT_STYLE[r.final][1],
        sort=lambda r: ORDER.index(r.final),
    ),
    ListColumn("Remediation", 130, lambda r: r.remediation.label),
    ListColumn("Direct Access", 180, lambda r: r.direct_summary),
]


def _match(count: ProviderCount) -> str:
    what = f"{plural(count.domains, 'application')} of {count.total:,}"
    if count.provider:
        return (
            f"DNS of {what} matches {count.name}. An application can match several providers.\n"
            "Show these applications"
        )
    return f"DNS of {what} matches no known provider, or was not tested.\nShow these applications"


def _exposed(count: ProviderCount) -> str:
    return (
        f"{count.domains:,} of {plural(count.total, 'application')} that DNS leads to "
        f"{count.name} can still be reached directly at an origin.\nShow these applications"
    )


class DirectOverviewTab(QWidget):
    run_requested = Signal()
    application_opened = Signal(int)
    filter_requested = Signal(str, str)  # category and option of the Results tab
    exposed_requested = Signal(str, bool)  # provider or all of them; also open the export

    def __init__(self, images: LogoImages) -> None:
        super().__init__()
        self._stack = QStackedLayout(self)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, Space.SM, 0)
        layout.setSpacing(Space.SM)
        status = QHBoxLayout()
        status.setSpacing(Space.SM)
        self.status_icon = IconLabel("circle-check")
        status.addWidget(self.status_icon)
        self.status = ValueText("", name="Inspection")
        status.addWidget(self.status, 1)
        layout.addLayout(status)
        self.scope = label("", "secondary", wrap=True)
        layout.addWidget(self.scope)
        self.notice = Banner("warning")
        layout.addWidget(self.notice)
        layout.addLayout(self._combined(images))
        layout.addSpacing(Space.SM)
        self.routes = SummaryCards(ROUTES)
        self.routes.bar.hide()  # the cards have the names and the numbers
        for name, card in self.routes.cards.items():
            status = next((s.value for s in RouteStatus if s.label == name), "")
            card.make_clickable("Show these applications")
            card.clicked.connect(lambda s=status: self.filter_requested.emit(ROUTE if s else "", s))
        layout.addWidget(self.routes)
        self.providers = ProviderBreakdown(images, _match, clickable=True)
        self.providers.chosen.connect(
            lambda c: self.filter_requested.emit(DETECTED, c.provider.key if c.provider else NOBODY)
        )
        layout.addWidget(self.providers)
        layout.addSpacing(Space.SM)
        self.normal_chart = BarChart("Applications by normal response")
        self.direct_chart = BarChart("Origins by direct response")
        self.app_chart = BarChart("Applications by final assessment")
        self.origin_chart = BarChart("Origins by final assessment")
        charts = QGridLayout()
        charts.setHorizontalSpacing(Space.XL)
        charts.setVerticalSpacing(Space.LG)
        for number, (title, chart, category) in enumerate((
            ("Normal response, by application", self.normal_chart, NORMAL),
            ("Direct response, by origin", self.direct_chart, DIRECT),
            ("Final assessment, by application", self.app_chart, FINAL),
            ("Final assessment, by origin", self.origin_chart, ""),
        )):  # fmt: skip
            box = QVBoxLayout()
            box.setSpacing(Space.SM)
            box.addWidget(label(title, "strong"))
            box.addWidget(chart)
            box.addStretch()
            charts.addLayout(box, number // 2, number % 2)
            charts.setColumnStretch(number % 2, 1)
            if category:
                chart.chosen.connect(lambda key, c=category: self.filter_requested.emit(c, key))
        layout.addLayout(charts)
        layout.addWidget(
            label(
                "The colours of responses are those of the protocol, not a judgement: a green "
                "direct response means that the origin answered. Routed means that DNS matches the "
                "expected provider, not that requests pass through it. Unreachable means that no "
                "connection was possible from the testing network, not why.",
                "caption",
                wrap=True,
            )
        )
        layout.addSpacing(Space.SM)
        self.actions_title = label("Applications requiring action", "section")
        layout.addWidget(self.actions_title)
        self.model: ListModel[AppRow] = ListModel(_COLUMNS)
        self.filter = ListFilter(self.model)
        self.actions = list_table(
            self.filter, _COLUMNS, "Applications requiring action", multi=False
        )
        self.actions.activated_row.connect(
            lambda row: self.application_opened.emit(self.filter.row_at(row).target.index)
        )
        layout.addWidget(self.actions)
        self.no_actions = label(
            "No application is marked for action. This does not confirm that direct access is "
            "blocked.",
            "muted",
            wrap=True,
        )
        layout.addWidget(self.no_actions)
        layout.addStretch()
        self._stack.addWidget(scroll(body))
        self.empty = EmptyState(
            "arrow-left-right",
            "No inspection yet",
            "Enter the applications on the Configuration tab, then run the inspection.",
            Button("Run Inspection…", "play", "primary", on_click=self.run_requested.emit),
        )
        self._stack.addWidget(self.empty)
        self.show_loaded(None)

    def _combined(self, images: LogoImages) -> QHBoxLayout:
        """The main question: routed through the Cloud WAF, and still directly accessible?"""
        self.combined_chart = BarChart("Applications by combined result")
        self.combined_chart.chosen.connect(lambda key: self.filter_requested.emit(COMBINED, key))
        left = QVBoxLayout()
        left.setSpacing(Space.SM)
        left.addWidget(label("Cloud WAF route and direct access, by application", "strong"))
        left.addWidget(self.combined_chart)
        left.addStretch()
        self.exposed_title = label(Combined.EXPOSED.label, "strong")
        self.exposed_icon = IconLabel(*COMBINED_STYLE[Combined.EXPOSED])
        title = QHBoxLayout()
        title.setSpacing(Space.SM)
        title.addWidget(self.exposed_icon)
        title.addWidget(self.exposed_title, 1)
        self.exposed = ProviderBreakdown(
            images, _exposed, clickable=True, title="By the provider DNS leads to"
        )
        self.exposed.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.exposed.chosen.connect(lambda c: self.exposed_requested.emit(c.provider.key, False))
        self.exposed_text = label("", "secondary", wrap=True)
        self.show_button = Button(
            "Show Applications", on_click=lambda: self.exposed_requested.emit("", False)
        )
        self.export_button = Button(
            "Export…",
            "download",
            tooltip="Export only the routed applications with confirmed direct access",
            on_click=lambda: self.exposed_requested.emit("", True),
        )
        actions = QHBoxLayout()
        actions.setSpacing(Space.SM)
        actions.addWidget(self.show_button)
        actions.addWidget(self.export_button)
        actions.addStretch()
        right = QVBoxLayout()
        right.setSpacing(Space.SM)
        right.addLayout(title)
        right.addWidget(self.exposed_text)
        right.addWidget(self.exposed)
        right.addLayout(actions)
        right.addStretch()
        row = QHBoxLayout()
        row.setSpacing(Space.XL)
        row.addLayout(left, 1)
        row.addLayout(right, 1)
        return row

    def _show_combined(self, loaded: Loaded) -> None:
        totals = loaded.totals
        self.combined_chart.set_items(
            bars(totals.combined, list(Combined), COMBINED_STYLE), [c.value for c in Combined]
        )
        count = totals.combined[Combined.EXPOSED]
        self.exposed_title.setText(f"{Combined.EXPOSED.label}: {count:,}")
        icon, token = COMBINED_STYLE[Combined.EXPOSED]
        self.exposed_icon.set_icon(icon, token if count else "text_muted")
        self.exposed_text.setText(
            "DNS leads to the expected provider, but the application also answers at an origin."
            if count
            else "No routed application has confirmed direct access. This does not confirm that "
            "direct access is blocked."
        )
        self.exposed.setVisible(count > 0)
        self.exposed.show_counts(
            [ProviderCount(p.name, n, every, p) for p, n, every in exposed_by_provider(loaded.rows)]
        )
        self.show_button.setVisible(count > 0)
        self.export_button.setVisible(count > 0)
        self.export_button.setEnabled(bool(loaded.inspection.ended_at))

    def show_loaded(self, loaded: Loaded | None) -> None:
        self._stack.setCurrentIndex(0 if loaded else 1)
        if loaded is None:
            return
        inspection, totals = loaded.inspection, loaded.totals
        self.status_icon.set_icon(*SESSION_STYLE[inspection.status])
        kind = "Retest" if inspection.kind is InspectionKind.RETEST else "Inspection"
        network = inspection.settings.network or "not recorded"
        self.status.setText(
            f"{kind} {inspection.status.label.lower()} · {local_text(inspection.started_at)} · "
            f"Duration {lasted(inspection)} · Testing network: {network}"
        )
        notices = []
        if inspection.status in (SessionStatus.CANCELLED, SessionStatus.INTERRUPTED):
            notices.append(
                f"The inspection did not finish: {inspection.done:,} of {inspection.planned:,} "
                "steps were done. Everything else is counted as not tested."
            )
        if inspection.excluded:
            count = len(inspection.excluded)
            noun = "entry was" if count == 1 else "entries were"
            notices.append(f"{count:,} invalid inventory {noun} left out.")
        if inspection.kind is InspectionKind.RETEST:
            notices.append("This is a retest. The totals of the original inspection do not change.")
        self.notice.text.setText("\n".join(notices))
        self.notice.setVisible(bool(notices))
        origins = f"{plural(totals.applications, 'application')} with "
        origins += f"{plural(totals.origins, 'origin')}, {totals.responding:,} answered"
        if totals.missing_origins:
            origins += f" · {totals.missing_origins:,} without an origin"
        self.scope.setText(origins)
        values = {s.label: totals.routes[s] for s in RouteStatus}
        self.routes.set_values({"Total Applications": totals.applications, **values}, [], 0)
        self._show_combined(loaded)
        self.providers.show_counts(
            [
                ProviderCount(p.name if p else NOT_DETECTED, n, totals.applications, p)
                for p, n in provider_counts(loaded.rows)
            ]
        )
        self._show_responses(self.normal_chart, [r.evidence.normal for r in loaded.rows])
        direct = [o.exchange for r in loaded.rows for o in r.origins if o.origin]
        self._show_responses(self.direct_chart, direct)
        self.app_chart.set_items(
            bars(totals.app_finals, ORDER, ASSESSMENT_STYLE), [a.value for a in ORDER]
        )
        self.origin_chart.set_items(bars(totals.origin_finals, ORDER, ASSESSMENT_STYLE))
        rows = sorted(
            (r for r in loaded.rows if r.needs_action), key=lambda r: ORDER.index(r.final)
        )
        self.actions_title.setText(f"Applications requiring action: {len(rows):,}")
        self.model.set_rows(rows)
        self.actions.setVisible(bool(rows))
        self.no_actions.setVisible(not rows and inspection.status is not SessionStatus.RUNNING)
        shown = min(8, len(rows))
        self.actions.setFixedHeight(36 + shown * Size.ROW + 2)

    @staticmethod
    def _show_responses(chart: BarChart, exchanges: list[Exchange | None]) -> None:
        found = distribution(exchanges)
        items = [
            (group_label(k), n, RESPONSE_STYLE.get(k, ("", "neutral"))[1]) for k, n in found.items()
        ]
        chart.set_items(items, list(found))
