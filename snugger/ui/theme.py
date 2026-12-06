"""Paper, ink and terracotta. One palette for the whole app.

Snugger ships two faces of the same room: the original cream "paper" theme and
"midnight", which keeps the terracotta warmth on dark paper. Palettes are
swapped in place so every module that imported ``PALETTE`` sees the new colours
without a restart.
"""

from __future__ import annotations

from string import Template

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QGraphicsDropShadowEffect, QWidget

LIGHT = {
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
    "bubble_border": "#E4C6B6",
    "sage": "#6F8064",
    "sage_soft": "#E2E8DB",
    "gold": "#B88B45",
    "danger": "#A33C2C",
    "danger_soft": "#F5DEDA",
    "danger_border": "#E4C4BE",
    "white": "#FFFFFF",
    "shadow": "#231F1A",
    "primary_text": "#FFF8F1",
    "primary_hover": "#9E4829",
    "primary_disabled": "#D8B7A7",
    "chip_checked_border": "#D9B7A5",
    "nav_hover": "rgba(180, 86, 50, 0.08)",
    "scrollbar": "#D8CCBA",
    "scrollbar_hover": "#C4B5A0",
    "toast_bg": "#231F1A",
    "toast_text": "#FFFFFF",
    "toast_muted": "#E9E1D5",
    "tooltip_bg": "#231F1A",
    "tooltip_text": "#FFFFFF",
}

MIDNIGHT = {
    "paper": "#171411",
    "paper_deep": "#1E1A16",
    "card": "#25201A",
    "card_alt": "#2C261F",
    "ink": "#F4ECDF",
    "ink_soft": "#D8CBBA",
    "muted": "#A49683",
    "line": "#3C342B",
    "line_strong": "#54483A",
    "accent": "#D9784F",
    "accent_dark": "#F0A17B",
    "accent_soft": "#3A271E",
    "bubble_border": "#5C3D2C",
    "sage": "#A2B591",
    "sage_soft": "#2A3227",
    "gold": "#DAB36E",
    "danger": "#E28C7B",
    "danger_soft": "#3B241F",
    "danger_border": "#5E3C34",
    "white": "#FFFFFF",
    "shadow": "#000000",
    "primary_text": "#231610",
    "primary_hover": "#E78C62",
    "primary_disabled": "#6B4B3B",
    "chip_checked_border": "#6D4A36",
    "nav_hover": "rgba(217, 120, 79, 0.14)",
    "scrollbar": "#4B4034",
    "scrollbar_hover": "#605344",
    "toast_bg": "#332B22",
    "toast_text": "#F6EFE3",
    "toast_muted": "#CBBDA9",
    "tooltip_bg": "#332B22",
    "tooltip_text": "#F6EFE3",
}

THEMES = {"paper": LIGHT, "midnight": MIDNIGHT}
THEME_LABELS = {
    "paper": "Paper — cream and terracotta",
    "midnight": "Midnight — warm dark paper",
}
DEFAULT_THEME = "paper"

