"""Images that the user adds to reference profiles. They stay in the storage folder.

An image is checked, drawn again as a small PNG and saved under a new random name. The
original file is only read. A saved image never changes and is never deleted: finished
analyses and database backups may still refer to it.
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Callable
from importlib import resources
from pathlib import Path
from xml.etree.ElementTree import Element, ParseError, tostring

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, QSize, Qt
from PySide6.QtGui import QImage, QImageReader, QPainter
from PySide6.QtSvg import QSvgRenderer

from dns_inspector.analysis.providers import provider_preset
from dns_inspector.core.errors import ImportFileError, StorageError

log = logging.getLogger(__name__)

EXTENSIONS = (".png", ".jpg", ".jpeg", ".svg")
MAX_BYTES = 2 * 1024 * 1024
MAX_SIDE = 4096
MIN_SIDE = 16
STORED_SIDE = 512
MAX_SVG_ELEMENTS = 5000

_ID = re.compile(r"[0-9a-f]{32}")
_FORMATS = {b"\x89PNG\r\n\x1a\n": b"png", b"\xff\xd8\xff": b"jpeg"}
_ACTIVE = {"script", "foreignobject", "iframe", "image", "feimage", "object", "embed", "handler",
           "audio", "video"}  # fmt: skip
_OUTSIDE = re.compile(r"@import|url\(\s*['\"]?\s*(?!['\"]?\s*#)", re.IGNORECASE)


class LogoService:
    def __init__(self, folder: Callable[[], Path]) -> None:
        self._folder = folder

    def read_file(self, path: Path) -> bytes:
        """Check an image and return it as PNG. Nothing is stored yet."""
        if path.suffix.lower() not in EXTENSIONS:
            raise ImportFileError("Choose a PNG, JPG or SVG image.")
        try:
            with path.open("rb") as file:
                data = file.read(MAX_BYTES + 1)
        except OSError as exc:
            raise ImportFileError(f"The image cannot be read: {exc.strerror or exc}") from exc
        if len(data) > MAX_BYTES:
            raise ImportFileError(f"The image is larger than {MAX_BYTES // 1024 // 1024} MB.")
        # The content decides, not the name of the file.
        kind = next((name for start, name in _FORMATS.items() if data.startswith(start)), b"")
        if not kind and path.suffix.lower() != ".svg":
            raise ImportFileError("This file is not a PNG, JPG or SVG image.")
        return _png(_read_pixels(data, kind) if kind else _draw_svg(data))

    def save(self, png: bytes) -> str:
        """Store an image from `read_file` and return its ID."""
        logo_id = uuid.uuid4().hex
        target = self._folder() / f"{logo_id}.png"
        part = target.with_suffix(".part")
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            part.write_bytes(png)
            part.replace(target)
        except OSError as exc:
            part.unlink(missing_ok=True)
            raise StorageError(f"The logo could not be saved: {exc.strerror or exc}") from exc
        return logo_id

    def provider(self, provider_id: str, logo_id: str) -> bytes:
        """The image that the user added for a provider, or else the built-in one, as PNG."""
        if logo_id and (data := self.load(logo_id)):
            return data
        preset = provider_preset(provider_id)
        return _packaged(preset.logo) if preset else b""

    def load(self, logo_id: str) -> bytes | None:
        """None when the ID is not one of ours or the file is missing or damaged."""
        if not _ID.fullmatch(logo_id):
            return None
        try:
            with (self._folder() / f"{logo_id}.png").open("rb") as file:
                data = file.read(MAX_BYTES + 1)
            _read_pixels(data, b"png")
        except (OSError, ImportFileError):
            log.warning("A logo of a reference profile is missing or damaged")
            return None
        return data


def _packaged(file: str) -> bytes:
    """A built-in logo as PNG, for reports. Files of the application need no check."""
    try:
        data = resources.files("dns_inspector").joinpath("assets", "providers", file).read_bytes()
    except OSError:
        return b""
    return data if file.endswith(".png") else _png(_draw_svg(data))


def _read_pixels(data: bytes, kind: bytes) -> QImage:
    buffer = QBuffer()
    buffer.setData(QByteArray(data))
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer, QByteArray(kind))
    reader.setAutoTransform(True)
    size = reader.size()  # from the header, before the picture is unpacked
    if size.isValid():
        _check_size(size)
    image = reader.read()
    if image.isNull() or not size.isValid():
        raise ImportFileError("The image is damaged or not supported.")
    return image


def _check_size(size: QSize) -> None:
    if max(size.width(), size.height()) > MAX_SIDE:
        raise ImportFileError(f"The image is larger than {MAX_SIDE} by {MAX_SIDE} pixels.")
    if min(size.width(), size.height()) < MIN_SIDE:
        raise ImportFileError(f"The image is smaller than {MIN_SIDE} by {MIN_SIDE} pixels.")


def _draw_svg(data: bytes) -> QImage:
    try:
        root = fromstring(data)
    except (ParseError, DefusedXmlException, ValueError, LookupError) as exc:
        raise ImportFileError("The SVG file is damaged or uses unsupported features.") from exc
    _check_svg(root)
    # Qt gets the checked elements, not the file: no document type, no style sheet links.
    renderer = QSvgRenderer(QByteArray(tostring(root)))
    size = renderer.viewBoxF().size()
    if not renderer.isValid() or size.isEmpty():
        raise ImportFileError("The SVG file has no picture or no size.")
    scale = STORED_SIDE / max(size.width(), size.height())
    width, height = size.width() * scale, size.height() * scale
    if min(width, height) < 1:
        raise ImportFileError("The SVG picture is too narrow.")
    image = QImage(round(width), round(height), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    renderer.render(painter, QRectF(0, 0, width, height))
    painter.end()
    return image


def _name(tag: object) -> str:
    return str(tag).rpartition("}")[2].lower()


def _check_svg(root: Element) -> None:
    elements = list(root.iter())
    if _name(root.tag) != "svg":
        raise ImportFileError("This file is not an SVG image.")
    if len(elements) > MAX_SVG_ELEMENTS:
        raise ImportFileError("The SVG file is too complex. Save the logo as PNG.")
    targets: set[str] = set()
    for element in elements:
        if _name(element.tag) in _ACTIVE:
            raise ImportFileError(
                "The SVG file contains scripts or embedded content. Save the logo as PNG."
            )
        for key, value in element.attrib.items():
            name = _name(key)
            link = name == "href"
            if link and value.strip().startswith("#"):
                targets.add(value.strip()[1:])
            elif link or name.startswith("on") or _OUTSIDE.search(value):
                raise ImportFileError(
                    "The SVG file refers to other files or contains scripts. Save the logo as PNG."
                )
        if _name(element.tag) == "style" and _OUTSIDE.search("".join(element.itertext())):
            raise ImportFileError("The SVG file refers to other files. Save the logo as PNG.")
    # Copies of copies can grow without limit from a very small file.
    for element in elements:
        if element.get("id") in targets and any(_name(e.tag) == "use" for e in element.iter()):
            raise ImportFileError("The SVG file is too complex. Save the logo as PNG.")


def _png(image: QImage) -> bytes:
    """Drawing the picture again leaves out metadata such as the place of a photo."""
    if max(image.width(), image.height()) > STORED_SIDE:
        image = image.scaled(
            STORED_SIDE,
            STORED_SIDE,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    clean = QImage(image.size(), QImage.Format.Format_ARGB32_Premultiplied)
    clean.fill(Qt.GlobalColor.transparent)
    painter = QPainter(clean)
    painter.drawImage(0, 0, image.convertToFormat(clean.format()))
    painter.end()
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not clean.save(buffer, "PNG"):
        raise ImportFileError("The image could not be converted.")
    return bytes(buffer.data().data())
