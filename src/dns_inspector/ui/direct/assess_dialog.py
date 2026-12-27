"""An engineer's assessment. The observations stay as they are."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtWidgets import QFormLayout, QLineEdit, QPlainTextEdit, QWidget

from dns_inspector.core.direct_assessment import AppRow, OriginRow
from dns_inspector.core.errors import AppError
from dns_inspector.models.direct_access import (
    APP_LEVEL,
    Assessment,
    AssessmentRecord,
    Remediation,
)
from dns_inspector.ui.components.basic import label
from dns_inspector.ui.dialogs.base import Dialog
from dns_inspector.ui.direct.parts import choice
from dns_inspector.ui.themes.tokens import Space

type Place = tuple[int, int]  # application and origin, or APP_LEVEL
KEEP = "Keep the automatic result"


class AssessDialog(Dialog):
    """`save` gets the values of `DirectService.assess`, except the inspection."""

    last_reviewer = ""  # typed once per start of the application

    def __init__(
        self,
        parent: QWidget | None,
        chosen: Sequence[tuple[AppRow, OriginRow | None]],
        save: Callable[..., None],
        reviewer: str = "",
    ) -> None:
        if len(chosen) == 1:
            row, origin = chosen[0]
            subject = f"{row.target.name}, origin {origin.label}" if origin else row.target.name
            current = origin.automatic if origin else row.automatic
            text = f"{subject}\nAutomatic result: {current.label}"
        else:
            text = f"{len(chosen):,} selected entries"
        super().__init__(parent, "Assess", text, width=560)
        self._places: list[Place] = [
            (row.target.index, origin.index if origin else APP_LEVEL) for row, origin in chosen
        ]
        self._save = save
        record = self._record(*chosen[0]) if len(chosen) == 1 else None
        form = QFormLayout()
        form.setHorizontalSpacing(Space.LG)
        form.setVerticalSpacing(Space.SM)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self.assessment = choice("Assessment", [(KEEP, None), *((a.label, a) for a in Assessment)])
        self.assessment.setMinimumContentsLength(24)
        self.remediation = choice(
            "Remediation status",
            [("Not set" if r is Remediation.NONE else r.label, r) for r in Remediation],
        )
        self.remarks = self._area("Remarks", "Why, in words that the customer can read")
        self.evidence = self._area("Supporting evidence", "For example: ticket, firewall log")
        self.recommendation = self._area(
            "Recommendation", "Empty: the reports use a standard recommendation"
        )
        self.reviewer = QLineEdit(
            (record.reviewer if record else "") or AssessDialog.last_reviewer or reviewer
        )
        self.reviewer.setAccessibleName("Reviewer")
        self.reviewer.setMaxLength(200)
        for title, widget in (
            ("Assessment", self.assessment), ("Remediation status", self.remediation),
            ("Remarks", self.remarks), ("Supporting evidence", self.evidence),
            ("Recommendation", self.recommendation), ("Reviewer", self.reviewer),
        ):  # fmt: skip
            form.addRow(label(title, "secondary"), widget)
        if record:
            self.assessment.setCurrentIndex(self.assessment.findData(record.assessment))
            self.remediation.setCurrentIndex(self.remediation.findData(record.remediation))
            self.remarks.setPlainText(record.remarks)
            self.evidence.setPlainText(record.evidence)
            self.recommendation.setPlainText(record.recommendation)
        self.body.addLayout(form)
        self.body.addWidget(
            label("Earlier assessments stay in the history. The observations do not change.",
                  "caption", wrap=True)
        )  # fmt: skip
        self.error = label("", "error", wrap=True)
        self.body.addWidget(self.error)
        self.add_button("Cancel")
        self.add_button("Save Assessment", "primary", self._try, default=True)

    @staticmethod
    def _record(row: AppRow, origin: OriginRow | None) -> AssessmentRecord | None:
        return origin.manual if origin else row.manual

    @staticmethod
    def _area(name: str, hint: str) -> QPlainTextEdit:
        area = QPlainTextEdit()
        area.setAccessibleName(name)
        area.setProperty("prose", True)
        area.setPlaceholderText(hint)
        area.setTabChangesFocus(True)
        area.setFixedHeight(64)
        return area

    def _try(self) -> None:
        chosen = self.assessment.currentData()  # Qt returns the plain text
        try:
            self._save(
                self._places,
                Assessment(chosen) if chosen else None,
                Remediation(self.remediation.currentData()),
                self.remarks.toPlainText(),
                self.evidence.toPlainText(),
                self.recommendation.toPlainText(),
                self.reviewer.text(),
            )
        except AppError as exc:
            self.error.setText(str(exc))
        else:
            AssessDialog.last_reviewer = self.reviewer.text().strip()
            self.accept()
