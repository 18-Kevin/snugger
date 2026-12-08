"""First-run setup. Short on purpose: four quiet steps, all skippable."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..llm import PROVIDER_LABELS, PROVIDER_ORDER, SECRET_NAMES
from ..network import effective_mode
from ..voice.tts import VOICE_CHOICES, voice_options
from . import icons
from .pages.settings import KEY_HINTS, STYLE_NOTES, VOICE_NOTES
from .theme import PALETTE, display_font, kicker_font
from .widgets import PillButton, ToggleSwitch


class StepMark(QLabel):
    def __init__(self, number: int, text: str, parent: QWidget | None = None) -> None:
        super().__init__(f"{number}   {text}", parent)
        self.setFixedHeight(32)
        self.setContentsMargins(8, 0, 0, 0)

    def set_active(self, active: bool, done: bool = False) -> None:
        if active:
            self.setStyleSheet(
                f"color: {PALETTE['accent_dark']}; font-weight: 700; font-size: 12px;"
                f"background: {PALETTE['card']}; border: none; border-radius: 8px; "
                "padding-left: 8px;"
            )
        elif done:
            self.setStyleSheet(
                f"color: {PALETTE['sage']}; font-weight: 600; font-size: 12px; "
                "background: transparent; border: none; padding-left: 8px;"
            )
        else:
            self.setStyleSheet(
                f"color: {PALETTE['muted']}; font-size: 12px; "
                "background: transparent; border: none; padding-left: 8px;"
            )


class Onboarding(QDialog):
    def __init__(self, window) -> None:
        super().__init__(window)
        self.window = window
        self.setWindowTitle("Welcome to Snugger")
        self.setModal(True)
        self.setMinimumSize(820, 640)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)

        shell = QHBoxLayout(self)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)

        rail = QFrame()
        rail.setFixedWidth(270)
        rail.setStyleSheet(
            f"background: {PALETTE['paper_deep']}; border-right: 1px solid {PALETTE['line']};"
        )
        rail_layout = QVBoxLayout(rail)
        rail_layout.setContentsMargins(28, 32, 24, 28)
        rail_layout.setSpacing(6)

        mark = QLabel("s")
        mark.setFixedSize(48, 48)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        mark.setStyleSheet(
            f"background: {PALETTE['accent']}; color: {PALETTE['card']}; "
            "font-family: Georgia; font-size: 32px; border-radius: 13px;"
        )
        rail_layout.addWidget(mark)
        name = QLabel("Snugger")
        name.setFont(display_font(27))
        rail_layout.addWidget(name)
        tagline = QLabel("A quiet assistant\nfor this laptop.")
        tagline.setObjectName("Muted")
        tagline.setWordWrap(True)
        rail_layout.addWidget(tagline)
        rail_layout.addSpacing(28)

        self.marks = [
            StepMark(1, "You"),
            StepMark(2, "Voice"),
            StepMark(3, "Mind"),
            StepMark(4, "Privacy"),
        ]
        for step in self.marks:
            rail_layout.addWidget(step)
        rail_layout.addStretch(1)
        note = QLabel(
            "Nothing is uploaded by this setup. The microphone stays local until you "
            "ask a question."
        )
        note.setObjectName("Tiny")
        note.setWordWrap(True)
        rail_layout.addWidget(note)
        shell.addWidget(rail)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(40, 34, 40, 26)
        right_layout.setSpacing(16)
        shell.addWidget(right, 1)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._welcome_page())
        self.stack.addWidget(self._voice_page())
        self.stack.addWidget(self._mind_page())
        self.stack.addWidget(self._privacy_page())
        # The privacy step is taller than a 720p laptop screen. Scrolling keeps
        # every toggle reachable instead of clipping the last choice.
        self.stack_scroll = QScrollArea()
        self.stack_scroll.setWidgetResizable(True)
        self.stack_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.stack_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.stack_scroll.setWidget(self.stack)
        self.stack_scroll.verticalScrollBar().setStyleSheet(
            "QScrollBar:vertical { background: transparent; width: 8px; margin: 0; }"
            f"QScrollBar::handle:vertical {{ background: {PALETTE['line']}; "
            "min-height: 30px; border-radius: 4px; }"
            f"QScrollBar::handle:vertical:hover {{ background: {PALETTE['muted']}; }}"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }"
            "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical "
            "{ background: transparent; }"
        )
        right_layout.addWidget(self.stack_scroll, 1)

        footer = QHBoxLayout()
        footer.setSpacing(10)
        self.skip = PillButton("Skip setup", variant="quiet")
        self.skip.clicked.connect(self._skip)
        footer.addWidget(self.skip)
        footer.addStretch(1)
        self.back = PillButton("Back", "chevron-left", "ghost")
        self.back.clicked.connect(self._back)
        footer.addWidget(self.back)
        self.next = PillButton("Continue", "chevron-right", "primary")
        self.next.clicked.connect(self._next)
        footer.addWidget(self.next)
        right_layout.addLayout(footer)

        self._show_step(0)

    # ------------------------------------------------------------------- pages

    def _page(self, kicker: str, title: str, body: str) -> tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        top = QLabel(kicker.upper())
        top.setObjectName("PageKicker")
        top.setFont(kicker_font())
        layout.addWidget(top)
        heading = QLabel(title)
        heading.setObjectName("PageTitle")
        heading.setWordWrap(True)
        layout.addWidget(heading)
        text = QLabel(body)
        text.setObjectName("Muted")
        text.setWordWrap(True)
        layout.addWidget(text)
        layout.addSpacing(10)
        return page, layout

    def _welcome_page(self) -> QWidget:
        page, layout = self._page(
            "Step one",
            "Good to meet you.",
            "Snugger lives on this laptop: it keeps tasks and calendar entries, "
            "reads mail when you connect it, searches your files, and answers in "
            "your own words. It asks before anything that changes the laptop or "
            "sends something.",
        )
        new = QFrame()
        new.setObjectName("FlatCard")
        new_layout = QVBoxLayout(new)
        new_layout.setContentsMargins(12, 10, 12, 10)
        new_layout.setSpacing(4)
        label = QLabel("NEW IN 1.1")
        label.setObjectName("SectionLabel")
        label.setFont(kicker_font())
        new_layout.addWidget(label)
        for icon_name, text in (
            (
                "sparkle",
                "Replies render Markdown, highlight code and carry a copy button.",
            ),
            (
                "paperclip",
                "Attach a PDF, Word file, spreadsheet or image to a question.",
            ),
            (
                "mic",
                "Local voice, live transcription and a floating assistant.",
            ),
            (
                "search",
                "One search box for pages, tasks, mail, notes and files.",
            ),
        ):
            row = QHBoxLayout()
            row.setContentsMargins(0, 1, 0, 1)
            row.setSpacing(8)
            badge = QLabel()
            badge.setPixmap(icons.pixmap(icon_name, PALETTE["accent_dark"], 15))
            badge.setFixedWidth(18)
            row.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
            detail = QLabel(text)
            detail.setObjectName("Muted")
            detail.setWordWrap(True)
            row.addWidget(detail, 1)
            new_layout.addLayout(row)
        layout.addWidget(new)

        layout.addWidget(self._field_label("What should Snugger call you?"))
        self.name = QLineEdit()
        self.name.setPlaceholderText("Your first name")
        self.name.setText(str(self.window.config.get("user_name", "")))
        layout.addWidget(self.name)
        layout.addWidget(self._field_label("Which city are you in? (optional)"))
        self.city = QLineEdit()
        self.city.setPlaceholderText("For weather and local time")
        self.city.setText(str(self.window.config.get("city", "")))
        layout.addWidget(self.city)
        layout.addStretch(1)
        return page

    def _voice_page(self) -> QWidget:
        page, layout = self._page(
            "Step two",
            "Choose a voice.",
            "Speech is generated on this laptop, not sent to a speech service. The "
            "standard build uses the built-in Windows voice; Piper is an optional "
            "owner-only extra.",
        )
        options, using_piper = voice_options(VOICE_NOTES)
        self._using_piper = using_piper
        layout.addWidget(
            self._field_label("Character" if using_piper else "Windows voice")
        )
        self.voice = QComboBox()
        if using_piper:
            current = str(self.window.config.get("voice", VOICE_CHOICES["Alba"]))
        else:
            current = str(self.window.config.get("sapi_voice", ""))
        for voice_id, note in options:
            self.voice.addItem(note, voice_id)
        index = self.voice.findData(current)
        self.voice.setCurrentIndex(index if index >= 0 else 0)
        layout.addWidget(self.voice)

        layout.addWidget(self._field_label("Tone"))
        self.style = QComboBox()
        current_style = str(self.window.config.get("voice_style", "signature"))
        for style_id, note in STYLE_NOTES.items():
            self.style.addItem(note, style_id)
        style_index = self.style.findData(current_style)
        self.style.setCurrentIndex(style_index if style_index >= 0 else 0)
        layout.addWidget(self.style)

        test = PillButton("Hear it", "volume", "ghost")
        test.clicked.connect(self._preview)
        test_row = QHBoxLayout()
        test_row.addWidget(test)
        test_row.addStretch(1)
        layout.addLayout(test_row)

        self.wake = self._toggle(
            "Listen for “Hey Snugger”",
            "A tiny local model keeps an ear out. Turn this off to use the mic button only.",
            bool(self.window.config.get("wake_enabled", True)),
        )
        layout.addWidget(self.wake)
        self.speak = self._toggle(
            "Speak replies aloud",
            "Short answers are read out. Long ones are shortened.",
            bool(self.window.config.get("speak_replies", True)),
        )
        layout.addWidget(self.speak)
        layout.addStretch(1)
        return page

    def _mind_page(self) -> QWidget:
        page, layout = self._page(
            "Step three",
            "Connect the mind.",
            "Choose one provider now, or add several later in Settings. Answers "
            "stream in with Markdown and highlighted code, and you can attach a "
            "local document to a question. The key is sealed with Windows DPAPI for "
            "this account and never appears in the repo, database or logs. You can "
            "skip this step and add a provider later.",
        )
        layout.addWidget(self._field_label("Provider"))
        self.provider = QComboBox()
        for name in PROVIDER_ORDER:
            if name in {"ollama", "custom"}:
                continue
            self.provider.addItem(PROVIDER_LABELS[name], name)
        layout.addWidget(self.provider)

        self.key_label = self._field_label("Gemini API key (optional)")
        layout.addWidget(self.key_label)
        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.EchoMode.Password)
        layout.addWidget(self.api_key)
        self.provider.currentIndexChanged.connect(self._provider_changed)
        self._provider_changed()

        hint = QLabel(
            "No key? Snugger still opens, keeps tasks and calendar entries, and works "
            "with the microphone. Only the conversation needs a provider."
        )
        hint.setObjectName("Tiny")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addStretch(1)
        return page

    def _provider_changed(self) -> None:
        provider = str(self.provider.currentData() or "gemini")
        label = PROVIDER_LABELS.get(provider, provider)
        self.key_label.setText(f"{label} API key (optional)")
        self.api_key.clear()
        self.api_key.setPlaceholderText(
            self.window.config.masked_secret(SECRET_NAMES[provider])
            or KEY_HINTS.get(provider, "Paste your key")
        )

    def _privacy_page(self) -> QWidget:
        page, layout = self._page(
            "Step four",
            "A short list of promises.",
            "These are enforced in the code, not just written here.",
        )
        for icon_name, title, body in (
            (
                "lock",
                "Secrets stay sealed",
                "Keys and passwords are encrypted with Windows DPAPI. The plaintext is never written to disk.",
            ),
            (
                "mic",
                "Voice stays local",
                "Speech recognition runs on this laptop. Only the text you choose to send reaches an AI provider.",
            ),
            (
                "mail",
                "Mail is read-only",
                "Snugger opens the mailbox read-only and uses BODY.PEEK. Reading here does not mark anything read on the server.",
            ),
            (
                "user",
                "Actions need a yes",
                "Sending mail, closing windows and power actions show a confirmation with the exact details first.",
            ),
            (
                "folder",
                "Files stay in reach",
                "Reads are limited to Documents, Desktop, Downloads, Pictures, Videos and Music. Writes go to Documents\\Snugger or Snugger's own data.",
            ),
        ):
            row = QFrame()
            row.setObjectName("FlatCard")
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(12, 9, 12, 9)
            row_layout.setSpacing(10)
            badge = QLabel()
            badge.setPixmap(icons.pixmap(icon_name, PALETTE["accent_dark"], 17))
            badge.setFixedWidth(20)
            row_layout.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
            text = QVBoxLayout()
            text.setContentsMargins(0, 0, 0, 0)
            text.setSpacing(1)
            heading = QLabel(title)
            heading.setStyleSheet("font-weight: 600;")
            text.addWidget(heading)
            detail = QLabel(body)
            detail.setObjectName("Tiny")
            detail.setWordWrap(True)
            text.addWidget(detail)
            row_layout.addLayout(text, 1)
            layout.addWidget(row)

        self.cloud = self._toggle(
            "Allow cloud AI providers",
            "When on, the text you send can go to Gemini, OpenAI, Claude or "
            "OpenRouter. When off, Snugger enters Private mode and only talks to "
            "a model running on this PC.",
            effective_mode(self.window.config) == "cloud",
        )
        layout.addWidget(self.cloud)

        self.strict = self._toggle(
            "Ask before every tool action",
            "Strict mode confirms even small changes. Leave it off to be asked only "
            "before actions that send, delete, close or power something.",
            str(self.window.config.get("confirm_actions", "sensitive")) == "all",
        )
        layout.addWidget(self.strict)

        self.autostart = self._toggle(
            "Start Snugger with Windows",
            "Recommended if you want reminders without opening the app first.",
            bool(self.window.config.get("autostart", False)),
        )
        layout.addWidget(self.autostart)
        layout.addStretch(1)
        return page

    # ----------------------------------------------------------------- helpers

    @staticmethod
    def _field_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("SectionLabel")
        label.setFont(kicker_font())
        return label

    @staticmethod
    def _toggle(title: str, body: str, checked: bool) -> QWidget:
        host = QWidget()
        row = QHBoxLayout(host)
        row.setContentsMargins(0, 3, 0, 3)
        row.setSpacing(16)
        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(1)
        heading = QLabel(title)
        heading.setStyleSheet("font-weight: 600;")
        text.addWidget(heading)
        detail = QLabel(body)
        detail.setObjectName("Tiny")
        detail.setWordWrap(True)
        text.addWidget(detail)
        row.addLayout(text, 1)
        switch = ToggleSwitch(checked)
        switch.setObjectName("OnboardingSwitch")
        row.addWidget(switch, 0, Qt.AlignmentFlag.AlignTop)
        host._switch = switch  # type: ignore[attr-defined]
        return host

    @staticmethod
    def _switch_of(host: QWidget) -> ToggleSwitch:
        return host._switch  # type: ignore[attr-defined]

    def _preview(self) -> None:
        voice_id = str(self.voice.currentData())
        style = str(self.style.currentData())
        values: dict[str, object] = {"voice_style": style, "voice_rate": 1.0}
        if getattr(self, "_using_piper", True):
            values["voice"] = voice_id
        else:
            values["sapi_voice"] = voice_id
        self.window.config.update(values)
        self.window.speaker.say(
            "Hello. I'm Snugger. I'll keep the small things in order and ask before "
            "anything that matters."
        )

    def _show_step(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.stack_scroll.verticalScrollBar().setValue(0)
        for number, mark in enumerate(self.marks):
            mark.set_active(number == index, number < index)
        self.back.setVisible(index > 0)
        self.next.setText("Finish" if index == len(self.marks) - 1 else "Continue")
        if index == 0:
            self.name.setFocus()

    def _back(self) -> None:
        self._show_step(max(0, self.stack.currentIndex() - 1))

    def _next(self) -> None:
        index = self.stack.currentIndex()
        if index < len(self.marks) - 1:
            self._show_step(index + 1)
            return
        self._finish()

    def _finish(self) -> None:
        key = self.api_key.text().strip()
        if key:
            provider = str(self.provider.currentData() or "gemini")
            self.window.config.set_secret(SECRET_NAMES[provider], key)
            self.window.assistant.llm.reset()
        voice_id = str(self.voice.currentData())
        cloud_on = self._switch_of(self.cloud).isChecked()
        values: dict[str, object] = {
            "user_name": self.name.text().strip(),
            "city": self.city.text().strip(),
            "voice_style": str(self.style.currentData()),
            "voice_rate": 1.0,
            "wake_enabled": self._switch_of(self.wake).isChecked(),
            "speak_replies": self._switch_of(self.speak).isChecked(),
            "cloud_enabled": cloud_on,
            "network_mode": "cloud" if cloud_on else "private",
            "confirm_actions": (
                "all" if self._switch_of(self.strict).isChecked() else "sensitive"
            ),
            "onboarding_done": True,
        }
        if getattr(self, "_using_piper", True):
            values["voice"] = voice_id
            values["voice_label"] = str(self.voice.currentText())
        else:
            values["sapi_voice"] = voice_id
            values["voice_label"] = str(self.voice.currentText())
        self.window.config.update(values)
        self.window.set_autostart(self._switch_of(self.autostart).isChecked())
        self.accept()

    def _skip(self) -> None:
        self.window.config.set("onboarding_done", True)
        self.accept()

    def reject(self) -> None:
        # Closing the wizard is a skip, not a reason to greet the same person
        # with the same four pages on every launch.
        if not self.window.config.get("onboarding_done", False):
            self.window.config.set("onboarding_done", True)
        super().reject()
