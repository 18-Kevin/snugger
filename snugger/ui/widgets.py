"""Reusable pieces of the Snugger interface."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QRectF, QSize, Qt, QTimer, QUrl, QVariantAnimation, Signal
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import icons
from .markdown import (
    extract_code_blocks,
    friendly_user_text,
    has_code,
    render_markdown,
)
from .theme import PALETTE, display_font, kicker_font, shadow


class Card(QFrame):
    def __init__(self, parent: QWidget | None = None, padding: int = 20) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(padding, padding, padding, padding)
        self.body.setSpacing(12)


class FlatCard(QFrame):
    def __init__(self, parent: QWidget | None = None, padding: int = 14) -> None:
        super().__init__(parent)
        self.setObjectName("FlatCard")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(padding, padding, padding, padding)
        self.body.setSpacing(8)


class PillButton(QPushButton):
    def __init__(
        self,
        text: str = "",
        icon_name: str | None = None,
        variant: str = "ghost",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(text, parent)
        self.setProperty("variant", variant)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(34)
        if text:
            self.setAccessibleName(text)
        if icon_name:
            color = (
                PALETTE["card"]
                if variant == "primary"
                else PALETTE["accent_dark"]
                if variant in {"quiet", "danger"}
                else PALETTE["ink_soft"]
            )
            self.setIcon(icons.icon(icon_name, color, 16))
            self.setIconSize(QSize(16, 16))


class IconButton(QPushButton):
    def __init__(
        self,
        icon_name: str,
        tooltip: str = "",
        size: int = 32,
        color: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("IconButton")
        self.setFixedSize(size, size)
        self.setIcon(icons.icon(icon_name, color or PALETTE["muted"], 18))
        self.setIconSize(QSize(18, 18))
        self.setToolTip(tooltip)
        if tooltip:
            self.setAccessibleName(tooltip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)


class NavButton(QPushButton):
    def __init__(self, text: str, icon_name: str, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("NavButton")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIconSize(QSize(18, 18))
        self.setMinimumHeight(38)
        self.setAccessibleName(text)
        self._icon_name = icon_name
        self.toggled.connect(self._sync_icon)
        self._sync_icon(False)

    def _sync_icon(self, checked: bool) -> None:
        color = PALETTE["accent_dark"] if checked else PALETTE["ink_soft"]
        self.setIcon(icons.icon(self._icon_name, color, 18))


class ToggleSwitch(QAbstractButton):
    def __init__(self, checked: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setFixedSize(46, 26)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._offset = 1.0 if checked else 0.0
        self._animation = QVariantAnimation(self)
        self._animation.setDuration(150)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._animation.valueChanged.connect(self._set_offset)
        self.toggled.connect(self._animate)

    def _set_offset(self, value) -> None:
        self._offset = float(value)
        self.update()

    def _animate(self, checked: bool) -> None:
        self._animation.stop()
        self._animation.setStartValue(self._offset)
        self._animation.setEndValue(1.0 if checked else 0.0)
        self._animation.start()

    def focusInEvent(self, event) -> None:
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QColor(PALETTE["accent"] if self.isChecked() else PALETTE["line_strong"])
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(track)
        painter.drawRoundedRect(QRectF(0, 2, self.width(), self.height() - 4), 12, 12)
        x = 3 + self._offset * (self.width() - 26)
        painter.setBrush(QColor(PALETTE["card"]))
        painter.drawEllipse(QRectF(x, 4, 18, 18))
        if self.hasFocus():
            painter.setPen(QPen(QColor(PALETTE["ink"]), 1.6))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(
                QRectF(1, 1, self.width() - 2, self.height() - 2), 12, 12
            )
        painter.end()


class RoundCheck(QAbstractButton):
    def __init__(self, checked: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setFixedSize(22, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self) -> QSize:
        return QSize(22, 22)

    def focusInEvent(self, event) -> None:
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(2, 2, 18, 18)
        if self.isChecked():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(PALETTE["sage"]))
            painter.drawEllipse(rect)
            pen = QPen(
                QColor(PALETTE["card"]),
                1.9,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
            painter.setPen(pen)
            path = QPainterPath()
            path.moveTo(7, 11.4)
            path.lineTo(9.8, 14.2)
            path.lineTo(15.2, 8)
            painter.drawPath(path)
        else:
            painter.setPen(QPen(QColor(PALETTE["line_strong"]), 1.5))
            painter.setBrush(QColor(PALETTE["card"]))
            painter.drawEllipse(rect)
        if self.hasFocus():
            painter.setPen(QPen(QColor(PALETTE["accent"]), 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QRectF(1, 1, 20, 20))
        painter.end()


class Avatar(QWidget):
    def __init__(
        self,
        name: str = "s",
        size: int = 34,
        accent: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        initials = "".join(part[0] for part in name.strip().split()[:2]) or "s"
        self._initials = initials.lower()
        self._accent = accent

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        background = PALETTE["accent_soft"] if self._accent else PALETTE["sage_soft"]
        foreground = PALETTE["accent_dark"] if self._accent else PALETTE["sage"]
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(background))
        painter.drawEllipse(QRectF(0, 0, self.width(), self.height()))
        painter.setPen(QColor(foreground))
        font = QFont("Georgia", max(10, int(self.width() * 0.42)))
        font.setWeight(QFont.Weight.Bold)
        painter.setFont(font)
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._initials)
        painter.end()


class PageHeader(QWidget):
    def __init__(
        self,
        kicker: str,
        title: str,
        subtitle: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(16)

        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(3)
        self.kicker = QLabel(kicker.upper())
        self.kicker.setObjectName("PageKicker")
        self.kicker.setFont(kicker_font())
        self.title = QLabel(title)
        self.title.setObjectName("PageTitle")
        self.title.setWordWrap(True)
        self.subtitle = QLabel(subtitle)
        self.subtitle.setObjectName("PageSub")
        self.subtitle.setWordWrap(True)
        left.addWidget(self.kicker)
        left.addWidget(self.title)
        if subtitle:
            left.addWidget(self.subtitle)

        self.actions = QHBoxLayout()
        self.actions.setContentsMargins(0, 0, 0, 0)
        self.actions.setSpacing(8)
        self.actions.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        outer.addLayout(left, 1)
        outer.addLayout(self.actions)

    def set_title(self, text: str) -> None:
        self.title.setText(text)

    def set_subtitle(self, text: str) -> None:
        self.subtitle.setText(text)

    def add_action(self, widget: QWidget) -> None:
        self.actions.addWidget(widget)


class SectionHeading(QWidget):
    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        label = QLabel(text)
        label.setFont(display_font(16))
        row.addWidget(label)
        row.addStretch(1)


class StatCard(QFrame):
    def __init__(
        self,
        label: str,
        value: str = "—",
        note: str = "",
        accent: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(18, 16, 18, 16)
        self._layout.setSpacing(6)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        title = QLabel(label.upper())
        title.setObjectName("SectionLabel")
        title.setFont(kicker_font())
        top.addWidget(title)
        top.addStretch(1)
        bar = QFrame()
        bar.setFixedSize(24, 3)
        bar.setStyleSheet(
            f"background: {accent or PALETTE['accent']}; border-radius: 1px;"
        )
        top.addWidget(bar)
        self._layout.addLayout(top)

        self.value = QLabel(value)
        self.value.setObjectName("StatValue")
        self.note = QLabel(note)
        self.note.setObjectName("Muted")
        self.note.setWordWrap(True)
        self._layout.addWidget(self.value)
        self._layout.addWidget(self.note)

    def set_value(self, value: str, note: str | None = None) -> None:
        self.value.setText(value)
        if note is not None:
            self.note.setText(note)


class Meter(QWidget):
    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(5)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel(label)
        self.label.setObjectName("Muted")
        self.value = QLabel("—")
        self.value.setObjectName("Tiny")
        row.addWidget(self.label)
        row.addStretch(1)
        row.addWidget(self.value)
        self.bar = QProgressBar()
        self.bar.setObjectName("Meter")
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        outer.addLayout(row)
        outer.addWidget(self.bar)

    def set_value(self, percent: float, text: str | None = None) -> None:
        value = max(0, min(100, int(round(percent))))
        self.bar.setValue(value)
        self.value.setText(text if text is not None else f"{value}%")


class ChatBubble(QWidget):
    edit_requested = Signal(int)
    branch_requested = Signal(int)
    artifact_requested = Signal(str, QWidget)

    def __init__(
        self,
        role: str,
        text: str,
        timestamp: str = "",
        meta: str = "",
        message_id: int = 0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.message_id = int(message_id or 0)
        self._role = role
        self._raw_text = text or ""
        self._actions_widget: QWidget | None = None
        self._edit_button: QPushButton | None = None
        self._branch_button: QPushButton | None = None
        self._artifact_enabled = False
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 3, 0, 3)
        outer.setSpacing(10)

        bubble = QFrame()
        bubble.setObjectName("UserBubble" if role == "user" else "AssistantBubble")
        bubble.setMaximumWidth(640)
        bubble.setMinimumWidth(250 if role == "user" else 400)
        inner = QVBoxLayout(bubble)
        inner.setContentsMargins(14, 10, 14, 9)
        inner.setSpacing(4)

        if role != "user":
            speaker = QLabel("Snugger")
            speaker.setObjectName("SectionLabel")
            speaker.setFont(kicker_font())
            inner.addWidget(speaker)

        label = QLabel()
        label.setWordWrap(True)
        label.setTextFormat(
            Qt.TextFormat.PlainText
            if role == "user"
            else Qt.TextFormat.RichText
        )
        label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | (
                Qt.TextInteractionFlag.LinksAccessibleByMouse
                if role != "user"
                else Qt.TextInteractionFlag.NoTextInteraction
            )
        )
        label.setObjectName("UserBubbleText" if role == "user" else "BubbleText")
        label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        if role != "user":
            label.setOpenExternalLinks(False)
            label.linkActivated.connect(self._open_link)
        inner.addWidget(label)
        self.text_label = label
        self._render_text()

        if meta:
            self.meta_label = QLabel(meta)
            self.meta_label.setObjectName("Tiny")
            self.meta_label.setWordWrap(True)
            inner.addWidget(self.meta_label)
        else:
            self.meta_label = None

        if timestamp:
            time_label = QLabel(timestamp)
            time_label.setObjectName("Tiny")
            time_label.setAlignment(
                Qt.AlignmentFlag.AlignRight
                if role == "user"
                else Qt.AlignmentFlag.AlignLeft
            )
            inner.addWidget(time_label)

        self._add_actions(inner, role)

        if role == "user":
            outer.addStretch(1)
            outer.addWidget(bubble)
        else:
            outer.addWidget(Avatar("s", 28, accent=True), 0, Qt.AlignmentFlag.AlignTop)
            outer.addWidget(bubble)
            outer.addStretch(1)

    def _add_actions(self, inner: QVBoxLayout, role: str) -> None:
        self._actions_widget = QWidget()
        actions = QHBoxLayout(self._actions_widget)
        actions.setContentsMargins(0, 1, 0, 0)
        actions.setSpacing(12)
        self._copy_button = self._action_button("Copy")
        self._copy_button.setToolTip("Copy this message")
        self._copy_button.clicked.connect(self.copy_text)
        actions.addWidget(self._copy_button)
        self._copy_code_button = self._action_button("Copy code")
        self._copy_code_button.setToolTip("Copy the fenced code in this message")
        self._copy_code_button.clicked.connect(self.copy_code)
        actions.addWidget(self._copy_code_button)
        if role != "user":
            self._artifact_button = self._action_button("Open in editor")
            self._artifact_button.clicked.connect(
                lambda: self.artifact_requested.emit(self._raw_text, self._artifact_button)
            )
            actions.addWidget(self._artifact_button)
        if role == "user":
            self._edit_button = self._action_button("Edit")
            self._edit_button.clicked.connect(
                lambda _checked=False: self.edit_requested.emit(self.message_id)
            )
            actions.addWidget(self._edit_button)
        self._branch_button = self._action_button("Branch")
        self._branch_button.clicked.connect(
            lambda _checked=False: self.branch_requested.emit(self.message_id)
        )
        actions.addWidget(self._branch_button)
        actions.addStretch(1)
        inner.addWidget(self._actions_widget)
        self._sync_action_visibility()

    def _sync_action_visibility(self) -> None:
        stored = bool(self.message_id)
        if self._edit_button is not None:
            self._edit_button.setVisible(stored)
        if self._branch_button is not None:
            self._branch_button.setVisible(stored)
        if hasattr(self, "_copy_code_button"):
            self._copy_code_button.setVisible(has_code(self._raw_text))
        if hasattr(self, "_artifact_button"):
            self._artifact_button.setVisible(stored and self._artifact_enabled)

    def enable_artifact_action(self) -> None:
        self._artifact_enabled = True
        self._sync_action_visibility()

    def set_message_id(self, message_id: int) -> None:
        """Attach actions once the stored row id is known."""
        if not message_id:
            return
        self.message_id = int(message_id)
        self._sync_action_visibility()

    @property
    def raw_text(self) -> str:
        return self._raw_text

    def append_text(self, text: str) -> None:
        self._raw_text += text
        self._render_text()

    def set_text(self, text: str) -> None:
        self._raw_text = text or ""
        self._render_text()

    def _render_text(self) -> None:
        if self._role == "user":
            self.text_label.setText(friendly_user_text(self._raw_text) or "…")
        else:
            self.text_label.setText(render_markdown(self._raw_text) or "…")
        if hasattr(self, "_copy_code_button"):
            self._sync_action_visibility()

    def refresh_theme(self) -> None:
        self._render_text()
        for button in (
            getattr(self, "_copy_button", None),
            getattr(self, "_copy_code_button", None),
            getattr(self, "_artifact_button", None),
            self._edit_button,
            self._branch_button,
        ):
            if button is not None:
                self._style_action_button(button)

    def copy_text(self) -> None:
        text = (
            friendly_user_text(self._raw_text)
            if self._role == "user"
            else self._raw_text
        )
        QApplication.clipboard().setText(text)
        self._flash(self._copy_button, "Copied")

    def copy_code(self) -> None:
        blocks = extract_code_blocks(self._raw_text)
        text = "\n\n".join(code for _language, code in blocks)
        if not text:
            return
        QApplication.clipboard().setText(text)
        self._flash(self._copy_code_button, "Copied")

    def _flash(self, button: QPushButton, message: str) -> None:
        original = button.text()
        button.setText(message)
        QTimer.singleShot(1400, lambda: button.setText(original))

    def _open_link(self, url: str) -> None:
        target = QUrl(url)
        if target.scheme().lower() not in {"http", "https", "mailto"}:
            return
        QDesktopServices.openUrl(target)

    def _action_button(self, text: str) -> QPushButton:
        button = QPushButton(text)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFixedHeight(20)
        self._style_action_button(button)
        return button

    def _style_action_button(self, button: QPushButton) -> None:
        button.setStyleSheet(
            f"QPushButton {{ border: none; background: transparent; padding: 0; "
            f"color: {PALETTE['muted']}; font-size: 11px; text-align: left; }}"
            f"QPushButton:hover {{ color: {PALETTE['accent_dark']}; }}"
        )


class TypingIndicator(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(52, 26)
        self._phase = 0
        self._timer = QTimer(self)
        self._timer.setInterval(260)
        self._timer.timeout.connect(self._tick)

    def start(self) -> None:
        self._phase = 0
        self._timer.start()
        self.update()

    def stop(self) -> None:
        self._timer.stop()

    def _tick(self) -> None:
        self._phase = (self._phase + 1) % 3
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        for index in range(3):
            alpha = 255 if index == self._phase else 90
            color = QColor(PALETTE["accent"])
            color.setAlpha(alpha)
            painter.setBrush(color)
            painter.drawEllipse(QRectF(8 + index * 13, 10, 6, 6))
        painter.end()


class EmptyState(QWidget):
    def __init__(
        self,
        icon_name: str,
        title: str,
        body: str,
        action_text: str = "",
        action=None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 28, 20, 28)
        layout.setSpacing(10)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        badge = QFrame()
        badge.setFixedSize(54, 54)
        badge.setStyleSheet(
            f"background: {PALETTE['accent_soft']}; border-radius: 27px;"
        )
        badge_layout = QVBoxLayout(badge)
        badge_layout.setContentsMargins(0, 0, 0, 0)
        badge_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon = QLabel()
        icon.setPixmap(icons.pixmap(icon_name, PALETTE["accent_dark"], 24))
        badge_layout.addWidget(icon)

        title_label = QLabel(title)
        title_label.setFont(display_font(19))
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body_label = QLabel(body)
        body_label.setObjectName("Muted")
        body_label.setWordWrap(True)
        body_label.setMaximumWidth(410)
        body_label.setMinimumWidth(340)
        body_label.setMinimumHeight(max(44, body_label.heightForWidth(380) + 6))
        body_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout.addWidget(badge, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(title_label)
        layout.addWidget(body_label, 0, Qt.AlignmentFlag.AlignHCenter)
        if action_text and action:
            button = PillButton(action_text, variant="primary")
            button.clicked.connect(action)
            layout.addSpacing(4)
            layout.addWidget(button, 0, Qt.AlignmentFlag.AlignHCenter)


class Toast(QFrame):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("Toast")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFixedWidth(360)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(3)
        self.title = QLabel()
        self.title.setObjectName("ToastTitle")
        self.body = QLabel()
        self.body.setObjectName("ToastBody")
        self.body.setWordWrap(True)
        layout.addWidget(self.title)
        layout.addWidget(self.body)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._dismiss)
        self.hide()

    def show_message(self, title: str, body: str, milliseconds: int = 4800) -> None:
        self.title.setText(title)
        self.body.setText(body)
        self.adjustSize()
        self.reposition()
        self.show()
        self.raise_()
        self._hide_timer.setInterval(milliseconds)
        self._hide_timer.start()

    def _dismiss(self) -> None:
        self.hide()

    def reposition(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        margin = 24
        self.move(
            max(margin, parent.width() - self.width() - margin),
            max(margin, parent.height() - self.height() - margin),
        )


class ConfirmDialog(QDialog):
    def __init__(self, title: str, detail: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Snugger")
        self.setModal(True)
        self.setFixedWidth(540)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(12)

        heading = QLabel(title)
        heading.setTextFormat(Qt.TextFormat.PlainText)
        heading.setFont(display_font(20))
        heading.setWordWrap(True)

        # The confirmation body must show literal text, not interpret an email
        # or file name as HTML. Long messages scroll; they are never shortened.
        body = QLabel(detail)
        body.setObjectName("Muted")
        body.setTextFormat(Qt.TextFormat.PlainText)
        body.setWordWrap(True)
        body.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        body.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        self.body_label = body
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(body)
        scroll.setMinimumHeight(120)
        scroll.setMaximumHeight(380)
        self.detail_scroll = scroll

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        deny = PillButton("Deny", variant="ghost")
        allow = PillButton("Allow", variant="primary")
        deny.clicked.connect(self.reject)
        allow.clicked.connect(self.accept)
        buttons.addWidget(deny)
        buttons.addWidget(allow)

        layout.addWidget(heading)
        layout.addWidget(scroll)
        layout.addSpacing(4)
        layout.addLayout(buttons)


class ActionRow(QFrame):
    clicked = Signal()

    def __init__(
        self,
        icon_name: str,
        title: str,
        subtitle: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("FlatCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(11)

        badge = QFrame()
        badge.setFixedSize(34, 34)
        badge.setStyleSheet(
            f"background: {PALETTE['accent_soft']}; border-radius: 10px;"
        )
        badge_layout = QVBoxLayout(badge)
        badge_layout.setContentsMargins(0, 0, 0, 0)
        badge_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon = QLabel()
        icon.setPixmap(icons.pixmap(icon_name, PALETTE["accent_dark"], 17))
        badge_layout.addWidget(icon)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(1)
        title_label = QLabel(title)
        title_label.setStyleSheet("font-weight: 600;")
        text.addWidget(title_label)
        if subtitle:
            sub = QLabel(subtitle)
            sub.setObjectName("Tiny")
            text.addWidget(sub)

        arrow = QLabel()
        arrow.setPixmap(icons.pixmap("chevron-right", PALETTE["muted"], 14))

        layout.addWidget(badge)
        layout.addLayout(text, 1)
        layout.addWidget(arrow)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)

    def enterEvent(self, event) -> None:
        self.setStyleSheet(
            f"QFrame#FlatCard {{ background: {PALETTE['card']}; "
            f"border: 1px solid {PALETTE['accent']}; border-radius: 12px; }}"
        )
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.setStyleSheet("")
        super().leaveEvent(event)


class Separator(QFrame):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(1)
        self.setStyleSheet(f"background: {PALETTE['line']};")
