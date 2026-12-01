"""Small layout helpers shared by pages."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QLayout, QScrollArea, QVBoxLayout, QWidget


def clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            # Unparent before the deferred delete so an old row cannot paint
            # over a freshly rebuilt list during the same frame.
            widget.setParent(None)
            widget.deleteLater()
            continue
        child = item.layout()
        if child is not None:
            clear_layout(child)


def scroll_page(
    margins: tuple[int, int, int, int] = (34, 28, 34, 28),
    spacing: int = 20,
) -> tuple[QScrollArea, QWidget, QVBoxLayout]:
    scroll = QScrollArea()
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    content = QWidget()
    layout = QVBoxLayout(content)
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    # Keep the page at its natural height. Without this the first layout pass
    # can squeeze combos and fields before the scroll area settles.
    layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
    scroll.setWidget(content)
    return scroll, content, layout


def time_label(iso_value: str | None, fallback: str = "Any time") -> str:
    if not iso_value:
        return fallback
    try:
        value = datetime.fromisoformat(iso_value)
        return value.strftime("%I:%M %p").lstrip("0")
    except ValueError:
        return fallback


def date_label(iso_value: str | None) -> str:
    if not iso_value:
        return ""
    try:
        value = datetime.fromisoformat(iso_value)
        return value.strftime("%b %d")
    except ValueError:
        return iso_value[:10]


def muted_label(text: str, object_name: str = "Muted") -> QLabel:
    label = QLabel(text)
    label.setObjectName(object_name)
    label.setWordWrap(True)
    return label
