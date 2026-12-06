"""A local polynomial graph with editable range and PNG export."""

from __future__ import annotations

from PySide6.QtCore import QMarginsF, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFontMetrics, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget,
)

from ..polynomial import sample_plot
from .theme import PALETTE, display_font
from .widgets import PillButton


class PlotCanvas(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(250)
        self.points: list[tuple[float, float]] = []
        self.expression = ""
        self.setAccessibleName("Polynomial plot")

    def save_png(self, path: str) -> bool:
        image = QImage(self.size(), QImage.Format.Format_RGB32)
        self.render(image)
        return image.save(path, "PNG")

    def paintEvent(self, event) -> None:
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.fillRect(self.rect(), QColor(PALETTE["card"]))
            if not self.points:
                return
            plot = QRectF(self.rect()).marginsRemoved(QMarginsF(78, 34, 28, 37))
            x_min, x_max = self.points[0][0], self.points[-1][0]
            y_min = min(y for _, y in self.points)
            y_max = max(y for _, y in self.points)
            pad = (y_max - y_min) * 0.08 or max(abs(y_min) * 0.08, 1)
            y_min, y_max = y_min - pad, y_max + pad
            font_metrics = QFontMetrics(painter.font())
            title = font_metrics.elidedText(f"y = {self.expression}", Qt.TextElideMode.ElideRight, int(plot.width()))
            painter.setPen(QColor(PALETTE["ink"]))
            painter.drawText(QPointF(plot.left(), 22), title)
            painter.drawText(QPointF(plot.left() - 23, plot.top() - 7), "y")
            painter.drawText(QPointF(plot.right() + 9, plot.bottom() + 18), "x")

            for index in range(5):
                part = index / 4
                x = plot.left() + part * plot.width()
                y = plot.bottom() - part * plot.height()
                painter.setPen(QPen(QColor(PALETTE["line"])))
                painter.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
                painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
                painter.setPen(QColor(PALETTE["ink_soft"]))
                x_label = f"{x_min + part * (x_max - x_min):.4g}"
                y_label = f"{y_min + part * (y_max - y_min):.4g}"
                painter.drawText(QPointF(x - font_metrics.horizontalAdvance(x_label) / 2, plot.bottom() + 18), x_label)
                painter.drawText(QPointF(plot.left() - font_metrics.horizontalAdvance(y_label) - 8, y + 4), y_label)

            def position(x: float, y: float) -> QPointF:
                return QPointF(
                    plot.left() + (x - x_min) / (x_max - x_min) * plot.width(),
                    plot.bottom() - (y - y_min) / (y_max - y_min) * plot.height(),
                )

            painter.setPen(QPen(QColor(PALETTE["muted"]), 1.2))
            if x_min <= 0 <= x_max:
                painter.drawLine(position(0, y_min), position(0, y_max))
            if y_min <= 0 <= y_max:
                painter.drawLine(position(x_min, 0), position(x_max, 0))
            curve = QPainterPath(position(*self.points[0]))
            for point in self.points[1:]:
                curve.lineTo(position(*point))
            painter.setPen(QPen(QColor(PALETTE["accent_dark"]), 2.4))
            painter.drawPath(curve)


class PolynomialPlot(QDialog):
    def __init__(
        self, parent: QWidget, expression: str = "x^2", lower: str = "-5", upper: str = "5",
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Plot a polynomial")
        self.resize(660, 480)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        heading = QLabel("Plot a polynomial")
        heading.setFont(display_font(20))
        layout.addWidget(heading)

        self.expression = QLineEdit(expression)
        self.expression.setMaxLength(200)
        self.lower = QLineEdit(lower)
        self.lower.setMaxLength(40)
        self.upper = QLineEdit(upper)
        self.upper.setMaxLength(40)
        form = QFormLayout()
        for label, field in (
            ("&Expression in x", self.expression), ("&From x", self.lower), ("&To x", self.upper),
        ):
            form.addRow(label, field)
        layout.addLayout(form)

        self.canvas = PlotCanvas()
        layout.addWidget(self.canvas, 1)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.summary)

        toolbar = QHBoxLayout()
        self.export = PillButton("Export PNG")
        self.export.clicked.connect(self._export)
        toolbar.addWidget(self.export)
        toolbar.addStretch()
        plot = PillButton("Plot", variant="primary")
        plot.setDefault(True)
        plot.clicked.connect(self.redraw)
        toolbar.addWidget(plot)
        layout.addLayout(toolbar)
        self.redraw()

    def redraw(self) -> None:
        try:
            self.canvas.points = sample_plot(self.expression.text(), self.lower.text(), self.upper.text())
        except (SyntaxError, ValueError, ArithmeticError, RecursionError):
            self.canvas.points = []
            self.summary.setText("Enter a polynomial such as 2x^2 − 3x + 1 and an increasing x range.")
        else:
            self.canvas.expression = self.expression.text()
            points = self.canvas.points
            midpoint = points[len(points) // 2]
            self.summary.setText("Sampled values   " + "    ·    ".join(
                f"x = {x:.5g}, y = {y:.5g}" for x, y in (points[0], midpoint, points[-1])
            ))
        self.canvas.setAccessibleDescription(self.summary.text())
        self.export.setEnabled(bool(self.canvas.points))
        self.canvas.update()

    def _export(self) -> None:
        dialog = QFileDialog(self, "Export plot")
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        dialog.setNameFilter("PNG image (*.png)")
        dialog.setDefaultSuffix("png")
        dialog.selectFile("Polynomial.png")
        if dialog.exec() and not self.canvas.save_png(dialog.selectedFiles()[0]):
            self.summary.setText("Could not save the plot.")
