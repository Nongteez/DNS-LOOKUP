"""Select the providers of a Cloud WAF analysis, and edit the rules of each on its own."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import replace

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QFocusEvent, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QCheckBox, QFrame, QHBoxLayout, QLabel, QMenu, QVBoxLayout, QWidget

from dns_inspector.analysis.base_analyzer import ConfigField, FieldKind, RuleAnalyzer
from dns_inspector.app import AppContext
from dns_inspector.core.clock import plural
from dns_inspector.core.errors import AppError
from dns_inspector.models.analysis_profile import MANUAL, AnalysisConfiguration
from dns_inspector.models.analysis_result import AnalysisSession, Reference, same_rules
from dns_inspector.ui.analysis_views.rules_panel import show_check
from dns_inspector.ui.components.basic import (
    Button,
    ElidedLabel,
    label,
    restyle,
    scroll,
    set_role,
)
from dns_inspector.ui.components.editor import LineEditor
from dns_inspector.ui.components.provider_logo import LogoImages, ProviderLogo
from dns_inspector.ui.components.reference_selector import reference_names
from dns_inspector.ui.dialogs.base import confirm, show_error
from dns_inspector.ui.dialogs.reference_dialog import ReferenceDialog, Save, new_profile_values
from dns_inspector.ui.text import tooltip
from dns_inspector.ui.themes.theme import theme
from dns_inspector.ui.themes.tokens import Size, Space

_TITLES = {
    FieldKind.CNAMES: "Expected CNAME Patterns",
    FieldKind.ADDRESSES: "Reference IP Addresses / CIDR",
}
_FIELD_MIN, _FIELD = 46, 100  # height of a rule field: two lines at least
_LIST_MIN, _LIST = 84, 2 * Size.OPTION + 32  # one and two providers with their heading


class ProviderRow(QFrame):
    """The check box selects the provider for the analysis, the rest of the row for editing."""

    toggled = Signal()
    chosen = Signal()

    def __init__(
        self,
        config: AnalysisConfiguration,
        name: str,
        module: RuleAnalyzer,
        images: LogoImages,
        menu: QMenu,
    ) -> None:
        super().__init__()
        self.config = config
        self.setProperty("surface", "option")
        self.setFixedHeight(Size.OPTION)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(f"Edit the rules of {name}")
        row = QHBoxLayout(self)
        row.setContentsMargins(Space.SM, 0, Space.XS, 0)
        row.setSpacing(Space.SM)
        self.check = QCheckBox()
        self.check.setProperty("compact", True)
        self.check.setProperty("bare", True)  # shows the focus itself
        self.check.setFixedWidth(Size.ICON)
        row.addWidget(self.check)
        logo = ProviderLogo(images)
        logo.show_logo(config.values.get("provider", ""), config.values.get("logo", ""), name)
        row.addWidget(logo)
        text = QVBoxLayout()
        text.setSpacing(0)
        text.addStretch()
        self.name = ElidedLabel(name)
        text.addWidget(self.name)
        self.caption = ElidedLabel("", "caption")
        text.addWidget(self.caption)
        text.addStretch()
        row.addLayout(text, 1)
        self.settings = Button(icon="settings", variant="ghost", tooltip=f"Settings of {name}")
        menu.setParent(self.settings, menu.windowFlags())
        self.settings.setMenu(menu)
        row.addWidget(self.settings)
        self._module = module
        self.has_rules = False
        self.describe(config.values, edited=False)
        self.check.toggled.connect(self._changed)

    def describe(self, values: dict[str, str], *, edited: bool) -> None:
        """Show what the rules contain; `values` can have edits that are not saved yet."""
        module = self._module
        checks = module.check(values)
        numbers = {
            kind: sum(len(checks[f.key].rules) for f in module.fields if f.kind is kind)
            for kind in (FieldKind.CNAMES, FieldKind.ADDRESSES)
        }
        parts = [
            f"{number:,} {'CNAME' if kind is FieldKind.CNAMES else 'IP'}"
            for kind, number in numbers.items()
            if number
        ]
        if edited:
            parts.append("Edited")
        elif updated := values.get("updated", "").strip():
            parts.append(updated)
        if any(check.errors for check in checks.values()):
            self.caption.setText("Contains invalid entries")
            set_role(self.caption, "warning")
        else:
            set_role(self.caption, "caption")
            self.caption.setText("  ·  ".join(parts) if any(numbers.values()) else "No rules yet")
        source = values.get("source", "").strip()
        lines = [self.name.text(), self.caption.text(), f"Source: {source}" if source else ""]
        for part in (self.name, self.caption):
            part.setToolTip(tooltip("\n".join(filter(None, lines))))
        self.has_rules = any(numbers.values())
        self._enable()
        self.check.setAccessibleName(f"{self.name.text()}, {self.caption.text()}")

    def _enable(self) -> None:
        # A selected provider can always be deselected, also while its rules are replaced.
        self.check.setEnabled(self.has_rules or self.check.isChecked())

    def set_checked(self, on: bool) -> None:
        self.check.blockSignals(True)
        self.check.setChecked(on and self.has_rules)
        self.check.blockSignals(False)
        self._enable()

    def _changed(self) -> None:
        self._enable()
        self.toggled.emit()

    def set_current(self, on: bool) -> None:
        """Highlight the provider whose rules are shown below the list."""
        if bool(self.property("on")) != on:
            self.setProperty("on", on)
            restyle(self)

    def _ring(self, on: bool) -> None:
        self.setProperty("ring", on)
        restyle(self)

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        self._ring(True)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        self._ring(False)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.chosen.emit()
        else:
            super().keyPressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        inside = self.rect().contains(event.position().toPoint())
        if event.button() is Qt.MouseButton.LeftButton and inside:
            self.chosen.emit()


class ProvidersPanel(QFrame):
    """The side panel of a module with `by_provider`; the counterpart of `RulesPanel`.

    Every provider keeps its own rules. An analysis gets the selected ones side by side.
    Edits of the fields are drafts until an analysis is applied, which saves them.
    """

    changed = Signal()  # the selection, or the rules of a provider
    apply_requested = Signal()

    def __init__(self, context: AppContext, module: RuleAnalyzer, images: LogoImages) -> None:
        super().__init__()
        self.setProperty("surface", "details")
        self.setMinimumWidth(288)
        self._context, self._module, self._images = context, module, images
        self._profile_id = ""
        self._selected: set[str] = set()
        self.configurations: list[AnalysisConfiguration] = []
        self.rows: dict[str, ProviderRow] = {}
        self.current_id = ""  # the provider whose rules are in the fields
        # Only the edited fields, by profile and provider.
        self.drafts: dict[tuple[str, str], dict[str, str]] = {}
        self._loading = False
        self._check = QTimer(self, singleShot=True, interval=250)
        self._check.timeout.connect(self._checked)
        # Rows have a place only after the next layout.
        self._reveal = QTimer(self, singleShot=True, interval=0)
        self._reveal.timeout.connect(self._show_current_row)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(Space.LG, Space.MD, Space.SM, Space.MD)
        outer.setSpacing(Space.SM)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, Space.SM, 0)
        top.addWidget(label(f"{module.name} providers", "section"), 1)
        top.addWidget(
            Button(
                icon="plus", tooltip="Add a provider of your own", on_click=lambda: self.create()
            )
        )
        outer.addLayout(top)
        body = QWidget()
        column = QVBoxLayout(body)
        column.setContentsMargins(0, 0, Space.SM, 0)
        column.setSpacing(0)
        self._list = scroll(QWidget())
        column.addWidget(self._list)
        self._fields = QWidget()
        self._form = QVBoxLayout(self._fields)
        self._form.setContentsMargins(0, 0, 0, 0)
        self._form.setSpacing(0)
        self.editors: dict[str, LineEditor] = {}
        self.messages: dict[str, QLabel] = {}
        for field in module.fields:
            if field.kind.is_rules:
                self._add_field(field)
        self.saving = label(
            "Apply Analysis saves this as a provider of your own.", "caption", wrap=True
        )
        self.saving.hide()
        self._form.addWidget(self.saving)
        column.addWidget(self._fields)
        column.addStretch(1)
        self._area = scroll(body)
        self._area.viewport().installEventFilter(self)
        outer.addWidget(self._area, 1)
        outer.addSpacing(Space.LG - Space.SM)
        self.manual_button = Button(
            "Add earlier manual rules…",
            "plus",
            "ghost",
            tooltip="Save the rules you entered here before as a provider",
            on_click=self._create_from_manual,
        )
        outer.addWidget(self.manual_button)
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

    def _add_field(self, field: ConfigField) -> None:
        title = _TITLES[field.kind]
        heading = label(title, "strong")
        editor = LineEditor(title, field.placeholder)
        editor.setFixedHeight(_FIELD)
        for part in (heading, editor):
            part.setToolTip(tooltip(field.hint))
        editor.textChanged.connect(self._edited)
        self.editors[field.key] = editor
        self.messages[field.key] = label("", "error", wrap=True)
        self.messages[field.key].hide()
        self._form.addSpacing(Space.LG)
        self._form.addWidget(heading)
        self._form.addSpacing(Space.LABEL)
        self._form.addWidget(editor)
        self._form.addWidget(self.messages[field.key])

    # -- layout ------------------------------------------------------------------------

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() is QEvent.Type.Resize:
            self._fit()
        return super().eventFilter(watched, event)

    def _fit(self) -> None:
        """Share the height: two providers, then the fields up to their size, then the list.

        In a low window the list and the fields scroll together.
        """
        if not (body := self._list.widget()):
            return
        full, room = body.sizeHint().height(), self._area.viewport().size()
        texts = self._texts_height(room.width() - Space.SM)
        free = room.height() - texts
        fits = free - 2 * _FIELD_MIN >= min(full, _LIST_MIN)
        for_fields = free - min(full, _LIST) if fits else free
        field = max(_FIELD_MIN, min(_FIELD, for_fields // 2))
        for editor in self.editors.values():
            editor.setFixedHeight(field)
        height = min(full, free - 2 * field) if fits else full
        if height != self._list.height():
            self._list.setFixedHeight(height)
            self._reveal.start()  # results that appear above make the list shorter

    def _texts_height(self, width: int) -> int:
        """Everything below the list except the two fields. A message can wrap."""
        form = self._form
        total = form.totalMinimumSize().height()
        if form.hasHeightForWidth():
            total = form.totalHeightForWidth(width)
        return total - sum(editor.minimumHeight() for editor in self.editors.values())

    def _row_chosen(self, config_id: str) -> None:
        self.show_rules_of(config_id)
        bar = self._area.verticalScrollBar()
        if bar.maximum():  # a low window: the click would seem to do nothing otherwise
            bar.setValue(self._fields.y())

    # -- what an analysis uses ---------------------------------------------------------

    def selection(self) -> list[AnalysisConfiguration]:
        """As configurations of this module: a provider can come from the other tab."""
        return [
            replace(c, module_id=self._module.id, values=self.values_of(c))
            for c in self.configurations
            if self.rows[c.id].check.isChecked()
        ]

    def references(self) -> list[Reference]:
        return [Reference(c.id, c.name, c.values) for c in self.selection()]

    # -- the rules of one provider -------------------------------------------------------

    def values_of(self, config: AnalysisConfiguration) -> dict[str, str]:
        """The saved values with the edits that are not saved yet."""
        return config.values | self.drafts.get((self._profile_id, config.id), {})

    @property
    def current(self) -> AnalysisConfiguration | None:
        return next((c for c in self.configurations if c.id == self.current_id), None)

    def show_rules_of(self, config_id: str) -> None:
        """Load one provider into the fields. This does not select it for the analysis."""
        self.flush()
        self.current_id = config_id
        self._load_fields()

    def _load_fields(self) -> None:
        for key, row in self.rows.items():
            row.set_current(key == self.current_id)
        config = self.current
        values = self.values_of(config) if config else {}
        self._loading = True
        for key, editor in self.editors.items():
            # The same text again would move the cursor and forget what can be undone.
            if editor.toPlainText() != values.get(key, ""):
                editor.setPlainText(values.get(key, ""))
        self._loading = False
        for field in self._module.fields:
            if config and field.key in self.editors:
                name = f"{_TITLES[field.kind]} of {config.name}"
                self.editors[field.key].setAccessibleName(name)
        self._show_checks()
        self._reveal.start()

    def _show_current_row(self) -> None:
        if row := self.rows.get(self.current_id):
            self._list.ensureWidgetVisible(row, 0, Space.XS)

    def _edited(self) -> None:
        config = self.current
        if self._loading or not config:
            return
        typed = {key: editor.toPlainText() for key, editor in self.editors.items()}
        key = self._profile_id, config.id
        if same_rules(config.values, config.values | typed):
            self.drafts.pop(key, None)
        else:
            self.drafts[key] = typed
        self._check.start()

    def _checked(self) -> None:
        self._check.stop()
        self._show_checks()
        self.changed.emit()

    def _show_checks(self) -> None:
        if not (config := self.current):
            return
        values = self.values_of(config)
        edited = (self._profile_id, config.id) in self.drafts
        self.rows[config.id].describe(values, edited=edited)
        checks = self._module.check(values)
        for field in self._module.fields:
            if field.key in self.editors:
                show_check(
                    self.editors[field.key], self.messages[field.key], field, checks[field.key]
                )
        self.saving.setVisible(edited and config.is_preset)
        self._fit()

    def prepare(self) -> bool:
        """Check the rules of the selected providers and save the edits.

        Built-in data never changes, so an edited built-in provider becomes a copy that takes
        its place. Edits of one that is not selected stay drafts.
        """
        self.flush()
        for config in self.selection():
            checks = self._module.check(config.values)
            wrong = [k for k in self.editors if checks[k].errors]
            if wrong or not any(checks[k].rules for k in self.editors):
                self._explain(config, wrong)
                return False
        before = self._selected
        try:
            self._save_drafts()
        except AppError as exc:
            show_error(self, str(exc), "The provider could not be saved")
            return False
        finally:
            self.sync()
            if self._selected != before:  # a copy took the place of a built-in provider
                self._remember()
        return True

    def _explain(self, config: AnalysisConfiguration, wrong: list[str]) -> None:
        """Show the provider that stops the analysis, with the reason at the field."""
        self.show_rules_of(config.id)
        key = wrong[0] if wrong else next(iter(self.editors))
        if not wrong:
            message = self.messages[key]
            set_role(message, "error")
            message.setText("Enter at least one rule, or deselect this provider")
            message.show()
            self._fit()
        self.editors[key].setFocus()
        self._area.ensureWidgetVisible(self.editors[key])

    def _save_drafts(self) -> None:
        service = self._context.analyses
        for config in list(self.configurations):
            key = self._profile_id, config.id
            values = self.values_of(config)
            checks = self._module.check(values).values()
            if key not in self.drafts or any(check.errors for check in checks):
                continue
            if not config.is_preset:
                service.save_configuration(replace(config, values=values))
            elif config.id in self._selected:
                name = self._free_name(f"{config.name} (custom)")
                self._take_place(config, self._save_new(name, values))
            else:
                continue
            self.drafts.pop(key)

    def _take_place(self, preset: AnalysisConfiguration, copy: AnalysisConfiguration) -> None:
        if preset.id in self._selected:
            self._selected = (self._selected - {preset.id}) | {copy.id}
        if self.current_id == preset.id:
            self.current_id = copy.id

    # -- data --------------------------------------------------------------------------

    def load(self, profile_id: str) -> None:
        """Show the providers with the selection that the user made for this profile."""
        self.flush()
        self._profile_id, self.current_id = profile_id, ""
        settings = self._context.settings.values
        chosen = settings.cloud_providers.get(profile_id)
        if chosen is None:  # versions with one reference at a time stored it here
            earlier = settings.references.get(f"{self._module.id}/{profile_id}")
            chosen = [earlier] if earlier else []
        self._show(chosen)

    def load_analysis(self, profile_id: str, analysis: AnalysisSession) -> None:
        """Select what an analysis used, as far as it still exists. This is not remembered."""
        self.flush()
        self._profile_id, self.current_id = profile_id, ""
        self._show([r.id for r in analysis.all_references])

    def sync(self) -> None:
        """The Custom Analysis tab shows and changes the same profiles."""
        if self._profile_id:
            self._show(self._selected)

    def _show(self, chosen: Collection[str]) -> None:
        service = self._context.analyses
        own = service.configurations(self._module.id, self._profile_id)
        presets = service.presets(self._module.id)
        found = [*presets, *sorted(own, key=lambda c: c.name.casefold())]
        self._selected = {c.id for c in found if c.id in set(chosen)}
        if found != self.configurations:
            self.configurations = found
            self._build()
        for config in found:
            edited = (self._profile_id, config.id) in self.drafts
            self.rows[config.id].describe(self.values_of(config), edited=edited)
            self.rows[config.id].set_checked(config.id in self._selected)
        if self.current is None:
            first = [c.id for c in found if c.id in self._selected]
            self.current_id = first[0] if first else found[0].id
        self._load_fields()
        manual = service.manual(self._module.id, self._profile_id)
        saved = any(same_rules(_rules_only(c), _rules_only(manual)) for c in found)
        self.manual_button.setVisible(self._has_rules(manual) and not saved)
        self._selection_changed()

    def _build(self) -> None:
        position = self._list.verticalScrollBar().value()
        body = QWidget()
        body.setObjectName("scrollBody")
        column = QVBoxLayout(body)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(Space.XS)
        self.rows = {}
        names = reference_names(self.configurations)
        heading = ""
        for config in self.configurations:
            title = "Built-in Providers" if config.is_preset else "Custom Providers"
            if title != heading:
                if heading:
                    column.addSpacing(Space.XS)
                heading = title
                column.addWidget(label(title, "muted"))
            row = ProviderRow(
                config, names[config.id], self._module, self._images, self._menu_of(config)
            )
            row.toggled.connect(self._toggled)
            row.chosen.connect(lambda key=config.id: self._row_chosen(key))
            self.rows[config.id] = row
            column.addWidget(row)
        column.addStretch()
        self._list.setWidget(body)
        self._fit()
        self._list.verticalScrollBar().setValue(position)

    def _has_rules(self, config: AnalysisConfiguration) -> bool:
        return any(check.rules for check in self._module.check(config.values).values())

    def _toggled(self) -> None:
        self._selected = {key for key, row in self.rows.items() if row.check.isChecked()}
        self._remember()
        self._selection_changed()

    def choose(self, *ids: str) -> None:
        """Select exactly these providers, like the check boxes do."""
        self._show(ids)
        self._remember()

    def _remember(self) -> None:
        """The selection is a preference, so it is not part of the database."""
        chosen = [c.id for c in self.configurations if c.id in self._selected]
        self._context.settings.values.cloud_providers[self._profile_id] = chosen
        self._context.settings.save()

    def _selection_changed(self) -> None:
        number = len(self.selection())
        self.count.setText(f"{plural(number, 'provider')} selected")
        self.changed.emit()

    def set_stale(self, stale: bool) -> None:
        self.stale.setText("Selection or rules changed since this analysis" if stale else "")
        self.stale.setVisible(stale)

    # -- the same calls as RulesPanel --------------------------------------------------

    def flush(self) -> bool:
        """Drafts are kept with every key; only their check can still be waiting."""
        if self._check.isActive():
            self._checked()
        return True

    def discard(self) -> None:
        self._check.stop()

    def forget_drafts(self) -> None:
        self.drafts.clear()

    def unsaved_names(self) -> list[str]:
        service, names = self._context.analyses, []
        for profile_id, config_id in self.drafts:
            own = service.configurations(self._module.id, profile_id)
            known = [*service.presets(self._module.id), *own]
            names += [f"“{c.name}”" for c in known if c.id == config_id]
        return names

    # -- actions -----------------------------------------------------------------------

    def _menu_of(self, config: AnalysisConfiguration) -> QMenu:
        menu = QMenu()
        menu.aboutToShow.connect(lambda: self._fill_menu(menu, config))
        return menu

    def _fill_menu(self, menu: QMenu, config: AnalysisConfiguration) -> None:
        menu.clear()
        edit = menu.addAction(theme().icon("pencil"), "Edit Settings…")
        edit.triggered.connect(lambda: self.edit(config))
        if config.is_preset:
            return
        copy = menu.addAction(theme().icon("copy"), "Duplicate…")
        copy.triggered.connect(
            lambda: self.create(self.values_of(config), self._free_name(config.name))
        )
        shared = menu.addAction("Available in all profiles")
        shared.setCheckable(True)
        shared.setChecked(config.is_shared)
        shared.triggered.connect(lambda on: self._set_shared(config, on))
        menu.addSeparator()
        delete = menu.addAction(theme().icon("trash-2", "danger"), "Delete…")
        delete.triggered.connect(lambda: self.delete(config))

    def _free_name(self, wanted: str) -> str:
        return self._context.analyses.free_name(self._module.id, self._profile_id, wanted)

    def _ask(
        self, title: str, action: str, save: Save, name: str, values: dict[str, str], note: str = ""
    ) -> object:
        dialog = ReferenceDialog(
            self, title, action, self._module, self._images, self._context.logos, save,
            name=name, values=values, note=note,
        )  # fmt: skip
        return dialog.result_value if dialog.exec() else None

    def _save_new(self, name: str, values: dict[str, str]) -> AnalysisConfiguration:
        return self._context.analyses.create_configuration(
            self._module.id, self._profile_id, name, values
        )

    def create(self, values: dict[str, str] | None = None, name: str = "") -> bool:
        """Ask for a new provider, empty or with the given rules, and select it."""
        found = self._ask(
            "Add Provider", "Add", self._save_new, name, new_profile_values(self._module, values)
        )
        if isinstance(found, AnalysisConfiguration):
            self.current_id = found.id
            self.choose(*self._selected, found.id)
        return bool(found)

    def _create_from_manual(self) -> None:
        self.create(self._context.analyses.manual(self._module.id, self._profile_id).values)

    def edit(self, config: AnalysisConfiguration) -> None:
        """Change one provider. A built-in one stays as it is; its copy takes its place."""
        if config.is_preset:
            found = self._ask(
                f"Settings of {config.name}",
                "Save as Own Provider",
                self._save_new,
                self._free_name(f"{config.name} (custom)"),
                self.values_of(config),
                "Built-in data never changes. Your version is saved as a provider of your own.",
            )
            if isinstance(found, AnalysisConfiguration):
                self.drafts.pop((self._profile_id, config.id), None)
                self._take_place(config, found)
                self.choose(*self._selected)
            return
        service = self._context.analyses
        if self._ask(
            f"Settings of {config.name}",
            "Save",
            lambda name, values: service.update_configuration(config.id, name, values),
            config.name,
            self.values_of(config),
        ):
            self.drafts.pop((self._profile_id, config.id), None)
            self.sync()

    def _set_shared(self, config: AnalysisConfiguration, shared: bool) -> None:
        try:
            self._context.analyses.save_configuration(
                replace(config, profile_id=None if shared else self._profile_id)
            )
        except AppError as exc:
            show_error(self, str(exc))
        self.configurations = []  # shows the stored state again, also after an error
        self.sync()

    def delete(self, config: AnalysisConfiguration) -> None:
        shared = " It disappears from all profiles." if config.is_shared else ""
        if confirm(
            self,
            "Delete this provider?",
            f"“{config.name}” will be deleted.{shared} Finished analyses keep their own copy of "
            "the rules.",
            "Delete",
            danger=True,
        ):
            try:
                self._context.analyses.delete_configuration(config.id)
                self.drafts.pop((self._profile_id, config.id), None)
            except AppError as exc:
                show_error(self, str(exc))
            self.sync()
            self._remember()


def _rules_only(config: AnalysisConfiguration) -> dict[str, str]:
    return {k: v for k, v in config.values.items() if k != MANUAL}
