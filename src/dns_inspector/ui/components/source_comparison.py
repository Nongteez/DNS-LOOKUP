"""One name, asked in different ways: Hosts file, operating system and each DNS server.

The origins stay apart, because `nslookup` reads neither the Hosts file nor the DNS cache.
"""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from dns_inspector.app import AppContext
from dns_inspector.models.hosts import HostsAvailability, SystemAnswer
from dns_inspector.models.lookup_result import LookupResult, LookupState
from dns_inspector.ui.components.basic import Button, IconLabel, label
from dns_inspector.ui.components.facts import Fact, add_facts, fact_grid
from dns_inspector.ui.status_style import OVERRIDE_STYLE
from dns_inspector.ui.table_models.results_model import OVERRIDE
from dns_inspector.ui.themes.tokens import Space
from dns_inspector.workers.task import run_in_background

HOSTS = "Hosts File Mapping"
SYSTEM_RESOLUTION = "System Resolution"


class SourceComparison(QWidget):
    def __init__(self, context: AppContext) -> None:
        super().__init__()
        self._context = context
        self.domain = ""
        self._lookups: list[LookupResult] = []
        self._answer: SystemAnswer | None = None
        self._request = 0
        self.facts: list[Fact] = []
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(Space.SM)
        self._layout.addWidget(label("Results by source", "strong"))
        # Shown at the top of the details, where it is visible without scrolling.
        self.mark = QWidget()
        mark = QHBoxLayout(self.mark)
        mark.setContentsMargins(0, 0, 0, 0)
        mark.setSpacing(Space.XS)
        mark.addWidget(IconLabel(*OVERRIDE_STYLE))
        mark.addWidget(label(OVERRIDE, "strong"))
        self._layout.addWidget(
            label(
                "Hosts file and system resolution describe this computer now. They are not part "
                "of the stored inspection.",
                "caption",
                wrap=True,
            )
        )
        self._grid_holder = QWidget()
        self._layout.addWidget(self._grid_holder)
        self.check_button = Button(
            "Check System Resolution",
            "monitor",
            tooltip="Asks the operating system for this name once, as other programs do. "
            "It can send a DNS query to the system's DNS server.",
            on_click=self.check_system,
        )
        self._layout.addWidget(self.check_button)

    @property
    def has_override(self) -> bool:
        return bool(self._context.hosts_monitor.snapshot.mappings_of(self.domain))

    def show_lookups(self, domain: str, lookups: Sequence[LookupResult]) -> None:
        """`lookups` are the stored answers for this domain, one for each DNS server."""
        if domain != self.domain:
            self._forget_answer()
        self.domain, self._lookups = domain, list(lookups)
        self.refresh()

    def refresh(self) -> None:
        if not self.domain:
            return
        facts = [self._hosts_fact(), self._system_fact()]
        facts += [self._lookup_fact(result) for result in self._lookups]
        self.mark.setVisible(self.has_override)
        if facts == self.facts:
            return  # keeps a selection in the values
        self.facts = facts
        holder = QWidget()
        grid: QGridLayout = fact_grid()
        holder.setLayout(grid)
        add_facts(grid, 0, facts, name_width=130)
        self._layout.replaceWidget(self._grid_holder, holder)
        self._grid_holder.deleteLater()
        self._grid_holder = holder

    # -- the origins ---------------------------------------------------------------

    def _hosts_fact(self) -> Fact:
        snapshot = self._context.hosts_monitor.snapshot
        if found := snapshot.mappings_of(self.domain):
            return Fact(HOSTS, "\n".join(f"{m.address} (line {m.line})" for m in found), True)
        if snapshot.is_available:
            return Fact(HOSTS, "No active entry")
        if snapshot.availability is HostsAvailability.NOT_READ:
            return Fact(HOSTS, snapshot.availability.label)
        return Fact(HOSTS, f"Unknown: {snapshot.availability.label.lower()}")

    def _system_fact(self) -> Fact:
        if self._answer is None:
            return Fact(SYSTEM_RESOLUTION, "Not checked")
        text = "\n".join(self._answer.addresses) or self._answer.problem
        return Fact(SYSTEM_RESOLUTION, text, bool(self._answer.addresses))

    @staticmethod
    def _lookup_fact(result: LookupResult) -> Fact:
        name = result.target.lookup_title
        if result.target.server:
            name += f"\n{result.target.server}"
        if result.target.lookup_title.startswith("Custom"):
            name += f"\n{result.resolver}"
        if result.state is LookupState.RESOLVED and result.ips:
            return Fact(name, "\n".join(result.ips), True)
        return Fact(name, result.dns_status.label)

    # -- system resolution ---------------------------------------------------------

    def _forget_answer(self) -> None:
        self._request += 1  # an answer that is still on its way belongs to another name
        self._answer = None
        self.check_button.setEnabled(True)

    def check_system(self) -> None:
        self._request += 1
        request, domain = self._request, self.domain
        self.check_button.setEnabled(False)

        def done(answer: SystemAnswer) -> None:
            if request == self._request:
                self._answer = answer
                self.check_button.setEnabled(True)
                self.refresh()

        run_in_background(
            self,
            lambda: self._context.hosts.ask_system(domain),
            done,
            lambda message: done(SystemAnswer(problem=message)),
        )
