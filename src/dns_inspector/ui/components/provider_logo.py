"""Logos of providers in a white circle, in one look for every place that shows them."""

from __future__ import annotations

import math
from collections.abc import Sequence
from importlib import resources

from PySide6.QtCore import (
    QByteArray,
    QModelIndex,
    QPersistentModelIndex,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
)
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QLabel, QStyleOptionViewItem

from dns_inspector.analysis.providers import NOT_USED, ProviderMatch, provider_preset
from dns_inspector.models.direct_access import RouteProvider
from dns_inspector.services.logo_service import LogoService
from dns_inspector.ui.components.table import DataTable, RowHover
from dns_inspector.ui.table_models.list_model import LOGO_ROLE
from dns_inspector.ui.themes.theme import theme
from dns_inspector.ui.themes.tokens import LIGHT, Size, Space

_SCALE = 3  # sharp up to 300 % display scaling
_GAP = 4
_NAME_ROOM = 40  # a shorter name says nothing
NO_PROVIDER = "—"
# Files of the public DNS servers; the first one that exists is used.
_RESOLVERS = ("google", "quad9", "opendns")


def _files(owner: str) -> list[str]:
    """Packaged images of a provider or resolver. Cloudflare is both."""
    if preset := provider_preset(owner):
        return [f"providers/{preset.logo}"]
    return [f"resolvers/{owner}{kind}" for kind in (".svg", ".png")] if owner in _RESOLVERS else []


