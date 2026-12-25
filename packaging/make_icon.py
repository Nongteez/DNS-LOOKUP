"""Create the PNG, ICO and ICNS files and the installer pictures from the SVG drawings.

Run this again only when a drawing changes. It works on every platform.
Usage: python packaging/make_icon.py
"""

import struct
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ICONS = Path(__file__).resolve().parent / "icon"
ASSETS = ICONS.parents[1] / "src" / "dns_inspector" / "assets"
ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
# ICNS entry types that hold PNG data, with their size in pixels
ICNS_TYPES = {
    b"ic11": 32, b"ic12": 64, b"ic07": 128, b"ic13": 256,
    b"ic08": 256, b"ic14": 512, b"ic09": 512, b"ic10": 1024,
}  # fmt: skip
MAC_SCALE = 824 / 1024  # macOS icons keep a transparent margin


def draw(size: int, scale: float = 1.0) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    inset = size * (1 - scale) / 2
    source = "app-small.svg" if size <= 32 else "app.svg"
    QSvgRenderer(str(ICONS / source)).render(
        painter, QRectF(inset, inset, size * scale, size * scale)
    )
    painter.end()
    return image


def png(image: QImage) -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, "PNG"):
        raise RuntimeError("The PNG data could not be created")
    return bytes(buffer.data().data())


def bitmap(image: QImage) -> bytes:
    """The uncompressed ICO form, which every Windows tool can read."""
    size = image.width()
    header = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    flipped = image.flipped(Qt.Orientation.Vertical)  # keep it alive while its bits are read
    pixels = bytes(flipped.constBits())
    mask = bytes((size + 31) // 32 * 4 * size)  # transparency comes from the alpha channel
    return header + pixels + mask


def ico() -> bytes:
    images = [png(draw(s)) if s == 256 else bitmap(draw(s)) for s in ICO_SIZES]
    offset = 6 + 16 * len(images)
    directory = struct.pack("<HHH", 0, 1, len(images))
    for size, data in zip(ICO_SIZES, images, strict=True):
        side = size % 256  # 0 means 256
        directory += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    return directory + b"".join(images)


def icns() -> bytes:
    entries = b""
    for kind, size in ICNS_TYPES.items():
        data = png(draw(size, MAC_SCALE))
        entries += kind + struct.pack(">I", len(data) + 8) + data
    return b"icns" + struct.pack(">I", len(entries) + 8) + entries


def wizard() -> QImage:
    """The left side of the first and the last page of the Windows installer."""
    image = QImage(492, 942, QImage.Format.Format_ARGB32)  # three times the size at 100%
    image.fill(QColor("#eef1f6"))
    painter = QPainter(image)
    painter.drawImage((492 - 288) // 2, 240, draw(288))
    painter.end()
    return image


if __name__ == "__main__":
    app = QGuiApplication([])
    (ICONS / "app.png").write_bytes(png(draw(1024)))
    (ICONS / "app.icns").write_bytes(icns())
    (ASSETS / "app.ico").write_bytes(ico())
    (ICONS / "wizard.png").write_bytes(png(wizard()))
    (ICONS / "wizard-small.png").write_bytes(png(draw(174)))
