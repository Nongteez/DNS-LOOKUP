"""Edit, save and select the reference rules of one analysis module."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QVBoxLayout,
    QWidget,
)

from dns_inspector.analysis.base_analyzer import ConfigField, FieldCheck, RuleAnalyzer
from dns_inspector.app import AppContext
from dns_inspector.core.clock import plural
from dns_inspector.core.errors import AppError
from dns_inspector.models.analysis_profile import AnalysisConfiguration
from dns_inspector.ui.components.basic import (
    Button,
    ignore_wheel,
    label,
    restyle,
    scroll,
    set_role,
)
from dns_inspector.ui.components.editor import LineEditor
from dns_inspector.ui.dialogs.base import NameDialog, confirm, show_error
from dns_inspector.ui.dialogs.import_dialog import ImportDialog, rule_import
from dns_inspector.ui.themes.theme import theme
from dns_inspector.ui.themes.tokens import Space


class RulesPanel(QFrame):
    """Edits are saved automatically, like the profile configuration."""

    changed = Signal()  # the rules, or which configuration is selected
    apply_requested = Signal()

    def __init__(self, context: AppContext, module: RuleAnalyzer) -> None:
        super().__init__()
        self.setProperty("surface", "details")
        self.setMinimumWidth(288)
        self._context = context
        self._module = module
        self._profile_id = ""
        self._loading = False
        self._dirty = False
        self.configurations: list[AnalysisConfiguration] = []
        self.current = self._blank()
        self._save = QTimer(self, singleShot=True, interval=600)
        self._save.timeout.connect(self.flush)
        self._check = QTimer(self, singleShot=True, interval=250)
        self._check.timeout.connect(self._checked)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(Space.LG, Space.MD, Space.SM, Space.MD)
        outer.setSpacing(Space.SM)
        outer.addWidget(label("Reference configuration", "section"))
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, Space.SM, 0)
        self.selector = QComboBox()
        self.selector.setAccessibleName(f"{module.name} configuration")
        self.selector.setMinimumContentsLength(12)
        self.selector.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        ignore_wheel(self.selector)
        self.selector.activated.connect(self._select)
        top.addWidget(self.selector, 1)
        self.menu_button = Button(icon="ellipsis", tooltip="Manage configurations")
        self._menu = QMenu(self)
        self._menu.aboutToShow.connect(self._build_menu)
        self.menu_button.setMenu(self._menu)
        top.addWidget(self.menu_button)
        outer.addLayout(top)

        body = QWidget()
        form = QVBoxLayout(body)
        form.setContentsMargins(0, 0, Space.SM, 0)
        form.setSpacing(Space.XS)
        self.editors: dict[str, LineEditor | QLineEdit] = {}
        self.messages = {}
        for field in module.fields:
            self._add_field(form, field)
        outer.addWidget(scroll(body), 1)
        self.stale = label("", "warning", wrap=True)
        self.stale.hide()
        outer.addWidget(self.stale)
        bottom = QHBoxLayout()
        bottom.setContentsMargins(0, 0, Space.SM, 0)
        self.count = label("", "caption", wrap=True)
        bottom.addWidget(self.count, 1)
        self.apply_button = Button(
            module.action,
            "play",
            "primary",
            tooltip="Uses the stored DNS results. No DNS query is sent.",
            on_click=self.apply_requested.emit,
        )
        bottom.addWidget(self.apply_button)
        outer.addLayout(bottom)

    def _add_field(self, form: QVBoxLayout, field: ConfigField) -> None:
        top = QHBoxLayout()
        top.addWidget(label(field.label, "strong"))
        top.addStretch()
        form.addLayout(top)
        if field.hint:
            form.addWidget(label(field.hint, "caption", wrap=True))
        if field.kind.is_rules:
            top.addWidget(
                Button(
                    "Import…",
                    "upload",
                    "ghost",
                    tooltip="Import from Excel, CSV or text",
                    on_click=lambda: self._choose_file(field),
                )
            )
            editor = LineEditor(field.label, field.placeholder, accept_files=True)
            editor.setMinimumHeight(110)
            editor.file_dropped.connect(lambda path: self.import_file(field, path))
            form.addWidget(editor, 1)
        else:
            editor = QLineEdit()
            editor.setAccessibleName(field.label)
            editor.setPlaceholderText(field.placeholder)
            form.addWidget(editor)
        editor.textChanged.connect(self._edited)
        self.editors[field.key] = editor
        self.messages[field.key] = label("", "error", wrap=True)
        form.addWidget(self.messages[field.key])
        form.addSpacing(Space.SM)

    def set_stale(self, stale: bool) -> None:
        self.stale.setText("Rules changed since this analysis" if stale else "")
        self.stale.setVisible(stale)

    # -- data ------------------------------------------------------------------------

    def _blank(self) -> AnalysisConfiguration:
        """Shown until the first edit creates a stored configuration."""
        return AnalysisConfiguration("", self._module.id, self._module.default_name, None)

    def load(self, profile_id: str, wanted: str = "") -> None:
        """Show a configuration by id, or the one that was edited last."""
        self.discard()
        self._profile_id = profile_id
        found = self._context.analyses.configurations(self._module.id, profile_id)
        self._show(next((c for c in found if c.id == wanted), found[0] if found else None))

    def discard(self) -> None:
        self._dirty = False
        self._save.stop()
        self._check.stop()

    def _show(self, config: AnalysisConfiguration | None) -> None:
        self.current = config or self._blank()
        self._refresh_selector()
        self._loading = True
        for key, editor in self.editors.items():
            text = self.current.values.get(key, "")
            if isinstance(editor, LineEditor):
                editor.setPlainText(text)
            else:
                editor.setText(text)
        self._loading = False
        self._checked()

    def _refresh_selector(self) -> None:
        found = self._context.analyses.configurations(self._module.id, self._profile_id)
        self.configurations = sorted(found, key=lambda c: c.name.casefold()) or [self.current]
        self.selector.clear()
        for config in self.configurations:
            shared = config.is_shared and config.id
            self.selector.addItem(f"{config.name} (all profiles)" if shared else config.name)
        ids = [c.id for c in self.configurations]
        self.selector.setCurrentIndex(ids.index(self.current.id))

    def values(self) -> dict[str, str]:
        return {
            key: e.toPlainText() if isinstance(e, LineEditor) else e.text()
            for key, e in self.editors.items()
        }

    def _edited(self) -> None:
        if not self._loading:
            self._dirty = True
            self._save.start()
            self._check.start()

    def flush(self) -> bool:
        """Store pending edits now. Returns False if they could not be stored."""
        self._save.stop()
        if not self._dirty:
            return True
        try:
            if self.current.id:
                self.current.values = self.values()
                self._context.analyses.save_configuration(self.current)
            else:
                self.current = self._context.analyses.create_configuration(
                    self._module.id, self._profile_id, self.current.name, self.values()
                )
                self._refresh_selector()
        except AppError as exc:
            show_error(self, str(exc), "The configuration could not be saved")
            return False
        self._dirty = False
        return True

    # -- validation --------------------------------------------------------------------

    def _checked(self) -> None:
        self._check.stop()
        checks = self._module.check(self.values())
        total = 0
        for field in self._module.fields:
            check, message = checks[field.key], self.messages[field.key]
            editor = self.editors[field.key]
            if isinstance(editor, LineEditor):
                editor.set_marks(
                    [(e.line, "danger_soft") for e in check.errors]
                    + [(d.line, "warning_soft") for d in check.duplicates]
                )
                total += len(check.rules)
            else:
                editor.setProperty("invalid", bool(check.errors))
                restyle(editor)
            text = _message(field, check)
            set_role(message, "error" if check.errors else "warning")
            message.setText(text)
            message.setVisible(bool(text))
        self.count.setText(plural(total, "rule") if total else "No rules yet")
        self.changed.emit()

    # -- actions -----------------------------------------------------------------------

    def _select(self, index: int) -> None:
        chosen = self.configurations[index].id
        if self.flush() and chosen != self.current.id:
            self.load(self._profile_id, chosen)
        else:
            self._refresh_selector()

    def _build_menu(self) -> None:
        stored = bool(self.current.id) or self._dirty
        self._menu.clear()
        for icon, text, handler, enabled in (
            ("plus", "New configuration…", self.create, True),
            ("pencil", "Rename…", self.rename, stored),
            ("copy", "Duplicate…", self.duplicate, stored),
        ):
            action = self._menu.addAction(theme().icon(icon), text)
            action.setEnabled(enabled)
            action.triggered.connect(lambda _=False, h=handler: h())
        shared = self._menu.addAction("Available in all profiles")
        shared.setCheckable(True)
        shared.setChecked(bool(self.current.id) and self.current.is_shared)
        shared.setEnabled(stored)
        shared.triggered.connect(self.set_shared)
        self._menu.addSeparator()
        delete = self._menu.addAction(theme().icon("trash-2", "danger"), "Delete…")
        delete.setEnabled(stored)
        delete.triggered.connect(lambda: self.delete())

    def _ask_name(self, title: str, action: str, submit, name: str = "") -> object:
        dialog = NameDialog(
            self, title, action, submit, name, what="Configuration name", example="Branch offices"
        )
        return dialog.result_value if dialog.exec() else None

    def create(self, values: dict[str, str] | None = None, name: str = "") -> None:
        """Ask for a name and store a new configuration, empty or with the given rules."""
        if not self.flush():
            return
        service = self._context.analyses
        config = self._ask_name(
            "New configuration",
            "Create",
            lambda text: service.create_configuration(
                self._module.id, self._profile_id, text, values
            ),
            name,
        )
        if config:
            self._show(config)

    def duplicate(self) -> None:
        if self.flush():
            name = self._context.analyses.free_name(
                self._module.id, self._profile_id, self.current.name
            )
            self.create(self.values(), name)

    def rename(self) -> None:
        if not self.flush():
            return
        config = self._ask_name(
            "Rename configuration",
            "Rename",
            lambda text: self._context.analyses.rename_configuration(self.current.id, text),
            self.current.name,
        )
        if config:
            self.current = config
            self._refresh_selector()

    def set_shared(self, shared: bool) -> None:
        if not self.flush():
            return
        changed = replace(self.current, profile_id=None if shared else self._profile_id)
        try:
            self._context.analyses.save_configuration(changed)
        except AppError as exc:
            show_error(self, str(exc))
            return
        self.current = changed
        self._refresh_selector()

    def delete(self) -> None:
        shared = " It disappears from all profiles." if self.current.is_shared else ""
        if self.flush() and confirm(
            self,
            "Delete this configuration?",
            f"“{self.current.name}” will be deleted.{shared} Finished analyses keep their own copy "
            "of the rules.",
            "Delete",
            danger=True,
        ):
            try:
                self._context.analyses.delete_configuration(self.current.id)
            except AppError as exc:
                show_error(self, str(exc))
            self.load(self._profile_id)

    def _choose_file(self, field: ConfigField) -> None:
        name, _ = QFileDialog.getOpenFileName(
            self, f"Import {field.label}", "", "Rule lists (*.xlsx *.csv *.txt)"
        )
        if name:
            self.import_file(field, Path(name))

    def import_file(self, field: ConfigField, path: Path) -> None:
        editor = self.editors[field.key]
        current = editor.toPlainText().rstrip("\n")
        dialog = ImportDialog(self, path, rule_import(field), has_existing=bool(current.strip()))
        if dialog.exec():
            text = "\n".join(dialog.values)
            if current.strip() and dialog.append.isChecked():
                text = f"{current}\n{text}"
            editor.replace_text(text)
            self._checked()


def _message(field: ConfigField, check: FieldCheck) -> str:
    if check.errors:
        first = check.errors[0]
        return f"Line {first.line}: {first.message}" if field.kind.is_rules else first.message
    if check.duplicates:
        return f"Line {check.duplicates[0].line}: {check.duplicates[0].message}"
    return ""
