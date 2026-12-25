"""Edit, save and select the reference rules of one analysis module."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QVBoxLayout,
    QWidget,
)

from dns_inspector.analysis.base_analyzer import ConfigField, FieldCheck, RuleAnalyzer
from dns_inspector.app import AppContext
from dns_inspector.core.clock import plural
from dns_inspector.core.errors import AppError
from dns_inspector.models.analysis_profile import EDITED, AnalysisConfiguration
from dns_inspector.models.analysis_result import AnalysisSession, Reference, same_rules
from dns_inspector.ui.components.basic import (
    Button,
    ignore_wheel,
    label,
    restyle,
    scroll,
    set_role,
)
from dns_inspector.ui.components.editor import LineEditor
from dns_inspector.ui.components.provider_logo import LogoImages
from dns_inspector.ui.components.reference_selector import ReferenceSelector, reference_names
from dns_inspector.ui.dialogs.base import NameDialog, confirm, show_error
from dns_inspector.ui.dialogs.import_dialog import ImportDialog, rule_import
from dns_inspector.ui.dialogs.reference_dialog import ReferenceDialog, Save, new_profile_values
from dns_inspector.ui.text import button_text, tooltip
from dns_inspector.ui.themes.theme import theme
from dns_inspector.ui.themes.tokens import Space

MORE = "Compare Also With…"


class RulesPanel(QFrame):
    """Lists of addresses and manual rules are saved automatically, like the profile.

    A reference profile changes only when the user saves it. Until then the panel keeps the
    edited text, also while another reference is selected.
    """

    changed = Signal()  # the rules, or which configuration is selected
    apply_requested = Signal()

    def __init__(self, context: AppContext, module: RuleAnalyzer, images: LogoImages) -> None:
        super().__init__()
        self.setProperty("surface", "details")
        self.setMinimumWidth(288)
        self._context = context
        self._module = module
        self._images = images
        self._more: list[str] = []  # IDs of the references that are used in addition
        self.drafts: dict[tuple[str, str], dict[str, str]] = {}  # by profile and reference
        self._stale = False  # the shown analysis used other rules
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
        name = f"{module.name} configuration"
        if module.provider_ids:
            self.selector = ReferenceSelector(images, name)
            self.selector.chosen.connect(self.choose)
            self.selector.create_requested.connect(self.create)
        else:
            self.selector = QComboBox()
            self.selector.setAccessibleName(name)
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
        self.origin = label("", "caption", wrap=True)
        self.origin.hide()

        body = QWidget()
        form = QVBoxLayout(body)
        form.setContentsMargins(0, 0, Space.SM, 0)
        form.setSpacing(Space.XS)
        form.addWidget(self.origin)
        self.editors: dict[str, LineEditor | QLineEdit] = {}
        self.messages = {}
        for field in module.fields:
            self._add_field(form, field)
        outer.addWidget(scroll(body), 1)
        self.unsaved = QWidget()
        row = QHBoxLayout(self.unsaved)
        row.setContentsMargins(0, 0, Space.SM, 0)
        row.setSpacing(Space.XS)
        self._unsaved_text = label("", "warning")
        row.addWidget(self._unsaved_text, 1)
        row.addWidget(
            Button("Discard", variant="ghost", on_click=self.discard_changes,
                   tooltip="Return to the saved reference")
        )  # fmt: skip
        self.save_button = Button("Save", on_click=self.save_changes)
        row.addWidget(self.save_button)
        self.unsaved.hide()
        outer.addWidget(self.unsaved)
        self.stale = label("", "warning", wrap=True)
        self.stale.hide()
        outer.addWidget(self.stale)
        self.more_button = Button(
            MORE,
            "plus",
            "ghost",
            tooltip="Use several references in one analysis",
        )
        self._more_menu = QMenu(self)
        self._more_menu.aboutToShow.connect(self._build_more_menu)
        self.more_button.setMenu(self._more_menu)
        if module.combines:
            outer.addWidget(self.more_button)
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
        self._stale = stale
        self._show_changes()

    # -- data ------------------------------------------------------------------------

    def _blank(self) -> AnalysisConfiguration:
        """Shown until the first edit creates a stored configuration."""
        if self._module.provider_ids:
            return self._context.analyses.manual(self._module.id, self._profile_id)
        return AnalysisConfiguration("", self._module.id, self._module.default_name, None)

    def load(self, profile_id: str, wanted: str | None = None) -> None:
        """Show a configuration by id. Without one: the last choice of the user.

        If the user never chose, a reference module starts with "Not used", and Internal WAF
        with the list that was edited last.
        """
        self.discard()
        if profile_id != self._profile_id:
            self._more = []
        self._profile_id = profile_id
        found = self._context.analyses.configurations(self._module.id, profile_id)
        known = [*self._presets(), *found]
        if self._module.provider_ids:
            choice = self._context.settings.values.references.get(self._choice_key)
            wanted = choice if wanted is None else wanted
            manual = self._blank()
            self._show(next((c for c in known if c.id == wanted), manual))
            return
        self._show(next((c for c in known if c.id == wanted), found[0] if found else None))

    def load_analysis(self, profile_id: str, analysis: AnalysisSession) -> None:
        """Select the references of an analysis, as far as they still exist."""
        self.load(profile_id, analysis.config_id)
        self.set_more([r.id for r in analysis.more])

    @property
    def _choice_key(self) -> str:
        return f"{self._module.id}/{self._profile_id}"

    def _remember(self) -> None:
        """The selection is a preference, so it is not part of the database."""
        if self._module.provider_ids:
            chosen = "" if self.current.is_manual else self.current.id
            self._context.settings.values.references[self._choice_key] = chosen
            self._context.settings.save()

    def sync(self) -> None:
        """Another tab may have changed or deleted the profiles that both show."""
        if not self._module.provider_ids or not self._profile_id:
            return
        if self.current.id and not (self.current.is_preset or self.current.is_manual):
            found = self._context.analyses.configurations(self._module.id, self._profile_id)
            stored = next((c for c in found if c.id == self.current.id), None)
            if stored is None or (not self.has_changes and stored.values != self.current.values):
                self._show(stored)
                return
            self.current = stored
        self._refresh_selector()
        self._show_changes()

    def _presets(self) -> list[AnalysisConfiguration]:
        return self._context.analyses.presets(self._module.id)

    @property
    def has_changes(self) -> bool:
        """The fields differ from the saved reference profile or preset."""
        if not self._module.provider_ids or self.current.is_manual:
            return False
        return not same_rules(self.current.values, self.values())

    def discard(self) -> None:
        self._dirty = False
        self._save.stop()
        self._check.stop()

    def _show(self, config: AnalysisConfiguration | None) -> None:
        self.current = config or self._blank()
        self._refresh_selector()
        shown = self.drafts.get((self._profile_id, self.current.id), self.current.values)
        self._loading = True
        for key, editor in self.editors.items():
            text = shown.get(key, "")
            if isinstance(editor, LineEditor):
                editor.setPlainText(text)
            else:
                editor.setText(text)
        self._loading = False
        self._checked()

    def _refresh_selector(self) -> None:
        found = self._context.analyses.configurations(self._module.id, self._profile_id)
        own = sorted(found, key=lambda c: c.name.casefold())
        if self._module.provider_ids:
            manual = self.current if self.current.is_manual else self._blank()
            self.configurations = [*self._presets(), *own, *([manual] if manual.id else [])]
            chosen = "" if self.current.is_manual else self.current.id
            self.selector.show_references(self._presets(), own, chosen)
            self.origin.setText(
                "Manual rules. Matches do not name a provider."
                if self.current.is_manual
                else "Built-in preset. Save changes as your own profile."
            )
            self.origin.setVisible(self.current.is_preset or self.current.is_manual)
            self._show_more()
            return
        self.configurations = own or [self.current]
        self.selector.clear()
        for config in self.configurations:
            shared = config.is_shared and config.id
            self.selector.addItem(f"{config.name} (all profiles)" if shared else config.name)
        ids = [c.id for c in self.configurations]
        self.selector.setCurrentIndex(ids.index(self.current.id))

    def values(self) -> dict[str, str]:
        """The fields as typed, and the provider and logo that belong to them."""
        typed = {
            key: e.toPlainText() if isinstance(e, LineEditor) else e.text()
            for key, e in self.editors.items()
        }
        return self.current.values | typed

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
            if self.current.is_manual:
                self.current.values = self.values()
                self._context.analyses.save_manual(self.current)
                self._refresh_selector()
            elif self._module.provider_ids:
                self._keep_draft()
                self._show_changes()
            elif self.current.id:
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

    def prepare(self) -> bool:
        """Called before an analysis. Edits of a reference profile are used without saving."""
        return self.flush()

    # -- unsaved changes of a reference profile ------------------------------------------

    @property
    def _draft_key(self) -> tuple[str, str]:
        return self._profile_id, self.current.id

    def _keep_draft(self) -> None:
        if self.has_changes:
            self.drafts[self._draft_key] = self.values()
        else:
            self.drafts.pop(self._draft_key, None)

    def forget_drafts(self) -> None:
        self.drafts.clear()

    def unsaved_names(self) -> list[str]:
        service, names = self._context.analyses, []
        for profile_id, config_id in self.drafts:
            known = [*self._presets(), *service.configurations(self._module.id, profile_id)]
            names += [f"“{c.name}”" for c in known if c.id == config_id]
        return names

    def _show_changes(self) -> None:
        """One line for both notices, so that the rules keep their room in a small window."""
        unsaved, stale = self.has_changes, self._stale
        self._unsaved_text.setText("Not saved or applied" if stale else "Unsaved changes")
        self.unsaved.setVisible(unsaved)
        self.stale.setText("Rules changed since this analysis" if stale else "")
        self.stale.setVisible(stale and not unsaved)
        preset = self.current.is_preset
        self.save_button.setText("Save as Profile…" if preset else "Save")

    def save_changes(self) -> None:
        """Overwrite the user's own profile, or make a new one from a changed preset."""
        if self.current.is_preset:
            key = self._draft_key
            wanted = f"{self.current.name} (custom)"
            name = self._context.analyses.free_name(self._module.id, self._profile_id, wanted)
            if self.create(self.values(), name):
                self.drafts.pop(key, None)
            return
        changed = replace(self.current, values=self.values())
        try:
            self._context.analyses.save_configuration(changed)
        except AppError as exc:
            show_error(self, str(exc), "The configuration could not be saved")
            return
        self.drafts.pop(self._draft_key, None)
        self._show(changed)

    def discard_changes(self) -> None:
        self.discard()
        self.drafts.pop(self._draft_key, None)
        self._show(self.current)

    # -- several references ------------------------------------------------------------

    def more(self) -> list[AnalysisConfiguration]:
        """References to use in addition to the selected one."""
        return [c for c in self.configurations if c.id in self._more and c.id != self.current.id]

    def set_more(self, ids: Sequence[str]) -> None:
        self._more = list(ids)
        self._show_more()
        self.changed.emit()

    def selection(self) -> list[AnalysisConfiguration]:
        """The same as configurations of this module."""
        used = self.references()[0]
        # A profile from another tab is used with the rules of this one.
        first = replace(self.current, module_id=self._module.id, name=used.name, values=used.values)
        return [first, *self.more()]

    def references(self) -> list[Reference]:
        """What an analysis would use now."""
        first = Reference(self.current.id, self.current.name, self.values())
        if self.has_changes:
            values = first.values | {EDITED: first.name}
            first = replace(first, name=f"{first.name} (edited)", values=values)
        return [first, *(Reference(c.id, c.name, c.values) for c in self.more())]

    def _show_more(self) -> None:
        names = [c.name for c in self.more()]
        self.more_button.setText(MORE + (f" ({len(names)})" if names else ""))
        hint = "Use several references in one analysis"
        self.more_button.setToolTip(
            tooltip("\n".join(["Also compared with:", *names]) if names else hint)
        )

    def _build_more_menu(self) -> None:
        self._more_menu.clear()
        names = reference_names(self.configurations)
        for config in self.configurations:
            if config.id == self.current.id or not self._has_rules(config):
                continue
            action = self._more_menu.addAction(button_text(names[config.id]))
            action.setCheckable(True)
            action.setChecked(config.id in self._more)
            action.toggled.connect(lambda on, key=config.id: self._toggle_more(key, on=on))

    def _has_rules(self, config: AnalysisConfiguration) -> bool:
        return any(check.rules for check in self._module.check(config.values).values())

    def _toggle_more(self, config_id: str, *, on: bool) -> None:
        rest = [i for i in self._more if i != config_id]
        self.set_more([*rest, config_id] if on else rest)

    # -- validation --------------------------------------------------------------------

    def _checked(self) -> None:
        self._check.stop()
        checks = self._module.check(self.values())
        total = 0
        for field in self._module.fields:
            check = checks[field.key]
            show_check(self.editors[field.key], self.messages[field.key], field, check)
            total += len(check.rules)
        self.count.setText(plural(total, "rule") if total else "No rules yet")
        self._show_changes()
        self.changed.emit()

    # -- actions -----------------------------------------------------------------------

    def _select(self, index: int) -> None:
        self.choose(self.configurations[index].id)

    def choose(self, chosen: str) -> None:
        """Select a reference; an empty ID means none, so manual rules."""
        if not self.flush():
            self._refresh_selector()
            return
        if chosen != ("" if self.current.is_manual else self.current.id):
            self.load(self._profile_id, chosen)
        else:
            self._refresh_selector()
        self._remember()

    def _build_menu(self) -> None:
        manual = self.current.is_manual
        stored = (bool(self.current.id) or self._dirty) and not self.current.is_preset
        stored = stored and not manual
        self._menu.clear()
        if self._module.provider_ids:
            create = ("plus", "Create Reference Profile…", self.create, True)
            edit = ("pencil", "Edit Reference Profile…", self.edit, stored)
        else:
            create = ("plus", "New configuration…", self.create, True)
            edit = ("pencil", "Rename…", self.rename, stored)
        copy = ("copy", "Duplicate…", self.duplicate, stored or self.current.is_preset)
        if manual:
            copy = ("copy", "Save as Reference Profile…", self.duplicate, True)
        for icon, text, handler, enabled in (
            create,
            edit,
            copy,
        ):
            action = self._menu.addAction(theme().icon(icon), text)
            action.setEnabled(enabled)
            action.triggered.connect(lambda _=False, h=handler: h())
        shared = self._menu.addAction("Available in all profiles")
        shared.setCheckable(True)
        shared.setChecked(stored and bool(self.current.id) and self.current.is_shared)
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

    def create(self, values: dict[str, str] | None = None, name: str = "") -> bool:
        """Ask for a name and store a new configuration, empty or with the given rules."""
        if not self.flush():
            return False
        service = self._context.analyses
        if self._module.provider_ids:
            config = self._ask_reference(
                "Create Reference Profile",
                "Create",
                lambda text, entered: service.create_configuration(
                    self._module.id, self._profile_id, text, entered
                ),
                name,
                new_profile_values(self._module, values),
            )
            if config:
                self._show(config)
                self._remember()
            return bool(config)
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
        return bool(config)

    def _ask_reference(
        self, title: str, action: str, save: Save, name: str, values: dict[str, str] | None
    ) -> object:
        dialog = ReferenceDialog(
            self, title, action, self._module, self._images, self._context.logos, save,
            name=name, values=values,
        )  # fmt: skip
        return dialog.result_value if dialog.exec() else None

    def edit(self) -> None:
        """Change name, logo and reference data of the user's own profile together."""
        if not self.flush():
            return

        def save(name: str, values: dict[str, str]) -> AnalysisConfiguration:
            return self._context.analyses.update_configuration(self.current.id, name, values)

        config = self._ask_reference(
            "Edit Reference Profile", "Save", save, self.current.name, self.values()
        )
        if config:
            self.drafts.pop(self._draft_key, None)
            self._show(config)

    def duplicate(self) -> None:
        if self.flush():
            if self.current.is_manual:
                self.create(self.values())
                return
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
            self.drafts.pop(self._draft_key, None)
            if self._module.provider_ids:
                self.load(self._profile_id, "")
                self._remember()
            else:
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


def show_check(
    editor: LineEditor | QLineEdit, message: QLabel, field: ConfigField, check: FieldCheck
) -> None:
    """Mark the lines with a problem and explain the first one below the editor."""
    if isinstance(editor, LineEditor):
        editor.set_marks(
            [(e.line, "danger_soft") for e in check.errors]
            + [(d.line, "warning_soft") for d in check.duplicates]
        )
    else:
        editor.setProperty("invalid", bool(check.errors))
        restyle(editor)
    text = _message(field, check)
    set_role(message, "error" if check.errors else "warning")
    message.setText(text)
    message.setVisible(bool(text))


def _message(field: ConfigField, check: FieldCheck) -> str:
    if check.errors:
        first = check.errors[0]
        return f"Line {first.line}: {first.message}" if field.kind.is_rules else first.message
    if check.duplicates:
        return f"Line {check.duplicates[0].line}: {check.duplicates[0].message}"
    return ""
