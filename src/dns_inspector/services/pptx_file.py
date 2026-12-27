"""Write a PowerPoint file: text, lines, tables, bars and PNG images on blank slides.

Only the parts of the format that the reports need, so that no further package is required.
Places and sizes are in inches.
"""

from __future__ import annotations

import re
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape

WIDTH, HEIGHT = 13.333, 7.5
_EMU = 914_400
_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_NS = (
    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
    'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
)
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_TYPE = "application/vnd.openxmlformats-officedocument.presentationml"
_ILLEGAL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
_GROUP = (
    '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
    '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/>'
    '<a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
)


def _text(value: str) -> str:
    return escape(_ILLEGAL.sub("", value), {'"': "&quot;"})


def _emu(inches: float) -> int:
    return round(inches * _EMU)


@dataclass(frozen=True, slots=True)
class Style:
    size: float = 12
    bold: bool = False
    color: str = "1F2937"
    align: str = "l"
    anchor: str = "t"
    bullet: bool = False


@dataclass(slots=True)
class Slide:
    title: str = ""  # shown in outlines and read by screen readers
    _shapes: list[str] = field(default_factory=list)
    images: list[bytes] = field(default_factory=list)

    def _next(self) -> int:
        return len(self._shapes) + 2

    def text(
        self,
        box: tuple[float, float, float, float],
        lines: str | Sequence[str],
        style: Style = Style(),
        *,
        is_title: bool = False,
    ) -> None:
        if is_title:
            self.title = lines if isinstance(lines, str) else " ".join(lines)
        paragraphs = [lines] if isinstance(lines, str) else list(lines)
        holder = '<p:nvPr><p:ph type="title"/></p:nvPr>' if is_title else "<p:nvPr/>"
        number = self._next()
        self._shapes.append(
            f'<p:sp><p:nvSpPr><p:cNvPr id="{number}" name="Text {number}"/>'
            f'<p:cNvSpPr txBox="1"/>{holder}</p:nvSpPr><p:spPr>{_place(box)}'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr><p:txBody>'
            f'<a:bodyPr wrap="square" lIns="0" tIns="0" rIns="0" bIns="0" anchor="{style.anchor}">'
            f"<a:noAutofit/></a:bodyPr><a:lstStyle/>{_paragraphs(paragraphs, style)}"
            "</p:txBody></p:sp>"
        )

    def block(self, box: tuple[float, float, float, float], color: str) -> None:
        number = self._next()
        self._shapes.append(
            f'<p:sp><p:nvSpPr><p:cNvPr id="{number}" name="Shape {number}"/><p:cNvSpPr/><p:nvPr/>'
            f'</p:nvSpPr><p:spPr>{_place(box)}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
            f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill><a:ln><a:noFill/></a:ln>'
            '</p:spPr><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="en-US"/></a:p>'
            "</p:txBody></p:sp>"
        )

    def image(self, box: tuple[float, float, float, float], png: bytes, name: str) -> None:
        self.images.append(png)
        number = self._next()
        self._shapes.append(
            f'<p:pic><p:nvPicPr><p:cNvPr id="{number}" name="Image {number}" '
            f'descr="{_text(name)}"/><p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr>'
            f'<p:nvPr/></p:nvPicPr><p:blipFill><a:blip r:embed="rId{len(self.images) + 1}"/>'
            f"<a:stretch><a:fillRect/></a:stretch></p:blipFill><p:spPr>{_place(box)}"
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>'
        )

    def table(
        self,
        left: float,
        top: float,
        widths: Sequence[float],
        rows: Sequence[Sequence[tuple[str, Style, str]]],
        heights: Sequence[float],
    ) -> None:
        """Cells are text, style and fill. The first row is the heading."""
        number = self._next()
        grid = "".join(f'<a:gridCol w="{_emu(w)}"/>' for w in widths)
        body = "".join(
            f'<a:tr h="{_emu(height)}">{"".join(_cell(*c) for c in row)}</a:tr>'
            for row, height in zip(rows, heights, strict=True)
        )
        box = (left, top, sum(widths), sum(heights))
        self._shapes.append(
            f'<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="{number}" name="Table {number}"/>'
            '<p:cNvGraphicFramePr><a:graphicFrameLocks noGrp="1"/></p:cNvGraphicFramePr><p:nvPr/>'
            f"</p:nvGraphicFramePr>{_place(box, 'p')}<a:graphic><a:graphicData "
            'uri="http://schemas.openxmlformats.org/drawingml/2006/table"><a:tbl>'
            f'<a:tblPr firstRow="1"/><a:tblGrid>{grid}</a:tblGrid>{body}</a:tbl>'
            "</a:graphicData></a:graphic></p:graphicFrame>"
        )

    def xml(self) -> str:
        return (
            f"{_HEAD}<p:sld {_NS}><p:cSld><p:spTree>{_GROUP}{''.join(self._shapes)}</p:spTree>"
            "</p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>"
        )


def _place(box: tuple[float, float, float, float], prefix: str = "a") -> str:
    x, y, width, height = (_emu(v) for v in box)
    return (
        f'<{prefix}:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{width}" cy="{height}"/>'
        f"</{prefix}:xfrm>"
    )


