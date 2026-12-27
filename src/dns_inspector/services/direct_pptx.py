"""The customer presentation of a Direct Access inspection.

Text that does not fit goes on another slide. Nothing is shortened.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Sequence
from pathlib import Path

from dns_inspector.models.direct_access import RouteStatus
from dns_inspector.services.direct_report import (
    ASSESSMENT_COLORS,
    CHART_COLORS,
    CLASS_COLORS,
    COMBINED_COLORS,
    RESULT_COLORS,
    ROUTE_COLORS,
    DirectReport,
)
from dns_inspector.services.direct_xlsx import _ORDER, png_size
from dns_inspector.services.pptx_file import HEIGHT, WIDTH, Slide, Style, write_pptx

_MARGIN = 0.6
_WIDE = WIDTH - 2 * _MARGIN
_TOP, _BOTTOM = 1.35, HEIGHT - 0.75
_MUTED = "64748B"
_HEAD = Style(10.5, True, "FFFFFF", anchor="ctr")
_CELL = Style(10)


def write_presentation(path: Path, report: DirectReport) -> None:
    deck = _Deck(report)
    font = "Tahoma" if report.words.language == "th" else "Calibri"
    author = report.settings.prepared_by or "DNS Inspector"
    write_pptx(path, deck.slides, title=report.title, author=author, font=font)


def line_count(text: str, width: float, size: float) -> int:
    """How many lines a text needs, rather one too many than one too few."""
    fitting = max(1, int(width * 72 / (size * 0.53)))
    lines = 0
    for paragraph in text.split("\n"):
        used, lines = 0, lines + 1
        for word in paragraph.split(" "):
            # Thai vowels and tone marks stand above or below a letter and need no room.
            length = sum(unicodedata.category(ch) != "Mn" for ch in word)
            if used and used + length > fitting:
                used, lines = 0, lines + 1
            while length > fitting:
                length, lines = length - fitting, lines + 1
            used += length + 1
    return lines


def _split(text: str, width: float, size: float, most: int) -> list[str]:
    """Parts of a text with at most so many lines each."""
    parts: list[str] = []
    current = ""
    for piece in _pieces(text):
        if current and line_count(current + piece, width, size) > most:
            parts.append(current.strip())
            current = ""
        current += piece
    return [*parts, current.strip()]


def _pieces(text: str) -> list[str]:
    """Words with the space after them; a long run of characters in small parts."""
    found: list[str] = []
    for line in text.splitlines(keepends=True):
        words = line.split(" ")
        for number, word in enumerate(words, start=1):
            found += [word[i : i + 20] for i in range(0, len(word), 20)] or [""]
            if number < len(words):
                found[-1] += " "
    return found


class _Deck:
    def __init__(self, report: DirectReport) -> None:
        self.report = report
        self.words = report.words
        self.slides: list[Slide] = []
        w = self.words
        self._cover()
        self._figures()
        self._combined()
        self._routes()
        self._responses()
        self._bullets(w("findings"), report.findings())
        self._actions()
        texts = [f"{text}\n{names}" for text, names in report.recommendations()]
        if texts:
            self._bullets(w("actions"), texts)
        self._results()
        if report.retests and any(p.latest for p in report.retests):
            self._retests()
        self._bullets(w("limitations"), report.limitations())
        self._number()

    def _slide(self, title: str) -> Slide:
        slide = Slide()
        slide.text((_MARGIN, 0.45, _WIDE - 2.2, 0.5), title, Style(24, True), is_title=True)
        logo = self.report.provider_logo or self.report.customer_logo
        if logo:
            _logo(slide, logo, (WIDTH - _MARGIN - 1.8, 0.4, 1.8, 0.5), "right")
        slide.block((_MARGIN, 1.1, _WIDE, 0.012), "D9DEE5")
        self.slides.append(slide)
        return slide

    def _number(self) -> None:
        for number, slide in enumerate(self.slides[1:], start=2):
            slide.text(
                (_MARGIN, HEIGHT - 0.45, 9, 0.25),
                " · ".join(x for x in (self.report.settings.customer, self.report.title) if x),
                Style(9, color=_MUTED),
            )
            slide.text(
                (WIDTH - _MARGIN - 1.5, HEIGHT - 0.45, 1.5, 0.25),
                f"{number} / {len(self.slides)}",
                Style(9, color=_MUTED, align="r"),
            )

    # -- slides --------------------------------------------------------------------------------

    def _cover(self) -> None:
        report = self.report
        slide = Slide()
        if report.customer_logo:
            _logo(slide, report.customer_logo, (_MARGIN, 0.6, 3.2, 0.95), "left")
        if report.provider_logo:
            _logo(slide, report.provider_logo, (WIDTH - _MARGIN - 3.2, 0.6, 3.2, 0.95), "right")
        size = 36 if line_count(report.title, 11, 36) <= 2 else 26
        slide.text((_MARGIN, 1.9, _WIDE, 1.35), report.title, Style(size, True, anchor="b"),
                   is_title=True)  # fmt: skip
        slide.block((_MARGIN, 3.42, 1.1, 0.05), "3B6FB6")
        top, wide = 3.7, _WIDE - 2.6
        rest = []
        for name, value in report.facts():
            height = 0.23 * line_count(value, wide, 12) + 0.08
            if top + height > HEIGHT - 0.35:
                rest.append(f"{name}\n{value}")
                continue
            slide.text((_MARGIN, top, 2.4, height), name, Style(12, color=_MUTED))
            slide.text((_MARGIN + 2.6, top, wide, height), value, Style(12))
            top += height
        self.slides.append(slide)
        if rest:
            self._bullets(self.words("scope"), rest)

    def _figures(self) -> None:
        w, t = self.words, self.report.totals
        slide = self._slide(w("summary"))
        half = (_WIDE - 0.7) / 2
        columns = (
            (_MARGIN, w("applications"), w("by_app"), t.app_finals, [
                (w("total_apps"), t.applications),
                (w.label(RouteStatus.ROUTED), t.routes[RouteStatus.ROUTED]),
                (w("no_origin"), t.missing_origins),
            ]),
            (_MARGIN + half + 0.7, w("origins"), w("by_origin"), t.origin_finals, [
                (w("total_origins"), t.origins), (w("responding"), t.responding),
            ]),
        )  # fmt: skip
        for left, title, chart, finals, numbers in columns:
            slide.text((left, _TOP, half, 0.35), title, Style(16, True))
            top = _TOP + 0.45
            for name, value in numbers:
                slide.text((left, top, half - 0.9, 0.28), name, Style(12))
                slide.text((left + half - 0.8, top, 0.8, 0.28), str(value),
                           Style(13, True, align="r"))  # fmt: skip
                top += 0.33
            items = [(w.label(a), finals[a], CHART_COLORS[a]) for a in _ORDER]
            self._bars(slide, left, half, chart, items, 3.45)

    def _combined(self) -> None:
        """The main question: routed to the provider, and still directly accessible?"""
        w, report = self.words, self.report
        slide = self._slide(w("combined"))
        half = (_WIDE - 0.7) / 2
        self._bars(slide, _MARGIN, half, w("by_combined"), report.combined(), _TOP, name=3.3)
        left = _MARGIN + half + 0.7
        providers = report.exposed_providers()
        slide.text((left, _TOP, half, 0.3), w("exposed"), Style(12, True, _MUTED))
        if providers:
            y = _TOP + 0.42
            for name, value in providers[:9]:
                slide.text((left, y, half - 0.9, 0.3), name, Style(13, anchor="ctr"))
                slide.text((left + half - 0.8, y, 0.8, 0.3), str(value),
                           Style(14, True, "991B1B", align="r", anchor="ctr"))  # fmt: skip
                y += 0.4
        else:
            slide.text((left, _TOP + 0.42, half, 1.2), w("exposed_none"), Style(12))
        slide.text((_MARGIN, _BOTTOM - 0.5, _WIDE, 0.45), w("l_firewall"),
                   Style(10.5, color=_MUTED))  # fmt: skip
        if rows := report.exposed():
            self._table(
                w("exposed"),
                [w(k) for k in ("c_app", "c_domain", "c_expected", "c_combined", "c_normal",
                                "confirmed_at", "c_remediation")],
                (2.0, 2.4, 1.4, 2.4, 1.5, 2.6, 1.4),
                [
                    (r.target.name, r.target.domain, report.expected_text(r), w.label(r.combined),
                     report.response_text(r.evidence.normal), report.confirmed_text(r),
                     w.label(r.remediation))
                    for r in rows
                ],
                (3, 4),
            )  # fmt: skip

    def _routes(self) -> None:
        """What DNS says: the route status, and the providers with their logos."""
        w, report = self.words, self.report
        slide = self._slide(w("routes"))
        half = (_WIDE - 0.7) / 2
        self._bars(slide, _MARGIN, half, w("by_route"), report.routes(), _TOP)
        left = _MARGIN + half + 0.7
        slide.text((left, _TOP, half, 0.3), w("by_provider"), Style(12, True, _MUTED))
        found = report.providers()
        room = 9
        # More than fit are added up; the workbook has every one.
        rest = found[room:]
        for number, (name, value, logo) in enumerate(found[:room]):
            y = _TOP + 0.42 + 0.44 * number
            if logo:
                _logo(slide, logo, (left, y + 0.02, 0.32, 0.26), "left")
            slide.text((left + 0.45, y, half - 1.3, 0.3), name, Style(11, anchor="ctr"))
            slide.text((left + half - 0.8, y, 0.8, 0.3), str(value),
                       Style(11, True, align="r", anchor="ctr"))  # fmt: skip
        if rest:
            y = _TOP + 0.42 + 0.44 * room
            slide.text((left + 0.45, y, half - 1.3, 0.3), f"+{len(rest)}", Style(11, color=_MUTED))
        slide.text((_MARGIN, _BOTTOM - 0.5, _WIDE, 0.45), w("l_dns"), Style(10.5, color=_MUTED))

    def _responses(self) -> None:
        w, report = self.words, self.report
        slide = self._slide(w("responses"))
        half = (_WIDE - 0.7) / 2
        self._bars(slide, _MARGIN, half, w("by_normal"), report.normal_responses(), _TOP)
        self._bars(slide, _MARGIN + half + 0.7, half, w("by_direct"), report.direct_responses(),
                   _TOP)  # fmt: skip
        slide.text((_MARGIN, _BOTTOM - 0.5, _WIDE, 0.45), w("m_colors_text"),
                   Style(10.5, color=_MUTED))  # fmt: skip

    def _bars(
        self,
        slide: Slide,
        left: float,
        width: float,
        title: str,
        items: Sequence[tuple[str, int, str]],
        top: float,
        name: float = 2.35,
    ) -> None:
        slide.text((left, top, width, 0.3), title, Style(12, True, _MUTED))
        most = max([1, *(value for _, value, _ in items)])
        room = width - name - 0.6
        for number, (text, value, color) in enumerate(items):
            y = top + 0.42 + min(0.44, 4.4 / len(items)) * number
            slide.text((left, y, name - 0.1, 0.3), text, Style(11, anchor="ctr"))
            if value:
                long = max(0.04, room * value / most)
                slide.block((left + name, y + 0.03, long, 0.24), color)
                slide.text((left + name + long + 0.1, y, 0.5, 0.3), str(value),
                           Style(11, True, anchor="ctr"))  # fmt: skip
            else:
                slide.text((left + name, y, 0.5, 0.3), "0", Style(11, color=_MUTED, anchor="ctr"))

    def _bullets(self, title: str, texts: Sequence[str]) -> None:
        size, wide = 15, _WIDE - 0.4
        room = _BOTTOM - _TOP
        line = size * 1.25 / 72
        most = int(room / line) - 1
        pages: list[list[str]] = [[]]
        used = 0.0
        for text in (part for t in texts for part in _split(t, wide, size, most)):
            # Each line of a text is a paragraph with some space after it.
            height = line_count(text, wide, size) * line + 0.1 * (1 + text.count("\n"))
            if pages[-1] and used + height > room:
                pages.append([])
                used = 0.0
            pages[-1].append(text)
            used += height
        for number, page in enumerate(pages):
            slide = self._slide(title if not number else f"{title} ({self.words('continued')})")
            top = _TOP
            for text in page:
                first, _, more = text.partition("\n")
                height = line_count(first, wide, size) * line + 0.1
                slide.text((_MARGIN, top, _WIDE, height), first, Style(size, bullet=True))
                top += height
                if more:
                    height = line_count(more, wide, size - 2) * line + 0.1 * (1 + more.count("\n"))
                    slide.text((_MARGIN + 0.25, top - 0.04, wide, height), more.split("\n"),
                               Style(size - 2, color=_MUTED))  # fmt: skip
                    top += height

    def _table(
        self,
        title: str,
        heads: Sequence[str],
        shares: Sequence[float],
        rows: Sequence[Sequence[str]],
        colored: Sequence[int],
    ) -> None:
        widths = [_WIDE * s / sum(shares) for s in shares]
        size, line = _CELL.size, _CELL.size * 1.22 / 72
        most = int((_BOTTOM - _TOP - 0.5) / line) - 1
        pieces: list[list[str]] = []
        for row in rows:
            cells = [_split(t, w - 0.18, size, most) for t, w in zip(row, widths, strict=True)]
            pieces += [
                [c[n] if n < len(c) else "" for c in cells] for n in range(max(map(len, cells)))
            ]
        head = [(t, _HEAD, "1F2937") for t in heads]
        head_height = 0.14 + max(
            line_count(t, w - 0.18, _HEAD.size) * _HEAD.size * 1.22 / 72
            for t, w in zip(heads, widths, strict=True)
        )
        pages: list[tuple[list, list[float]]] = []
        room = 0.0
        for row in pieces:
            height = 0.12 + line * max(
                line_count(t, w - 0.18, size) for t, w in zip(row, widths, strict=True)
            )
            if height > room:
                pages.append(([head], [head_height]))
                room = _BOTTOM - _TOP - head_height
            cells = []
            for index, text in enumerate(row):
                fill, ink = self._color(text) if index in colored else ("", "")
                cells.append((text, Style(size, bool(fill) or index == 0, ink or "1F2937"), fill))
            pages[-1][0].append(cells)
            pages[-1][1].append(height)
            room -= height
        for number, (cells, heights) in enumerate(pages):
            slide = self._slide(title if not number else f"{title} ({self.words('continued')})")
            slide.table(_MARGIN, _TOP, widths, cells, heights)

    def _color(self, text: str) -> tuple[str, str]:
        """Fill and text of an assessment, a route status or a response."""
        for colors in (COMBINED_COLORS, ASSESSMENT_COLORS, ROUTE_COLORS, RESULT_COLORS):
            for value, color in colors.items():
                if text == self.words.label(value):
                    return color
        code = text.partition(" ")[0]
        return (
            CLASS_COLORS.get(text[:1], ("", "")) if len(code) == 3 and code.isdigit() else ("", "")
        )

    def _actions(self) -> None:
        w, report = self.words, self.report
        rows = report.actions()
        if not rows:
            self._bullets(w("action_required"), [w("no_action")])
            return
        self._table(
            w("action_required"),
            [w(k) for k in ("c_app", "c_domain", "c_final", "c_finding", "c_remediation",
                            "c_remarks")],
            (2.0, 2.3, 1.8, 3.6, 1.4, 2.2),
            [
                (r.target.name, r.target.domain, w.label(r.final), report.finding(r),
                 w.label(r.remediation), r.remarks)
                for r in rows
            ],
            (2,),
        )  # fmt: skip

    def _results(self) -> None:
        w, report = self.words, self.report
        self._table(
            w("all_results"),
            [w(k) for k in ("c_app", "c_domain", "c_expected", "c_detected", "c_combined",
                            "c_normal", "c_direct", "c_final")],
            (1.8, 2.1, 1.1, 1.2, 1.9, 1.4, 2.6, 1.6),
            [
                (r.target.name, r.target.domain, report.expected_text(r), report.detected_text(r),
                 w.label(r.combined), report.response_text(r.evidence.normal),
                 report.direct_text(r), w.label(r.final))
                for r in report.rows
            ] or [(w("nothing"), *[""] * 7)],
            (4, 5, 6, 7),
        )  # fmt: skip

    def _retests(self) -> None:
        w = self.words
        sheet = self.report.retest_comparison()
        self._table(
            w("retests"),
            [w(k) for k in ("c_app", "c_original", "c_retested", "c_retest_response",
                            "c_retest_final", "c_reviewed")],
            (2.2, 2.0, 1.4, 3.6, 2.0, 1.0),
            [
                (r[0], r[3], f"{r[4]:%Y-%m-%d %H:%M}" if r[4] else "", r[5], r[6], r[8])
                for r in sheet.rows
            ],
            (1, 4),
        )  # fmt: skip


def _logo(slide: Slide, png: bytes, box: tuple[float, float, float, float], side: str) -> None:
    """As large as it fits, without changing its proportions."""
    left, top, width, height = box
    pixels = png_size(png)
    scale = min(width / pixels[0], height / pixels[1])
    shown = (pixels[0] * scale, pixels[1] * scale)
    if side == "right":
        left += width - shown[0]
    slide.image((left, top + (height - shown[1]) / 2, *shown), png, "Logo")
