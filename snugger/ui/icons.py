"""Line icons drawn in code, so the app has no external icon dependency."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QApplication

from ..paths import ICON_PATH
from .theme import PALETTE

_CACHE: dict[tuple[str, str, int], QIcon] = {}


def pixmap(name: str, color: str | None = None, size: int = 20) -> QPixmap:
    color = color or PALETTE["ink_soft"]
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(size / 24.0, size / 24.0)
    pen = QPen(
        QColor(color),
        1.8,
        Qt.PenStyle.SolidLine,
        Qt.PenCapStyle.RoundCap,
        Qt.PenJoinStyle.RoundJoin,
    )
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    _draw(painter, name)
    painter.end()
    return pm


def icon(name: str, color: str | None = None, size: int = 20) -> QIcon:
    resolved = color or PALETTE["ink_soft"]
    key = (name, resolved, size)
    if key not in _CACHE:
        _CACHE[key] = QIcon(pixmap(name, resolved, size))
    return _CACHE[key]


def app_icon() -> QIcon:
    if ICON_PATH.exists():
        return QIcon(str(ICON_PATH))
    pm = QPixmap(256, 256)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor(PALETTE["accent"]))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(QRectF(8, 8, 240, 240), 58, 58)
    painter.setPen(QColor(PALETTE["card"]))
    font = QFont("Georgia", 150)
    font.setWeight(QFont.Weight.Bold)
    painter.setFont(font)
    painter.drawText(QRectF(8, 8, 240, 240), Qt.AlignmentFlag.AlignCenter, "s")
    painter.setBrush(QColor(PALETTE["gold"]))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawEllipse(QPointF(178, 72), 13, 13)
    painter.end()
    return QIcon(pm)


def _draw(p: QPainter, name: str) -> None:
    if name == "home":
        path = QPainterPath()
        path.moveTo(3.5, 11)
        path.lineTo(12, 3.8)
        path.lineTo(20.5, 11)
        p.drawPath(path)
        p.drawRoundedRect(QRectF(6, 10, 12, 10), 1.6, 1.6)
        p.drawLine(QPointF(12, 15), QPointF(12, 20))
    elif name == "chat":
        p.drawRoundedRect(QRectF(3.5, 4.5, 17, 12.5), 3, 3)
        path = QPainterPath()
        path.moveTo(9, 17)
        path.lineTo(9, 21)
        path.lineTo(13, 17)
        p.drawPath(path)
        p.drawLine(QPointF(7.5, 9.5), QPointF(16.5, 9.5))
        p.drawLine(QPointF(7.5, 12.5), QPointF(13.5, 12.5))
    elif name == "tasks":
        p.drawEllipse(QRectF(3.5, 3.5, 17, 17))
        path = QPainterPath()
        path.moveTo(8, 12)
        path.lineTo(10.8, 15)
        path.lineTo(16.4, 8.8)
        p.drawPath(path)
    elif name == "mail":
        p.drawRoundedRect(QRectF(3, 5.5, 18, 13), 2.2, 2.2)
        path = QPainterPath()
        path.moveTo(3.6, 7)
        path.lineTo(12, 13)
        path.lineTo(20.4, 7)
        p.drawPath(path)
    elif name == "calendar":
        p.drawRoundedRect(QRectF(3.5, 5, 17, 15), 2.4, 2.4)
        p.drawLine(QPointF(3.5, 9.5), QPointF(20.5, 9.5))
        p.drawLine(QPointF(8, 3.5), QPointF(8, 6.5))
        p.drawLine(QPointF(16, 3.5), QPointF(16, 6.5))
        for x in (7.5, 12, 16.5):
            p.drawPoint(QPointF(x, 13.5))
            p.drawPoint(QPointF(x, 17))
    elif name == "settings":
        p.drawEllipse(QRectF(8.5, 8.5, 7, 7))
        for index in range(8):
            angle = index * math.pi / 4
            x1 = 12 + math.cos(angle) * 6.3
            y1 = 12 + math.sin(angle) * 6.3
            x2 = 12 + math.cos(angle) * 9
            y2 = 12 + math.sin(angle) * 9
            p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
    elif name == "mic":
        p.drawRoundedRect(QRectF(9, 3, 6, 11.5), 3, 3)
        path = QPainterPath()
        path.moveTo(5.5, 11.5)
        path.arcTo(QRectF(5.5, 6.5, 13, 12), 180, 180)
        p.drawPath(path)
        p.drawLine(QPointF(12, 17.5), QPointF(12, 21))
        p.drawLine(QPointF(8.5, 21), QPointF(15.5, 21))
    elif name == "send-up":
        p.drawLine(QPointF(12, 19), QPointF(12, 5))
        p.drawLine(QPointF(12, 5), QPointF(6.5, 10.5))
        p.drawLine(QPointF(12, 5), QPointF(17.5, 10.5))
    elif name == "send":
        path = QPainterPath()
        path.moveTo(3.5, 12)
        path.lineTo(20.5, 4)
        path.lineTo(14, 20.5)
        path.lineTo(11, 13.2)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(11, 13.2), QPointF(20.5, 4))
    elif name == "stop":
        p.setBrush(p.pen().color())
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(6, 6, 12, 12), 2.4, 2.4)
    elif name == "plus":
        p.drawLine(QPointF(12, 4.5), QPointF(12, 19.5))
        p.drawLine(QPointF(4.5, 12), QPointF(19.5, 12))
    elif name == "search":
        p.drawEllipse(QRectF(4, 4, 12.5, 12.5))
        p.drawLine(QPointF(15, 15), QPointF(20.5, 20.5))
    elif name == "refresh":
        p.drawArc(QRectF(4, 4, 16, 16), 40 * 16, 280 * 16)
        path = QPainterPath()
        path.moveTo(18.6, 3.8)
        path.lineTo(19.6, 8.4)
        path.lineTo(15, 8.2)
        p.drawPath(path)
    elif name == "trash":
        p.drawLine(QPointF(4, 6.5), QPointF(20, 6.5))
        p.drawLine(QPointF(9, 3.8), QPointF(15, 3.8))
        p.drawRoundedRect(QRectF(6, 6.5, 12, 14), 1.8, 1.8)
        p.drawLine(QPointF(10, 10), QPointF(10, 17))
        p.drawLine(QPointF(14, 10), QPointF(14, 17))
    elif name == "check":
        path = QPainterPath()
        path.moveTo(4.5, 12.5)
        path.lineTo(9.5, 17.5)
        path.lineTo(19.5, 6.5)
        p.drawPath(path)
    elif name == "star":
        path = QPainterPath()
        path.moveTo(12, 3.8)
        path.lineTo(14.5, 9.1)
        path.lineTo(20.2, 9.8)
        path.lineTo(16, 13.9)
        path.lineTo(17.1, 19.6)
        path.lineTo(12, 16.8)
        path.lineTo(6.9, 19.6)
        path.lineTo(8, 13.9)
        path.lineTo(3.8, 9.8)
        path.lineTo(9.5, 9.1)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "archive":
        p.drawRoundedRect(QRectF(3.5, 4.5, 17, 4.5), 1.4, 1.4)
        p.drawRoundedRect(QRectF(5, 9, 14, 10.5), 1.8, 1.8)
        p.drawLine(QPointF(9.5, 12.5), QPointF(14.5, 12.5))
    elif name == "close":
        p.drawLine(QPointF(6, 6), QPointF(18, 18))
        p.drawLine(QPointF(18, 6), QPointF(6, 18))
    elif name == "chevron-left":
        path = QPainterPath()
        path.moveTo(14.5, 5.5)
        path.lineTo(8, 12)
        path.lineTo(14.5, 18.5)
        p.drawPath(path)
    elif name == "chevron-right":
        path = QPainterPath()
        path.moveTo(9.5, 5.5)
        path.lineTo(16, 12)
        path.lineTo(9.5, 18.5)
        p.drawPath(path)
    elif name == "sparkle":
        path = QPainterPath()
        path.moveTo(12, 3)
        path.cubicTo(12.7, 8.2, 15.8, 11.3, 21, 12)
        path.cubicTo(15.8, 12.7, 12.7, 15.8, 12, 21)
        path.cubicTo(11.3, 15.8, 8.2, 12.7, 3, 12)
        path.cubicTo(8.2, 11.3, 11.3, 8.2, 12, 3)
        p.drawPath(path)
    elif name == "lock":
        p.drawRoundedRect(QRectF(5.5, 10, 13, 10), 2.2, 2.2)
        path = QPainterPath()
        path.moveTo(8, 10)
        path.lineTo(8, 7.5)
        path.arcTo(QRectF(8, 3.5, 8, 8), 180, -180)
        path.lineTo(16, 10)
        p.drawPath(path)
        p.drawLine(QPointF(12, 14), QPointF(12, 16.5))
    elif name == "volume":
        path = QPainterPath()
        path.moveTo(4, 9.5)
        path.lineTo(8, 9.5)
        path.lineTo(12.5, 5.5)
        path.lineTo(12.5, 18.5)
        path.lineTo(8, 14.5)
        path.lineTo(4, 14.5)
        path.closeSubpath()
        p.drawPath(path)
        p.drawArc(QRectF(11, 8, 7, 8), -55 * 16, 110 * 16)
        p.drawArc(QRectF(11, 5.5, 11, 13), -50 * 16, 100 * 16)
    elif name == "sun":
        p.drawEllipse(QRectF(8, 8, 8, 8))
        for index in range(8):
            angle = index * math.pi / 4
            p.drawLine(
                QPointF(12 + math.cos(angle) * 6.8, 12 + math.sin(angle) * 6.8),
                QPointF(12 + math.cos(angle) * 9, 12 + math.sin(angle) * 9),
            )
    elif name == "moon":
        path = QPainterPath()
        path.moveTo(15.2, 3.8)
        path.cubicTo(10.1, 5.2, 6.8, 9.6, 7.6, 14.3)
        path.cubicTo(8.3, 18.6, 12.1, 21, 16.4, 20.2)
        path.cubicTo(12.8, 18.8, 10.6, 15.1, 11.4, 11.1)
        path.cubicTo(11.9, 8.3, 13.3, 5.7, 15.2, 3.8)
        p.drawPath(path)
    elif name == "activity":
        path = QPainterPath()
        path.moveTo(3.5, 12)
        path.lineTo(7, 12)
        path.lineTo(9.2, 6.2)
        path.lineTo(12.6, 18)
        path.lineTo(15.2, 10.2)
        path.lineTo(17, 12)
        path.lineTo(20.5, 12)
        p.drawPath(path)
    elif name == "paperclip":
        p.save()
        p.translate(12, 12)
        p.rotate(-42)
        p.drawRoundedRect(QRectF(-4.2, -9, 8.4, 18), 4.2, 4.2)
        p.drawRoundedRect(QRectF(-1.8, -5.8, 3.6, 12), 1.8, 1.8)
        p.restore()
    elif name == "folder":
        path = QPainterPath()
        path.moveTo(3.5, 7)
        path.lineTo(3.5, 19)
        path.lineTo(20.5, 19)
        path.lineTo(20.5, 9)
        path.lineTo(11, 9)
        path.lineTo(9, 6.5)
        path.lineTo(4.5, 6.5)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "play":
        path = QPainterPath()
        path.moveTo(8, 5.5)
        path.lineTo(18.5, 12)
        path.lineTo(8, 18.5)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "pause":
        p.drawLine(QPointF(9, 5.5), QPointF(9, 18.5))
        p.drawLine(QPointF(15, 5.5), QPointF(15, 18.5))
    elif name == "phone":
        path = QPainterPath()
        path.moveTo(6.2, 3.8)
        path.lineTo(9.2, 6.8)
        path.lineTo(7.6, 9.2)
        path.cubicTo(9, 12.3, 11.7, 15, 14.8, 16.4)
        path.lineTo(17.2, 14.8)
        path.lineTo(20.2, 17.8)
        path.lineTo(18.4, 20)
        path.cubicTo(11, 19.2, 4.8, 13, 4, 5.6)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "bell":
        path = QPainterPath()
        path.moveTo(6, 17)
        path.lineTo(7.5, 14)
        path.lineTo(7.5, 10.5)
        path.cubicTo(7.5, 7.2, 9.4, 5, 12, 5)
        path.cubicTo(14.6, 5, 16.5, 7.2, 16.5, 10.5)
        path.lineTo(16.5, 14)
        path.lineTo(18, 17)
        path.closeSubpath()
        p.drawPath(path)
        p.drawArc(QRectF(10, 16, 4, 4), 180, 180)
    elif name == "user":
        p.drawEllipse(QRectF(8.5, 4, 7, 7))
        path = QPainterPath()
        path.moveTo(4.5, 20.5)
        path.cubicTo(5.2, 15.8, 8.2, 13.5, 12, 13.5)
        path.cubicTo(15.8, 13.5, 18.8, 15.8, 19.5, 20.5)
        p.drawPath(path)
    elif name == "cpu":
        p.drawRoundedRect(QRectF(5.5, 5.5, 13, 13), 2, 2)
        p.drawRoundedRect(QRectF(9, 9, 6, 6), 1, 1)
        for offset in (8.5, 12, 15.5):
            p.drawLine(QPointF(offset, 2.8), QPointF(offset, 5.2))
            p.drawLine(QPointF(offset, 18.8), QPointF(offset, 21.2))
            p.drawLine(QPointF(2.8, offset), QPointF(5.2, offset))
            p.drawLine(QPointF(18.8, offset), QPointF(21.2, offset))
    elif name == "arrow-up-right":
        p.drawLine(QPointF(6.5, 17.5), QPointF(17.5, 6.5))
        path = QPainterPath()
        path.moveTo(9, 6.5)
        path.lineTo(17.5, 6.5)
        path.lineTo(17.5, 15)
        p.drawPath(path)
    elif name == "edit":
        path = QPainterPath()
        path.moveTo(5, 19)
        path.lineTo(5.6, 15.2)
        path.lineTo(15.8, 5)
        path.lineTo(19, 8.2)
        path.lineTo(8.8, 18.4)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(13.8, 7), QPointF(17, 10.2))
    elif name == "download":
        p.drawLine(QPointF(12, 4), QPointF(12, 15))
        path = QPainterPath()
        path.moveTo(7.5, 10.5)
        path.lineTo(12, 15)
        path.lineTo(16.5, 10.5)
        p.drawPath(path)
        p.drawLine(QPointF(4.5, 19.5), QPointF(19.5, 19.5))
    elif name == "info":
        p.drawEllipse(QRectF(3.5, 3.5, 17, 17))
        p.drawPoint(QPointF(12, 8))
        p.drawLine(QPointF(12, 11), QPointF(12, 17))
    elif name == "photo":
        p.drawRoundedRect(QRectF(3.5, 4.5, 17, 15), 2.4, 2.4)
        p.drawEllipse(QRectF(7, 8, 3.2, 3.2))
        path = QPainterPath()
        path.moveTo(4.5, 17)
        path.lineTo(9.5, 12.5)
        path.lineTo(12.5, 15)
        path.lineTo(15.5, 12)
        path.lineTo(19.5, 16.5)
        p.drawPath(path)
    elif name == "video":
        p.drawRoundedRect(QRectF(3, 6, 12.5, 12), 2.2, 2.2)
        path = QPainterPath()
        path.moveTo(15.5, 10.5)
        path.lineTo(21, 7.5)
        path.lineTo(21, 16.5)
        path.lineTo(15.5, 13.5)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(6.5, 9.5), QPointF(12, 9.5))
    elif name == "file":
        path = QPainterPath()
        path.moveTo(6, 3.5)
        path.lineTo(14, 3.5)
        path.lineTo(19, 8.5)
        path.lineTo(19, 20.5)
        path.lineTo(6, 20.5)
        path.closeSubpath()
        p.drawPath(path)
        path = QPainterPath()
        path.moveTo(14, 3.5)
        path.lineTo(14, 8.5)
        path.lineTo(19, 8.5)
        p.drawPath(path)
        p.drawLine(QPointF(9, 12.5), QPointF(16, 12.5))
        p.drawLine(QPointF(9, 16), QPointF(16, 16))
    elif name == "share":
        for point in ((6, 12), (17, 6), (17, 18)):
            p.drawEllipse(QRectF(point[0] - 2.2, point[1] - 2.2, 4.4, 4.4))
        p.drawLine(QPointF(8, 11), QPointF(15, 7))
        p.drawLine(QPointF(8, 13), QPointF(15, 17))
    elif name == "dot":
        p.setBrush(QColor(PALETTE["accent"]))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QRectF(8, 8, 8, 8))
    elif name == "wave":
        for index, height in enumerate((5, 10, 15, 9, 13, 6)):
            x = 4 + index * 3.2
            p.drawLine(QPointF(x, 12 - height / 2), QPointF(x, 12 + height / 2))
    else:
        p.drawEllipse(QRectF(5, 5, 14, 14))


def ensure_app_icon_loaded() -> None:
    app = QApplication.instance()
    if app is not None:
        app.setWindowIcon(app_icon())
