"""What an inspection will do, before anything is sent."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QVBoxLayout, QWidget

from dns_inspector.core.clock import duration_text, plural
from dns_inspector.models.direct_access import Origin, Target
from dns_inspector.services.direct_inspector import Plan
from dns_inspector.ui.components.basic import Banner, label
from dns_inspector.ui.components.facts import Fact, add_facts, fact_grid
from dns_inspector.ui.components.table import DataTable
from dns_inspector.ui.dialogs.base import Dialog
from dns_inspector.ui.table_models.list_model import ListColumn, ListModel
from dns_inspector.ui.themes.tokens import Size, Space
from dns_inspector.workers.task import run_in_background

type _Request = tuple[Target, Origin | None]
_COLUMNS: list[ListColumn[_Request]] = [
    ListColumn("Application", 170, lambda r: r[0].name),
    ListColumn("Request", 250, lambda r: f"GET {r[0].url(r[1])}"),
    ListColumn(
        "Connects to",
        210,
        lambda r: r[1].label if r[1] else "Address from the system's name resolution",
        token=lambda r: "text" if r[1] else "text_secondary",
    ),
    ListColumn("Purpose", 110, lambda r: "Direct Access" if r[1] else "Normal Access"),
]


class RunDialog(Dialog):
    """Read-only preview. It starts only after the user confirms the authorization."""

    def __init__(self, parent: QWidget | None, make_plan: Callable[[], Plan], *, retest: bool):
        title = "Review the retest" if retest else "Review the inspection"
        super().__init__(parent, title, width=800)
        self.plan: Plan | None = None
        self.waiting = label("Checking the inventory and this computer…", "muted")
        self.body.addWidget(self.waiting)
        self._content = QVBoxLayout()
        self._content.setSpacing(Space.SM)
        self.body.addLayout(self._content, 1)
        self.exclude = QCheckBox()
        self.exclude.toggled.connect(self._update)
        self.exclude.hide()
        self.body.addWidget(self.exclude)
        self.authorized = QCheckBox("I am authorized to test all endpoints in this list")
        self.authorized.toggled.connect(self._update)
        self.authorized.hide()
        self.body.addWidget(self.authorized)
        self.add_button("Cancel")
        self.start = self.add_button("Start Retest" if retest else "Start Inspection", "primary",
                                     self.accept, default=True)  # fmt: skip
        self.start.setEnabled(False)
        run_in_background(self, make_plan, self._show, self._failed)

    def _failed(self, message: str) -> None:
        self.waiting.setText(message)

    def _update(self) -> None:
        plan = self.plan
        self.start.setEnabled(
            plan is not None
            and not plan.blockers
            and self.authorized.isChecked()
            and (not plan.invalid or self.exclude.isChecked())
        )

    def _show(self, plan: Plan) -> None:
        self.plan = plan
        self.waiting.hide()
        columns = QHBoxLayout()
        columns.setSpacing(Space.XL)
        for facts in self._facts(plan):
            grid = fact_grid()
            add_facts(grid, 0, facts, name_width=128)
            half = QVBoxLayout()
            half.addLayout(grid)
            half.addStretch()
            columns.addLayout(half, 1)
        self._content.addLayout(columns)
        for tone, text in self._notices(plan):
            self._content.addWidget(Banner(tone, text))
        if plan.targets:
            self._content.addWidget(label("Requests that will be sent", "strong"))
            requests: list[_Request] = [(t, o) for t in plan.targets for o in (None, *t.origins)]
            model: ListModel[_Request] = ListModel(_COLUMNS)
            model.set_rows(requests)
            self.requests = DataTable(model, "Requests that will be sent")
            for index, column in enumerate(_COLUMNS):
                self.requests.setColumnWidth(index, column.width)
            self.requests.horizontalHeader().setStretchLastSection(True)
            self.requests.setMinimumHeight(32 + 4 * Size.ROW)
            self._content.addWidget(self.requests, 1)
        count = len(plan.invalid)
        self.exclude.setText(
            f"Leave out {plural(count, 'invalid entry')}".replace("entrys", "entries")
        )
        self.exclude.setVisible(bool(count and plan.targets))
        self.authorized.setVisible(bool(plan.targets))
        self._update()
        self.adjustSize()

    @staticmethod
    def _facts(plan: Plan) -> tuple[list[Fact], list[Fact]]:
        settings, environment = plan.settings, plan.environment
        shortest = max(0, plan.http_requests - 1) * settings.interval_ms / 1000
        requests = f"{plan.steps:,}: {plural(len(plan.targets), 'DNS lookup')}, "
        requests += plural(plan.http_requests, "HTTP request")
        if settings.retries:
            requests += f" (at most {plan.most_requests:,} with retries)"
        return (
            [
                Fact("Profile", plan.profile.name),
                Fact("Applications", f"{len(plan.targets):,}"),
                Fact("Origins", f"{plan.origin_count:,}"),
                Fact("Without an origin", f"{len(plan.without_origin):,}"),
                Fact("Planned requests", requests),
                Fact("Shortest duration", duration_text(shortest)),
            ],
            [
                Fact(
                    "Expected provider", ", ".join(dict.fromkeys(t.provider for t in plan.targets))
                ),
                Fact("DNS server", settings.target.label),
                Fact("Engine", environment.engine.label),
                Fact("Proxy", f"{environment.proxy} (not used)" if environment.proxy else "None"),
                Fact("Hosts file entries", f"{len(plan.overridden):,} for these domains"),
                Fact("Timeout, retries", f"{settings.timeout_s} s, {settings.retries}"),
                Fact(
                    "Load",
                    f"{plural(settings.workers, 'application')} at a time, at least "
                    f"{settings.interval_ms:,} ms between requests",
                ),
                Fact("Testing network", settings.network or "Not recorded"),
            ],
        )

    @staticmethod
    def _notices(plan: Plan) -> list[tuple[str, str]]:
        found = [("danger", text) for text in plan.blockers]
        if plan.invalid:
            lines = [
                f"Row {row + 1}, {plan.profile.applications[row].name.strip() or 'no name'}: "
                f"{check.errors[0].text}"
                for row, check in plan.invalid[:4]
            ]
            more = len(plan.invalid) - len(lines)
            if more:
                lines.append(f"and {more:,} more. Use the filter “With errors” to see them.")
            found.append(("warning", "These entries cannot be tested:\n" + "\n".join(lines)))
        if plan.edges:
            names = [f"{o.address} of {t.name} ({name})" for t, o, name in plan.edges[:3]]
            text = ", ".join(names) + (f" and {len(plan.edges) - 3} more" * (len(plan.edges) > 3))
            found.append(
                ("warning", f"These origins lie in the published ranges of a Cloud WAF, so they "
                 f"are probably not origins: {text}.")
            )  # fmt: skip
        if plan.unmapped:
            found.append(
                ("warning", f"No mapping rule is known for {', '.join(plan.unmapped[:4])}, so "
                 "these routes cannot be verified. Add a reference profile in Cloud WAF Analysis, "
                 "or enter the expected CNAME.")
            )  # fmt: skip
        if plan.unusable:
            found.append(
                ("warning", "These reference profiles have invalid rules and are not used: "
                 f"{', '.join(plan.unusable[:4])}.")
            )  # fmt: skip
        if plan.overridden:
            names = ", ".join(t.domain for t in plan.overridden[:4])
            more = len(plan.overridden) - 4
            found.append(
                ("warning", f"The Hosts file of this computer redirects {names}"
                 f"{f' and {more:,} more' if more > 0 else ''}. Their normal access does not show "
                 "the public route. The file is not changed.")
            )  # fmt: skip
        if plan.environment.hosts_problem:
            found.append(("warning", f"{plan.environment.hosts_problem}, so redirections by it "
                          "cannot be detected."))  # fmt: skip
        if plan.environment.proxy:
            found.append(
                ("info", "This computer uses a proxy. The test connects without it, so the result "
                 "can differ from a browser.")
            )  # fmt: skip
        return found
