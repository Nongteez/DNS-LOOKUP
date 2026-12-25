"""Names and values that can be selected, copied and read in full."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFontMetrics, QTextDocument, QTextOption
from PySide6.QtWidgets import QFrame, QGridLayout, QSizePolicy, QTextEdit

from dns_inspector.ui.components.basic import label
from dns_inspector.ui.themes.tokens import Space

_ANYWHERE = QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere


@dataclass(frozen=True, slots=True)
class Fact:
    name: str
    value: str
    mono: bool = False


@dataclass(frozen=True, slots=True)
class FactGroup:
    title: str
    facts: list[Fact] = field(default_factory=list)


class ValueText(QTextEdit):
    """Plain text that is as high as it needs to be.

    A label cannot break a long host name or IPv6 address, so its end would be cut off.
    """

    def __init__(self, text: str = "", kind: str = "plain", name: str = "") -> None:
        super().__init__()
        self.setProperty("value", kind)
        self.setAccessibleName(name)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setReadOnly(True)
        self.setAcceptRichText(False)
        self.setUndoRedoEnabled(False)
        self.setTabChangesFocus(True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setWordWrapMode(_ANYWHERE)
        self.document().setDocumentMargin(0)
        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.setText(text)

    def text(self) -> str:
        return self.toPlainText()

    def setText(self, text: str) -> None:
        self.setPlainText(text)
        self.updateGeometry()

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        self.ensurePolished()
        measure = QTextDocument()
        measure.setDocumentMargin(0)
        measure.setDefaultFont(self.font())
        measure.setDefaultTextOption(QTextOption(self.document().defaultTextOption()))
        measure.setPlainText(self.toPlainText())
        measure.setTextWidth(max(1, width))
        return round(measure.size().height() + 0.5)

    def sizeHint(self) -> QSize:
        self.ensurePolished()
        metrics = QFontMetrics(self.font())
        lines = self.toPlainText().splitlines() or [""]
        width = min(260, max(metrics.horizontalAdvance(x) for x in lines) + 2)
        return QSize(width, self.heightForWidth(width))

    def minimumSizeHint(self) -> QSize:
        self.ensurePolished()
        return QSize(80, QFontMetrics(self.font()).lineSpacing())


def add_facts(grid: QGridLayout, row: int, facts: Sequence[Fact], *, name_width: int = 0) -> int:
    """Append rows with aligned names and values; returns the next free row.

    With a fixed width, long names wrap and several grids share the same edge.
    """
    top = Qt.AlignmentFlag.AlignTop
    for fact in facts:
        name = label(fact.name, "muted", wrap=bool(name_width))
        if name_width:
            name.setFixedWidth(name_width)
        grid.addWidget(name, row, 0, top)
        kind = "mono" if fact.mono else "plain"
        grid.addWidget(ValueText(fact.value, kind, fact.name), row, 1)
        row += 1
    return row


def fact_grid() -> QGridLayout:
    grid = QGridLayout()
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setHorizontalSpacing(Space.MD)
    grid.setVerticalSpacing(6)
    grid.setColumnStretch(1, 1)
    return grid


def facts_text(groups: Sequence[FactGroup]) -> str:
    """For the clipboard."""
    blocks = []
    for group in groups:
        lines = [f"{f.name}: {', '.join(f.value.splitlines())}" for f in group.facts]
        blocks.append("\n".join([group.title, *lines]))
    return "\n\n".join(blocks)
