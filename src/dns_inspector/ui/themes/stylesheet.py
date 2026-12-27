"""The application stylesheet, generated from the tokens."""

from __future__ import annotations

from dns_inspector.ui.themes.tokens import Font, Palette, Radius, Size, Space


def build_stylesheet(p: Palette, images: dict[str, str]) -> str:
    inner = Size.CONTROL - 2  # controls have a 1 px border on each side
    ink = "\n".join(
        f'QLabel[ink="{name}"] {{ color: {getattr(p, name)}; }}'
        for name in ("success", "danger", "error", "warning", "neutral", "info")
    )
    return f"""
* {{ font-family: {Font.FAMILY}; font-size: {Font.BODY}px; }}
QWidget {{ color: {p.text}; }}
QMainWindow, QDialog, #page {{ background: {p.background}; }}
QToolTip {{ background: {p.raised}; color: {p.text}; border: 1px solid {p.border_strong};
    padding: {Space.XS}px {Space.SM}px; }}

/* Text roles */
QLabel {{ background: transparent; }}
QLabel[role="title"] {{ font-size: {Font.TITLE}px; font-weight: 600; }}
QLabel[role="section"] {{ font-size: {Font.SECTION}px; font-weight: 600; }}
QLabel[role="strong"] {{ font-weight: 600; }}
QLabel[role="secondary"] {{ color: {p.text_secondary}; }}
QLabel[role="muted"] {{ color: {p.text_muted}; }}
QLabel[role="caption"] {{ color: {p.text_muted}; font-size: {Font.CAPTION}px; }}
QLabel[role="metric"] {{ font-size: {Font.TITLE}px; font-weight: 600; }}
{ink}
QLabel[ink="zero"] {{ color: {p.text_muted}; }}
QTextEdit[value] {{ background: transparent; border: none; padding: 0;
    selection-background-color: {p.focus}; selection-color: {p.on_focus}; }}
QTextEdit[value="mono"] {{ font-family: {Font.MONO}; font-size: {Font.CAPTION}px; }}
QTextEdit[value="caption"] {{ font-size: {Font.CAPTION}px; color: {p.text_muted}; }}
QTextEdit[value="strong"] {{ font-weight: 600; }}
QTextEdit[value="section"] {{ font-size: {Font.SECTION}px; font-weight: 600; }}
QLabel[role="error"] {{ color: {p.danger}; font-size: {Font.CAPTION}px; }}
QLabel[role="warning"] {{ color: {p.warning}; font-size: {Font.CAPTION}px; }}
QLabel[role="terminal-title"] {{ color: {p.terminal_text}; font-weight: 600; }}
QLabel[role="terminal-note"] {{ color: {p.terminal_muted}; font-size: {Font.CAPTION}px; }}
QLabel[role="mono"] {{ font-family: {Font.MONO}; font-size: {Font.CAPTION}px; }}

/* Sidebar */
#sidebar {{ background: {p.sidebar}; border: none; border-right: 1px solid {p.border}; }}
QPushButton[variant="nav"] {{ text-align: left; border: 1px solid transparent;
    background: transparent; color: {p.text_secondary}; padding: 0 {Space.SM}px;
    border-radius: {Radius.MD}px; min-height: {inner}px; }}
QPushButton[variant="nav"]:hover {{ background: {p.hover}; color: {p.text}; }}
QPushButton[variant="nav"]:checked {{ background: {p.selected}; color: {p.text};
    font-weight: 600; }}
QPushButton[variant="nav"]:focus {{ border-color: {p.focus}; }}

/* Buttons */
QPushButton {{ min-height: {inner}px; padding: 0 {Space.MD}px; border-radius: {Radius.MD}px;
    border: 1px solid {p.border_strong}; background: {p.surface}; color: {p.text}; }}
QPushButton:hover {{ background: {p.hover}; }}
QPushButton:pressed {{ background: {p.selected}; }}
QPushButton:focus {{ border: 1px solid {p.focus}; }}
QPushButton:disabled {{ color: {p.text_muted}; border-color: {p.border};
    background: {p.background}; }}
QPushButton::menu-indicator {{ image: none; width: 0; }}
QPushButton[variant="primary"] {{ background: {p.primary}; color: {p.on_primary};
    border-color: {p.primary}; font-weight: 600; }}
QPushButton[variant="primary"]:hover {{ background: {p.primary_hover}; }}
QPushButton[variant="primary"]:focus {{ border: 2px solid {p.focus};
    padding: 0 {Space.MD - 1}px; min-height: {inner - 2}px; }}
QPushButton[variant="primary"]:disabled {{ background: {p.neutral_soft};
    color: {p.text_muted}; border-color: {p.border}; }}
QPushButton[variant="danger"] {{ background: {p.danger_soft}; color: {p.danger};
    border-color: {p.danger}; font-weight: 600; }}
QPushButton[variant="danger"]:focus {{ border: 2px solid {p.focus}; }}
QPushButton[variant="ghost"] {{ border-color: transparent; background: transparent;
    color: {p.text_secondary}; padding: 0 {Space.SM}px; }}
QPushButton[variant="ghost"]:hover {{ background: {p.hover}; color: {p.text}; }}
QPushButton[variant="ghost"]:focus {{ border-color: {p.focus}; }}
QPushButton[variant="ghost"]:disabled {{ color: {p.text_muted}; background: transparent; }}
QPushButton[variant="link"] {{ border: none; background: transparent; padding: 0;
    color: {p.text_secondary}; min-height: 24px; }}
QPushButton[variant="link"]:hover {{ color: {p.text}; text-decoration: underline; }}
QPushButton[variant="link"]:focus {{ color: {p.focus}; text-decoration: underline; }}
QPushButton[variant="segment"] {{ color: {p.text_secondary}; border-radius: 0; }}
QPushButton[variant="segment"][edge="left"] {{ border-top-left-radius: {Radius.MD}px;
    border-bottom-left-radius: {Radius.MD}px; border-right-width: 0; }}
QPushButton[variant="segment"][edge="right"] {{ border-top-right-radius: {Radius.MD}px;
    border-bottom-right-radius: {Radius.MD}px; }}
QPushButton[variant="segment"]:checked {{ background: {p.selected}; color: {p.text};
    font-weight: 600; }}
QPushButton[variant="segment"]:focus {{ border: 1px solid {p.focus}; }}
QPushButton[variant="tab"] {{ border: none; border-bottom: 2px solid transparent;
    border-radius: 0; background: transparent; color: {p.text_muted};
    padding: 0 {Space.XS}px; margin-right: {Space.LG}px; min-height: 34px; }}
QPushButton[variant="tab"]:hover {{ color: {p.text}; }}
QPushButton[variant="tab"]:checked {{ color: {p.text}; font-weight: 600;
    border-bottom-color: {p.text}; }}
QPushButton[variant="tab"]:focus {{ color: {p.focus}; border-bottom-color: {p.focus}; }}
QPushButton[variant="subtab"] {{ border-color: transparent; background: transparent;
    color: {p.text_secondary}; padding: 0 {Space.SM}px; min-height: {inner - 4}px; }}
QPushButton[variant="subtab"]:hover {{ background: {p.hover}; color: {p.text}; }}
QPushButton[variant="subtab"]:checked {{ background: {p.selected}; color: {p.text};
    font-weight: 600; }}
QPushButton[variant="subtab"]:focus {{ border-color: {p.focus}; }}

QPushButton[variant="terminal"] {{ border-color: transparent; background: transparent;
    color: {p.terminal_text}; padding: 0 {Space.SM}px; min-height: {inner - 4}px; }}
QPushButton[variant="terminal"]:hover {{ background: {p.terminal_border}; }}
QPushButton[variant="terminal"]:focus {{ border-color: {p.terminal_program}; }}
QPushButton[variant="terminal"]:disabled {{ color: {p.terminal_muted};
    background: transparent; }}

/* Inputs */
QLineEdit, QComboBox, QSpinBox {{ min-height: {inner}px; border-radius: {Radius.MD}px;
    border: 1px solid {p.border_control}; background: {p.surface}; padding: 0 {Space.SM}px;
    selection-background-color: {p.focus}; selection-color: {p.on_focus}; }}
QPlainTextEdit {{ border-radius: {Radius.MD}px; border: 1px solid {p.border_control};
    background: {p.surface}; selection-background-color: {p.focus}; selection-color: {p.on_focus};
    font-family: {Font.MONO}; }}
QPlainTextEdit[prose="true"] {{ font-family: {Font.FAMILY}; padding: 2px 4px; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit:focus {{
    border-color: {p.focus}; }}
QPlainTextEdit[terminal="true"] {{ background: {p.terminal}; color: {p.terminal_text};
    border: none; border-bottom-left-radius: {Radius.LG - 1}px;
    border-bottom-right-radius: {Radius.LG - 1}px; padding: {Space.SM}px {Space.MD}px;
    font-size: {Font.CAPTION}px; selection-background-color: {p.terminal_program};
    selection-color: {p.terminal}; }}
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {{ color: {p.text_muted};
    background: {p.background}; border-color: {p.border}; }}
QLineEdit[invalid="true"] {{ border-color: {p.danger}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{ image: url("{images["down"]}"); width: 14px; height: 14px; }}
QComboBox QAbstractItemView {{ background: {p.raised}; border: 1px solid {p.border_strong};
    selection-background-color: {p.selected}; selection-color: {p.text}; outline: none; }}
QSpinBox::up-button, QSpinBox::down-button {{ border: none; background: transparent;
    width: 20px; }}
QSpinBox::up-arrow {{ image: url("{images["up"]}"); width: 11px; height: 11px; }}
QSpinBox::down-arrow {{ image: url("{images["down"]}"); width: 11px; height: 11px; }}
QCheckBox, QRadioButton {{ spacing: {Space.SM}px; min-height: 24px; background: transparent; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 14px; height: 14px;
    border: 1px solid {p.border_control}; background: {p.surface}; }}
QCheckBox::indicator {{ border-radius: {Radius.SM}px; }}
QRadioButton::indicator {{ border-radius: 8px; }}
QCheckBox::indicator:checked {{ background: {p.primary}; border-color: {p.primary};
    image: url("{images["check"]}"); }}
QRadioButton::indicator:checked {{ border: 5px solid {p.primary}; width: 6px; height: 6px; }}
QCheckBox[compact="true"] {{ min-height: 18px; }}
QCheckBox:focus, QRadioButton:focus {{ color: {p.focus}; }}
QCheckBox[bare="true"]::indicator:focus {{ border-color: {p.focus}; }}

/* Surfaces */
QFrame[surface="panel"] {{ background: {p.surface}; border: 1px solid {p.border};
    border-radius: {Radius.LG}px; }}
QFrame[surface="card"] {{ background: {p.surface}; border: 1px solid {p.border};
    border-radius: {Radius.LG}px; }}
QFrame[surface="popover"] {{ background: {p.raised}; border: 1px solid {p.border_strong};
    border-radius: {Radius.LG}px; }}
QFrame[clickable="true"]:hover {{ border-color: {p.border_control}; }}
QFrame[clickable="true"]:focus {{ border-color: {p.focus}; }}
QFrame[surface="chip"] {{ background: {p.background}; border: 1px solid {p.border};
    border-radius: {Radius.MD}px; }}
QFrame[surface="drop"] {{ background: transparent; border: 1px dashed {p.border_control};
    border-radius: {Radius.MD}px; }}
QFrame[surface="drop"][active="true"] {{ background: {p.info_soft}; border-color: {p.focus}; }}
QFrame[surface="option"] {{ background: transparent; border: 1px solid {p.border};
    border-radius: {Radius.MD}px; }}
QFrame[surface="option"]:hover {{ background: {p.hover}; }}
QFrame[surface="option"][on="true"] {{ background: {p.selected};
    border-color: {p.border_control}; }}
QFrame[surface="option"][ring="true"] {{ border-color: {p.focus}; }}
QFrame[surface="record"] {{ background: transparent; border: none;
    border-radius: {Radius.SM}px; }}
QFrame[surface="record"][differs="true"] {{ background: {p.warning_soft}; }}
QFrame[surface="terminal"] {{ background: {p.terminal}; border: 1px solid {p.terminal_border};
    border-radius: {Radius.LG}px; }}
QFrame[surface="terminal-bar"] {{ background: {p.terminal_bar}; border: none;
    border-top-left-radius: {Radius.LG - 1}px; border-top-right-radius: {Radius.LG - 1}px; }}
QFrame[surface="line"] {{ background: {p.border}; border: none; }}
QFrame[surface="details"] {{ background: {p.surface}; border: 1px solid {p.border};
    border-radius: {Radius.LG}px; }}
QFrame[surface="row"] {{ background: transparent; border: 1px solid transparent;
    border-bottom-color: {p.border}; }}
QFrame[surface="row"]:hover {{ background: {p.hover}; }}
QFrame[surface="row"]:focus {{ border: 1px solid {p.focus}; border-radius: {Radius.MD}px; }}
QFrame[tone="info"] {{ background: {p.info_soft}; }}
QFrame[tone="warning"] {{ background: {p.warning_soft}; }}
QFrame[tone="danger"] {{ background: {p.danger_soft}; }}
QFrame[tone="success"] {{ background: {p.success_soft}; }}
QFrame[tone="neutral"] {{ background: {p.neutral_soft}; }}
QFrame[surface="banner"] {{ border: 1px solid {p.border}; border-radius: {Radius.MD}px; }}
QFrame[surface="toast"] {{ background: {p.raised}; border: 1px solid {p.border_strong};
    border-radius: {Radius.LG}px; }}
QScrollArea, QScrollArea > QWidget > #scrollBody {{ background: transparent; border: none; }}
QSplitter::handle {{ background: transparent; }}

/* Tables */
QTableView {{ background: {p.surface}; border: 1px solid {p.border};
    border-radius: {Radius.LG}px; gridline-color: transparent; outline: none;
    selection-background-color: {p.selected}; selection-color: {p.text}; }}
QTableView[inset="true"] {{ border: none; }}
QTableView QLineEdit {{ border-radius: 0; border-color: {p.focus}; padding: 0 6px; }}
QTableView::indicator, QTreeView::indicator {{ width: 14px; height: 14px;
    border: 1px solid {p.border_control};
    border-radius: {Radius.SM}px; background: {p.surface}; }}
QTableView::indicator:checked, QTreeView::indicator:checked {{ background: {p.primary};
    border-color: {p.primary};
    image: url("{images["check"]}"); }}
QTableView[pinned="true"] {{ border: none; border-right: 1px solid {p.border_strong};
    border-radius: 0; }}
QTableView:focus {{ border-color: {p.focus}; }}
QTableView::item {{ padding: 0 {Space.SM}px; border-bottom: 1px solid {p.border}; }}
QTableView::item:selected {{ background: {p.selected}; }}
QTreeView {{ background: {p.surface}; border: 1px solid {p.border};
    border-radius: {Radius.LG}px; outline: none; show-decoration-selected: 1;
    selection-background-color: {p.selected}; selection-color: {p.text}; }}
QTreeView:focus {{ border-color: {p.focus}; }}
QTreeView::item {{ height: {Size.ROW - 1}px; padding: 0 {Space.SM}px;
    border-bottom: 1px solid {p.border}; }}
QTreeView::item:hover {{ background: {p.hover}; }}
QTreeView::item:selected {{ background: {p.selected}; }}
QTreeView::branch {{ border-bottom: 1px solid {p.border}; }}
QTreeView::branch:hover {{ background: {p.hover}; }}
QTreeView::branch:selected {{ background: {p.selected}; }}
QTreeView::branch:has-children:closed {{ image: url("{images["right"]}"); }}
QTreeView::branch:has-children:open {{ image: url("{images["down"]}"); }}
QHeaderView {{ background: transparent; border: none; }}
QHeaderView::section {{ background: {p.surface}; color: {p.text_muted}; border: none;
    border-bottom: 1px solid {p.border_strong}; padding: 0 {Space.SM}px 0 11px; height: 32px;
    font-size: {Font.CAPTION}px; font-weight: 600; text-align: left; }}
QHeaderView::section:hover {{ color: {p.text}; }}
QHeaderView::down-arrow {{ image: url("{images["down"]}"); width: 12px; height: 12px; }}
QHeaderView::up-arrow {{ image: url("{images["up"]}"); width: 12px; height: 12px; }}
QAbstractScrollArea::corner {{ background: transparent; border: none; }}
QTableCornerButton::section {{ background: {p.surface}; border: none; }}

/* Menus, progress, scroll bars */
QMenu {{ background: {p.raised}; border: 1px solid {p.border_strong}; padding: {Space.XS}px; }}
QMenu::item {{ padding: 6px {Space.XL}px 6px {Space.SM}px; border-radius: {Radius.SM}px; }}
QMenu::item:selected {{ background: {p.hover}; }}
QMenu::item:disabled {{ color: {p.text_muted}; }}
QMenu::separator {{ height: 1px; background: {p.border}; margin: {Space.XS}px 0; }}
QMenu::indicator {{ width: 14px; height: 14px; margin-left: {Space.SM}px;
    border: 1px solid {p.border_strong}; border-radius: {Radius.SM}px; }}
QMenu::indicator:checked {{ background: {p.primary}; border-color: {p.primary};
    image: url("{images["check"]}"); }}
QProgressBar {{ background: {p.neutral_soft}; border: none; border-radius: 3px;
    max-height: 6px; min-height: 6px; }}
QProgressBar::chunk {{ background: {p.info}; border-radius: 3px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0; }}
QScrollBar::handle {{ background: {p.border_strong}; border-radius: 3px; margin: 2px; }}
QScrollBar::handle:vertical {{ min-height: 28px; }}
QScrollBar::handle:horizontal {{ min-width: 28px; }}
QScrollBar::handle:hover {{ background: {p.text_muted}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
"""
