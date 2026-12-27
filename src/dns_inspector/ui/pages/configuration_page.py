"""Workspace tab: domains, DNS resolver and execution settings."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from dns_inspector.app import AppContext
from dns_inspector.core.clock import duration_text, plural
from dns_inspector.core.errors import AppError, ValidationError
from dns_inspector.core.validators import analyze_domains, lookup_entries, validate_dns_config
from dns_inspector.models.inspection import DomainEntry
from dns_inspector.models.profile import ExecutionSettings, Profile
from dns_inspector.models.resolver import DnsConfig, DnsTarget
from dns_inspector.services.import_service import EXTENSIONS
from dns_inspector.ui.commands import keys_text
from dns_inspector.ui.components.basic import (
    Banner,
    Button,
    ignore_wheel,
    label,
    line,
    panel,
    scroll,
)
from dns_inspector.ui.components.command_preview import CommandPreview
from dns_inspector.ui.components.count_chips import Chip, CountChips
from dns_inspector.ui.components.editor import LineEditor
from dns_inspector.ui.components.file_drop import FileDropArea
from dns_inspector.ui.components.provider_logo import LogoImages
from dns_inspector.ui.components.resolver_selector import ResolverSelector
from dns_inspector.ui.dialogs.base import confirm, show_error
from dns_inspector.ui.dialogs.import_dialog import ImportDialog, domain_import
from dns_inspector.ui.dialogs.resolver_dialog import CustomDnsDialog
from dns_inspector.ui.dialogs.review_dialog import ReviewDialog
from dns_inspector.ui.text import tooltip
from dns_inspector.ui.themes.tokens import Space

_SETTINGS = (
    ("query_delay_ms", "Query delay", " ms", 100, "Minimum time between query starts"),
    (
        "timeout_s",
        "Query timeout",
        " s",
        1,
        "nslookup is stopped after this time. Each request in it gets about a third (-timeout)",
    ),
    ("workers", "Concurrent workers", "", 1, "The query delay applies across all workers"),
    ("retries", "Retry attempts", "", 1, "Only for timeouts, SERVFAIL and network errors"),
    ("retry_delay_ms", "Retry delay", " ms", 100, "Extra wait before a retry"),
)
_INSTANT_LINES = 2000
SIDE_WIDTH = 340
SIDE_FRAME = 42  # the margins and the border around a resolver
_CHIPS = (
    Chip("domains", "Domain", "Domains", "globe", hint="Different valid domains"),
    Chip(
        "duplicates",
        "Duplicate",
        "Duplicates",
        "copy",
        "warning",
        "Valid lines that repeat an earlier domain",
    ),
    Chip("invalid", "Invalid", "Invalid", "circle-alert", "danger", "Lines that are not a domain"),
    Chip(
        "normalized",
        "Normalized",
        "Normalized",
        "link",
        "info",
        "Valid lines where the host name that is looked up differs from the text",
    ),
)


class ConfigurationPage(QWidget):
    changed = Signal()
    readiness_changed = Signal()  # `has_resolver` may have changed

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
        column.addWidget(self._dns_panel())
        column.addWidget(self._preview_section())
        column.addWidget(self._settings_panel())
        column.addStretch()
        self.side_area = scroll(side)
        self.side_area.setMinimumWidth(SIDE_WIDTH)
        layout.addWidget(self.side_area, 2)

    # -- construction ----------------------------------------------------------

    def _domain_panel(self) -> QWidget:
        frame, box = panel()
        box.addWidget(label("Domains", "section"))
        files = QHBoxLayout()
        files.setSpacing(Space.SM)
        self.drop_area = FileDropArea("Drag & drop file here", EXTENSIONS)
        self.drop_area.file_dropped.connect(self.import_file)
        files.addWidget(self.drop_area, 1)
        self.import_button = Button(
            "Import…",
            "upload",
            tooltip="Import from Excel, CSV or text",
            on_click=self.choose_file,
        )
        files.addWidget(self.import_button)
        box.addLayout(files)
        self.domains = LineEditor(
            "Domains", "app.example.com\nportal.example.com", accept_files=True
        )
        self.domains.file_dropped.connect(self.import_file)
        self.domains.textChanged.connect(self._edited)
        box.addWidget(self.domains, 1)
        self.domain_issue = label("", "warning", wrap=True)
        box.addWidget(self.domain_issue)
        self.domain_stats = CountChips(_CHIPS)
        box.addWidget(self.domain_stats)
        box.addWidget(line())
        self.normalize = QCheckBox("Automatically normalize URLs")
        self.normalize.setToolTip(
            tooltip(
                "On: https://example.com:8443/login is looked up as example.com.\n"
                "Off: web addresses, ports and paths are invalid.\n"
                "The list itself is never changed, and no address is opened."
            )
        )
        self.normalize.toggled.connect(self._option_changed)
        # Close together, so that the list keeps its height in a small window.
        options = QVBoxLayout()
        options.setSpacing(0)
        options.addWidget(self.normalize)
        bottom = QHBoxLayout()
        self.dedupe = QCheckBox("Remove duplicates")
        self.dedupe.setToolTip(
            tooltip(
                "On: each domain is looked up once with every selected resolver.\n"
                "Off: a domain is looked up as often as it is in the list.\n"
                "The list itself is never changed."
            )
        )
        self.dedupe.toggled.connect(self._option_changed)
        bottom.addWidget(self.dedupe)
        bottom.addStretch()
        self.review_button = Button("Review issues", variant="ghost", on_click=self._review)
        self.clear_button = Button("Clear", "eraser", "ghost", on_click=self._clear)
        for button in (self.review_button, self.clear_button):
            bottom.addWidget(button)
        options.addLayout(bottom)
        self.ready = label("", "secondary")
        options.addWidget(self.ready)
        box.addLayout(options)
        return frame

    def _dns_panel(self) -> QWidget:
        frame, box = panel()
        heading = QHBoxLayout()
        heading.addWidget(label("DNS resolver", "section"))
        heading.addStretch()
        self.custom_button = Button(
            "Custom DNS…",
            "plus",
            tooltip="Add, edit or delete your own DNS servers",
            on_click=self._manage_custom,
        )
        heading.addWidget(self.custom_button)
        box.addLayout(heading)
        box.addWidget(label("Select one or more DNS resolvers.", "muted", wrap=True))
        self.resolvers = ResolverSelector(
            LogoImages(self._context.logos), self._context.resolvers.logo
        )
        self.resolvers.changed.connect(self._option_changed)
        box.addWidget(self.resolvers)
        self.dns_error = label("", "error", wrap=True)
        box.addWidget(self.dns_error)
        self.public_note = Banner(
            "warning",
            "Selected public resolvers may receive internal domain names. You are asked before "
            "every run.",
        )
        box.addWidget(self.public_note)
        box.addWidget(line())
        self.mode_title = label("", "strong")
        box.addWidget(self.mode_title)
        totals = QHBoxLayout()
        self.mode_count = label("", "muted")
        self.mode_lookups = label("", "secondary")
        totals.addWidget(self.mode_count)
        totals.addStretch()
        totals.addWidget(self.mode_lookups)
        box.addLayout(totals)
        return frame

    def _preview_section(self) -> QWidget:
        section = QWidget()
        box = QVBoxLayout(section)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(Space.XS)
        self.preview = CommandPreview(windows=self._context.resolvers.is_windows)
        box.addWidget(self.preview)
        self.preview_note = label("Preview for the first domain in the list.", "caption")
        box.addWidget(self.preview_note)
        return section

    def _settings_panel(self) -> QWidget:
        frame, box = panel()
        box.addWidget(label("Execution settings", "section"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(Space.MD)
        grid.setVerticalSpacing(Space.SM)
        grid.setColumnStretch(0, 1)
        self.use_delay = QCheckBox("Enable query delay")
        self.use_delay.setToolTip(
            tooltip("Off: queries start without a wait between them. The value is kept.")
        )
        self.use_delay.toggled.connect(self._delay_switched)
        box.addWidget(self.use_delay)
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
            spin.setToolTip(tooltip(f"{hint} ({low} to {high}{suffix})"))
            title_box = QWidget()
            text = QVBoxLayout(title_box)
            text.setContentsMargins(0, 0, 0, 0)
            text.setSpacing(0)
            text.addWidget(label(title))
            text.addWidget(label(hint, "caption", wrap=True))
            grid.addWidget(title_box, row, 0)
            grid.addWidget(spin, row, 1, Qt.AlignmentFlag.AlignVCenter)
            self.spins[key] = spin
            if key == "query_delay_ms":
                self._delay_row = (title_box, spin)
        box.addLayout(grid)
        box.addWidget(line())
        box.addWidget(label("Inspection overview", "strong"))
        overview = QGridLayout()
        overview.setVerticalSpacing(Space.XS)
        overview.setColumnStretch(0, 1)
        self.overview: dict[str, QLabel] = {}
        for row, name in enumerate(("Domains", "DNS servers", "Planned lookups")):
            value = label("0", "strong" if name == "Planned lookups" else "secondary")
            overview.addWidget(
                label(name, "" if name == "Planned lookups" else "secondary"), row, 0
            )
            overview.addWidget(value, row, 1, Qt.AlignmentFlag.AlignRight)
            self.overview[name] = value
        box.addLayout(overview)
        self.estimate = label("", "caption", wrap=True)
        box.addWidget(self.estimate)
        return frame

    # -- data ------------------------------------------------------------------

    def load(self, profile: Profile) -> None:
        self.flush()
        self._loading = True
        self._dirty = False
        self._profile = profile
        self.domains.setPlainText(profile.domain_text)
        resolvers = self._context.resolvers.available()
        # Older profiles say whether they compare; now this follows from the servers.
        profile.dns = profile.dns.with_resolvers(resolvers).normalized()
        self.resolvers.load(profile.dns, resolvers)
        # The font and the controls of macOS are wider than those of Windows.
        self.side_area.setMinimumWidth(max(SIDE_WIDTH, self.resolvers.full_width() + SIDE_FRAME))
        for key, spin in self.spins.items():
            spin.setValue(getattr(profile.settings, key))
        self.dedupe.setChecked(profile.settings.remove_duplicates)
        self.normalize.setChecked(profile.settings.normalize_urls)
        self.use_delay.setChecked(profile.settings.use_query_delay)
        self._show_delay()
        self._loading = False
        self._analyze()

    def _edited(self) -> None:
        if not self._loading:
            self._dirty = True
            self._save.start()
            if self.domains.blockCount() <= _INSTANT_LINES:
                self._analyze()
            else:
                self._analysis.start()  # a long list waits for a pause in typing

    def _option_changed(self) -> None:
        if not self._loading:
            self._dirty = True
            self._save.start()
            self._analyze()

    def _delay_switched(self) -> None:
        self._show_delay()
        self._option_changed()

    def _show_delay(self) -> None:
        for widget in self._delay_row:
            widget.setVisible(self.use_delay.isChecked())

    def _manage_custom(self) -> None:
        CustomDnsDialog(self, self._context.resolvers, self._context.logos).exec()
        resolvers = self._context.resolvers.available()
        self.resolvers.load(self.resolvers.config().with_resolvers(resolvers), resolvers)
        self._option_changed()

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
        profile.dns = self.resolvers.config()
        profile.settings = ExecutionSettings(
            **{k: s.value() for k, s in self.spins.items()},
            remove_duplicates=self.dedupe.isChecked(),
            normalize_urls=self.normalize.isChecked(),
            use_query_delay=self.use_delay.isChecked(),
        )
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
        self.entries = analyze_domains(
            self.domains.toPlainText(), normalize_urls=self.normalize.isChecked()
        )
        invalid = [e for e in self.entries if e.domain is None]
        duplicates = [e for e in self.entries if e.is_duplicate]
        normalized = sum(e.is_normalized for e in self.entries)
        self.domain_stats.set_counts(
            {
                "domains": len(self.entries) - len(invalid) - len(duplicates),
                "duplicates": len(duplicates),
                "invalid": len(invalid),
                "normalized": normalized,
            }
        )
        self.domains.set_marks(
            [(e.line, "danger_soft") for e in invalid]
            + [(e.line, "warning_soft") for e in duplicates]
        )
        first = f"Line {invalid[0].line}: {invalid[0].error}" if invalid else ""
        self.domain_issue.setText(first)
        self.domain_issue.setVisible(bool(first))
        self.review_button.setVisible(bool(invalid or duplicates or normalized))
        self.clear_button.setEnabled(bool(self.entries))
        domains = len(self.lookups)
        text = f"{plural(domains, 'domain')} ready to inspect" if domains else "No valid domain yet"
        if domains and duplicates and not self.dedupe.isChecked():
            text += f", including {plural(len(duplicates), 'duplicate')}"
        self.ready.setText(text)
        self._show_plan(domains, self._analyze_dns())

    @property
    def lookups(self) -> list[DomainEntry]:
        """The entries a run would ask for."""
        return lookup_entries(self.entries, remove_duplicates=self.dedupe.isChecked())

    @property
    def has_resolver(self) -> bool:
        return bool(self.resolvers.config().choices)

    def _analyze_dns(self) -> list[DnsTarget]:
        """Check the resolvers and show their commands. Returns the servers to ask."""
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
        self.public_note.setToolTip(tooltip(f"Public: {', '.join(public)}"))
        self._show_mode(config, targets)
        example = next((e.domain for e in self.entries if e.domain), None)
        if targets and example:
            timeout = self.spins["timeout_s"].value()
            commands = self._context.resolvers.preview(example, targets, timeout)
            self.preview.show_commands([(target.label, lines) for target, lines in commands])
        elif not config.choices:
            self.preview.show_message("Select a DNS resolver to see the command.")
        elif not targets:
            self.preview.show_message("Correct the DNS resolver to see the command.")
        else:
            self.preview.show_message("Add a valid domain to see the command.")
        self.preview_note.setVisible(bool(self.preview.commands))
        return targets

    def _show_mode(self, config: DnsConfig, targets: list[DnsTarget]) -> None:
        chosen = len(config.choices)
        if not chosen:
            title = "No resolver selected"
        else:
            title = "Resolver comparison" if config.is_compare else "Single resolver"
        text = f"{plural(chosen, 'resolver')} selected"
        if len(targets) > chosen:
            text += f", {len(targets)} servers"
        self.mode_title.setText(title)
        self.mode_count.setText(text)
        self.readiness_changed.emit()

    def _show_plan(self, domains: int, targets: list[DnsTarget]) -> None:
        planned = domains * len(targets)
        self.mode_lookups.setText(plural(planned, "lookup"))
        for name, value in zip(self.overview, (domains, len(targets), planned), strict=True):
            self.overview[name].setText(f"{value:,}")
        notes = []
        delay = self.spins["query_delay_ms"].value() / 1000
        if planned > 1 and delay and self.use_delay.isChecked():
            # The delay holds between all starts, however many workers there are.
            wait = duration_text((planned - 1) * delay)
            notes.append(f"Takes at least {wait} because of the query delay.")
        if planned and self.spins["retries"].value():
            notes.append("Retries can add nslookup processes and time.")
        self.estimate.setText(" ".join(notes))
        self.estimate.setVisible(bool(notes))

    # -- actions -----------------------------------------------------------------

    def choose_file(self) -> None:
        name, _ = QFileDialog.getOpenFileName(
            self, "Import domains", "", "Domain lists (*.xlsx *.csv *.txt)"
        )
        if name:
            self.import_file(Path(name))

    def import_file(self, path: Path) -> None:
        current = self.domains.toPlainText().rstrip("\n")
        dialog = ImportDialog(
            self,
            path,
            domain_import(normalize_urls=self.normalize.isChecked()),
            has_existing=bool(current.strip()),
        )
        if dialog.exec():
            text = "\n".join(dialog.values)
            if current.strip() and dialog.append.isChecked():
                text = f"{current}\n{text}"
            self.domains.replace_text(text)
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
        ReviewDialog(self, self.entries, remove_duplicates=self.dedupe.isChecked()).exec()
