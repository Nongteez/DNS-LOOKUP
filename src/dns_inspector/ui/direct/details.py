"""The evidence of one application: every tool with its command, result and raw output.

Everything comes from the stored inspection. Opening it never sends a request.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from dns_inspector.app import AppContext
from dns_inspector.core.direct_assessment import AppRow, OriginRow
from dns_inspector.core.direct_filter import response_text
from dns_inspector.core.log_sections import COMMAND, LogPart, dns_command, read_log
from dns_inspector.core.redaction import redact_text
from dns_inspector.models.direct_access import APP_LEVEL, AssessmentRecord, Exchange, Stage
from dns_inspector.services.direct_service import Loaded
from dns_inspector.ui.actions import Notify
from dns_inspector.ui.components.basic import (
    Button,
    ElidedLabel,
    IconLabel,
    TabBar,
    bold_width,
    label,
    line,
    scroll,
)
from dns_inspector.ui.components.facts import ValueText, fact_grid
from dns_inspector.ui.components.provider_logo import LogoImages, ProviderLogo
from dns_inspector.ui.direct.evidence import (
    READING,
    Item,
    Section,
    application_section,
    assessment_section,
    dns_sections,
    http_sections,
    inspection_name,
    inventory_section,
    record_items,
    section,
    text_of,
)
from dns_inspector.ui.direct.log_viewer import LogViewer, save_log
from dns_inspector.ui.direct.parts import choice, endpoint_text, to_clipboard
from dns_inspector.ui.status_style import (
    ASSESSMENT_STYLE,
    COMBINED_STYLE,
    ROUTE_STYLE,
    response_style,
)
from dns_inspector.ui.themes.tokens import Size, Space
from dns_inspector.workers.task import run_in_background

OVERVIEW, DNS, NORMAL, DIRECT, ASSESSMENT = range(5)
_TABS = ("Overview", "DNS Lookup", "Normal Access", "Direct Access", "Assessment")
_STAGES = {DNS: Stage.DNS, NORMAL: Stage.NORMAL, DIRECT: Stage.DIRECT}
_TOP = Qt.AlignmentFlag.AlignTop
_NAME = 116  # width of the names
_LONGEST = 44  # characters of a result in the overview
_COMPLETE = "Complete log"
NO_LOG = "The inspection has no log of this step."

type Logs = Mapping[tuple[Stage, int], str]

_COMPARED: tuple[tuple[str, Callable[[Exchange], str], bool], ...] = (
    ("Response", response_text, False),
    ("Connected to", endpoint_text, True),
    ("Page title", lambda e: e.title or ("None" if e.has_response else "—"), False),
    ("Redirect", lambda e: e.location or ("None" if e.has_response else "—"), True),
    ("TLS", lambda e: e.tls.value, False),
    ("Total time", lambda e: f"{e.duration_ms:,} ms" if e.attempts else "—", False),
)


class EvidencePanel(QFrame):
    closed = Signal()
    widened = Signal(bool)  # use the whole page
    assess_requested = Signal(object)  # (AppRow, OriginRow | None)
    log_requested = Signal(int, int)

    def __init__(self, context: AppContext, notify: Notify, images: LogoImages) -> None:
        super().__init__()
        self._context, self._notify, self._images = context, notify, images
        self.setProperty("surface", "details")
        self._loaded: Loaded | None = None
        self._row: AppRow | None = None
        self._shown: tuple = ()
        self._logs: Logs | None = None  # None while they are read
        self._request = 0
        self.tab = OVERVIEW
        self.is_raw = False
        outer = QVBoxLayout(self)
        outer.setContentsMargins(Space.MD, Space.MD, Space.SM, Space.MD)
        outer.setSpacing(Space.SM)
        outer.addLayout(self._heading())
        self.tabs = TabBar([(name, "") for name in _TABS], secondary=True, tight=True)
        self.tabs.changed.connect(self.show_tab)
        outer.addWidget(self.tabs)
        self.origin_box = choice("Origin", [("—", 0)], self._origin_chosen)
        outer.addWidget(self.origin_box)
        self.tools = self._tool_bar()
        outer.addWidget(self.tools)
        self._body = QVBoxLayout()
        holder = QWidget()
        holder.setLayout(self._body)
        self._body.setContentsMargins(0, 0, Space.SM, 0)
        self._content = QWidget()
        self._body.addWidget(self._content)
        self._body.addStretch()
        self._scroll = scroll(holder)
        self.log = LogViewer("Raw output", "Search output")
        self.part_box = choice("Part of the output", [(_COMPLETE, "")], self._show_part)
        self.log.tools.insertWidget(0, self.part_box)
        self._pages = QStackedWidget()
        self._pages.addWidget(self._scroll)
        self._pages.addWidget(self.log)
        outer.addWidget(self._pages, 1)
        self.tabs.select(OVERVIEW)
        margins = outer.contentsMargins()
        self.setMinimumWidth(
            self.tabs.minimumSizeHint().width() + margins.left() + margins.right() + 2
        )

    def _heading(self) -> QHBoxLayout:
        top = QHBoxLayout()
        top.setSpacing(Space.SM)
        self.icon = IconLabel("circle-dashed")
        top.addWidget(self.icon)
        self.name = ElidedLabel("", "section")
        top.addWidget(self.name, 1)
        self.wide_button = Button(
            icon="arrow-left-right", variant="ghost", tooltip="Use the whole width",
            on_click=lambda: self.set_wide(not self._is_wide),
        )  # fmt: skip
        self._is_wide = False
        self.copy_button = Button(
            icon="copy", variant="ghost", tooltip="Copy all details", on_click=self.copy
        )
        self.log_button = Button(
            icon="terminal", variant="ghost", tooltip="Show in Raw Logs", on_click=self._log
        )
        self.assess_button = Button(
            icon="pencil", variant="ghost", tooltip="Assess this origin", on_click=self._assess
        )
        close = Button(
            icon="x", variant="ghost", tooltip="Close details (Esc)", on_click=self.closed.emit
        )
        for button in (self.assess_button, self.copy_button, self.log_button, self.wide_button,
                       close):  # fmt: skip
            top.addWidget(button)
        return top

    def _tool_bar(self) -> QWidget:
        holder = QWidget()
        box = QVBoxLayout(holder)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(Space.SM)
        views = QHBoxLayout()
        views.setSpacing(0)
        self.views: list[Button] = []
        for number, (name, edge) in enumerate((("Parsed Result", "left"), ("Raw Output", "right"))):
            button = Button(name, variant="segment", on_click=lambda n=number: self.show_raw(n > 0))
            button.setProperty("edge", edge)
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.setMinimumWidth(bold_width(button) + 2 * Space.LG)
            views.addWidget(button)
            self.views.append(button)
        self.views[0].setChecked(True)
        views.addStretch()
        box.addLayout(views)
        actions = QHBoxLayout()
        actions.setSpacing(Space.XS)
        self.command_button = Button("Copy Command", "copy", "ghost", on_click=self.copy_command)
        self.output_button = Button("Copy Output", "copy", "ghost", on_click=self.copy_output)
        self.export_button = Button("Export Log…", "download", "ghost", on_click=self.export_log)
        for button in (self.command_button, self.output_button, self.export_button):
            actions.addWidget(button)
        actions.addStretch()
        box.addLayout(actions)
        return holder

    # -- what is shown -----------------------------------------------------------------------------

    @property
    def origin(self) -> OriginRow | None:
        """The origin whose evidence is shown."""
        if self._row is None:
            return None
        return self._row.origins[max(0, self.origin_box.currentData() or 0)]

    def show_place(
        self,
        loaded: Loaded,
        row: AppRow,
        origin: OriginRow | None,
        first: OriginRow | None = None,
    ) -> None:
        """`first` is the origin to start with when the application itself was opened."""
        same = (
            self._row is not None
            and self._loaded is not None
            and self._loaded.inspection.id == loaded.inspection.id
            and self._row.target == row.target
        )
        chosen = origin or (None if same else first)
        index = chosen.index if chosen else self.origin_box.currentData() if same else 0
        history = [r for r in loaded.records if r.app == row.target.index]
        shown = (loaded.inspection.id, loaded.inspection.ended_at, row, index, history)
        if shown == self._shown:
            return
        moved = origin is not None and not (same and self.origin_box.currentData() == index)
        self._shown = shown
        self._loaded, self._row = loaded, row
        self.name.setText(row.target.name)
        self.icon.set_icon(*ASSESSMENT_STYLE[row.final])
        self.icon.setToolTip(row.final.label)
        self.assess_button.setEnabled(bool(loaded.inspection.ended_at))
        self.origin_box.blockSignals(True)
        self.origin_box.clear()
        for o in row.origins:
            text = f"Origin {o.index + 1} of {len(row.origins)}: {o.label}"
            self.origin_box.addItem(text, o.index)
        self.origin_box.setCurrentIndex(index or 0)
        self.origin_box.blockSignals(False)
        if not same:
            self._logs = None
        self._read_logs()
        if moved and self.tab not in (DIRECT, ASSESSMENT):
            self.tab = DIRECT  # the other tools do not depend on the origin
            self.tabs.select(DIRECT)
        self._fill()
        if not same:
            self._scroll.verticalScrollBar().setValue(0)

    def _read_logs(self) -> None:
        assert self._loaded and self._row
        self._request += 1
        request = self._request
        service = self._context.direct
        inspection, app = self._loaded.inspection.id, self._row.target.index

        def read() -> Logs:
            # Written without secrets; an earlier version may have known fewer of them.
            entries = service.logs(inspection, app)
            return {(e.stage, e.origin): redact_text(e.text) for e in entries}

        def done(logs: Logs) -> None:
            if request == self._request and logs != self._logs:
                self._logs = logs
                self._fill()

        run_in_background(self, read, done, lambda _: done({}))

    def show_tab(self, index: int) -> None:
        self.tab = index
        self.tabs.select(index)
        self._fill()
        self._scroll.verticalScrollBar().setValue(0)

    def show_raw(self, raw: bool) -> None:
        self.is_raw = raw
        self.views[int(raw)].setChecked(True)
        self._fill()

    def set_wide(self, wide: bool) -> None:
        if wide != self._is_wide:
            self._is_wide = wide
            text = "Show the list again" if wide else "Use the whole width"
            self.wide_button.setToolTip(text)
            self.wide_button.setAccessibleName(text)
            self.widened.emit(wide)

    def _origin_chosen(self) -> None:
        self._shown = ()
        self._fill()

    # -- the parts of the log ----------------------------------------------------------------------

    def _log_text(self, tab: int, origin: OriginRow | None) -> str:
        if self._logs is None or tab not in _STAGES:
            return ""
        place = origin.index if tab == DIRECT and origin else APP_LEVEL
        return self._logs.get((_STAGES[tab], place), "")

    def _parts(self, tab: int, origin: OriginRow | None) -> list[LogPart] | None:
        """None while the log is read."""
        return None if self._logs is None else read_log(self._log_text(tab, origin))

    def _command(self) -> str:
        parts = self._parts(self.tab, self.origin)
        if not parts:
            return ""
        return dns_command(parts[-1]) if self.tab == DNS else parts[-1].get(COMMAND)

    # -- content -----------------------------------------------------------------------------------

    def _fill(self) -> None:
        row, origin, loaded = self._row, self.origin, self._loaded
        if row is None or origin is None or loaded is None:
            return
        is_tool = self.tab in _STAGES
        self.tools.setVisible(is_tool)
        self.origin_box.setVisible(len(row.origins) > 1 and self.tab in (DIRECT, ASSESSMENT))
        text = self._log_text(self.tab, origin)
        self.command_button.setEnabled(bool(text) and bool(self._command()))
        for button in (self.output_button, self.export_button):
            button.setEnabled(bool(text))
        raw = is_tool and self.is_raw
        self._pages.setCurrentIndex(1 if raw else 0)
        if raw:
            self._fill_raw(text)
            return
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Space.SM)
        if self.tab == OVERVIEW:
            self._sections(layout, [application_section(loaded, row)])
            layout.addWidget(line())
            layout.addWidget(label("Results", "strong"))
            layout.addLayout(self._results(row))
            if (inventory := inventory_section(row.target)).items:
                layout.addWidget(line())
                self._sections(layout, [inventory])
        elif self.tab == ASSESSMENT:
            self._sections(layout, [assessment_section(row, origin)])
            layout.addWidget(line())
            layout.addWidget(label("Normal and direct access", "strong"))
            layout.addLayout(self._comparison(row.evidence.normal, origin))
            for record in reversed(self._history(row)):
                layout.addWidget(line())
                self._sections(layout, [self._record_section(row, record)])
        else:
            self._sections(layout, self._tool(self.tab, row, origin))
        self._body.replaceWidget(self._content, content)
        self._content.hide()  # it is deleted later, and would show through until then
        self._content.deleteLater()
        self._content = content

    def _tool(self, tab: int, row: AppRow, origin: OriginRow) -> list[Section]:
        parts = self._parts(tab, origin)
        if tab == DNS:
            return dns_sections(row, parts)
        return http_sections(row, origin if tab == DIRECT else None, parts)

    def _sections(self, layout: QVBoxLayout, sections: Sequence[Section]) -> None:
        for number, part in enumerate(sections):
            if number:
                layout.addWidget(line())
            if part.title:
                layout.addWidget(label(part.title, "strong"))
            grid = fact_grid()
            for row, item in enumerate(part.items):
                name = label(item.name, "muted", wrap=True)
                name.setFixedWidth(_NAME)
                grid.addWidget(name, row, 0, _TOP)
                grid.addLayout(self._value(item), row, 1)
            layout.addLayout(grid)

    def _value(self, item: Item) -> QHBoxLayout:
        box = QHBoxLayout()
        box.setSpacing(Space.SM)
        if item.provider:
            logo = ProviderLogo(self._images, Size.LOGO_LIST)
            logo.show_logo(item.provider.provider_id, item.provider.logo, item.provider.name)
            box.addWidget(logo, 0, _TOP)
        elif item.style:
            box.addWidget(IconLabel(*item.style), 0, _TOP)
        value = ValueText(item.value, "mono" if item.mono else "plain", item.name)
        box.addWidget(value, 1, Qt.AlignmentFlag.AlignVCenter if item.provider else _TOP)
        return box

    def _results(self, row: AppRow) -> QGridLayout:
        """Every tool with its result. A click opens the evidence."""
        dns = row.evidence.dns
        found: list[tuple[str, str, tuple[str, str], int, int]] = [
            ("DNS Lookup", f"{dns.status}, {row.route.label}" if dns else "Not Tested",
             ROUTE_STYLE[row.route], DNS, 0),
            ("Normal Access", response_text(row.evidence.normal),
             response_style(row.evidence.normal), NORMAL, 0),
        ]  # fmt: skip
        for o in row.origins:
            name = "Direct Access" if len(row.origins) == 1 else f"Direct, origin {o.index + 1}"
            place = f" · {o.origin.address}" if o.origin and len(row.origins) > 1 else ""
            text = f"{response_text(o.exchange)}{place}"
            found.append((name, text, response_style(o.exchange), DIRECT, o.index))
        found.append(
            ("Final Assessment", row.final.label, ASSESSMENT_STYLE[row.final], ASSESSMENT, 0)
        )
        found.append(
            ("Combined Result", row.combined.label, COMBINED_STYLE[row.combined], ASSESSMENT, 0)
        )
        grid = fact_grid()
        for number, (name, text, style, tab, origin) in enumerate(found):
            title = label(name, "muted")
            title.setFixedWidth(_NAME)
            grid.addWidget(title, number, 0)
            box = QHBoxLayout()
            box.setSpacing(Space.SM)
            box.addWidget(IconLabel(*style))
            short = text if len(text) <= _LONGEST else f"{text[:_LONGEST]}…"
            button = Button(short, variant="link", tooltip=f"{text}\nOpen the evidence",
                            on_click=lambda t=tab, o=origin: self._open(t, o))  # fmt: skip
            button.setAccessibleName(f"{name}: {text}. Open the evidence")
            box.addWidget(button)
            box.addStretch()
            grid.addLayout(box, number, 1)
        return grid

    def _open(self, tab: int, origin: int) -> None:
        if tab == DIRECT:
            self.origin_box.setCurrentIndex(origin)
        self.show_tab(tab)

    @staticmethod
    def _comparison(normal: Exchange | None, origin: OriginRow) -> QGridLayout:
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(Space.MD)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)
        for column, title in ((1, "Normal Access"), (2, "Direct Access")):
            grid.addWidget(label(title, "caption"), 0, column)
        for number, (name, value, mono) in enumerate(_COMPARED, start=1):
            title = label(name, "muted")
            title.setFixedWidth(88)
            grid.addWidget(title, number, 0, _TOP)
            for column, exchange in ((1, normal or Exchange()), (2, origin.exchange)):
                side = "Normal access" if column == 1 else "Direct access"
                text = ValueText(value(exchange), "mono" if mono else "plain", f"{side}, {name}")
                grid.addWidget(text, number, column, _TOP)
        return grid

    def _history(self, row: AppRow) -> list[AssessmentRecord]:
        records = self._loaded.records if self._loaded else []
        return [r for r in records if r.app == row.target.index]

    @staticmethod
    def _record_section(row: AppRow, record: AssessmentRecord) -> Section:
        place = "Application"
        if record.origin != APP_LEVEL:
            place = f"Origin {row.origins[record.origin].label}"
        return section("Assessment history", Item("For", place), *record_items(record))

    # -- raw output --------------------------------------------------------------------------------

    def _fill_raw(self, text: str) -> None:
        kept = self.part_box.currentText()
        items = [(_COMPLETE, text)]
        parts = read_log(text)
        for part in parts:
            which = f"Attempt {part.number}: " if len(parts) > 1 else ""
            items += [(f"{which}{name}", value) for name, value in part.sections.items()]
        self.part_box.blockSignals(True)
        self.part_box.clear()
        for name, value in items:
            self.part_box.addItem(name, value)
        self.part_box.setCurrentIndex(max(0, self.part_box.findText(kept)))
        self.part_box.blockSignals(False)
        self._show_part()

    def _show_part(self) -> None:
        text = self.part_box.currentData() or ""
        if not text:
            text = READING if self._logs is None else NO_LOG
        if text != self.log.viewer.content:
            self.log.show_text(text)

    # -- actions -----------------------------------------------------------------------------------

    def _place(self) -> tuple[AppRow, OriginRow | None] | None:
        if self._row is None:
            return None
        return self._row, self.origin if len(self._row.origins) > 1 else None

    def _assess(self) -> None:
        if place := self._place():
            self.assess_requested.emit(place)

    def _log(self) -> None:
        """The record of the shown tool."""
        if self._row and (origin := self.origin):
            index = origin.index if origin.origin and self.tab not in (DNS, NORMAL) else APP_LEVEL
            self.log_requested.emit(self._row.target.index, index)

    def copy_command(self) -> None:
        if command := self._command():
            to_clipboard(command)
            self._notify("Command copied")

    def copy_output(self) -> None:
        """What the program wrote, of every attempt, without the notes of this application."""
        parts = self._parts(self.tab, self.origin) or []
        texts = [
            f"=== Attempt {p.number} ===\n{p.output}" if len(parts) > 1 else p.output for p in parts
        ]
        if any(p.output for p in parts):
            to_clipboard("\n\n".join(texts))
            self._notify("Output copied")
        elif parts:
            self._notify("The program wrote nothing")

    def export_log(self) -> None:
        row, origin = self._row, self.origin
        text = self._log_text(self.tab, origin)
        if row and origin and text:
            what = _TABS[self.tab]
            if self.tab == DIRECT and origin.origin:
                what += f" {origin.origin.address}"
            folder = self._context.storage.layout.exports
            save_log(self, folder, f"{row.target.name}_{what}", text, self._notify)

    def text(self) -> str:
        """The details of all tools. Every origin has a part of its own."""
        row, loaded = self._row, self._loaded
        if row is None or loaded is None:
            return ""
        blocks = [
            f"{row.target.name} ({row.target.domain})\n{inspection_name(loaded)}",
            text_of([application_section(loaded, row), inventory_section(row.target)]),
            f"=== DNS lookup ===\n{text_of(dns_sections(row, self._parts(DNS, None)))}",
            f"=== Normal access ===\n"
            f"{text_of(http_sections(row, None, self._parts(NORMAL, None)))}",
        ]
        for origin in row.origins:
            sections = http_sections(row, origin, self._parts(DIRECT, origin))
            blocks.append(f"=== Direct access, {origin.label} ===\n{text_of(sections)}")
        assessments = [assessment_section(row, o) for o in row.origins]
        assessments += [self._record_section(row, r) for r in reversed(self._history(row))]
        blocks.append(f"=== Assessment ===\n{text_of(assessments)}")
        return redact_text("\n\n".join(blocks))

    def copy(self) -> None:
        to_clipboard(self.text())
        self._notify("Details copied")
