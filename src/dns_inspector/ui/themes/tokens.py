"""Design tokens. Every colour, size and space used by the UI is defined here."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Palette:
    background: str
    sidebar: str
    surface: str
    raised: str
    hover: str
    selected: str
    border: str
    border_strong: str
    border_control: str  # 3:1 against the surface: the edge is all that shows an empty field
    text: str
    text_secondary: str
    text_muted: str
    primary: str
    primary_hover: str
    on_primary: str
    focus: str
    on_focus: str
    success: str
    danger: str
    error: str
    warning: str
    neutral: str
    info: str
    success_soft: str
    danger_soft: str
    warning_soft: str
    neutral_soft: str
    info_soft: str
    # A terminal is dark in both themes.
    terminal: str = "#101216"
    terminal_bar: str = "#1b1e25"
    terminal_border: str = "#363b46"
    terminal_text: str = "#e4e6eb"
    terminal_muted: str = "#9aa1ad"
    terminal_program: str = "#7fb0ff"
    terminal_name: str = "#5fd08a"
    terminal_server: str = "#ecb65a"


LIGHT = Palette(
    background="#fbfbfc",
    sidebar="#f4f4f6",
    surface="#ffffff",
    raised="#ffffff",
    hover="#f0f0f3",
    selected="#e8ecf6",
    border="#e4e4e9",
    border_strong="#c9c9d1",
    border_control="#8b8b96",
    text="#18181b",
    text_secondary="#4b4b55",
    text_muted="#666670",
    primary="#1f2430",
    primary_hover="#343b4b",
    on_primary="#ffffff",
    focus="#2866dd",
    on_focus="#ffffff",
    success="#12733a",
    danger="#c42b2b",
    error="#8f1d3f",
    warning="#a85408",
    neutral="#5f6673",
    info="#1d5fd0",
    success_soft="#e9f7ee",
    danger_soft="#fdeeee",
    warning_soft="#fdf4e3",
    neutral_soft="#f0f1f4",
    info_soft="#eaf1fd",
)

DARK = Palette(
    background="#121214",
    sidebar="#0d0d0f",
    surface="#18181b",
    raised="#1f1f23",
    hover="#232328",
    selected="#29303f",
    border="#29292f",
    border_strong="#46464f",
    border_control="#71717c",
    text="#ececef",
    text_secondary="#b4b4be",
    text_muted="#9a9aa6",
    primary="#ececef",
    primary_hover="#ffffff",
    on_primary="#18181b",
    focus="#6ea0ff",
    on_focus="#0d0d0f",
    success="#4cc777",
    danger="#f37272",
    error="#ef83a7",
    warning="#e9ac45",
    neutral="#a0a5b1",
    info="#74a7f8",
    success_soft="#16291d",
    danger_soft="#321b1c",
    warning_soft="#2f2413",
    neutral_soft="#232429",
    info_soft="#18253b",
)


class Font:
    FAMILY = '"Segoe UI Variable Text", "Segoe UI", ".AppleSystemUIFont", "Noto Sans"'
    MONO = '"Cascadia Mono", "Consolas", "Menlo", "DejaVu Sans Mono"'
    CAPTION = 12
    BODY = 13
    SECTION = 14
    TITLE = 19


class Space:
    XS = 4
    LABEL = 6  # between a label and its field
    SM = 8
    MD = 12
    LG = 16
    XL = 24


class Radius:
    SM = 4
    MD = 6
    LG = 8


class Size:
    ICON = 16
    ICON_LARGE = 28
    CONTROL = 32
    ROW = 34
    OPTION = 44
    CHIP = 28
    LOGO = 32
    LOGO_CELL = 24
    LOGO_LIST = 20
    LOGO_LARGE = 76
    SIDEBAR = 212
    DETAILS = 400
    POPOVER = 440