def _paragraphs(lines: Sequence[str], style: Style) -> str:
    size, bold = round(style.size * 100), int(style.bold)
    look = (
        f'lang="en-US" sz="{size}" b="{bold}" dirty="0"><a:solidFill><a:srgbClr '
        f'val="{style.color}"/></a:solidFill>'
    )
    bullet = f'algn="{style.align}"><a:buNone/>'
    if style.bullet:
        bullet = (
            f'marL="228600" indent="-228600" algn="{style.align}"><a:spcAft><a:spcPts val="700"/>'
            '</a:spcAft><a:buFont typeface="Arial"/><a:buChar char="&#8226;"/>'
        )
    found = []
    for line in lines:
        for part in line.split("\n"):
            run = f"<a:r><a:rPr {look}</a:rPr><a:t>{_text(part)}</a:t></a:r>" if part else ""
            found.append(
                f"<a:p><a:pPr {bullet}</a:pPr>{run}<a:endParaRPr {look}</a:endParaRPr></a:p>"
            )
    return "".join(found)


def _cell(text: str, style: Style, fill: str) -> str:
    none = "".join(f'<a:ln{side} w="0"><a:noFill/></a:ln{side}>' for side in "LRT")
    line = '<a:lnB w="6350"><a:solidFill><a:srgbClr val="D9DEE5"/></a:solidFill></a:lnB>'
    colour = f'<a:solidFill><a:srgbClr val="{fill}"/></a:solidFill>' if fill else "<a:noFill/>"
    return (
        f"<a:tc><a:txBody><a:bodyPr/><a:lstStyle/>{_paragraphs([text], style)}</a:txBody>"
        f'<a:tcPr marL="73152" marR="73152" marT="45720" marB="45720" anchor="{style.anchor}">'
        f"{none}{line}{colour}</a:tcPr></a:tc>"
    )


# -- the package -----------------------------------------------------------------------------------


def _relations(items: Sequence[tuple[str, str]]) -> str:
    inner = "".join(
        f'<Relationship Id="rId{n}" Type="{_REL}/{kind}" Target="{target}"/>'
        for n, (kind, target) in enumerate(items, start=1)
    )
    space = "http://schemas.openxmlformats.org/package/2006/relationships"
    return f'{_HEAD}<Relationships xmlns="{space}">{inner}</Relationships>'


def _theme(font: str) -> str:
    colors = {
        "dk1": "1F2937", "lt1": "FFFFFF", "dk2": "334155", "lt2": "F1F4F8", "accent1": "3B6FB6",
        "accent2": "C0392B", "accent3": "D9822B", "accent4": "C9A227", "accent5": "7C5CBF",
        "accent6": "94A3B8", "hlink": "1D5FD0", "folHlink": "5B21B6",
    }  # fmt: skip
    scheme = "".join(f'<a:{k}><a:srgbClr val="{v}"/></a:{k}>' for k, v in colors.items())
    face = f'<a:latin typeface="{font}"/><a:ea typeface=""/><a:cs typeface="{font}"/>'
    fill = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    edge = f'<a:ln w="9525">{fill}</a:ln>'
    effect = "<a:effectStyle><a:effectLst/></a:effectStyle>"
    return (
        f'{_HEAD}<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        f'name="Report"><a:themeElements><a:clrScheme name="Report">{scheme}</a:clrScheme>'
        f'<a:fontScheme name="Report"><a:majorFont>{face}</a:majorFont><a:minorFont>{face}'
        f'</a:minorFont></a:fontScheme><a:fmtScheme name="Report"><a:fillStyleLst>{fill * 3}'
        f"</a:fillStyleLst><a:lnStyleLst>{edge * 3}</a:lnStyleLst><a:effectStyleLst>{effect * 3}"
        f"</a:effectStyleLst><a:bgFillStyleLst>{fill * 3}</a:bgFillStyleLst></a:fmtScheme>"
        "</a:themeElements></a:theme>"
    )


def _master() -> str:
    names = ("accent1", "accent2", "accent3", "accent4", "accent5", "accent6", "hlink", "folHlink")
    same = " ".join(f'{n}="{n}"' for n in names)
    level, title = (
        f'<a:lvl1pPr><a:defRPr sz="1200"><a:latin typeface="+{kind}-lt"/><a:cs '
        f'typeface="+{kind}-cs"/></a:defRPr></a:lvl1pPr>'
        for kind in ("mn", "mj")
    )
    return (
        f'{_HEAD}<p:sldMaster {_NS}><p:cSld><p:bg><p:bgPr><a:solidFill><a:schemeClr val="bg1"/>'
        f"</a:solidFill><a:effectLst/></p:bgPr></p:bg><p:spTree>{_GROUP}{_title_holder()}"
        f'</p:spTree></p:cSld><p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" {same}/>'
        '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>'
        f"<p:txStyles><p:titleStyle>{title}</p:titleStyle><p:bodyStyle>{level}</p:bodyStyle>"
        f"<p:otherStyle>{level}</p:otherStyle></p:txStyles></p:sldMaster>"
    )


