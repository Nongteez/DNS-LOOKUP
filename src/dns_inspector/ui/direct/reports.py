"""Branding and wording of the reports, and the export of reports and evidence."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QPlainTextEdit,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from dns_inspector.app import AppContext
from dns_inspector.core.direct_filter import ResultQuery
from dns_inspector.core.errors import AppError
from dns_inspector.models.direct_access import DirectProfile
from dns_inspector.services.direct_export import DirectFormat, ExportRequest, Scope
from dns_inspector.services.direct_service import Loaded
from dns_inspector.services.direct_text import LANGUAGES
from dns_inspector.services.logo_service import MAX_BYTES
from dns_inspector.ui.actions import Notify, open_folder
from dns_inspector.ui.components.basic import Button, ignore_wheel, label, panel, scroll
from dns_inspector.ui.components.logo_picker import LogoPicker
from dns_inspector.ui.components.provider_logo import LogoImages
from dns_inspector.ui.dialogs.base import show_error
from dns_inspector.ui.direct.parts import choice, inspection_text
from dns_inspector.ui.themes.tokens import Space
from dns_inspector.workers.task import run_in_background

FORMATS = (
    ("Excel report (.xlsx)", DirectFormat.XLSX),
    ("PowerPoint report (.pptx)", DirectFormat.PPTX),
    ("Evidence package (.zip)", DirectFormat.ZIP),
    ("Results as text (.txt)", DirectFormat.TXT),
    ("Raw logs (.log)", DirectFormat.LOG),
    ("Data (.json)", DirectFormat.JSON),
    ("Origins as CSV (.csv)", DirectFormat.CSV),
)
_ZONES = (-600, -480, -420, -360, -300, -180, 0, 60, 120, 180, 240, 330, 420, 480, 540, 600, 720)
_FIELDS = (
    ("title", "Report title", ""),
    ("customer", "Customer name", ""),
    ("provider", "Service provider", ""),
    ("prepared_by", "Prepared by", "Name of the engineer"),
    ("period", "Inspection period", "Empty: the dates of the inspection"),
)


def _zone(minutes: int) -> str:
    sign = "-" if minutes < 0 else "+"
    return "UTC" if not minutes else f"UTC{sign}{abs(minutes) // 60:02d}:{abs(minutes) % 60:02d}"


class ReportsTab(QWidget):
    changed = Signal()  # the report settings of the profile

    def __init__(self, context: AppContext, notify: Notify) -> None:
        super().__init__()
        self._context, self._notify = context, notify
        self._profile: DirectProfile | None = None
        self._loaded: Loaded | None = None
        self.selected: Callable[[], frozenset[int]] = frozenset
        self.query: Callable[[], ResultQuery] = ResultQuery
        self._loading = False
        self._exporting = False
        self._request = 0
        self._typing = QTimer(self, singleShot=True, interval=400)
        self._typing.timeout.connect(self.refresh_preview)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        split = QSplitter()
        split.setHandleWidth(Space.LG)
        split.setChildrenCollapsible(False)
        split.addWidget(scroll(self._settings()))
        split.addWidget(scroll(self._export()))
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 1)
        split.setSizes([500, 500])
        outer.addWidget(split)

    # -- construction --------------------------------------------------------------------------

    def _settings(self) -> QWidget:
        body = QWidget()
        outer = QVBoxLayout(body)
        outer.setContentsMargins(0, 0, Space.SM, 0)
        frame, box = panel()
        box.addWidget(label("Report settings", "section"))
        box.addWidget(
            label("Saved with this profile. Stored inspections do not change.", "caption",
                  wrap=True)
        )  # fmt: skip
        form = QFormLayout()
        form.setHorizontalSpacing(Space.LG)
        form.setVerticalSpacing(Space.SM)
        self.texts: dict[str, QLineEdit] = {}
        for key, title, hint in _FIELDS:
            field = QLineEdit()
            field.setAccessibleName(title)
            field.setPlaceholderText(hint)
            field.setMaxLength(200)
            field.textChanged.connect(self._edited)
            form.addRow(label(title, "secondary"), field)
            self.texts[key] = field
        self.language = choice("Report language", [(n, k) for k, n in LANGUAGES.items()],
                               self._edited)  # fmt: skip
        zones = [("Time zone of this computer", None), *((_zone(m), m) for m in _ZONES)]
        self.zone = choice("Time zone", zones, self._edited)
        for title, widget in (("Language", self.language), ("Time zone", self.zone)):
            ignore_wheel(widget)
            form.addRow(label(title, "secondary"), widget)
        self.scope_text = QPlainTextEdit()
        self.scope_text.setAccessibleName("Scope")
        self.scope_text.setProperty("prose", True)
        self.scope_text.setPlaceholderText("What was agreed to be tested")
        self.scope_text.setTabChangesFocus(True)
        self.scope_text.setFixedHeight(64)
        self.scope_text.textChanged.connect(self._edited)
        form.addRow(label("Scope", "secondary"), self.scope_text)
        box.addLayout(form)
        self._logos = QVBoxLayout()
        self._logos.setSpacing(Space.SM)
        box.addLayout(self._logos)
        self._logo_holder = QWidget()
        self._logos.addWidget(self._logo_holder)
        box.addWidget(
            label(f"PNG, JPG or SVG, up to {MAX_BYTES // 1024 // 1024} MB", "caption", wrap=True)
        )
        outer.addWidget(frame)
        outer.addStretch()
        return body

    def _export(self) -> QWidget:
        body = QWidget()
        outer = QVBoxLayout(body)
        outer.setContentsMargins(0, 0, Space.SM, 0)
        outer.setSpacing(Space.LG)
        frame, box = panel()
        box.addWidget(label("Export", "section"))
        self.source = label("", "secondary", wrap=True)
        box.addWidget(self.source)
        form = QFormLayout()
        form.setHorizontalSpacing(Space.LG)
        form.setVerticalSpacing(Space.SM)
        self.format_box = choice("Format", FORMATS, self._update)
        self.scope_box = choice("Applications", [(s.value, s) for s in Scope],
                                self._typing.start)  # fmt: skip
        for title, widget in (("Format", self.format_box), ("Applications", self.scope_box)):
            ignore_wheel(widget)
            form.addRow(label(title, "secondary"), widget)
        row = QHBoxLayout()
        row.setSpacing(Space.SM)
        self.folder = QLineEdit()
        self.folder.setAccessibleName("Output folder")
        self.folder.setReadOnly(True)
        row.addWidget(self.folder, 1)
        row.addWidget(Button("Choose…", "folder", on_click=self._choose_folder))
        form.addRow(label("Folder", "secondary"), row)
        box.addLayout(form)
        self.retests = QCheckBox("Use reviewed retests in place of the original results")
        self.retests.toggled.connect(lambda: self._typing.start())
        box.addWidget(self.retests)
        self.note = label("", "caption", wrap=True)
        box.addWidget(self.note)
        buttons = QHBoxLayout()
        self.export_button = Button("Export", "download", "primary", on_click=self.export)
        buttons.addWidget(self.export_button)
        buttons.addWidget(Button("Open Folder", "folder-open", "ghost", on_click=self._open))
        buttons.addStretch()
        box.addLayout(buttons)
        outer.addWidget(frame)
        frame, box = panel()
        box.addWidget(label("Preview of the summary", "section"))
        self.preview = QPlainTextEdit()
        self.preview.setAccessibleName("Preview of the report summary")
        self.preview.setReadOnly(True)
        self.preview.setProperty("prose", True)
        self.preview.setTabChangesFocus(True)
        self.preview.setMinimumHeight(220)
        box.addWidget(self.preview, 1)
        outer.addWidget(frame, 1)
        return body

    # -- data ------------------------------------------------------------------------------------

    def load_profile(self, profile: DirectProfile) -> None:
        self._loading = True
        self._profile = profile
        report = profile.report
        for key, field in self.texts.items():
            field.setText(getattr(report, key))
        self.language.setCurrentIndex(max(0, self.language.findData(report.language)))
        self.zone.setCurrentIndex(max(0, self.zone.findData(report.utc_offset)))
        self.scope_text.setPlainText(report.scope)
        self.format_box.setCurrentIndex(0)
        self.scope_box.setCurrentIndex(0)
        self.retests.setChecked(False)
        holder = QWidget()
        box = QVBoxLayout(holder)
        box.setContentsMargins(0, Space.SM, 0, 0)
        self.pickers: dict[str, LogoPicker] = {}
        images = LogoImages(self._context.logos)
        for key, title in (
            ("customer_logo", "Customer logo"), ("provider_logo", "Service provider logo"),
        ):  # fmt: skip
            picker = LogoPicker(
                holder, images, self._context.logos, logo_id=getattr(report, key), name=title
            )
            box.addWidget(label(title, "strong"))
            row = QHBoxLayout()
            row.addWidget(picker.logo)
            row.addLayout(picker.row, 1)
            picker.hint.hide()  # it is shown once below both
            picker.remove.setText("")
            picker.remove.setToolTip(f"Remove the {title.lower()}")
            picker.remove.setAccessibleName(f"Remove the {title.lower()}")
            box.addLayout(row)
            box.addWidget(picker.error)
            picker.changed = lambda k=key: self._logo_changed(k)
            self.pickers[key] = picker
        self._logos.replaceWidget(self._logo_holder, holder)
        self._logo_holder.deleteLater()
        self._logo_holder = holder
        self._loading = False
        self._show_folder()

    def show_loaded(self, loaded: Loaded | None) -> None:
        self._loaded = loaded
        reviewed = bool(loaded and loaded.retests)
        self.retests.setEnabled(reviewed)
        if not reviewed:
            self.retests.setChecked(False)
        self._update()
        if self.isVisible():
            self.refresh_preview()

    def sync(self) -> None:
        """The tab was opened. The customer can have changed on the Configuration tab."""
        if self._profile:
            self._loading = True
            self.texts["customer"].setText(self._profile.report.customer)
            self._loading = False
        self._update()
        self.refresh_preview()

    def choose_scope(self, scope: Scope) -> None:
        self.scope_box.setCurrentIndex(list(Scope).index(scope))

    def _edited(self) -> None:
        profile = self._profile
        if self._loading or profile is None:
            return
        for key, field in self.texts.items():
            setattr(profile.report, key, field.text().strip())
        profile.report.language = self.language.currentData()
        profile.report.utc_offset = self.zone.currentData()
        profile.report.scope = self.scope_text.toPlainText().strip()[:2000]
        self.changed.emit()
        self._typing.start()

    def _logo_changed(self, key: str) -> None:
        picker = self.pickers[key]
        if self._profile is None:
            return
        try:
            setattr(self._profile.report, key, picker.store())
        except AppError as exc:
            picker.error.setText(str(exc))
            picker.error.show()
            return
        self.changed.emit()

    # -- export ----------------------------------------------------------------------------------

    @property
    def _folder(self) -> Path:
        chosen = self._profile.report.folder if self._profile else ""
        return Path(chosen) if chosen else self._context.storage.layout.exports

    def _show_folder(self) -> None:
        self.folder.setText(str(self._folder))
        self.folder.setCursorPosition(0)
        self.folder.setToolTip(str(self._folder))

    def _choose_folder(self) -> None:
        name = QFileDialog.getExistingDirectory(self, "Folder for exports", str(self._folder))
        if name and self._profile:
            self._profile.report.folder = name
            self._show_folder()
            self.changed.emit()

    def _open(self) -> None:
        open_folder(self._folder)

    def request(self) -> ExportRequest | None:
        if not self._loaded or not self._profile or not self._loaded.inspection.ended_at:
            return None
        return ExportRequest(
            self._loaded.inspection.id,
            DirectFormat(self.format_box.currentData()),  # Qt returns the plain text
            self._profile.report,
            Scope(self.scope_box.currentData()),
            self.selected(),
            self.retests.isChecked(),
            self.query(),
        )

    def _update(self) -> None:
        loaded = self._loaded
        ready = bool(loaded and loaded.inspection.ended_at)
        self.export_button.setEnabled(ready and not self._exporting)
        self.export_button.setText("Exporting…" if self._exporting else "Export")
        if loaded is None:
            text = "There is no inspection to export yet."
        elif not ready:
            text = "The inspection is still running."
        else:
            text = f"From the {inspection_text(loaded.inspection)}."
            text = text.replace("Inspection", "inspection").replace("Retest", "retest")
        self.source.setText(text)
        fmt = DirectFormat(self.format_box.currentData())
        self.note.setText(
            "Made for customers. It contains no raw logs."
            if fmt.is_report
            else "Internal evidence. It is stored apart from the reports for customers. Cookies, "
            "credentials, tokens and page contents are left out."
        )

    def refresh_preview(self) -> None:
        self._typing.stop()
        self._request += 1
        number, request = self._request, self.request()
        if request is None:
            self.preview.setPlainText("")
            return

        def build() -> str:
            report = self._context.direct_exports.report(request)
            facts = [f"{name}: {value}" for name, value in report.facts()]
            return "\n".join([report.title, "", *facts, "", *(f"• {t}" for t in report.findings())])

        def show(text: str) -> None:
            if number == self._request:
                self.preview.setPlainText(text)

        run_in_background(self, build, show, show)

    def export(self) -> None:
        request = self.request()
        if request is None or self._exporting:
            return
        self._exporting = True
        self._update()
        folder = self._folder

        def done(path: Path) -> None:
            self._exporting = False
            self._update()
            self._notify(f"Saved {path.name}", "Open folder", lambda: open_folder(path.parent))

        def failed(message: str) -> None:
            self._exporting = False
            self._update()
            show_error(self, message, "Export failed")

        run_in_background(
            self, lambda: self._context.direct_exports.export(folder, request), done, failed
        )