def _packaged(file: str) -> QImage | None:
    """`file` is a path below the assets, such as "providers/aws.png"."""
    source = resources.files("dns_inspector").joinpath("assets", *file.split("/"))
    try:
        data = source.read_bytes()
    except OSError:
        return None
    if not file.endswith(".svg"):
        image = QImage.fromData(data)
        return None if image.isNull() else image
    renderer = QSvgRenderer(QByteArray(data))
    size = renderer.defaultSize()
    if not renderer.isValid() or size.isEmpty():
        return None
    side = 512
    size.scale(side, side, Qt.AspectRatioMode.KeepAspectRatio)
    image = QImage(size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    renderer.render(painter)
    painter.end()
    return image


def _visible_circle(image: QImage) -> tuple[QPointF, float]:
    """Centre and radius of what can be seen, as parts of the image size.

    A square logo then keeps its corners inside the circle, and a round one is not made
    smaller than it has to be.
    """
    small = image.scaled(
        64, 64, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
    ).convertToFormat(QImage.Format.Format_ARGB32)
    points = [
        (x, y)
        for y in range(small.height())
        for x in range(small.width())
        if small.pixelColor(x, y).alpha() > 24
    ]
    if not points:
        return QPointF(image.width() / 2, image.height() / 2), max(image.width(), image.height())
    xs, ys = [x for x, _ in points], [y for _, y in points]
    cx, cy = (min(xs) + max(xs) + 1) / 2, (min(ys) + max(ys) + 1) / 2
    radius = max(math.hypot(abs(x + 0.5 - cx) + 0.5, abs(y + 0.5 - cy) + 0.5) for x, y in points)
    factor = image.width() / small.width()
    return QPointF(cx * factor, cy * factor), radius * factor


class LogoImages:
    """Draws and remembers logos: the user's image, else the built-in one, else an icon."""

    def __init__(self, service: LogoService) -> None:
        self._service = service
        self._images: dict[str, tuple[QImage, QPointF, float]] = {}
        self._pixmaps: dict[tuple[object, ...], QPixmap] = {}

    def pixmap(self, provider_id: str, logo: str, size: int, fallback: str = "cloud") -> QPixmap:
        """`provider_id` may also be the key of a resolver. `fallback` is an icon."""
        source = self._source(provider_id, logo)
        key = (source or fallback, bool(source), size, theme().is_dark)
        if key not in self._pixmaps:
            self._pixmaps[key] = self._paint(self._images.get(source), size, fallback)
        return self._pixmaps[key]

    def icon(self, provider_id: str, logo: str, size: int = Size.LOGO) -> QIcon:
        icon = QIcon()
        pixmap = self.pixmap(provider_id, logo, size)
        for mode in (QIcon.Mode.Normal, QIcon.Mode.Selected, QIcon.Mode.Disabled):
            icon.addPixmap(pixmap, mode)
        return icon

    @staticmethod
    def framed(name: str, size: int = Size.LOGO) -> QIcon:
        """A normal icon with empty space around it, for a list that otherwise shows logos."""
        pixmap = QPixmap(size * _SCALE, size * _SCALE)
        pixmap.fill(Qt.GlobalColor.transparent)
        offset = (size - Size.ICON) // 2 * _SCALE
        painter = QPainter(pixmap)
        area = QRect(offset, offset, Size.ICON * _SCALE, Size.ICON * _SCALE)
        color = theme().color("text_secondary").name()
        painter.drawPixmap(area, theme().draw(name, color, Size.ICON))
        painter.end()
        pixmap.setDevicePixelRatio(_SCALE)
        return QIcon(pixmap)

    def preview(self, png: bytes, size: int) -> QPixmap:
        """An image that is not stored yet."""
        image = QImage.fromData(png)
        return self._paint((image, *_visible_circle(image)), size)

    def _source(self, provider_id: str, logo: str) -> str:
        """The first image that can be used. Empty: none, so the icon is drawn."""
        if logo:
            if logo in self._images:
                return logo
            # A missing file is asked for again: a synchronised folder may still deliver it.
            if (data := self._service.load(logo)) and self._keep(logo, QImage.fromData(data)):
                return logo
        for file in _files(provider_id):
            if file in self._images or self._keep(file, _packaged(file)):
                return file
        return ""

    def _keep(self, key: str, image: QImage | None) -> bool:
        if image is None or image.isNull():
            return False
        self._images[key] = (image, *_visible_circle(image))
        return True

    @staticmethod
    def _paint(
        content: tuple[QImage, QPointF, float] | None, size: int, fallback: str = "cloud"
    ) -> QPixmap:
        side = size * _SCALE
        pixmap = QPixmap(side, side)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        # White in both themes: logos are made for it, and dark ones would vanish otherwise.
        painter.setBrush(QColor(LIGHT.surface))
        painter.setPen(QPen(theme().color("border_strong"), _SCALE))
        edge = _SCALE / 2
        painter.drawEllipse(QRectF(edge, edge, side - _SCALE, side - _SCALE))
        if content:
            image, center, radius = content
            room = side / 2 - max(2, round(size * 0.09)) * _SCALE
            scale = room / radius
            target = QRectF(
                side / 2 - center.x() * scale,
                side / 2 - center.y() * scale,
                image.width() * scale,
                image.height() * scale,
            )
            # In one step, a large image would lose its thin lines at this size.
            smooth = image.scaled(
                max(1, round(target.width())),
                max(1, round(target.height())),
                Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            painter.drawImage(target, smooth)
        else:
            icon = round(size * 0.55)
            offset = round((size - icon) / 2 * _SCALE)
            area = QRect(offset, offset, icon * _SCALE, icon * _SCALE)
            painter.drawPixmap(area, theme().draw(fallback, LIGHT.text_secondary, icon))
        painter.end()
        pixmap.setDevicePixelRatio(_SCALE)
        return pixmap


class ProviderLogo(QLabel):
    """One logo of a fixed size."""

    def __init__(self, images: LogoImages, size: int = Size.LOGO, fallback: str = "cloud") -> None:
        super().__init__()
        self._images, self._side, self._fallback = images, size, fallback
        self._provider, self._logo, self._png = "", "", b""
        self.setFixedSize(size, size)
        theme().changed.connect(self._update)

    def show_logo(self, provider_id: str, logo: str, name: str) -> None:
        self._provider, self._logo, self._png = provider_id, logo, b""
        self.setAccessibleName(f"Logo of {name}" if name else "Logo")
        self._update()

    def show_preview(self, png: bytes) -> None:
        self._png = png
        self._update()

    def _update(self) -> None:
        if self._png:
            self.setPixmap(self._images.preview(self._png, self._side))
        else:
            self.setPixmap(
                self._images.pixmap(self._provider, self._logo, self._side, self._fallback)
            )


def fitting_logos(count: int, width: int) -> int:
    """How many logos fit; when not all do, there is room for a number after them."""
    step = Size.LOGO_CELL + _GAP
    room = width - 2 * Space.SM + _GAP
    if count * step <= room:
        return count
    return max(1, (room - Space.XL) // step)


def paint_logos(
    painter: QPainter,
    option: QStyleOptionViewItem,
    found: Sequence[ProviderMatch | RouteProvider],
    images: LogoImages,
    *,
    names: bool,
    nothing: str = NO_PROVIDER,
) -> None:
    """The providers of one cell. `nothing` is shown when there is none."""
    area = option.rect.adjusted(Space.SM, 0, -Space.SM, 0)
    middle = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
    painter.save()
    painter.setPen(theme().color("text_muted"))
    if not found and nothing == NOT_USED:
        top = area.top() + (area.height() - Size.ICON) // 2
        left = area.left() + (Size.LOGO_CELL - Size.ICON) // 2
        icon = theme().icon("minus", "text_secondary")
        icon.paint(painter, QRect(left, top, Size.ICON, Size.ICON))
        painter.setPen(theme().color("text_secondary"))
        text = area.adjusted(Size.LOGO_CELL + _GAP, 0, 0, 0)
        painter.drawText(text, middle, NOT_USED)
    elif not found:
        painter.drawText(area, middle, nothing)
    shown = fitting_logos(len(found), option.rect.width())
    side = Size.LOGO_CELL
    for position, provider in enumerate(found[:shown]):
        pixmap = images.pixmap(provider.provider_id, provider.logo, side)
        left = area.left() + position * (side + _GAP)
        top = area.top() + (area.height() - side) // 2
        painter.drawPixmap(QRect(left, top, side, side), pixmap)
    if len(found) > shown:
        rest = area.adjusted(shown * (side + _GAP), 0, 0, 0)
        painter.setPen(theme().color("text_secondary"))
        painter.drawText(rest, middle, f"+{len(found) - shown}")
    elif found and names:
        rest = area.adjusted(shown * (side + _GAP), 0, 0, 0)
        text = ", ".join(p.name for p in found)
        if rest.width() >= _NAME_ROOM:
            shape = option.fontMetrics.elidedText(text, Qt.TextElideMode.ElideRight, rest.width())
            painter.setPen(theme().color("text"))
            painter.drawText(rest, middle, shape)
    painter.restore()


class LogoCells(RowHover):
    """Logos, and after them the names if wanted. Tooltip and copied text always have names."""

    def __init__(self, table: DataTable, images: LogoImages, *, names: bool = False) -> None:
        super().__init__(table)
        self._table, self._images, self._names = table, images, names

    @property
    def row(self) -> int:
        return self._table.hovered_row

    fitting = staticmethod(fitting_logos)

    def initStyleOption(
        self, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex
    ) -> None:
        super().initStyleOption(option, index)
        option.text = ""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        super().paint(painter, option, index)
        found: Sequence[ProviderMatch] = index.data(LOGO_ROLE) or ()
        nothing = NOT_USED if index.data() == NOT_USED else NO_PROVIDER
        paint_logos(painter, option, found, self._images, names=self._names, nothing=nothing)

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        return QSize(Size.LOGO_CELL + 2 * Space.SM, Size.ROW)


def provider_tooltip(found: Sequence[ProviderMatch | RouteProvider]) -> str:
    """What the icon-only cell does not say."""
    blocks = []
    for provider in found:
        lines = [provider.name, f"Reference profile: {', '.join(provider.references)}"]
        if provider.services:
            lines.append(f"Service: {', '.join(provider.services)}")
        lines += [f"{m.kind.label}: {m.value} matches {m.rule}" for m in provider.evidence[:4]]
        if len(provider.evidence) > 4:
            lines.append(f"and {len(provider.evidence) - 4} more matches")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) or "No matching provider reference"
