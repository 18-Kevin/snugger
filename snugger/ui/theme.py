"""Paper, ink and terracotta. One palette for the whole app."""

from __future__ import annotations

from string import Template

from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QGraphicsDropShadowEffect, QWidget

PALETTE = {
    "paper": "#F5F0E6",
    "paper_deep": "#ECE4D5",
    "card": "#FFFCF7",
    "card_alt": "#FBF7EF",
    "ink": "#231F1A",
    "ink_soft": "#4E463C",
    "muted": "#8A7F70",
    "line": "#E1D7C7",
    "line_strong": "#CFC2AE",
    "accent": "#B45632",
    "accent_dark": "#8E4025",
    "accent_soft": "#F2DDD1",
    "sage": "#6F8064",
    "sage_soft": "#E2E8DB",
    "gold": "#B88B45",
    "danger": "#A33C2C",
    "danger_soft": "#F5DEDA",
    "white": "#FFFFFF",
    "shadow": "#231F1A",
}

DISPLAY_FAMILY = "Georgia"
BODY_FAMILY = "Segoe UI"
MONO_FAMILY = "Cascadia Mono"

_QSS = Template(
    """
    * {
        outline: none;
    }
    QWidget {
        color: $ink;
    }
    QMainWindow, QWidget#Root {
        background: $paper;
    }
    QFrame#Sidebar {
        background: $paper_deep;
        border-right: 1px solid $line;
    }
    QFrame#Card {
        background: $card;
        border: 1px solid $line;
        border-radius: 16px;
    }
    QFrame#FlatCard {
        background: $card_alt;
        border: 1px solid $line;
        border-radius: 12px;
    }
    QLabel {
        background: transparent;
    }
    QLabel#PageKicker {
        color: $muted;
        font-size: 10px;
        font-weight: 700;
    }
    QLabel#PageTitle {
        color: $ink;
        font-family: "Georgia";
        font-size: 33px;
    }
    QLabel#PageSub {
        color: $muted;
        font-size: 13px;
    }
    QLabel#Muted {
        color: $muted;
    }
    QLabel#Tiny {
        color: $muted;
        font-size: 10px;
    }
    QLabel#StatValue {
        color: $ink;
        font-family: "Georgia";
        font-size: 27px;
    }
    QLabel#CardTitle {
        color: $ink;
        font-family: "Georgia";
        font-size: 18px;
    }
    QLabel#SectionLabel {
        color: $muted;
        font-size: 10px;
        font-weight: 700;
    }
    QLabel#Error {
        color: $danger;
        font-size: 12px;
    }
    QLabel#Success {
        color: $sage;
        font-size: 12px;
    }
    QLabel#BubbleText {
        color: $ink;
        font-size: 13px;
    }
    QLabel#UserBubbleText {
        color: $ink;
        font-size: 13px;
    }
    QFrame#UserBubble {
        background: $accent_soft;
        border: 1px solid #E4C6B6;
        border-radius: 14px;
    }
    QFrame#AssistantBubble {
        background: $card;
        border: 1px solid $line;
        border-radius: 14px;
    }
    QFrame#Toast {
        background: $ink;
        border-radius: 12px;
    }
    QLabel#ToastTitle {
        color: $white;
        font-weight: 700;
        font-size: 12px;
    }
    QLabel#ToastBody {
        color: #E9E1D5;
        font-size: 12px;
    }
    QPushButton {
        font-family: "Segoe UI";
        font-size: 13px;
    }
    QPushButton[variant="primary"] {
        background: $accent;
        color: #FFF8F1;
        border: none;
        border-radius: 10px;
        padding: 10px 16px;
        font-weight: 600;
    }
    QPushButton[variant="primary"]:hover {
        background: #9E4829;
    }
    QPushButton[variant="primary"]:pressed {
        background: $accent_dark;
    }
    QPushButton[variant="primary"]:disabled {
        background: #D8B7A7;
        color: #FFF8F1;
    }
    QPushButton[variant="ghost"] {
        background: transparent;
        color: $ink_soft;
        border: 1px solid $line_strong;
        border-radius: 10px;
        padding: 9px 14px;
    }
    QPushButton[variant="ghost"]:hover {
        background: $card;
        border-color: $accent;
        color: $accent_dark;
    }
    QPushButton[variant="quiet"] {
        background: transparent;
        border: none;
        color: $accent_dark;
        padding: 6px 8px;
    }
    QPushButton[variant="quiet"]:hover {
        color: $accent;
        background: $accent_soft;
        border-radius: 7px;
    }
    QPushButton[variant="chip"] {
        background: $card;
        border: 1px solid $line;
        border-radius: 15px;
        padding: 7px 12px;
        color: $ink_soft;
    }
    QPushButton[variant="chip"]:hover {
        border-color: $accent;
        color: $accent_dark;
    }
    QPushButton[variant="chip"]:checked {
        background: $accent_soft;
        border-color: #D9B7A5;
        color: $accent_dark;
        font-weight: 600;
    }
    QPushButton[variant="danger"] {
        background: transparent;
        color: $danger;
        border: 1px solid #E4C4BE;
        border-radius: 10px;
        padding: 9px 14px;
    }
    QPushButton[variant="danger"]:hover {
        background: $danger_soft;
    }
    QPushButton#NavButton {
        background: transparent;
        border: none;
        border-radius: 10px;
        color: $ink_soft;
        text-align: left;
        padding: 9px 12px;
        font-size: 13px;
    }
    QPushButton#NavButton:hover {
        background: rgba(180, 86, 50, 0.08);
    }
    QPushButton#NavButton:checked {
        background: $card;
        color: $accent_dark;
        font-weight: 600;
    }
    QPushButton#IconButton {
        background: transparent;
        border: none;
        border-radius: 8px;
        padding: 5px;
    }
    QPushButton#IconButton:hover {
        background: $accent_soft;
    }
    QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QDateEdit, QTimeEdit, QSpinBox {
        background: $card;
        color: $ink;
        border: 1px solid $line;
        border-radius: 9px;
        padding: 8px 10px;
        selection-background-color: $accent_soft;
        selection-color: $ink;
    }
    QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus,
    QDateEdit:focus, QTimeEdit:focus, QSpinBox:focus {
        border: 1px solid $accent;
    }
    QLineEdit:disabled, QTextEdit:disabled {
        color: $muted;
        background: $paper_deep;
    }
    QComboBox::drop-down {
        border: none;
        width: 24px;
    }
    QComboBox QAbstractItemView {
        background: $card;
        color: $ink;
        border: 1px solid $line;
        border-radius: 8px;
        selection-background-color: $accent_soft;
        selection-color: $ink;
        padding: 4px;
    }
    QScrollArea {
        border: none;
        background: transparent;
    }
    QScrollArea > QWidget > QWidget {
        background: transparent;
    }
    QScrollBar:vertical {
        background: transparent;
        width: 10px;
        margin: 2px;
    }
    QScrollBar::handle:vertical {
        background: #D8CCBA;
        border-radius: 4px;
        min-height: 28px;
    }
    QScrollBar::handle:vertical:hover {
        background: #C4B5A0;
    }
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
        height: 0;
        background: transparent;
    }
    QScrollBar:horizontal {
        height: 0;
    }
    QProgressBar#Meter {
        background: $paper_deep;
        border: none;
        border-radius: 3px;
        height: 6px;
        text-align: center;
    }
    QProgressBar#Meter::chunk {
        background: $sage;
        border-radius: 3px;
    }
    QSlider::groove:horizontal {
        background: $paper_deep;
        height: 5px;
        border-radius: 2px;
    }
    QSlider::sub-page:horizontal {
        background: $accent;
        border-radius: 2px;
    }
    QSlider::handle:horizontal {
        background: $card;
        border: 2px solid $accent;
        width: 15px;
        height: 15px;
        margin: -6px 0;
        border-radius: 8px;
    }
    QCheckBox {
        spacing: 8px;
        color: $ink_soft;
    }
    QDialog {
        background: $paper;
    }
    QToolTip {
        background: $ink;
        color: $white;
        border: none;
        padding: 5px 8px;
        border-radius: 5px;
    }
    QMenu {
        background: $card;
        border: 1px solid $line;
        border-radius: 8px;
        padding: 5px;
    }
    QMenu::item {
        padding: 7px 22px 7px 12px;
        border-radius: 5px;
    }
    QMenu::item:selected {
        background: $accent_soft;
        color: $accent_dark;
    }
    QTextBrowser {
        background: transparent;
        border: none;
        color: $ink;
    }
    """
)


def stylesheet() -> str:
    return _QSS.substitute(PALETTE)


def apply_app_font() -> None:
    """Set the base body font without a global QSS font-size.

    A font-size in the ``QWidget`` rule overrides every QFont passed to
    ``setFont``, which flattens dialogs and headings to body text. Setting the
    application font instead leaves those explicit fonts in charge.
    """
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        return
    font = QFont(BODY_FAMILY)
    font.setPixelSize(13)
    app.setFont(font)


def display_font(size: int, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    font = QFont(DISPLAY_FAMILY, size)
    font.setWeight(weight)
    return font


def body_font(size: int, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    font = QFont(BODY_FAMILY, size)
    font.setWeight(weight)
    return font


def mono_font(size: int) -> QFont:
    return QFont(MONO_FAMILY, size)


def kicker_font() -> QFont:
    font = QFont(BODY_FAMILY, 8)
    font.setWeight(QFont.Weight.Bold)
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.6)
    return font


def shadow(widget: QWidget, blur: int = 26, opacity: int = 28, y: int = 7) -> None:
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    color = QColor(PALETTE["shadow"])
    color.setAlpha(opacity)
    effect.setColor(color)
    effect.setOffset(0, y)
    widget.setGraphicsEffect(effect)
