"""Workspace tab: domains, WAF subnets, DNS server and execution settings."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from waf_dns_inspector.app import AppContext
from waf_dns_inspector.core.clock import duration_text, plural
from waf_dns_inspector.core.errors import AppError, ValidationError
from waf_dns_inspector.core.subnet_matcher import parse_subnets
from waf_dns_inspector.core.validators import analyze_domains, validate_dns_config
from waf_dns_inspector.models.inspection import DomainEntry
from waf_dns_inspector.models.profile import ExecutionSettings, Profile
from waf_dns_inspector.ui.commands import keys_text
from waf_dns_inspector.ui.components.basic import (
    Banner,
    Button,
    ignore_wheel,
    label,
    panel,
    scroll,
    set_role,
)
from waf_dns_inspector.ui.components.editor import LineEditor
from waf_dns_inspector.ui.components.resolver_selector import ResolverSelector
from waf_dns_inspector.ui.dialogs.base import Dialog, confirm, show_error
from waf_dns_inspector.ui.dialogs.import_dialog import ImportDialog
from waf_dns_inspector.ui.dialogs.resolver_dialog import CustomDnsDialog
from waf_dns_inspector.ui.text import tooltip
from waf_dns_inspector.ui.themes.tokens import Space

_SETTINGS = (
    ("query_delay_ms", "Query delay", " ms", 100, "Minimum time between query starts"),
    ("timeout_s", "Query timeout", " s", 1, "nslookup is stopped after this time"),
    ("workers", "Concurrent workers", "", 1, "The query delay applies across all workers"),
    ("retries", "Retry attempts", "", 1, "Only for timeouts, SERVFAIL and network errors"),
    ("retry_delay_ms", "Retry delay", " ms", 100, "Extra wait before a retry"),
)
_MAX_ISSUES = 200


class ConfigurationPage(QWidget):
    changed = Signal()

    def __init__(self, context: AppContext) -> None:
        super().__init__()
        self._context = context
        self._profile: Profile | None = None
        self._loading = False
        self._dirty = False  # edits that are not stored yet
        self.entries: list[DomainEntry] = []
        self._analysis = QTimer(self, singleShot=True, interval=250)
        self._analysis.timeout.connect(self._analyze)
        self._save = QTimer(self, singleShot=True, interval=600)
        self._save.timeout.connect(self.flush)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Space.LG)
        layout.addWidget(self._domain_panel(), 3)
        side = QWidget()
        column = QVBoxLayout(side)
        column.setContentsMargins(0, 0, Space.SM, 0)
        column.setSpacing(Space.LG)
        column.addWidget(self._subnet_panel(), 1)
        column.addWidget(self._dns_panel())
        column.addWidget(self._settings_panel())
        area = scroll(side)
        area.setMinimumWidth(340)
        layout.addWidget(area, 2)

    # -- construction ----------------------------------------------------------

    def _domain_panel(self) -> QWidget:
        frame, box = panel()
        top = QHBoxLayout()
        top.addWidget(label("Domains", "section"))
        top.addStretch()
        self.import_button = Button(
            "Import…",
            "upload",
            tooltip="Import from Excel, CSV or text",
            on_click=self.choose_file,
        )
        top.addWidget(self.import_button)
        box.addLayout(top)
        box.addWidget(
            label(
                "One domain per line. Paste a list, or drop an .xlsx, .csv or .txt file.",
                "muted",
                wrap=True,
            )
        )
        self.domains = LineEditor(
            "Domains", "app.example.com\nportal.example.com", accept_files=True
        )
        self.domains.file_dropped.connect(self.import_file)
        self.domains.textChanged.connect(self._edited)
        box.addWidget(self.domains, 1)
        self.domain_issue = label("", "warning", wrap=True)
        box.addWidget(self.domain_issue)
        bottom = QHBoxLayout()
        self.domain_stats = label("", "secondary")
        box.addWidget(self.domain_stats)
        bottom.addStretch()
        self.review_button = Button("Review issues", variant="ghost", on_click=self._review)
        self.dedupe_button = Button(
            "Remove duplicates", "list-x", "ghost", on_click=self.remove_duplicates
        )
        self.clear_button = Button("Clear", "eraser", "ghost", on_click=self._clear)
        for button in (self.review_button, self.dedupe_button, self.clear_button):
            bottom.addWidget(button)
        box.addLayout(bottom)
        return frame

    def _subnet_panel(self) -> QWidget:
        frame, box = panel()
        box.addWidget(label("Internal WAF subnets", "section"))
        box.addWidget(
            label(
                "Optional. One CIDR range or IP address per line; a label may follow it.",
                "muted",
                wrap=True,
            )
        )
        self.subnets = LineEditor(
            "Internal WAF subnets", "192.0.2.0/24  Primary site\n198.51.100.7\n2001:db8::/48"
        )
        self.subnets.setMinimumHeight(LineEditor.HEIGHT)
        self.subnets.textChanged.connect(self._edited)
        box.addWidget(self.subnets, 1)
        self.subnet_status = label("", "caption", wrap=True)
        box.addWidget(self.subnet_status)
        return frame

    def _dns_panel(self) -> QWidget:
        frame, box = panel()
        top = QHBoxLayout()
        top.addWidget(label("DNS resolver", "section"))
        top.addStretch()
        self.custom_button = Button(
            "Custom DNS…",
            "server",
            "ghost",
            tooltip="Add, edit or delete your own DNS servers",
            on_click=self._manage_custom,
        )
        top.addWidget(self.custom_button)
        box.addLayout(top)
        self.resolvers = ResolverSelector()
        self.resolvers.changed.connect(self._dns_changed)
        box.addWidget(self.resolvers)
        self.dns_error = label("", "error", wrap=True)
        box.addWidget(self.dns_error)
        self.public_note = Banner("warning")
        box.addWidget(self.public_note)
        self.preview_title = label("Command preview", "caption")
        box.addWidget(self.preview_title)
        self.preview = label("", "mono", wrap=True, selectable=True)
        self.preview.setAccessibleName("Command preview")
        box.addWidget(self.preview)
        return frame

    def _settings_panel(self) -> QWidget:
        frame, box = panel()
        self.advanced_button = Button(
            "Advanced settings", "chevron-right", "link", on_click=self._toggle_advanced
        )
        self.advanced_button.setCheckable(True)
        box.addWidget(self.advanced_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.advanced = QWidget()
        grid = QGridLayout(self.advanced)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(Space.MD)
        grid.setVerticalSpacing(Space.SM)
        grid.setColumnStretch(0, 1)
        self.spins: dict[str, QSpinBox] = {}
        for row, (key, title, suffix, step, hint) in enumerate(_SETTINGS):
            low, high = ExecutionSettings.LIMITS[key]
            spin = QSpinBox()
            spin.setRange(low, high)
            spin.setSingleStep(step)
            spin.setSuffix(suffix)
            spin.setFixedWidth(120)
            ignore_wheel(spin)
            spin.setAccessibleName(title)
            spin.setAccessibleDescription(hint)
            spin.valueChanged.connect(self._edited)
            text = QVBoxLayout()
            text.setSpacing(0)
            text.addWidget(label(title))
            text.addWidget(label(f"{hint} ({low} to {high}{suffix})", "caption", wrap=True))
            grid.addLayout(text, row, 0)
            grid.addWidget(spin, row, 1, Qt.AlignmentFlag.AlignTop)
            self.spins[key] = spin
        self.advanced.hide()
        box.addWidget(self.advanced)
        self.estimate = label("", "caption", wrap=True)
        box.addWidget(self.estimate)
        return frame

    def _toggle_advanced(self) -> None:
        opened = self.advanced_button.isChecked()
        self.advanced.setVisible(opened)
        self.advanced_button.set_icon("chevron-down" if opened else "chevron-right")

    # -- data ------------------------------------------------------------------

    def load(self, profile: Profile) -> None:
        self.flush()
        self._loading = True
        self._dirty = False
        self._profile = profile
        self.domains.setPlainText(profile.domain_text)
        self.subnets.setPlainText(profile.subnet_text)
        resolvers = self._context.resolvers.available()
        profile.dns = profile.dns.with_resolvers(resolvers)
        self.resolvers.load(profile.dns, resolvers)
        for key, spin in self.spins.items():
            spin.setValue(getattr(profile.settings, key))
        self._loading = False
        self._analyze()

    def _edited(self) -> None:
        if not self._loading:
            self._dirty = True
            self._analysis.start()
            self._save.start()

    def _dns_changed(self) -> None:
        if not self._loading:
            self._dirty = True
            self._save.start()
            self._analyze()

    def _manage_custom(self) -> None:
        CustomDnsDialog(self, self._context.resolvers).exec()
        resolvers = self._context.resolvers.available()
        self.resolvers.load(self.resolvers.config().with_resolvers(resolvers), resolvers)
        self._dns_changed()

    def flush(self) -> bool:
        """Save pending edits now. Returns False if they could not be stored.

        The timer cannot tell whether there are edits: it is already inactive when
        it calls this method.
        """
        self._save.stop()
        if self._profile is None or not self._dirty:
            return True
        profile = self._profile
        profile.domain_text = self.domains.toPlainText()
        profile.subnet_text = self.subnets.toPlainText()
        profile.dns = self.resolvers.config()
        profile.settings = ExecutionSettings(**{k: s.value() for k, s in self.spins.items()})
        try:
            self._context.profiles.save(profile)
        except AppError as exc:
            show_error(self, str(exc), "The profile could not be saved")
            return False
        self._dirty = False
        self.changed.emit()
        return True

    def discard(self) -> None:
        """Forget the profile without saving, for example after a restore."""
        self._dirty = False
        self._save.stop()
        self._analysis.stop()
        self._profile = None

    def commit(self) -> bool:
        """Make the stored profile and `entries` match the editors before a run."""
        self._analyze()
        return self.flush()

    # -- analysis ----------------------------------------------------------------

    def _analyze(self) -> None:
        self._analysis.stop()
        self.entries = analyze_domains(self.domains.toPlainText())
        invalid = [e for e in self.entries if e.domain is None]
        duplicates = [e for e in self.entries if e.is_duplicate]
        usable = len(self.entries) - len(invalid) - len(duplicates)
        self.domain_stats.setText(
            f"{plural(usable, 'domain')}   ·   {plural(len(duplicates), 'duplicate')}   ·   "
            f"{len(invalid):,} invalid"
        )
        self.domains.set_marks(
            [(e.line, "danger_soft") for e in invalid]
            + [(e.line, "warning_soft") for e in duplicates]
        )
        first = f"Line {invalid[0].line}: {invalid[0].error}" if invalid else ""
        self.domain_issue.setText(first)
        self.domain_issue.setVisible(bool(first))
        self.review_button.setVisible(bool(invalid or duplicates))
        self.dedupe_button.setEnabled(bool(duplicates))
        self.clear_button.setEnabled(bool(self.entries))
        self._analyze_subnets()
        self._update_estimate(usable * self._analyze_dns())

    def _analyze_subnets(self) -> None:
        result = parse_subnets(self.subnets.toPlainText())
        self.subnets.set_marks(
            [(e.line, "danger_soft") for e in result.errors]
            + [(d.line, "warning_soft") for d in result.duplicates]
        )
        if result.errors:
            set_role(self.subnet_status, "error")
            self.subnet_status.setText(f"Line {result.errors[0].line}: {result.errors[0].message}")
            return
        set_role(self.subnet_status, "caption")
        if not result.rules:
            self.subnet_status.setText("No subnets: DNS lookup only, WAF status is not evaluated.")
            return
        text = plural(len(result.rules), "subnet")
        if result.duplicates:
            text += f"  ·  line {result.duplicates[0].line}: {result.duplicates[0].message}"
        self.subnet_status.setText(text)

    def _analyze_dns(self) -> int:
        """Check the resolvers and show what will run. Returns the number of servers."""
        config = self.resolvers.config()
        message, targets = "", []
        try:
            targets = validate_dns_config(config)
        except ValidationError as exc:
            message = str(exc)
        self.dns_error.setText(message)
        self.dns_error.setVisible(bool(message))
        public = list(dict.fromkeys(t.name for t in targets if t.is_public))
        self.public_note.setVisible(bool(public))
        self.public_note.text.setText(
            f"Domain names will leave this computer for {', '.join(public)}. You are asked to "
            "confirm before every run."
        )
        example = next((e.domain for e in self.entries if e.domain), "host.example.com")
        timeout = self.spins["timeout_s"].value()
        commands = self._context.resolvers.preview(example, targets, timeout) if targets else []
        shown = commands[:1]
        if len(commands) > 1:
            shown.append(f"… and {len(commands) - 1} more for each domain")
        self.preview.setText("\n".join(shown))
        self.preview.setToolTip(tooltip("\n".join(commands)))
        for widget in (self.preview, self.preview_title):
            widget.setVisible(bool(commands))
        return len(targets)

    def _update_estimate(self, lookups: int) -> None:
        delay = self.spins["query_delay_ms"].value() / 1000
        if lookups and delay:
            wait = duration_text((lookups - 1) * delay)
            text = f"{plural(lookups, 'lookup')}. The query delay alone takes about {wait}."
        else:
            text = "No query delay: lookups start as soon as a worker is free." if lookups else ""
        self.estimate.setText(text)
        self.estimate.setVisible(bool(text))

    # -- actions -----------------------------------------------------------------

    def choose_file(self) -> None:
        name, _ = QFileDialog.getOpenFileName(
            self, "Import domains", "", "Domain lists (*.xlsx *.csv *.txt)"
        )
        if name:
            self.import_file(Path(name))

    def import_file(self, path: Path) -> None:
        current = self.domains.toPlainText().rstrip("\n")
        dialog = ImportDialog(self, path, has_existing=bool(current.strip()))
        if dialog.exec():
            text = "\n".join(dialog.values)
            if current.strip() and dialog.append.isChecked():
                text = f"{current}\n{text}"
            self.domains.replace_text(text)
            self._analyze()

    def remove_duplicates(self) -> None:
        drop = {e.line for e in analyze_domains(self.domains.toPlainText()) if e.is_duplicate}
        lines = self.domains.toPlainText().split("\n")
        self.domains.replace_text(
            "\n".join(text for number, text in enumerate(lines, 1) if number not in drop)
        )
        self._analyze()

    def _clear(self) -> None:
        if confirm(
            self,
            "Clear the domain list?",
            f"All {len(self.entries):,} lines are removed. You can undo this with "
            f"{keys_text('Ctrl+Z')} until you leave the profile.",
            "Clear List",
            danger=True,
        ):
            self.domains.replace_text("")
            self._analyze()

    def _review(self) -> None:
        issues = [e for e in self.entries if not e.is_usable]
        dialog = Dialog(
            self,
            "Domain list issues",
            "These lines stay in the list but are not looked up.",
            width=560,
        )
        lines = [
            f"Line {e.line}:  {e.original.strip()[:120]}\n"
            f"    {e.error or f'Duplicate of {e.domain}'}"
            for e in issues[:_MAX_ISSUES]
        ]
        if len(issues) > _MAX_ISSUES:
            lines.append(f"… and {len(issues) - _MAX_ISSUES:,} more")
        view = LineEditor("Domain list issues", "")
        view.setPlainText("\n".join(lines))
        view.setReadOnly(True)
        view.setMinimumHeight(280)
        dialog.body.addWidget(view)
        dialog.add_button("Close", "primary", default=True)
        dialog.exec()
