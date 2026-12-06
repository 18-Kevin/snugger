"""Snugger's small folded-paper mascot."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from .theme import PALETTE


class Mascot(QWidget):
    def __init__(self, size: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._state = ""
        self._lift = 0.0
        self._animation = QVariantAnimation(self)
        self._animation.setDuration(240)
        self._animation.setStartValue(0.0)
        self._animation.setKeyValueAt(0.42, 2.2)
        self._animation.setEndValue(0.0)
        self._animation.setEasingCurve(QEasingCurve.Type.InOutSine)
        self._animation.valueChanged.connect(self._set_lift)
        self.set_state("Ready")

    def set_state(self, state: str) -> None:
        if self._state == state:
            return
        self._state = state
        self.setAccessibleName(f"Snugger mascot, {state.lower()}")
        self.setToolTip(state)
        if self.isVisible():
            self._animation.stop()
            self._animation.start()
        self.update()

    def hideEvent(self, event) -> None:
        self._animation.stop()
        self._lift = 0.0
        super().hideEvent(event)

    def _set_lift(self, value: float) -> None:
        self._lift = value
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.scale(self.width() / 64, self.height() / 64)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(PALETTE["accent_soft"]))
        painter.drawEllipse(QRectF(2, 2, 60, 60))
        painter.translate(0, -self._lift)

        sheet = QPainterPath()
        sheet.moveTo(17, 24)
        sheet.quadTo(17, 18, 23, 18)
        sheet.lineTo(35, 18)
        sheet.lineTo(47, 29)
        sheet.lineTo(47, 42)
        sheet.quadTo(47, 46, 42, 46)
        sheet.lineTo(23, 46)
        sheet.quadTo(17, 46, 17, 40)
        sheet.closeSubpath()
        painter.setBrush(QColor(PALETTE["accent"]))
        painter.drawPath(sheet)

        fold = QPainterPath()
        fold.moveTo(35, 18)
        fold.lineTo(47, 29)
        fold.lineTo(37, 29)
        fold.quadTo(35, 29, 35, 27)
        fold.closeSubpath()
        painter.setBrush(QColor(PALETTE["accent_dark"]))
        painter.drawPath(fold)

        painter.setBrush(QColor(PALETTE["primary_text"]))
        if self._state in {"Thinking", "Researching", "Working"}:
            painter.drawEllipse(QPointF(27, 33), 1.7, 1.1)
            painter.drawEllipse(QPointF(37, 33), 1.7, 1.1)
        else:
            painter.drawEllipse(QPointF(27, 32), 1.6, 2.0)
            painter.drawEllipse(QPointF(37, 32), 1.6, 2.0)
        if self._state in {"Listening", "Speaking"}:
            painter.drawEllipse(QPointF(32, 39), 2.0, 2.1)
        else:
            pen = QPen(QColor(PALETTE["primary_text"]), 1.3)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawArc(QRectF(29, 35, 6, 5), 205 * 16, 130 * 16)
        painter.end()