def _title_holder() -> str:
    box = _place((0.6, 0.45, WIDTH - 1.2, 0.5))
    return (
        '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Title"/><p:cNvSpPr><a:spLocks noGrp="1"/>'
        f'</p:cNvSpPr><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr><p:spPr>{box}'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr><p:txBody><a:bodyPr/>'
        '<a:lstStyle/><a:p><a:endParaRPr lang="en-US"/></a:p></p:txBody></p:sp>'
    )


def _layout() -> str:
    return (
        f'{_HEAD}<p:sldLayout {_NS} type="titleOnly" preserve="1"><p:cSld name="Title Only">'
        f"<p:spTree>{_GROUP}{_title_holder()}</p:spTree></p:cSld><p:clrMapOvr>"
        "<a:masterClrMapping/></p:clrMapOvr></p:sldLayout>"
    )


def write_pptx(path: Path, slides: Sequence[Slide], *, title: str, author: str, font: str) -> None:
    order = "".join(f'<p:sldId id="{256 + n}" r:id="rId{n + 3}"/>' for n in range(len(slides)))
    presentation = (
        f'{_HEAD}<p:presentation {_NS} saveSubsetFonts="1"><p:sldMasterIdLst><p:sldMasterId '
        f'id="2147483648" r:id="rId1"/></p:sldMasterIdLst><p:sldIdLst>{order}</p:sldIdLst>'
        f'<p:sldSz cx="{_emu(WIDTH)}" cy="{_emu(HEIGHT)}"/><p:notesSz cx="6858000" cy="9144000"/>'
        "</p:presentation>"
    )
    kinds = [
        ("/ppt/presentation.xml", f"{_TYPE}.presentation.main+xml"),
        ("/ppt/slideMasters/slideMaster1.xml", f"{_TYPE}.slideMaster+xml"),
        ("/ppt/slideLayouts/slideLayout1.xml", f"{_TYPE}.slideLayout+xml"),
        ("/ppt/theme/theme1.xml", "application/vnd.openxmlformats-officedocument.theme+xml"),
        ("/docProps/core.xml", "application/vnd.openxmlformats-package.core-properties+xml"),
        *((f"/ppt/slides/slide{n}.xml", f"{_TYPE}.slide+xml") for n in range(1, len(slides) + 1)),
    ]
    types = "".join(f'<Override PartName="{p}" ContentType="{k}"/>' for p, k in kinds)
    core = (
        f"{_HEAD}<cp:coreProperties "
        'xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        f'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>{_text(title)}</dc:title>'
        f"<dc:creator>{_text(author)}</dc:creator></cp:coreProperties>"
    )
    package = "http://schemas.openxmlformats.org/package/2006"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as out:
        out.writestr(
            "[Content_Types].xml",
            f'{_HEAD}<Types xmlns="{package}/content-types"><Default Extension="rels" '
            'ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default '
            'Extension="xml" ContentType="application/xml"/><Default Extension="png" '
            f'ContentType="image/png"/>{types}</Types>',
        )
        main = _relations([("officeDocument", "ppt/presentation.xml")])
        out.writestr(
            "_rels/.rels",
            main.replace(
                "</Relationships>",
                f'<Relationship Id="rId2" Type="{package}/relationships/metadata/core-properties" '
                'Target="docProps/core.xml"/></Relationships>',
            ),
        )
        out.writestr("docProps/core.xml", core)
        out.writestr("ppt/presentation.xml", presentation)
        out.writestr(
            "ppt/_rels/presentation.xml.rels",
            _relations(
                [("slideMaster", "slideMasters/slideMaster1.xml"), ("theme", "theme/theme1.xml")]
                + [("slide", f"slides/slide{n}.xml") for n in range(1, len(slides) + 1)]
            ),
        )
        out.writestr("ppt/theme/theme1.xml", _theme(font))
        out.writestr("ppt/slideMasters/slideMaster1.xml", _master())
        out.writestr(
            "ppt/slideMasters/_rels/slideMaster1.xml.rels",
            _relations(
                [("slideLayout", "../slideLayouts/slideLayout1.xml"),
                 ("theme", "../theme/theme1.xml")]
            ),
        )  # fmt: skip
        out.writestr("ppt/slideLayouts/slideLayout1.xml", _layout())
        out.writestr(
            "ppt/slideLayouts/_rels/slideLayout1.xml.rels",
            _relations([("slideMaster", "../slideMasters/slideMaster1.xml")]),
        )
        stored: dict[bytes, str] = {}  # the same logo is on every slide
        for number, slide in enumerate(slides, start=1):
            links = [("slideLayout", "../slideLayouts/slideLayout1.xml")]
            for image in slide.images:
                if image not in stored:
                    stored[image] = f"image{len(stored) + 1}.png"
                    out.writestr(f"ppt/media/{stored[image]}", image)
                links.append(("image", f"../media/{stored[image]}"))
            out.writestr(f"ppt/slides/slide{number}.xml", slide.xml())
            out.writestr(f"ppt/slides/_rels/slide{number}.xml.rels", _relations(links))
