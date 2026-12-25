"""Draw the background of the macOS disk image. Run it again only when the drawing changes.

Usage: python packaging/macos/make_background.py
"""

import sys
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPen

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src"))
from dns_inspector import APP_NAME, TAGLINE  # noqa: E402
from dns_inspector.ui.themes.tokens import LIGHT  # noqa: E402

WIDTH, HEIGHT = 640, 400


def draw(scale: int) -> QImage:
    image = QImage(WIDTH * scale, HEIGHT * scale, QImage.Format.Format_RGB32)
    image.fill(QColor(LIGHT.background))
    painter = QPainter(image)
    painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
    painter.scale(scale, scale)

    def text(y: float, size: int, weight: QFont.Weight, color: str, words: str) -> None:
        font = QFont("Segoe UI")
        font.setPixelSize(size)
        font.setWeight(weight)
        painter.setFont(font)
        painter.setPen(QColor(color))
        painter.drawText(QRectF(0, y, WIDTH, size * 2), Qt.AlignmentFlag.AlignCenter, words)

    text(24, 22, QFont.Weight.DemiBold, LIGHT.text, APP_NAME)
    text(60, 13, QFont.Weight.Normal, LIGHT.text_secondary, TAGLINE)
    text(330, 14, QFont.Weight.Normal, LIGHT.text_secondary,
         f"Drag {APP_NAME} to the Applications folder")  # fmt: skip
    pen = QPen(QColor(LIGHT.primary), 4)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.drawLine(QPointF(282, 200), QPointF(356, 200))
    painter.drawPolyline([QPointF(340, 184), QPointF(356, 200), QPointF(340, 216)])
    painter.end()
    return image


if __name__ == "__main__":
    app = QGuiApplication([])
    for scale, name in ((1, "dmg-background.png"), (2, "dmg-background@2x.png")):
        if not draw(scale).save(str(HERE / name)):
            sys.exit(f"{name} could not be written")