PALETTE = dict(LIGHT)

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
        border: 1px solid $bubble_border;
        border-radius: 14px;
    }
    QFrame#AssistantBubble {
        background: $card;
        border: 1px solid $line;
        border-radius: 14px;
    }
    QFrame#Toast {
        background: $toast_bg;
        border-radius: 12px;
    }
    QLabel#ToastTitle {
        color: $toast_text;
        font-weight: 700;
        font-size: 12px;
    }
    QLabel#ToastBody {
        color: $toast_muted;
        font-size: 12px;
    }
    QPushButton {
        font-family: "Segoe UI";
        font-size: 13px;
    }
    QPushButton:focus {
        border: 1px solid $accent;
    }
    QPushButton[variant="primary"] {
        background: $accent;
        color: $primary_text;
        border: none;
        border-radius: 10px;
        padding: 10px 16px;
        font-weight: 600;
    }
    QPushButton[variant="primary"]:hover {
        background: $primary_hover;
    }
    QPushButton[variant="primary"]:pressed {
        background: $accent_dark;
    }
    QPushButton[variant="primary"]:disabled {
        background: $primary_disabled;
        color: $primary_text;
    }
    QPushButton[variant="primary"]:focus {
        border: 2px solid $ink;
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
        border-color: $chip_checked_border;
        color: $accent_dark;
        font-weight: 600;
    }
    QPushButton[variant="danger"] {
        background: transparent;
        color: $danger;
        border: 1px solid $danger_border;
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
        background: $nav_hover;
    }
    QPushButton#NavButton:checked {
        background: $card;
        color: $accent_dark;
        font-weight: 600;
    }
    QPushButton#NavButton:focus {
        background: $accent_soft;
        border: none;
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
    QPushButton#IconButton:focus {
        background: $accent_soft;
        border: 1px solid $accent;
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
    QListWidget {
        background: $card;
        color: $ink;
        border: 1px solid $line;
        border-radius: 10px;
        padding: 4px;
    }
    QListWidget::item {
        padding: 6px 8px;
        border-radius: 6px;
    }
    QListWidget::item:hover {
        background: $card_alt;
    }
    QListWidget::item:selected {
        background: $accent_soft;
        color: $accent_dark;
    }
    QCheckBox {
        spacing: 8px;
        color: $ink_soft;
    }
    QCheckBox::indicator {
        width: 15px;
        height: 15px;
        border: 1px solid $line_strong;
        border-radius: 4px;
        background: $card;
    }
    QCheckBox::indicator:hover {
        border-color: $accent;
    }
    QCheckBox::indicator:checked {
        background: $accent;
        border-color: $accent;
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
        background: $scrollbar;
        border-radius: 4px;
        min-height: 28px;
    }
    QScrollBar::handle:vertical:hover {
        background: $scrollbar_hover;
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
    QDialog {
        background: $paper;
    }
    QToolTip {
        background: $tooltip_bg;
        color: $tooltip_text;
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
    QFrame#WorkspaceTop {
        background: $paper;
        border-bottom: 1px solid $line;
    }
    QPushButton#WorkspaceBrand {
        font-family: "Georgia";
        font-size: 22px;
        color: $ink;
        padding: 1px 7px;
        background: transparent;
        border: 1px solid transparent;
    }
    QPushButton#IntelligenceButton {
        background: $card;
        border: 1px solid $line;
        border-radius: 8px;
        min-height: 29px;
        padding: 1px 10px;
    }
    QPushButton#NewChatButton, QPushButton#WorkspaceNav, QPushButton#RecentChatsHeading {
        text-align: left;
        padding: 3px 9px;
        border: 1px solid transparent;
        border-radius: 7px;
    }
    QPushButton#NewChatButton {
        background: $card;
        border-color: $line;
        font-weight: 600;
    }
    QPushButton#RecentChatsHeading {
        color: $ink_soft;
        font-weight: 600;
        min-height: 23px;
        padding-top: 1px;
        padding-bottom: 1px;
    }
    QPushButton#WorkspaceNav:hover, QPushButton#NewChatButton:hover,
    QPushButton#IntelligenceButton:hover, QPushButton#RecentChatsHeading:hover {
        background: $nav_hover;
    }
    QPushButton#WorkspaceNav:focus, QPushButton#NewChatButton:focus,
    QPushButton#IntelligenceButton:focus, QPushButton#WorkspaceBrand:focus,
    QPushButton#RecentChatsHeading:focus, QPushButton#ChatSend:focus {
        border: 1px solid $accent_dark;
    }
    QListWidget#RecentChats {
        background: transparent;
        border: 1px solid transparent;
        font-size: 13px;
    }
    QListWidget#RecentChats:focus {
        border-color: $accent;
        border-radius: 7px;
    }
    QListWidget#RecentChats::item {
        color: $ink_soft;
        min-height: 28px;
        padding: 2px 9px;
        border-radius: 6px;
    }
    QListWidget#RecentChats::item:hover {
        background: $nav_hover;
    }
    QListWidget#RecentChats::item:selected {
        color: $ink;
        background: $accent_soft;
    }
    QScrollArea#ConversationScroll {
        background: $paper;
        border: none;
    }
    QLabel#ConversationTitle {
        color: $ink_soft;
        font-size: 13px;
        font-weight: 600;
    }
    QFrame#ArtifactPanel {
        background: $card_alt;
        border-left: 1px solid $line;
    }
    QPlainTextEdit {
        color: $ink;
        background: $card;
        border: 1px solid $line;
        border-radius: 7px;
        padding: 7px;
    }
    QLabel#ChatGreeting {
        color: $ink;
    }
    QFrame#ChatComposer {
        background: $card;
        border: 1px solid $line_strong;
        border-radius: 15px;
    }
    QTextEdit#ChatPrompt {
        background: transparent;
        border: 1px solid transparent;
        border-radius: 6px;
        padding: 4px 6px;
        font-size: 15px;
    }
    QTextEdit#ChatPrompt:focus {
        border-color: $line;
    }
    QPushButton#ChatSend {
        border-radius: 8px;
        padding: 0;
    }

    """
)


_ALIASES = {"light": "paper", "dark": "midnight", "system": "paper"}


def normalise_theme(name: str) -> str:
    """Return a known theme key, falling back to the original paper theme."""
    value = str(name or "").strip().lower()
    value = _ALIASES.get(value, value)
    return value if value in THEMES else DEFAULT_THEME


def set_theme(name: str) -> str:
    """Switch the shared palette in place and return the key that was used."""
    key = normalise_theme(name)
    PALETTE.clear()
    PALETTE.update(THEMES[key])
    return key


def current_theme() -> str:
    """Infer the active theme from the palette (used by tests and the UI)."""
    for key, palette in THEMES.items():
        if all(PALETTE.get(name) == value for name, value in palette.items()):
            return key
    return DEFAULT_THEME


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


def apply_app_palette() -> None:
    """Give native dialogs and menus the same paper or midnight colours.

    The stylesheet covers Snugger's own widgets, but a native file picker or
    message box uses the application palette. Keeping both in step avoids a
    bright white dialog appearing over the midnight theme.
    """
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        return
    palette = QPalette()
    roles = {
        QPalette.ColorRole.Window: "paper",
        QPalette.ColorRole.WindowText: "ink",
        QPalette.ColorRole.Base: "card",
        QPalette.ColorRole.AlternateBase: "card_alt",
        QPalette.ColorRole.ToolTipBase: "tooltip_bg",
        QPalette.ColorRole.ToolTipText: "tooltip_text",
        QPalette.ColorRole.Text: "ink",
        QPalette.ColorRole.Button: "paper_deep",
        QPalette.ColorRole.ButtonText: "ink",
        QPalette.ColorRole.BrightText: "danger",
        QPalette.ColorRole.Link: "accent_dark",
        QPalette.ColorRole.Highlight: "accent_soft",
        QPalette.ColorRole.HighlightedText: "ink",
        QPalette.ColorRole.PlaceholderText: "muted",
    }
    for role, token in roles.items():
        palette.setColor(role, QColor(PALETTE[token]))
    for role in (
        QPalette.ColorRole.WindowText,
        QPalette.ColorRole.Text,
        QPalette.ColorRole.ButtonText,
    ):
        palette.setColor(
            QPalette.ColorGroup.Disabled, role, QColor(PALETTE["muted"])
        )
    palette.setColor(
        QPalette.ColorGroup.Disabled,
        QPalette.ColorRole.Button,
        QColor(PALETTE["paper"]),
    )
    app.setPalette(palette)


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
