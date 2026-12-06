"""A compact, always-on-top voice and text assistant.

The floating window is deliberately small: status, the live transcript, one
input line and the microphone. It uses the same conversation, tools and local
speech engine as the main window; it is not a second assistant.
"""

from __future__ import annotations

import re

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from .theme import PALETTE, stylesheet
from .widgets import IconButton, PillButton


class FloatingAssistant(QWidget):
    closed = Signal()

    def __init__(self, window) -> None:
        super().__init__(
            None,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.window = window
        self._placed = False
        self._voice_state = "idle"
        self._speech_state = "idle"
        self._partial = ""
        self.setObjectName("FloatingAssistant")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(430, 330)
        self.setWindowTitle("Snugger")
        # Top-level windows do not inherit the main window's stylesheet; without
        # this, buttons inside the floating assistant render unstyled.
        self.setStyleSheet(stylesheet())

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        panel = QFrame()
        panel.setObjectName("FloatingPanel")
        panel.setStyleSheet(
            f"QFrame#FloatingPanel {{ background: {PALETTE['card']}; "
            f"border: 1px solid {PALETTE['line_strong']}; border-radius: 18px; }}"
            f"QLabel#FloatTitle {{ font-family: Georgia; font-size: 18px; "
            f"font-weight: 600; color: {PALETTE['ink']}; }}"
            f"QLabel#FloatState {{ color: {PALETTE['muted']}; font-size: 12px; }}"
            f"QFrame#FloatTranscript {{ background: {PALETTE['card_alt']}; "
            f"border: 1px solid {PALETTE['line']}; border-radius: 12px; }}"
            f"QLabel#FloatText {{ color: {PALETTE['ink_soft']}; font-size: 12px; }}"
            f"QLineEdit#FloatInput {{ background: {PALETTE['card']}; "
            f"border: 1px solid {PALETTE['line_strong']}; border-radius: 9px; "
            "padding: 6px 9px; min-height: 22px; }"
        )
        outer.addWidget(panel)
        body = QVBoxLayout(panel)
        body.setContentsMargins(16, 13, 16, 14)
        body.setSpacing(9)

        header = QHBoxLayout()
        header.setSpacing(9)
        avatar = QLabel("s")
        avatar.setFixedSize(32, 32)
        avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        avatar.setStyleSheet(
            f"background: {PALETTE['accent']}; color: {PALETTE['card']}; "
            "font-family: Georgia; font-size: 21px; border-radius: 9px;"
        )
        header.addWidget(avatar)
        names = QVBoxLayout()
        names.setContentsMargins(0, 0, 0, 0)
        names.setSpacing(0)
        title = QLabel("Snugger")
        title.setObjectName("FloatTitle")
        self.state_label = QLabel("Ready")
        self.state_label.setObjectName("FloatState")
        names.addWidget(title)
        names.addWidget(self.state_label)
        header.addLayout(names, 1)
        open_button = IconButton("chat", "Open the main conversation", 28)
        open_button.clicked.connect(self._open_main)
        header.addWidget(open_button)
        close_button = IconButton("close", "Hide the floating assistant", 28)
        close_button.clicked.connect(self._hide)
        header.addWidget(close_button)
        body.addLayout(header)

        meter_row = QHBoxLayout()
        meter_row.setSpacing(7)
        self.dot = QLabel()
        self.dot.setFixedSize(7, 7)
        meter_row.addWidget(self.dot)
        self.level = QProgressBar()
        self.level.setObjectName("Meter")
        self.level.setRange(0, 100)
        self.level.setTextVisible(False)
        self.level.setFixedHeight(6)
        meter_row.addWidget(self.level, 1)
        self.stop_button = PillButton("Stop", "stop", "quiet")
        self.stop_button.setFixedHeight(26)
        self.stop_button.clicked.connect(self.window.stop_speaking)
        self.stop_button.hide()
        meter_row.addWidget(self.stop_button)
        body.addLayout(meter_row)

        transcript = QFrame()
        transcript.setObjectName("FloatTranscript")
        transcript_layout = QVBoxLayout(transcript)
        transcript_layout.setContentsMargins(11, 9, 11, 9)
        self.transcript = QLabel(
            "Ask in your own words. Audio stays on this laptop."
        )
        self.transcript.setObjectName("FloatText")
        self.transcript.setWordWrap(True)
        self.transcript.setAlignment(
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft
        )
        self.transcript.setMinimumHeight(82)
        self.transcript.setMaximumHeight(120)
        transcript_layout.addWidget(self.transcript)
        body.addWidget(transcript, 1)

        composer = QHBoxLayout()
        composer.setSpacing(7)
        self.input = QLineEdit()
        self.input.setObjectName("FloatInput")
        self.input.setPlaceholderText("Message Snugger…")
        self.input.returnPressed.connect(self._submit)
        composer.addWidget(self.input, 1)
        mic = IconButton("mic", "Talk (Ctrl+Space)", 32)
        mic.clicked.connect(self.window.listen_now)
        composer.addWidget(mic)
        send = PillButton("Send", "send", "primary")
        send.setFixedHeight(32)
        send.clicked.connect(self._submit)
        composer.addWidget(send)
        body.addLayout(composer)

        hint = QLabel("Ctrl+Space to talk · Esc to hide")
        hint.setObjectName("Tiny")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body.addWidget(hint)

        self.set_voice_state("idle")
        self.set_speech_state("idle")

    # ----------------------------------------------------------------- display

    def present(self) -> None:
        if not self._placed:
            self._place_default()
            self._placed = True
        self.set_voice_state(self.window._voice_state)
        self.set_speech_state(self.window._speech_state)
        if self.window._voice_state == "listening":
            self.set_partial(self.window._partial_text)
        self.show()
        self.raise_()
        self.activateWindow()

    def _place_default(self) -> None:
        screen = self.window.screen() or QApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        self.move(
            area.right() - self.width() - 26,
            area.bottom() - self.height() - 26,
        )

    def set_voice_state(self, state: str) -> None:
        self._voice_state = state
        if state != "listening":
            self.level.setValue(0)
            if self.transcript.text().startswith(("You: ", "Listening")):
                self.transcript.setText(
                    "Ask in your own words. Audio stays on this laptop."
                )
        if state == "listening":
            self.transcript.setText("Listening…")
            self._set_status("Listening now — speak", PALETTE["sage"])
        elif state == "error":
            self._set_status("Microphone unavailable", PALETTE["danger"])
        elif state == "off":
            self._set_status("Microphone off", PALETTE["muted"])
        else:
            self._set_status("Ready — Ctrl+Space to talk", PALETTE["sage"])

    def set_speech_state(self, state: str) -> None:
        self._speech_state = state
        self.stop_button.setVisible(state == "speaking")
        if state == "speaking":
            self.level.setValue(0)
            self._set_status("Speaking — tap Stop to interrupt", PALETTE["accent"])
        elif self._voice_state == "listening":
            self._set_status("Listening now — speak", PALETTE["sage"])
        elif self._voice_state == "error":
            self._set_status("Microphone unavailable", PALETTE["danger"])
        elif self._voice_state == "off":
            self._set_status("Microphone off", PALETTE["muted"])
        else:
            self._set_status("Ready — Ctrl+Space to talk", PALETTE["sage"])

    def set_voice_level(self, level: float) -> None:
        self.level.setValue(max(0, min(100, int(round(level * 100)))))

    def set_partial(self, text: str) -> None:
        self._partial = (text or "").strip()
        if self._partial:
            self.transcript.setText(f"You: {self._partial[-400:]}")
        elif self._voice_state == "listening":
            self.transcript.setText("Listening…")

    def show_reply(self, text: str) -> None:
        clean = re.sub(r"[`*_#>]+", " ", text or "")
        clean = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", clean)
        clean = re.sub(r"\s+", " ", clean).strip()
        self.transcript.setText("Snugger: " + (clean[:700] or "Done."))

    def _set_status(self, text: str, color: str) -> None:
        self.state_label.setText(text)
        self.dot.setStyleSheet(f"background: {color}; border-radius: 3px;")

    # ----------------------------------------------------------------- actions

    def _submit(self) -> None:
        text = self.input.text().strip()
        if not text:
            return
        if not self.window.assistant.llm.has_any_provider():
            self.window.bring_forward()
            self.window.open_provider_settings()
            return
        if self.window.pages["chat"].busy:
            self.transcript.setText(
                "Snugger is still working on the last request. One moment."
            )
            return
        self.input.clear()
        self.transcript.setText("You: " + text[:700])
        self.window.send_to_chat(text, show=False)

    def _open_main(self) -> None:
        self.window.bring_forward()
        self.window.show_page("chat")

    def _hide(self) -> None:
        self.hide()
        self.closed.emit()

    # ------------------------------------------------------------------ events

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self.windowHandle()
            if handle is not None:
                handle.startSystemMove()
                event.accept()
                return
        super().mousePressEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self._hide()
            event.accept()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:
        self.hide()
        self.closed.emit()
        event.ignore()
