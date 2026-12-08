"""Settings: the only screen where private things are typed in.

Every secret goes straight into the DPAPI store. The page never writes a key
or password to a log, and it never echoes one back in full.
"""

from __future__ import annotations

import os
import threading
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QSlider,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ... import __version__
from ...diagnostics import collect_diagnostics
from ...knownfolders import documents
from ...llm import (
    DEFAULT_BASE_URLS,
    DEFAULT_MODELS,
    MODEL_PRESETS,
    PROVIDER_KEY_URLS,
    PROVIDER_LABELS,
    PROVIDER_ORDER,
    SECRET_NAMES,
    capability_label,
    fetch_models,
)
from ...mailbox import test_connection
from ...network import MODE_DESCRIPTIONS, MODE_LABELS, MODES, effective_mode
from ...voice.audio import input_devices, output_devices
from ...voice.tts import STYLE_PRESETS, VOICE_CHOICES, voice_options
from ..theme import (
    PALETTE,
    THEME_LABELS,
    display_font,
    kicker_font,
    normalise_theme,
)
from ..utils import clear_layout, scroll_page
from ..widgets import (
    Card,
    ConfirmDialog,
    IconButton,
    PageHeader,
    PillButton,
    ToggleSwitch,
)

VOICE_NOTES = {
    "en_GB-alba-medium": "Alba · British, low and even",
    "en_US-lessac-medium": "Lessac · American, clear and neutral",
    "en_US-amy-medium": "Amy · American, light and quick",
    "en_US-ryan-high": "Ryan · American, deeper and slower",
}

STYLE_NOTES = {
    "signature": "Signature · low, unhurried and close",
    "warm": "Warm · softer edges, a little air",
    "natural": "Natural · closest to the raw model",
    "bright": "Bright · quicker, lighter",
    "deep": "Deep · slower, darker",
}

WAKE_SENSITIVITY_NOTES = {
    "high": "High · catches softer speech in a quiet room",
    "balanced": "Balanced · the everyday default",
    "strict": "Strict · ignores more background noise",
}

DEPTH_CHOICES = [
    ("adaptive", "Adaptive · match the length to the question"),
    ("detailed", "Detailed · complete answers, steps, examples and checks"),
    ("balanced", "Balanced · complete but skips side topics"),
    ("concise", "Concise · only the answer and the minimum explanation"),
]

TEMPERATURE_CHOICES = [
    ("0.2", "Precise · 0.2"),
    ("0.4", "Steady · 0.4"),
    ("0.6", "Balanced · 0.6"),
    ("0.8", "Lively · 0.8"),
    ("1.0", "Creative · 1.0"),
]

REASONING_CHOICES = [
    ("auto", "Automatic · let the model decide"),
    ("none", "Lowest · fastest, least reasoning"),
    ("low", "Low · a little thinking"),
    ("medium", "Medium · balanced thinking"),
    ("high", "High · hardest problems, slower"),
]

OPENAI_API_CHOICES = [
    ("chat", "Chat Completions · broadly compatible"),
    ("responses", "Responses API · recommended for new OpenAI models"),
]

PROVIDER_NOTES = {
    "gemini": "Uses a Google AI Studio key. It is separate from a Gemini app subscription.",
    "openai": (
        "A ChatGPT subscription does not include API access. Create a key at "
        "platform.openai.com/api-keys; API usage is billed separately. "
        "GPT-6.2 Astra is in the Preset list below."
    ),
    "anthropic": "Create a Claude API key in the Anthropic Console. A Claude app plan is separate.",
    "openrouter": "One OpenRouter key can reach many hosted models, including OpenAI and Anthropic models.",
    "xai": "An xAI API key reaches Grok models directly. A consumer subscription is separate.",
    "deepseek": "A DeepSeek API key reaches the chat and reasoner models. Usage is billed separately.",
    "mistral": "A Mistral API key reaches its hosted models and Codestral. Model names can be fetched below.",
    "groq": "Groq hosts open models on fast inference hardware. Model names can be fetched below.",
    "ollama": "Local models run on this laptop. No key and no cloud request are needed.",
    "custom": "Any OpenAI-compatible server. Keep the base URL local if you want no cloud traffic.",
}

KEY_REQUIRED = {
    "gemini", "openai", "anthropic", "openrouter",
    "xai", "deepseek", "mistral", "groq",
}
MODEL_SETTINGS = {
    "gemini": "llm_model",
    "openai": "openai_model",
    "anthropic": "anthropic_model",
    "openrouter": "openrouter_model",
    "xai": "xai_model",
    "deepseek": "deepseek_model",
    "mistral": "mistral_model",
    "groq": "groq_model",
    "ollama": "ollama_model",
    "custom": "custom_model",
}
BASE_SETTINGS = {
    "openai": "openai_base_url",
    "anthropic": "anthropic_base_url",
    "openrouter": "openrouter_base_url",
    "xai": "xai_base_url",
    "deepseek": "deepseek_base_url",
    "mistral": "mistral_base_url",
    "groq": "groq_base_url",
    "ollama": "ollama_base_url",
    "custom": "custom_base_url",
}
KEY_HINTS = {
    "gemini": "Paste a key from aistudio.google.com/apikey",
    "openai": "Paste a key from platform.openai.com/api-keys",
    "anthropic": "Paste a key from console.anthropic.com",
    "openrouter": "Paste a key from openrouter.ai/keys",
    "xai": "Paste a key from console.x.ai",
    "deepseek": "Paste a key from platform.deepseek.com/api_keys",
    "mistral": "Paste a key from console.mistral.ai/api-keys",
    "groq": "Paste a key from console.groq.com/keys",
    "ollama": "Optional for a local server",
    "custom": "Optional if your endpoint needs no key",
}


class MemoryDialog(QDialog):
    """Add or edit one saved fact without touching the rest."""

    def __init__(
        self,
        key: str = "",
        value: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit saved fact" if key else "Add saved fact")
        self.setModal(True)
        self.resize(560, 360)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(10)
        heading = QLabel("Edit saved fact" if key else "Add saved fact")
        heading.setFont(display_font(20))
        layout.addWidget(heading)
        hint = QLabel(
            "Keep the label short. Saved facts are only added to a request when "
            "their words overlap what you asked."
        )
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addWidget(QLabel("Label"))
        self.key = QLineEdit(key)
        self.key.setPlaceholderText("e.g. coffee order")
        layout.addWidget(self.key)
        layout.addWidget(QLabel("Fact"))
        self.value = QTextEdit()
        self.value.setAcceptRichText(False)
        self.value.setPlainText(value)
        self.value.setPlaceholderText("e.g. Black, one sugar")
        layout.addWidget(self.value, 1)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = PillButton("Cancel", variant="ghost")
        save = PillButton("Save", "check", "primary")
        cancel.clicked.connect(self.reject)
        save.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        layout.addLayout(buttons)

    def values(self) -> tuple[str, str]:
        return self.key.text().strip(), self.value.toPlainText().strip()


class SettingsPage(QWidget):
    mail_tested = Signal(bool, str)
    provider_tested = Signal(bool, str, list)

    def __init__(self, window) -> None:
        super().__init__(window)
        self.window = window
        self._loading = True
        self._search_entries: list[Card] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll, _content, layout = scroll_page()
        self.scroll = scroll
        outer.addWidget(scroll)

        self.header = PageHeader(
            "Settings",
            "Settings",
            "The quiet controls: who you are, how Snugger sounds, and what it may touch.",
        )
        self.saved = QLabel("")
        self.saved.setObjectName("Success")
        self.header.add_action(self.saved)
        layout.addWidget(self.header)

        self.search = QLineEdit()
        self.search.setPlaceholderText(
            "Search settings — try “theme”, “voice”, “mail” or “privacy”"
        )
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(560)
        self.search.setAccessibleName("Search settings")
        self.search.textChanged.connect(self._filter_settings)
        layout.addWidget(self.search)
        self.no_matches = QLabel(
            "No setting matches that. Try “theme”, “voice”, “mail”, “privacy” "
            "or “key”."
        )
        self.no_matches.setObjectName("Muted")
        self.no_matches.setWordWrap(True)
        self.no_matches.hide()
        layout.addWidget(self.no_matches)

        layout.addWidget(self._build_you())
        self.appearance_card = self._build_appearance()
        layout.addWidget(self.appearance_card)
        layout.addWidget(self._build_voice())
        self.intelligence_card = self._build_intelligence()
        layout.addWidget(self.intelligence_card)
        layout.addWidget(self._build_mail())
        layout.addWidget(self._build_permissions())
        layout.addWidget(self._build_privacy())
        layout.addWidget(self._build_memory())
        layout.addWidget(self._build_about())
        layout.addStretch(1)
        self._search_shortcut = QShortcut(QKeySequence("Ctrl+F"), self)
        self._search_shortcut.setContext(
            Qt.ShortcutContext.WidgetWithChildrenShortcut
        )
        self._search_shortcut.activated.connect(self._focus_search)

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(1200)
        self._save_timer.timeout.connect(lambda: self.saved.setText(""))
        self.mail_tested.connect(self._on_mail_tested)
        self.provider_tested.connect(self._on_provider_tested)
        self._loading = False

    # ------------------------------------------------------------------ pieces

    def _card(self, title: str, subtitle: str = "") -> tuple[Card, QVBoxLayout]:
        card = Card()
        self._search_entries.append(card)
        heading = QLabel(title)
        heading.setObjectName("CardTitle")
        card.body.addWidget(heading)
        if subtitle:
            sub = QLabel(subtitle)
            sub.setObjectName("Muted")
            sub.setWordWrap(True)
            card.body.addWidget(sub)
        body = QVBoxLayout()
        body.setContentsMargins(0, 2, 0, 0)
        body.setSpacing(10)
        card.body.addLayout(body)
        return card, body

    def _label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("SectionLabel")
        label.setFont(kicker_font())
        return label

    def _line(
        self,
        label: str,
        value: str,
        placeholder: str = "",
        password: bool = False,
    ) -> tuple[QWidget, QLineEdit]:
        host = QWidget()
        box = QVBoxLayout(host)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(4)
        box.addWidget(self._label(label))
        field = QLineEdit()
        field.setText(value)
        field.setPlaceholderText(placeholder)
        if password:
            field.setEchoMode(QLineEdit.EchoMode.Password)
        box.addWidget(field)
        return host, field

    def _toggle_row(
        self,
        title: str,
        description: str,
        checked: bool,
    ) -> tuple[QWidget, ToggleSwitch]:
        host = QWidget()
        row = QHBoxLayout(host)
        row.setContentsMargins(0, 2, 0, 2)
        row.setSpacing(16)
        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(1)
        title_label = QLabel(title)
        title_label.setStyleSheet("font-weight: 600;")
        text.addWidget(title_label)
        body = QLabel(description)
        body.setObjectName("Muted")
        body.setWordWrap(True)
        text.addWidget(body)
        row.addLayout(text, 1)
        switch = ToggleSwitch(checked)
        switch.setAccessibleName(title)
        row.addWidget(switch, 0, Qt.AlignmentFlag.AlignTop)
        return host, switch

    def _flash_saved(self, message: str = "Saved") -> None:
        self.saved.setText(message)
        self._save_timer.start()

    def _focus_search(self) -> None:
        self.search.setFocus()
        self.search.selectAll()

    def _filter_settings(self, query: str) -> None:
        words = [word for word in str(query).lower().split() if word]
        visible = 0
        for card in self._search_entries:
            text = self._card_search_text(card)
            show = not words or all(word in text for word in words)
            card.setVisible(show)
            visible += int(show)
        self.no_matches.setVisible(bool(words) and visible == 0)
        if words:
            self.scroll.verticalScrollBar().setValue(0)

    @staticmethod
    def _card_search_text(card: Card) -> str:
        parts: list[str] = []
        for widget in card.findChildren(QWidget):
            text = getattr(widget, "text", None)
            if callable(text):
                try:
                    value = text()
                except TypeError:
                    value = ""
                if isinstance(value, str):
                    parts.append(value)
            if isinstance(widget, QComboBox):
                parts.extend(
                    widget.itemText(index) for index in range(widget.count())
                )
            elif isinstance(widget, QLineEdit):
                parts.append(widget.placeholderText())
                if widget.text():
                    parts.append(widget.text())
        return " ".join(parts).lower()

    def _save_theme(self) -> None:
        if self._loading:
            return
        key = normalise_theme(str(self.theme.currentData() or "paper"))
        if key == normalise_theme(str(self.window.config.get("theme", "paper"))):
            return
        self._flash_saved("Changing theme…")
        QTimer.singleShot(0, lambda: self._apply_theme(key))

    def _apply_theme(self, key: str) -> None:
        if self.window.apply_theme(key):
            return
        # The window refused (usually because a reply is running). Put the
        # selector back where the saved setting says it should be.
        self._loading = True
        try:
            index = self.theme.findData(
                normalise_theme(str(self.window.config.get("theme", "paper")))
            )
            self.theme.setCurrentIndex(index if index >= 0 else 0)
        finally:
            self._loading = False

    # ------------------------------------------------------------------- build

    def _build_you(self) -> Card:
        card, body = self._card(
            "You",
            "Used in the greeting and in the private context Snugger keeps.",
        )
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        name_wrap, self.name = self._line("Name", str(self.window.config.get("user_name", "")), "What should Snugger call you?")
        city_wrap, self.city = self._line("City", str(self.window.config.get("city", "")), "For weather and local time")
        grid.addWidget(name_wrap, 0, 0)
        grid.addWidget(city_wrap, 0, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        body.addLayout(grid)
        self.name.editingFinished.connect(self._save_person)
        self.city.editingFinished.connect(self._save_person)
        return card

    def _build_appearance(self) -> Card:
        card, body = self._card(
            "Appearance",
            "Two faces of the same room. Paper is the original cream and "
            "terracotta; Midnight keeps the warmth on dark paper.",
        )
        body.addWidget(self._label("Theme"))
        self.theme = QComboBox()
        self.theme.setAccessibleName("Interface theme")
        for key, label in THEME_LABELS.items():
            self.theme.addItem(label, key)
        index = self.theme.findData(
            normalise_theme(str(self.window.config.get("theme", "paper")))
        )
        self.theme.setCurrentIndex(index if index >= 0 else 0)
        self.theme.currentIndexChanged.connect(self._save_theme)
        body.addWidget(self.theme)
        note = QLabel(
            "The window redraws in place, keeping the conversation, draft and "
            "attachments you have open. No restart is needed."
        )
        note.setObjectName("Muted")
        note.setWordWrap(True)
        body.addWidget(note)
        keys = QLabel(
            "Keyboard · Ctrl+N new conversation · Ctrl+, Settings · "
            "Ctrl+Shift+A Activity · Ctrl+K search · Ctrl+Space listen · "
            "Esc stops a reply or speech."
        )
        keys.setObjectName("Tiny")
        keys.setWordWrap(True)
        body.addWidget(keys)
        return card

    def _build_voice(self) -> Card:
        card, body = self._card(
            "Voice",
            "The wake phrase is “Hey Snugger”. Speech is synthesized on this laptop.",
        )
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)

        voice_wrap = QWidget()
        voice_box = QVBoxLayout(voice_wrap)
        voice_box.setContentsMargins(0, 0, 0, 0)
        voice_box.setSpacing(4)
        options, using_piper = voice_options(VOICE_NOTES)
        self._using_piper = using_piper
        voice_box.addWidget(
            self._label("Character" if using_piper else "Windows voice")
        )
        self.voice = QComboBox()
        if using_piper:
            current_voice = str(
                self.window.config.get("voice", VOICE_CHOICES["Alba"])
            )
        else:
            current_voice = str(self.window.config.get("sapi_voice", ""))
        for voice_id, note in options:
            self.voice.addItem(note, voice_id)
        index = self.voice.findData(current_voice)
        self.voice.setCurrentIndex(index if index >= 0 else 0)
        voice_box.addWidget(self.voice)
        grid.addWidget(voice_wrap, 0, 0)

        style_wrap = QWidget()
        style_box = QVBoxLayout(style_wrap)
        style_box.setContentsMargins(0, 0, 0, 0)
        style_box.setSpacing(4)
        style_box.addWidget(self._label("Tone"))
        self.style = QComboBox()
        current_style = str(self.window.config.get("voice_style", "signature"))
        for style_id, note in STYLE_NOTES.items():
            self.style.addItem(note, style_id)
        style_index = self.style.findData(current_style)
        self.style.setCurrentIndex(style_index if style_index >= 0 else 0)
        style_box.addWidget(self.style)
        grid.addWidget(style_wrap, 0, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        body.addLayout(grid)

        pace = QWidget()
        pace_row = QHBoxLayout(pace)
        pace_row.setContentsMargins(0, 0, 0, 0)
        pace_row.setSpacing(10)
        self.rate_label = QLabel("Pace")
        self.rate_label.setObjectName("SectionLabel")
        self.rate_label.setFont(kicker_font())
        self.rate_value = QLabel("")
        self.rate_value.setObjectName("Tiny")
        self.rate = QSlider(Qt.Orientation.Horizontal)
        self.rate.setRange(85, 115)
        self.rate.setValue(int(round(float(self.window.config.get("voice_rate", 1.0)) * 100)))
        self.rate.valueChanged.connect(self._rate_changed)
        self.rate.sliderReleased.connect(self._save_voice)
        pace_row.addWidget(self.rate_label)
        pace_row.addWidget(self.rate, 1)
        pace_row.addWidget(self.rate_value)
        body.addWidget(pace)
        self._rate_changed(self.rate.value())

        sense_row = QWidget()
        sense_layout = QHBoxLayout(sense_row)
        sense_layout.setContentsMargins(0, 0, 0, 0)
        sense_layout.setSpacing(10)
        sense_label = self._label("Wake sensitivity")
        self.wake_sensitivity = QComboBox()
        current_sensitivity = str(
            self.window.config.get("wake_sensitivity", "balanced")
        )
        for sense_id, note in WAKE_SENSITIVITY_NOTES.items():
            self.wake_sensitivity.addItem(note, sense_id)
        sense_index = self.wake_sensitivity.findData(current_sensitivity)
        self.wake_sensitivity.setCurrentIndex(sense_index if sense_index >= 0 else 1)
        sense_layout.addWidget(sense_label)
        sense_layout.addWidget(self.wake_sensitivity, 1)
        body.addWidget(sense_row)

        devices = QGridLayout()
        devices.setHorizontalSpacing(12)
        devices.setVerticalSpacing(4)
        devices.addWidget(self._label("Microphone"), 0, 0)
        devices.addWidget(self._label("Speaker"), 0, 1)
        self.input_device = QComboBox()
        self.output_device = QComboBox()
        self.input_device.addItem("System default", "")
        self.output_device.addItem("System default", "")
        for device in input_devices():
            self.input_device.addItem(f"{device.name}", device.index)
        for device in output_devices():
            self.output_device.addItem(f"{device.name}", device.index)
        self._select_device(
            self.input_device, self.window.config.get("input_device", "")
        )
        self._select_device(
            self.output_device, self.window.config.get("output_device", "")
        )
        devices.addWidget(self.input_device, 1, 0)
        devices.addWidget(self.output_device, 1, 1)
        devices.setColumnStretch(0, 1)
        devices.setColumnStretch(1, 1)
        body.addLayout(devices)
        device_actions = QHBoxLayout()
        refresh_devices = PillButton("Refresh device list", "refresh", "quiet")
        refresh_devices.clicked.connect(self._refresh_devices)
        device_actions.addWidget(refresh_devices)
        device_actions.addStretch(1)
        body.addLayout(device_actions)

        self.voice.currentIndexChanged.connect(self._save_voice)
        self.style.currentIndexChanged.connect(self._save_voice)
        self.wake_sensitivity.currentIndexChanged.connect(self._save_voice)
        self.input_device.currentIndexChanged.connect(self._save_voice)
        self.output_device.currentIndexChanged.connect(self._save_voice)

        speak_row, self.speak_toggle = self._toggle_row(
            "Read replies aloud",
            "Snugger speaks the short version of each answer. You can still mute it from the tray.",
            bool(self.window.config.get("speak_replies", True)),
        )
        self.speak_toggle.toggled.connect(self._save_voice)
        body.addWidget(speak_row)

        wake_row, self.wake_toggle = self._toggle_row(
            "Listen for the wake phrase",
            "A tiny local model listens for “Hey Snugger”. Audio never leaves the laptop.",
            bool(self.window.config.get("wake_enabled", True)),
        )
        self.wake_toggle.toggled.connect(self._save_wake)
        body.addWidget(wake_row)

        noise_row, self.noise_toggle = self._toggle_row(
            "Clean up background noise",
            "A local filter removes steady fan and desk noise before transcription. "
            "It never sends audio anywhere.",
            bool(self.window.config.get("noise_suppression", True)),
        )
        self.noise_toggle.toggled.connect(self._save_voice)
        body.addWidget(noise_row)

        live_row, self.live_toggle = self._toggle_row(
            "Show words while I speak",
            "A lightweight partial transcript appears during recording. The final "
            "answer always uses a full second pass.",
            bool(self.window.config.get("live_transcription", True)),
        )
        self.live_toggle.toggled.connect(self._save_voice)
        body.addWidget(live_row)

        follow_row, self.followup_toggle = self._toggle_row(
            "Keep a spoken conversation going",
            "After a spoken answer, Snugger listens once more without the wake "
            "phrase. A typed message or the Stop control ends the loop.",
            bool(self.window.config.get("voice_followup", False)),
        )
        self.followup_toggle.toggled.connect(self._save_voice)
        body.addWidget(follow_row)

        self.voice_preview_text = QLineEdit()
        self.voice_preview_text.setMaxLength(240)
        self.voice_preview_text.setPlaceholderText("Optional text for the voice preview")
        self.voice_preview_text.setAccessibleName("Voice preview text")
        self.voice_preview_text.returnPressed.connect(self._preview_voice)
        body.addWidget(self.voice_preview_text)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        preview = PillButton("Preview voice", "volume", "ghost")
        preview.clicked.connect(self._preview_voice)
        floating = PillButton("Floating assistant", "chat", "ghost")
        floating.clicked.connect(self.window.toggle_floating_assistant)
        self.floating_button = floating
        self.voice_status = QLabel("")
        self.voice_status.setObjectName("Tiny")
        if not using_piper:
            self.voice_status.setText(
                "Pace changes speaking speed. Tone also changes pitch on "
                "Windows voices that support it."
            )
        actions.addWidget(preview)
        actions.addWidget(floating)
        actions.addWidget(self.voice_status, 1)
        body.addLayout(actions)
        return card

    def _build_intelligence(self) -> Card:
        card, body = self._card(
            "Intelligence",
            "A pinned provider is used alone. Automatic fallback is a separate "
            "choice because it sends the same conversation to another provider. "
            "Keys are encrypted for this Windows account.",
        )

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(4)

        pref_wrap = QWidget()
        pref_box = QVBoxLayout(pref_wrap)
        pref_box.setContentsMargins(0, 0, 0, 0)
        pref_box.setSpacing(4)
        pref_box.addWidget(self._label("Preference"))
        self.provider_pref = QComboBox()
        self.provider_pref.addItem("Auto · use every connected provider", "auto")
        for name in PROVIDER_ORDER:
            self.provider_pref.addItem(PROVIDER_LABELS[name], name)
        pref_box.addWidget(self.provider_pref)
        grid.addWidget(pref_wrap, 0, 0)

        edit_wrap = QWidget()
        edit_box = QVBoxLayout(edit_wrap)
        edit_box.setContentsMargins(0, 0, 0, 0)
        edit_box.setSpacing(4)
        edit_box.addWidget(self._label("Set up a provider"))
        self.provider_edit = QComboBox()
        for name in PROVIDER_ORDER:
            self.provider_edit.addItem(PROVIDER_LABELS[name], name)
        edit_box.addWidget(self.provider_edit)
        grid.addWidget(edit_wrap, 0, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        body.addLayout(grid)

        fallback_row, self.fallback_toggle = self._toggle_row(
            "Try another provider if the pinned one fails",
            "Off by default. When on, a failed request may send the same "
            "conversation, saved facts and tool results to the next configured "
            "provider. Turn it on only if you are comfortable with that.",
            bool(self.window.config.get("allow_provider_fallback", False)),
        )
        self.fallback_toggle.toggled.connect(self._save_provider_fallback)
        body.addWidget(fallback_row)

        depth_wrap = QWidget()
        depth_box = QVBoxLayout(depth_wrap)
        depth_box.setContentsMargins(0, 0, 0, 0)
        depth_box.setSpacing(4)
        depth_box.addWidget(self._label("Answer depth"))
        self.depth = QComboBox()
        for value, label in DEPTH_CHOICES:
            self.depth.addItem(label, value)
        index = self.depth.findData(
            str(self.window.config.get("answer_depth", "detailed"))
        )
        self.depth.setCurrentIndex(index if index >= 0 else 0)
        self.depth.currentIndexChanged.connect(self._save_depth)
        depth_box.addWidget(self.depth)
        body.addWidget(depth_wrap)

        generation = QGridLayout()
        generation.setHorizontalSpacing(12)
        generation.setVerticalSpacing(4)

        temp_wrap = QWidget()
        temp_box = QVBoxLayout(temp_wrap)
        temp_box.setContentsMargins(0, 0, 0, 0)
        temp_box.setSpacing(4)
        temp_box.addWidget(self._label("Temperature"))
        self.temperature = QComboBox()
        for value, label in TEMPERATURE_CHOICES:
            self.temperature.addItem(label, value)
        index = self.temperature.findData(
            str(self.window.config.get("temperature", 0.6))
        )
        self.temperature.setCurrentIndex(index if index >= 0 else 2)
        self.temperature.currentIndexChanged.connect(self._save_generation)
        temp_box.addWidget(self.temperature)
        generation.addWidget(temp_wrap, 0, 0)

        reason_wrap = QWidget()
        reason_box = QVBoxLayout(reason_wrap)
        reason_box.setContentsMargins(0, 0, 0, 0)
        reason_box.setSpacing(4)
        reason_box.addWidget(self._label("Reasoning effort"))
        self.reasoning = QComboBox()
        for value, label in REASONING_CHOICES:
            self.reasoning.addItem(label, value)
        index = self.reasoning.findData(
            str(self.window.config.get("reasoning_effort", "auto"))
        )
        self.reasoning.setCurrentIndex(index if index >= 0 else 0)
        self.reasoning.currentIndexChanged.connect(self._save_generation)
        reason_box.addWidget(self.reasoning)
        generation.addWidget(reason_wrap, 0, 1)

        tokens_wrap = QWidget()
        tokens_box = QVBoxLayout(tokens_wrap)
        tokens_box.setContentsMargins(0, 0, 0, 0)
        tokens_box.setSpacing(4)
        tokens_box.addWidget(self._label("Output token ceiling"))
        self.max_tokens = QLineEdit()
        configured_tokens = int(self.window.config.get("max_output_tokens", 0) or 0)
        self.max_tokens.setText(str(configured_tokens) if configured_tokens else "")
        self.max_tokens.setPlaceholderText("Automatic · from answer depth")
        self.max_tokens.editingFinished.connect(self._save_generation)
        tokens_box.addWidget(self.max_tokens)
        generation.addWidget(tokens_wrap, 0, 2)
        generation.setColumnStretch(0, 1)
        generation.setColumnStretch(1, 1)
        generation.setColumnStretch(2, 1)
        body.addLayout(generation)

        openai_wrap = QWidget()
        openai_box = QVBoxLayout(openai_wrap)
        openai_box.setContentsMargins(0, 0, 0, 0)
        openai_box.setSpacing(4)
        openai_box.addWidget(self._label("OpenAI API"))
        self.openai_api = QComboBox()
        for value, label in OPENAI_API_CHOICES:
            self.openai_api.addItem(label, value)
        index = self.openai_api.findData(
            str(self.window.config.get("openai_api", "chat"))
        )
        self.openai_api.setCurrentIndex(index if index >= 0 else 0)
        self.openai_api.currentIndexChanged.connect(self._save_generation)
        openai_box.addWidget(self.openai_api)
        self.openai_api_wrap = openai_wrap
        body.addWidget(openai_wrap)

        meta_row, self.meta_toggle = self._toggle_row(
            "Show model and usage under replies",
            "Adds the answering model, token count, latency and an estimated "
            "cost when the price is known. The estimate is not a bill.",
            bool(self.window.config.get("show_reply_meta", True)),
        )
        self.meta_toggle.toggled.connect(self._save_reply_display)
        body.addWidget(meta_row)

        stream_row, self.stream_toggle = self._toggle_row(
            "Stream answers as they are written",
            "Shows text as the model produces it. Turn this off if a provider "
            "streams badly; answers will appear all at once instead.",
            bool(self.window.config.get("stream_replies", True)),
        )
        self.stream_toggle.toggled.connect(self._save_reply_display)
        body.addWidget(stream_row)

        key_wrap = QWidget()
        key_box = QVBoxLayout(key_wrap)
        key_box.setContentsMargins(0, 0, 0, 0)
        key_box.setSpacing(4)
        self.key_label = self._label("API key")
        key_box.addWidget(self.key_label)
        self.key_link = QLabel("")
        self.key_link.setObjectName("Tiny")
        self.key_link.setOpenExternalLinks(True)
        self.key_link.setTextFormat(Qt.TextFormat.RichText)
        self.key_link.setWordWrap(True)
        key_box.addWidget(self.key_link)
        key_row = QHBoxLayout()
        key_row.setSpacing(8)
        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.EchoMode.Password)
        key_row.addWidget(self.api_key, 1)
        self.save_provider = PillButton("Save provider", "check", "primary")
        self.save_provider.clicked.connect(self._save_provider)
        key_row.addWidget(self.save_provider)
        self.remove_key = PillButton("Remove key", "trash", "danger")
        self.remove_key.clicked.connect(self._remove_key)
        key_row.addWidget(self.remove_key)
        key_box.addLayout(key_row)
        body.addWidget(key_wrap)

        details = QGridLayout()
        details.setHorizontalSpacing(12)
        details.setVerticalSpacing(4)
        model_wrap = QWidget()
        model_box = QVBoxLayout(model_wrap)
        model_box.setContentsMargins(0, 0, 0, 0)
        model_box.setSpacing(4)
        model_box.addWidget(self._label("Model preset"))
        self.model_preset = QComboBox()
        self.model_preset.currentIndexChanged.connect(self._apply_model_preset)
        model_box.addWidget(self.model_preset)
        model_box.addWidget(self._label("Model"))
        self.model_field = QLineEdit()
        model_box.addWidget(self.model_field)
        details.addWidget(model_wrap, 0, 0)

        base_wrap = QWidget()
        base_box = QVBoxLayout(base_wrap)
        base_box.setContentsMargins(0, 0, 0, 0)
        base_box.setSpacing(4)
        self.base_label = self._label("Base URL")
        base_box.addWidget(self.base_label)
        self.base_url = QLineEdit()
        base_box.addWidget(self.base_url)
        details.addWidget(base_wrap, 0, 1)
        details.setColumnStretch(0, 1)
        details.setColumnStretch(1, 1)
        body.addLayout(details)

        catalogue_wrap = QWidget()
        catalogue_box = QVBoxLayout(catalogue_wrap)
        catalogue_box.setContentsMargins(0, 0, 0, 0)
        catalogue_box.setSpacing(4)
        catalogue_box.addWidget(self._label("Model catalogue"))
        self.model_search = QLineEdit()
        self.model_search.setPlaceholderText(
            "Search by model name or capability, then click a result"
        )
        self.model_search.textChanged.connect(self._filter_catalogue)
        catalogue_box.addWidget(self.model_search)
        self.model_catalogue = QListWidget()
        self.model_catalogue.setFixedHeight(118)
        self.model_catalogue.itemClicked.connect(self._pick_catalogue_model)
        catalogue_box.addWidget(self.model_catalogue)
        body.addWidget(catalogue_wrap)

        test_row = QHBoxLayout()
        test_row.setSpacing(8)
        self.test_provider = PillButton("Test key and fetch models", "refresh", "ghost")
        self.test_provider.clicked.connect(self._test_provider)
        self.provider_test_status = QLabel("")
        self.provider_test_status.setObjectName("Tiny")
        self.provider_test_status.setWordWrap(True)
        test_row.addWidget(self.test_provider)
        test_row.addWidget(self.provider_test_status, 1)
        body.addLayout(test_row)

        self.provider_note = QLabel("")
        self.provider_note.setObjectName("Tiny")
        self.provider_note.setWordWrap(True)
        body.addWidget(self.provider_note)

        self.key_status = QLabel("")
        self.key_status.setObjectName("Tiny")
        self.key_status.setWordWrap(True)
        body.addWidget(self.key_status)

        mission_grid = QGridLayout()
        mission_grid.setHorizontalSpacing(12)
        mission_grid.setVerticalSpacing(4)
        tasks_wrap = QWidget()
        tasks_box = QVBoxLayout(tasks_wrap)
        tasks_box.setContentsMargins(0, 0, 0, 0)
        tasks_box.setSpacing(4)
        tasks_box.addWidget(self._label("Deep-task steps"))
        self.mission_tasks = QSpinBox()
        self.mission_tasks.setRange(1, 10)
        self.mission_tasks.setValue(
            max(1, min(10, int(self.window.config.get("mission_max_tasks", 6) or 6)))
        )
        tasks_box.addWidget(self.mission_tasks)
        mission_grid.addWidget(tasks_wrap, 0, 0)
        calls_wrap = QWidget()
        calls_box = QVBoxLayout(calls_wrap)
        calls_box.setContentsMargins(0, 0, 0, 0)
        calls_box.setSpacing(4)
        calls_box.addWidget(self._label("Model calls per run"))
        self.mission_calls = QSpinBox()
        self.mission_calls.setRange(6, 40)
        self.mission_calls.setValue(
            max(6, min(40, int(self.window.config.get("mission_max_calls", 24) or 24)))
        )
        calls_box.addWidget(self.mission_calls)
        mission_grid.addWidget(calls_wrap, 0, 1)
        mission_grid.setColumnStretch(0, 1)
        mission_grid.setColumnStretch(1, 1)
        body.addLayout(mission_grid)
        mission_actions = QHBoxLayout()
        mission_actions.setSpacing(8)
        save_mission = PillButton("Save deep-task limits", "check", "ghost")
        save_mission.clicked.connect(self._save_mission_budgets)
        mission_actions.addWidget(save_mission)
        mission_note = QLabel(
            "Limits apply to each run. A stopped or interrupted run can resume "
            "within a fresh budget."
        )
        mission_note.setObjectName("Tiny")
        mission_note.setWordWrap(True)
        mission_actions.addWidget(mission_note, 1)
        body.addLayout(mission_actions)

        note = QLabel(
            "Snugger sends only the conversation and the tool results a request "
            "needs. Mail bodies and file contents travel only when a tool call "
            "requires them. Local models stay on this laptop. Turn cloud providers "
            "off in Permissions if you want local-only chat."
        )
        note.setObjectName("Tiny")
        note.setWordWrap(True)
        body.addWidget(note)

        configured = str(self.window.config.get("llm_provider", "auto"))
        index = self.provider_pref.findData(configured)
        self.provider_pref.setCurrentIndex(index if index >= 0 else 0)
        preferred = configured if configured in PROVIDER_ORDER else "gemini"
        edit_index = self.provider_edit.findData(preferred)
        self.provider_edit.setCurrentIndex(edit_index if edit_index >= 0 else 0)

        self.provider_pref.currentIndexChanged.connect(self._save_provider_pref)
        self.provider_edit.currentIndexChanged.connect(self._load_provider_fields)
        self._load_provider_fields()
        self._refresh_key_status()
        return card

    def _build_mail(self) -> Card:
        card, body = self._card(
            "Email",
            "Read-only over IMAP. Sending stays off until you turn it on and confirm each message.",
        )
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        address_wrap, self.email_address = self._line(
            "Address", str(self.window.config.get("email_address", "")), "you@gmail.com"
        )
        grid.addWidget(address_wrap, 0, 0)
        password_wrap, self.email_password = self._line(
            "App password",
            "",
            self.window.config.masked_secret("email_password") or "16-character app password",
            password=True,
        )
        grid.addWidget(password_wrap, 0, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        body.addLayout(grid)

        servers = QGridLayout()
        servers.setHorizontalSpacing(12)
        servers.setVerticalSpacing(8)
        imap_wrap, self.imap_host = self._line(
            "IMAP server", str(self.window.config.get("email_host", "imap.gmail.com"))
        )
        servers.addWidget(imap_wrap, 0, 0)
        imap_port_wrap, self.imap_port = self._line(
            "IMAP port", str(self.window.config.get("email_port", 993))
        )
        servers.addWidget(imap_port_wrap, 0, 1)
        smtp_wrap, self.smtp_host = self._line(
            "SMTP server", str(self.window.config.get("smtp_host", "smtp.gmail.com"))
        )
        servers.addWidget(smtp_wrap, 0, 2)
        smtp_port_wrap, self.smtp_port = self._line(
            "SMTP port", str(self.window.config.get("smtp_port", 587))
        )
        servers.addWidget(smtp_port_wrap, 0, 3)
        for column in range(4):
            servers.setColumnStretch(column, 1)
        body.addLayout(servers)

        folder_wrap, self.email_folder = self._line(
            "Folder", str(self.window.config.get("email_folder", "INBOX")), "INBOX"
        )
        body.addWidget(folder_wrap)

        send_row, self.send_toggle = self._toggle_row(
            "Allow sending",
            "Adds a second confirmation for every outgoing message. Leave it off if you only read mail here.",
            bool(self.window.config.get("allow_send_email", False)),
        )
        self.send_toggle.toggled.connect(self._toggle_send)
        body.addWidget(send_row)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        save = PillButton("Save email settings", "check", "primary")
        save.clicked.connect(lambda: self._save_mail(True))
        test = PillButton("Test connection", "refresh", "ghost")
        test.clicked.connect(self._test_mail)
        self.mail_status = QLabel("")
        self.mail_status.setObjectName("Tiny")
        self.mail_status.setWordWrap(True)
        actions.addWidget(save)
        actions.addWidget(test)
        actions.addWidget(self.mail_status, 1)
        body.addLayout(actions)
        return card

    def _build_permissions(self) -> Card:
        card, body = self._card(
            "Permissions",
            "Snugger asks before actions that change something. These switches remove or add friction.",
        )
        confirm_wrap = QWidget()
        confirm_box = QVBoxLayout(confirm_wrap)
        confirm_box.setContentsMargins(0, 0, 0, 0)
        confirm_box.setSpacing(4)
        confirm_box.addWidget(self._label("Action confirmations"))
        self.confirm_mode = QComboBox()
        self.confirm_mode.addItem(
            "Important actions · sending, deleting, closing, power", "sensitive"
        )
        self.confirm_mode.addItem(
            "Every tool action · including reads and small changes", "all"
        )
        index = self.confirm_mode.findData(
            str(self.window.config.get("confirm_actions", "sensitive"))
        )
        self.confirm_mode.setCurrentIndex(index if index >= 0 else 0)
        self.confirm_mode.currentIndexChanged.connect(self._save_permissions)
        confirm_box.addWidget(self.confirm_mode)
        body.addWidget(confirm_wrap)

        network_wrap = QWidget()
        network_box = QVBoxLayout(network_wrap)
        network_box.setContentsMargins(0, 0, 0, 0)
        network_box.setSpacing(4)
        network_box.addWidget(self._label("Network mode"))
        self.network_mode = QComboBox()
        for mode in MODES:
            self.network_mode.addItem(MODE_LABELS[mode], mode)
        index = self.network_mode.findData(effective_mode(self.window.config))
        self.network_mode.setCurrentIndex(index if index >= 0 else 0)
        self.network_mode.currentIndexChanged.connect(self._save_permissions)
        network_box.addWidget(self.network_mode)
        self.network_note = QLabel("")
        self.network_note.setObjectName("Tiny")
        self.network_note.setWordWrap(True)
        network_box.addWidget(self.network_note)
        body.addWidget(network_wrap)
        self._refresh_network_note()

        close_row, self.close_toggle = self._toggle_row(
            "Allow closing apps",
            "Closing a program can lose unsaved work, so it always asks first. This switch only allows the request to be made.",
            bool(self.window.config.get("allow_close_apps", False)),
        )
        self.close_toggle.toggled.connect(self._save_permissions)
        body.addWidget(close_row)

        autostart_row, self.autostart_toggle = self._toggle_row(
            "Start with Windows",
            "Adds a small entry for this account. The tray icon appears after sign-in.",
            bool(self.window.config.get("autostart", False)),
        )
        self.autostart_toggle.toggled.connect(self._toggle_autostart)
        body.addWidget(autostart_row)

        tray_row, self.tray_toggle = self._toggle_row(
            "Keep running in the tray",
            "Closing the window hides it instead of quitting, so reminders still arrive.",
            bool(self.window.config.get("close_to_tray", True)),
        )
        self.tray_toggle.toggled.connect(self._save_permissions)
        body.addWidget(tray_row)
        return card

    def _build_privacy(self) -> Card:
        card, body = self._card(
            "Privacy and activity",
            "Everything below stays on this laptop. The activity log records every tool call and every confirmation.",
        )
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        title = QLabel("Recent activity")
        title.setStyleSheet("font-weight: 600;")
        header.addWidget(title)
        header.addStretch(1)
        refresh = IconButton("refresh", "Refresh activity", 28)
        refresh.clicked.connect(self._refresh_activity)
        header.addWidget(refresh)
        body.addLayout(header)

        self.activity_host = QWidget()
        self.activity_layout = QVBoxLayout(self.activity_host)
        self.activity_layout.setContentsMargins(0, 0, 0, 0)
        self.activity_layout.setSpacing(4)
        body.addWidget(self.activity_host)
        self._refresh_activity()

        actions = QHBoxLayout()
        actions.setSpacing(8)
        open_data = PillButton("Open data folder", "folder", "ghost")
        open_data.clicked.connect(self._open_data)
        clear_chat = PillButton("Clear chat history", "trash", "ghost")
        clear_chat.clicked.connect(self._clear_chat)
        clear_mail = PillButton("Clear mail cache", "trash", "ghost")
        clear_mail.clicked.connect(self._clear_mail)
        clear_activity = PillButton("Clear activity log", "trash", "ghost")
        clear_activity.clicked.connect(self._clear_activity)
        actions.addWidget(open_data)
        actions.addWidget(clear_chat)
        actions.addWidget(clear_mail)
        actions.addWidget(clear_activity)
        actions.addStretch(1)
        body.addLayout(actions)

        note = QLabel(
            "Secrets are sealed with Windows DPAPI for this account. They are not in the "
            "repo, the database, or the logs. Mail is fetched with BODY.PEEK and a "
            "read-only mailbox."
        )
        note.setObjectName("Tiny")
        note.setWordWrap(True)
        body.addWidget(note)
        return card

    def _build_memory(self) -> Card:
        card, body = self._card(
            "Saved facts",
            "Small facts Snugger may remember between conversations. Review them "
            "here; nothing is saved during a temporary conversation.",
        )
        self.memory_toggle = ToggleSwitch(
            bool(self.window.config.get("memory_enabled", True))
        )
        self.memory_toggle.toggled.connect(self._save_memory_settings)
        body.addWidget(
            self._toggle_line(
                "Use saved facts",
                "Add facts to a request only when their words overlap what you "
                "asked. The remember and forget tools also follow this switch.",
                self.memory_toggle,
            )
        )
        self.memory_cloud_toggle = ToggleSwitch(
            bool(self.window.config.get("memory_cloud_enabled", True))
        )
        self.memory_cloud_toggle.toggled.connect(self._save_memory_settings)
        body.addWidget(
            self._toggle_line(
                "Allow saved facts with cloud providers",
                "When off, facts stay out of every request that could reach a "
                "hosted provider. Local and offline modes are unaffected.",
                self.memory_cloud_toggle,
            )
        )

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        title = QLabel("Facts on this laptop")
        title.setStyleSheet("font-weight: 600;")
        header.addWidget(title)
        header.addStretch(1)
        add = PillButton("Add fact", "plus", "ghost")
        add.clicked.connect(self._add_memory)
        header.addWidget(add)
        body.addLayout(header)

        self.memory_host = QWidget()
        self.memory_layout = QVBoxLayout(self.memory_host)
        self.memory_layout.setContentsMargins(0, 0, 0, 0)
        self.memory_layout.setSpacing(4)
        body.addWidget(self.memory_host)
        self._refresh_memory()

        note = QLabel(
            "Facts are not sent just because they exist. They are stored in the "
            "local database and can be edited or removed at any time."
        )
        note.setObjectName("Tiny")
        note.setWordWrap(True)
        body.addWidget(note)
        return card

    def _toggle_line(
        self, title: str, subtitle: str, toggle: ToggleSwitch
    ) -> QWidget:
        host = QWidget()
        row = QHBoxLayout(host)
        row.setContentsMargins(0, 2, 0, 2)
        row.setSpacing(12)
        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(1)
        heading = QLabel(title)
        heading.setStyleSheet("font-weight: 600;")
        detail = QLabel(subtitle)
        detail.setObjectName("Muted")
        detail.setWordWrap(True)
        text.addWidget(heading)
        text.addWidget(detail)
        row.addLayout(text, 1)
        row.addWidget(toggle, 0, Qt.AlignmentFlag.AlignTop)
        return host

    def _save_memory_settings(self) -> None:
        if self._loading:
            return
        enabled = self.memory_toggle.isChecked()
        self.memory_cloud_toggle.setEnabled(enabled)
        self.window.config.update(
            {
                "memory_enabled": enabled,
                "memory_cloud_enabled": self.memory_cloud_toggle.isChecked(),
            }
        )
        self._flash_saved("Memory settings saved")

    def _refresh_memory(self) -> None:
        if not hasattr(self, "memory_layout"):
            return
        clear_layout(self.memory_layout)
        rows = self.window.store.list_memories()
        if not rows:
            empty = QLabel(
                "Nothing saved yet. Ask Snugger to remember something, or add a "
                "fact here."
            )
            empty.setObjectName("Muted")
            empty.setWordWrap(True)
            self.memory_layout.addWidget(empty)
            return
        for fact in rows[:100]:
            line = QFrame()
            line.setObjectName("FlatCard")
            layout = QHBoxLayout(line)
            layout.setContentsMargins(10, 7, 10, 7)
            layout.setSpacing(10)
            text = QVBoxLayout()
            text.setContentsMargins(0, 0, 0, 0)
            text.setSpacing(1)
            key = QLabel(str(fact.get("key") or "fact"))
            key.setStyleSheet("font-weight: 600; font-size: 12px;")
            key.setTextFormat(Qt.TextFormat.PlainText)
            value = QLabel(str(fact.get("value") or ""))
            value.setObjectName("Muted")
            value.setWordWrap(True)
            text.addWidget(key)
            text.addWidget(value)
            layout.addLayout(text, 1)
            edit = IconButton("edit", "Edit this fact", 26)
            edit.clicked.connect(
                lambda _checked=False, row=fact: self._edit_memory(row)
            )
            forget = IconButton("trash", "Forget this fact", 26)
            forget.clicked.connect(
                lambda _checked=False, row=fact: self._forget_memory(row)
            )
            layout.addWidget(edit, 0, Qt.AlignmentFlag.AlignTop)
            layout.addWidget(forget, 0, Qt.AlignmentFlag.AlignTop)
            self.memory_layout.addWidget(line)

    def _add_memory(self) -> None:
        dialog = MemoryDialog(parent=self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        key, value = dialog.values()
        if not key or not value:
            self.window.notify("Saved fact", "A fact needs both a label and a value.")
            return
        self.window.store.update_memory("", key, value)
        self.window.store.log_activity("memory", "saved a fact", "safe")
        self._refresh_memory()
        self._flash_saved("Fact saved")

    def _edit_memory(self, fact: dict) -> None:
        old_key = str(fact.get("key") or "")
        dialog = MemoryDialog(old_key, str(fact.get("value") or ""), self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        key, value = dialog.values()
        if not key or not value:
            self.window.notify("Saved fact", "A fact needs both a label and a value.")
            return
        self.window.store.update_memory(old_key, key, value)
        self.window.store.log_activity("memory", "edited a fact", "safe")
        self._refresh_memory()
        self._flash_saved("Fact updated")

    def _forget_memory(self, fact: dict) -> None:
        key = str(fact.get("key") or "")
        dialog = ConfirmDialog(
            "Forget this fact?",
            f"“{key}” will be removed from this laptop. Conversations and tasks "
            "are not affected.",
            self.window,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self.window.store.forget(key)
        self.window.store.log_activity("memory", "forgot a fact", "safe")
        self._refresh_memory()
        self._flash_saved("Fact removed")

    def _build_about(self) -> Card:
        card, body = self._card("About")
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        mark = QLabel("s")
        mark.setFixedSize(46, 46)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        mark.setStyleSheet(
            f"background: {PALETTE['accent']}; color: {PALETTE['card']}; "
            "font-family: Georgia; font-size: 30px; border-radius: 12px;"
        )
        row.addWidget(mark)
        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(1)
        name = QLabel("Snugger")
        name.setFont(display_font(18))
        version = QLabel(f"Version {__version__} · local-first Windows assistant")
        version.setObjectName("Muted")
        text.addWidget(name)
        text.addWidget(version)
        row.addLayout(text, 1)
        body.addLayout(row)
        line = QLabel(
            "Snugger is a local-first project. The interface, voice pipeline and tools "
            "run here. The AI provider you choose is used only for language and tool "
            "selection, and cloud providers can be switched off in Permissions."
        )
        line.setObjectName("Tiny")
        line.setWordWrap(True)
        body.addWidget(line)
        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        diagnostics = PillButton("Save diagnostics", "download", "ghost")
        diagnostics.setToolTip(
            "Write a redacted zip with versions, table counts, safe settings and "
            "the recent log."
        )
        diagnostics.clicked.connect(self._save_diagnostics)
        actions.addWidget(diagnostics)
        actions.addStretch(1)
        body.addLayout(actions)
        return card

    def _save_diagnostics(self) -> None:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        suggested = documents() / "Snugger" / f"Snugger-diagnostics-{stamp}.zip"
        target, _filter = QFileDialog.getSaveFileName(
            self,
            "Save diagnostics",
            str(suggested),
            "Zip archive (*.zip)",
        )
        if not target:
            return
        try:
            path = collect_diagnostics(Path(target), self.window.config)
        except OSError as exc:
            self.window.notify("Diagnostics", f"The bundle was not written: {exc}")
            return
        self.window.store.log_activity(
            "privacy", "saved a redacted diagnostics bundle", "safe"
        )
        self.window.notify(
            "Diagnostics saved",
            f"{path}\nReview the file before sharing it.",
        )

    # ------------------------------------------------------------------ helpers

    def _select_device(self, combo: QComboBox, value) -> None:
        index = combo.findData(value)
        if index < 0 and isinstance(value, str) and value.isdigit():
            index = combo.findData(int(value))
        combo.setCurrentIndex(index if index >= 0 else 0)

    def _refresh_devices(self) -> None:
        # Device indexes can change when hardware is plugged in or removed.
        # Remember the names so a refresh keeps the same physical device
        # selected instead of silently jumping to whichever device now owns
        # the old index.
        current_input = self.input_device.currentText()
        current_output = self.output_device.currentText()
        for combo, devices in (
            (self.input_device, input_devices()),
            (self.output_device, output_devices()),
        ):
            combo.blockSignals(True)
            combo.clear()
            combo.addItem("System default", "")
            for device in devices:
                combo.addItem(device.name, device.index)
            combo.blockSignals(False)
        for combo, name in (
            (self.input_device, current_input),
            (self.output_device, current_output),
        ):
            index = combo.findText(name) if name else -1
            combo.setCurrentIndex(index if index >= 0 else 0)
        self._save_voice()

    def _rate_changed(self, value: int) -> None:
        self.rate_value.setText(f"{value / 100:.2f}×")

    # -------------------------------------------------------------------- saves

    def _save_person(self) -> None:
        name = self.name.text().strip()
        city = self.city.text().strip()
        if (
            name == str(self.window.config.get("user_name", ""))
            and city == str(self.window.config.get("city", ""))
        ):
            return
        self.window.config.update({"user_name": name, "city": city})
        self.window.refresh("home")
        self._flash_saved()

    def _save_voice(self) -> None:
        if self._loading:
            return
        voice_id = str(self.voice.currentData())
        style_id = str(self.style.currentData())
        input_device = self.input_device.currentData()
        output_device = self.output_device.currentData()
        values: dict[str, object] = {
            "voice_style": style_id,
            "voice_rate": round(self.rate.value() / 100, 2),
            "speak_replies": self.speak_toggle.isChecked(),
            "input_device": input_device if input_device is not None else "",
            "output_device": output_device if output_device is not None else "",
            "wake_sensitivity": str(
                self.wake_sensitivity.currentData() or "balanced"
            ),
            "noise_suppression": self.noise_toggle.isChecked(),
            "live_transcription": self.live_toggle.isChecked(),
            "voice_followup": self.followup_toggle.isChecked(),
        }
        if getattr(self, "_using_piper", True):
            values["voice"] = voice_id
            values["voice_label"] = str(self.voice.currentText())
        else:
            values["sapi_voice"] = voice_id
        self.window.config.update(values)
        self.window.apply_voice_settings()
        self._flash_saved()

    def _save_wake(self, enabled: bool) -> None:
        self.window.set_wake_enabled(bool(enabled))
        self._flash_saved()

    def _save_permissions(self) -> None:
        if self._loading:
            return
        mode = str(self.network_mode.currentData() or "cloud")
        self.window.config.update(
            {
                "allow_close_apps": self.close_toggle.isChecked(),
                "close_to_tray": self.tray_toggle.isChecked(),
                "confirm_actions": str(self.confirm_mode.currentData() or "sensitive"),
                "network_mode": mode,
                "cloud_enabled": mode == "cloud",
            }
        )
        self._refresh_network_note()
        self.window.assistant.llm.reset()
        self.window.pages["chat"].refresh_connection()
        self._refresh_key_status()
        self._flash_saved()

    def _refresh_network_note(self) -> None:
        if not hasattr(self, "network_note"):
            return
        mode = str(self.network_mode.currentData() or "cloud")
        self.network_note.setText(MODE_DESCRIPTIONS.get(mode, ""))

    def _toggle_autostart(self, enabled: bool) -> None:
        if self._loading:
            return
        ok, message = self.window.set_autostart(bool(enabled))
        if not ok:
            self.autostart_toggle.blockSignals(True)
            self.autostart_toggle.setChecked(not enabled)
            self.autostart_toggle.blockSignals(False)
            self.window.notify("Autostart", message)
            return
        self._flash_saved()

    def _toggle_send(self, enabled: bool) -> None:
        if self._loading:
            return
        if enabled:
            dialog = ConfirmDialog(
                "Allow Snugger to send email?",
                "Every send will still show its own confirmation with the recipient and "
                "the full text. Turning this on only makes the attempt possible.",
                self.window,
            )
            if dialog.exec() != QDialog.DialogCode.Accepted:
                self.send_toggle.blockSignals(True)
                self.send_toggle.setChecked(False)
                self.send_toggle.blockSignals(False)
                return
        self.window.config.set("allow_send_email", bool(enabled))
        self._flash_saved()

    def _load_provider_fields(self) -> None:
        if not hasattr(self, "provider_edit"):
            return
        provider = str(self.provider_edit.currentData() or "gemini")
        label = PROVIDER_LABELS.get(provider, provider)
        self.key_label.setText(
            f"{label} API key" + (" (optional)" if provider in {"ollama", "custom"} else "")
        )
        masked = self.window.config.masked_secret(SECRET_NAMES[provider])
        self.api_key.clear()
        self.api_key.setPlaceholderText(masked or KEY_HINTS.get(provider, "Paste a key"))
        url = PROVIDER_KEY_URLS.get(provider, "")
        self.key_link.setVisible(bool(url))
        self.key_link.setText(
            f'<a href="{url}">Open the {label} key page</a>' if url else ""
        )
        self.provider_note.setText(PROVIDER_NOTES.get(provider, ""))
        self.provider_test_status.setText("")
        self.provider_test_status.setStyleSheet("")

        default_model = DEFAULT_MODELS.get(provider, "")
        current_model = str(
            self.window.config.get(MODEL_SETTINGS[provider], default_model)
        )
        self.model_field.setText(current_model)
        self.model_field.setPlaceholderText(default_model or "Model name")

        presets = list(MODEL_PRESETS.get(provider, []))
        if current_model and current_model not in presets:
            presets.insert(0, current_model)
        self.model_preset.blockSignals(True)
        self.model_preset.clear()
        self.model_preset.addItem("Choose a preset, or type a model below", "")
        for name in presets:
            self.model_preset.addItem(name, name)
        preset_index = self.model_preset.findData(current_model)
        self.model_preset.setCurrentIndex(preset_index if preset_index >= 0 else 0)
        self.model_preset.blockSignals(False)

        base = BASE_SETTINGS.get(provider)
        self.base_label.setVisible(base is not None)
        self.base_url.setVisible(base is not None)
        if base:
            self.base_url.setText(
                str(
                    self.window.config.get(
                        base, DEFAULT_BASE_URLS.get(provider, "")
                    )
                )
            )
            self.base_url.setPlaceholderText(DEFAULT_BASE_URLS.get(provider, "https://…"))
        self.openai_api_wrap.setVisible(provider == "openai")
        self._fill_catalogue(provider)
        self.remove_key.setEnabled(self.window.config.has_secret(SECRET_NAMES[provider]))

    def _save_provider_pref(self) -> None:
        if self._loading:
            return
        self.window.config.set(
            "llm_provider", str(self.provider_pref.currentData() or "auto")
        )
        self.window.assistant.llm.reset()
        self._refresh_key_status()
        self.window.pages["chat"].refresh_connection()
        self._flash_saved()

    def _save_provider_fallback(self) -> None:
        if self._loading:
            return
        self.window.config.set(
            "allow_provider_fallback", bool(self.fallback_toggle.isChecked())
        )
        self.window.assistant.llm.reset()
        self._refresh_key_status()
        self._flash_saved("Provider fallback updated")

    def _apply_model_preset(self, _index: int = -1) -> None:
        if self._loading:
            return
        value = str(self.model_preset.currentData() or "")
        if value:
            self.model_field.setText(value)

    def _save_mission_budgets(self) -> None:
        if self._loading:
            return
        self.window.config.update(
            {
                "mission_max_tasks": int(self.mission_tasks.value()),
                "mission_max_calls": int(self.mission_calls.value()),
            }
        )
        self._flash_saved("Deep-task limits saved")

    def _save_depth(self) -> None:
        if self._loading:
            return
        self.window.config.set(
            "answer_depth", str(self.depth.currentData() or "detailed")
        )
        self._flash_saved("Answer depth saved")

    def _save_generation(self) -> None:
        if self._loading:
            return
        try:
            temperature = float(self.temperature.currentData() or 0.6)
        except (TypeError, ValueError):
            temperature = 0.6
        try:
            max_tokens = int(self.max_tokens.text().strip() or 0)
        except ValueError:
            max_tokens = 0
        max_tokens = max(0, min(32768, max_tokens))
        self.window.config.update(
            {
                "temperature": temperature,
                "reasoning_effort": str(
                    self.reasoning.currentData() or "auto"
                ),
                "max_output_tokens": max_tokens,
                "openai_api": str(self.openai_api.currentData() or "chat"),
            }
        )
        self._flash_saved("Generation settings saved")

    def _save_reply_display(self) -> None:
        if self._loading:
            return
        self.window.config.update(
            {
                "show_reply_meta": bool(self.meta_toggle.isChecked()),
                "stream_replies": bool(self.stream_toggle.isChecked()),
            }
        )
        self._flash_saved("Reply display saved")

    def _fill_catalogue(
        self, provider: str, models: list[str] | None = None
    ) -> None:
        names = list(models if models is not None else MODEL_PRESETS.get(provider, []))
        current = self.model_field.text().strip()
        if current and current not in names:
            names.insert(0, current)
        self.model_catalogue.clear()
        for name in names:
            label = capability_label(provider, name)
            item = QListWidgetItem(f"{name}  ·  {label}")
            item.setData(Qt.ItemDataRole.UserRole, name)
            item.setToolTip(f"{name}\n{label}\nClick to put this model in the field above.")
            self.model_catalogue.addItem(item)
        self._filter_catalogue(self.model_search.text())

    def _filter_catalogue(self, text: str) -> None:
        needle = (text or "").strip().lower()
        for index in range(self.model_catalogue.count()):
            item = self.model_catalogue.item(index)
            item.setHidden(bool(needle) and needle not in item.text().lower())

    def _pick_catalogue_model(self, item: QListWidgetItem) -> None:
        name = str(item.data(Qt.ItemDataRole.UserRole) or "")
        if not name:
            return
        self.model_field.setText(name)
        index = self.model_preset.findData(name)
        if index >= 0:
            self.model_preset.blockSignals(True)
            self.model_preset.setCurrentIndex(index)
            self.model_preset.blockSignals(False)
        self._flash_saved("Model selected — press Save provider to keep it")

    def _test_provider(self) -> None:
        provider = str(self.provider_edit.currentData() or "gemini")
        label = PROVIDER_LABELS.get(provider, provider)
        key = self.api_key.text().strip() or self.window.config.secret(
            SECRET_NAMES[provider]
        )
        base = self.base_url.text().strip() if BASE_SETTINGS.get(provider) else ""
        if provider in KEY_REQUIRED and not key:
            self.provider_test_status.setStyleSheet(
                f"color: {PALETTE['danger']}; font-size: 11px;"
            )
            self.provider_test_status.setText(f"Paste a {label} key first.")
            return
        self.provider_test_status.setStyleSheet("")
        self.provider_test_status.setText(f"Checking {label} and fetching models…")
        self.test_provider.setEnabled(False)

        def work() -> None:
            try:
                models = fetch_models(
                    provider, key, base, config=self.window.config
                )
            except Exception as exc:
                self.provider_tested.emit(False, str(exc)[:400], [])
                return
            self.provider_tested.emit(
                True, f"Key works. {label} returned {len(models)} models.", models
            )

        threading.Thread(target=work, name="snugger-provider-test", daemon=True).start()

    def _on_provider_tested(self, ok: bool, message: str, models: list) -> None:
        self.test_provider.setEnabled(True)
        self.provider_test_status.setStyleSheet(
            f"color: {PALETTE['sage'] if ok else PALETTE['danger']}; font-size: 11px;"
        )
        self.provider_test_status.setText(message)
        if not ok or not models:
            return
        current = self.model_field.text().strip()
        existing = {
            str(self.model_preset.itemData(index) or "")
            for index in range(self.model_preset.count())
        }
        self.model_preset.blockSignals(True)
        for name in models[:300]:
            if name not in existing:
                self.model_preset.addItem(name, name)
                existing.add(name)
        if current:
            index = self.model_preset.findData(current)
            if index >= 0:
                self.model_preset.setCurrentIndex(index)
        elif models:
            self.model_field.setText(str(models[0]))
            self.model_preset.setCurrentIndex(self.model_preset.findData(models[0]))
        self.model_preset.blockSignals(False)
        provider = str(self.provider_edit.currentData() or "gemini")
        self._fill_catalogue(
            provider,
            [
                str(self.model_preset.itemData(index) or "")
                for index in range(self.model_preset.count())
                if self.model_preset.itemData(index)
            ],
        )

    def _save_provider(self) -> None:
        provider = str(self.provider_edit.currentData() or "gemini")
        label = PROVIDER_LABELS.get(provider, provider)
        model = self.model_field.text().strip() or DEFAULT_MODELS.get(provider, "")
        base = self.base_url.text().strip() if BASE_SETTINGS.get(provider) else ""
        key = self.api_key.text().strip()
        if not model:
            self.key_status.setText("Add a model name for this provider.")
            return
        if provider == "custom" and not base:
            self.key_status.setText("A custom endpoint needs a base URL.")
            return
        if (
            key == ""
            and provider in KEY_REQUIRED
            and not self.window.config.has_secret(SECRET_NAMES[provider])
        ):
            self.key_status.setText(f"Paste a {label} key first.")
            return
        if key:
            self.window.config.set_secret(SECRET_NAMES[provider], key)
            self.api_key.clear()
        self.window.config.set(MODEL_SETTINGS[provider], model)
        if BASE_SETTINGS.get(provider) and base:
            self.window.config.set(BASE_SETTINGS[provider], base)
        self.window.assistant.llm.reset()
        self._load_provider_fields()
        self._refresh_key_status()
        self.window.pages["chat"].refresh_connection()
        self._flash_saved(f"{label} saved")

    def _remove_key(self) -> None:
        provider = str(self.provider_edit.currentData() or "gemini")
        label = PROVIDER_LABELS.get(provider, provider)
        secret_name = SECRET_NAMES[provider]
        if not self.window.config.has_secret(secret_name):
            return
        dialog = ConfirmDialog(
            f"Remove the {label} key?",
            "Snugger will stop using this provider. If it was the only one "
            "connected, chat and tool calling pause until another key is added. "
            "Tasks, calendar and mail settings are untouched.",
            self.window,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.window.config.clear_secret(secret_name)
            self.window.assistant.llm.reset()
            self._load_provider_fields()
            self._refresh_key_status()
            self.window.pages["chat"].refresh_connection()
            self._flash_saved(f"{label} key removed")

    def _refresh_key_status(self) -> None:
        try:
            providers = self.window.assistant.llm.providers()
        except Exception:
            providers = []
        if providers:
            order = " → ".join(
                PROVIDER_LABELS.get(name, name)
                + (" (local, if running)" if name == "ollama" else "")
                for name in providers
            )
            pinned = str(self.window.config.get("llm_provider", "auto")).lower()
            fallback = bool(self.window.config.get("allow_provider_fallback", False))
            if pinned != "auto" and not fallback:
                route = "Only this provider will be used."
            else:
                route = "Chat may try them in this order."
            self.key_status.setStyleSheet(
                f"color: {PALETTE['sage']}; font-size: 11px;"
            )
            self.key_status.setText(f"Available: {order}. {route}")
        else:
            self.key_status.setStyleSheet(
                f"color: {PALETTE['danger']}; font-size: 11px;"
            )
            mode = effective_mode(self.window.config)
            if mode == "offline":
                self.key_status.setText(
                    "Offline mode is on. Only a model running on this PC can answer; "
                    "change the network mode in Permissions to reconnect."
                )
            elif mode == "private":
                self.key_status.setText(
                    "Private mode is on, so hosted AI is not used. Connect a local "
                    "Ollama or custom endpoint, or switch to Cloud and local."
                )
            else:
                self.key_status.setText(
                    "No AI provider is connected. Add a key above to start chatting."
                )
        if hasattr(self, "provider_edit"):
            provider = str(self.provider_edit.currentData() or "gemini")
            self.remove_key.setEnabled(
                self.window.config.has_secret(SECRET_NAMES[provider])
            )

    def focus_providers(self) -> None:
        self.scroll.ensureWidgetVisible(self.intelligence_card)
        self.provider_edit.setFocus()

    def focus_email(self) -> None:
        self.scroll.ensureWidgetVisible(self.email_address)
        self.email_address.setFocus()

    def _save_mail(self, announce: bool) -> None:
        address = self.email_address.text().strip()
        try:
            imap_port = int(self.imap_port.text().strip() or 993)
            smtp_port = int(self.smtp_port.text().strip() or 587)
        except ValueError:
            self.mail_status.setStyleSheet(f"color: {PALETTE['danger']}; font-size: 11px;")
            self.mail_status.setText("Ports need to be numbers.")
            return
        password = self.email_password.text().strip()
        if address and not password and not self.window.config.has_secret("email_password"):
            self.mail_status.setStyleSheet(f"color: {PALETTE['danger']}; font-size: 11px;")
            self.mail_status.setText("Add an app password for this address.")
            return
        self.window.config.update(
            {
                "email_address": address,
                "email_host": self.imap_host.text().strip() or "imap.gmail.com",
                "email_port": imap_port,
                "email_folder": self.email_folder.text().strip() or "INBOX",
                "smtp_host": self.smtp_host.text().strip() or "smtp.gmail.com",
                "smtp_port": smtp_port,
            }
        )
        if password:
            self.window.config.set_secret("email_password", password)
            self.email_password.clear()
            self.email_password.setPlaceholderText(
                self.window.config.masked_secret("email_password")
            )
        self.window.pages["mail"].refresh()
        self.mail_status.setStyleSheet(f"color: {PALETTE['sage']}; font-size: 11px;")
        self.mail_status.setText("Mail settings saved." if announce else "")
        if announce:
            self._flash_saved()

    def _test_mail(self) -> None:
        self._save_mail(False)
        if not self.window.config.get("email_address"):
            self.mail_status.setStyleSheet(f"color: {PALETTE['danger']}; font-size: 11px;")
            self.mail_status.setText("Add an address first.")
            return
        self.mail_status.setStyleSheet("")
        self.mail_status.setText("Talking to the mail server…")

        def work() -> None:
            ok, message = test_connection(self.window.config)
            self.mail_tested.emit(ok, message)

        threading.Thread(target=work, name="snugger-mail-test", daemon=True).start()

    def _on_mail_tested(self, ok: bool, message: str) -> None:
        self.mail_status.setStyleSheet(
            f"color: {PALETTE['sage'] if ok else PALETTE['danger']}; font-size: 11px;"
        )
        self.mail_status.setText(message)
        if ok:
            self.window.pages["mail"].refresh()

    # ---------------------------------------------------------------- previews

    def _preview_voice(self) -> None:
        if self._loading:
            return
        self._save_voice()
        if getattr(self, "_using_piper", True):
            self.voice_status.setText(
                "Preparing the voice. The first preview downloads a model."
            )
        else:
            self.voice_status.setText("Speaking with the selected Windows voice.")
        self.window.speaker.say(
            self.voice_preview_text.text().strip()
            or "Hello. This is how I sound. If this is too quick or too flat, change the "
            "character or the tone and try again."
        )

    # ------------------------------------------------------------------ privacy

    def _refresh_activity(self) -> None:
        clear_layout(self.activity_layout)
        rows = self.window.store.recent_activity(10)
        if not rows:
            empty = QLabel("Nothing yet. Tool calls and confirmations appear here.")
            empty.setObjectName("Muted")
            empty.setWordWrap(True)
            self.activity_layout.addWidget(empty)
            return
        for row in rows:
            line = QFrame()
            line.setObjectName("FlatCard")
            layout = QHBoxLayout(line)
            layout.setContentsMargins(10, 6, 10, 6)
            layout.setSpacing(10)
            stamp = QLabel(str(row.get("created_at", ""))[5:16].replace("T", " "))
            stamp.setObjectName("Tiny")
            stamp.setFixedWidth(82)
            layout.addWidget(stamp)
            detail = QLabel(str(row.get("detail", "")))
            detail.setObjectName("Muted")
            detail.setWordWrap(True)
            layout.addWidget(detail, 1)
            risk = str(row.get("risk", "safe"))
            color = {
                "blocked": PALETTE["danger"],
                "denied": PALETTE["danger"],
                "failed": PALETTE["danger"],
                "invalid": PALETTE["danger"],
                "cancelled": PALETTE["gold"],
                "duplicate": PALETTE["gold"],
                "confirmed": PALETTE["sage"],
                "ok": PALETTE["sage"],
                "allowed": PALETTE["sage"],
            }.get(risk, PALETTE["muted"])
            chip = QLabel(risk)
            chip.setStyleSheet(f"color: {color}; font-size: 10px; font-weight: 600;")
            layout.addWidget(chip)
            self.activity_layout.addWidget(line)

    def _open_data(self) -> None:
        try:
            os.startfile(str(self.window.store.db_path.parent))
        except OSError as exc:
            self.window.notify("Data folder", f"Could not open it: {exc}")

    def _clear_chat(self) -> None:
        dialog = ConfirmDialog(
            "Clear all chat history?",
            "Stored conversations, messages, artifacts and unsent chat drafts will be cleared. "
            "Tasks, mail, notes and saved facts stay.",
            self.window,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            if not self.window.pages["chat"].clear_history():
                self.window.notify("One moment", "Finish or stop the current reply before clearing chat history.")
                return
            self.window.store.log_activity("privacy", "cleared chat history", "safe")
            self._refresh_activity()
            self._flash_saved("Chat cleared")

    def _clear_activity(self) -> None:
        dialog = ConfirmDialog(
            "Clear the activity log?",
            "Every recorded tool call, confirmation and outcome is removed. This "
            "does not change tasks, mail, notes or memories.",
            self.window,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.window.store.clear_activity()
            self._refresh_activity()
            self._flash_saved("Activity log cleared")

    def _clear_mail(self) -> None:
        dialog = ConfirmDialog(
            "Clear the local mail cache?",
            "Messages already downloaded are removed. The server copy is untouched, "
            "and the next check downloads them again.",
            self.window,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.window.store.clear_mail()
            self.window.pages["mail"].reload_cache()
            self.window.store.log_activity("privacy", "cleared mail cache", "safe")
            self.window.refresh("home")
            self._refresh_activity()
            self._flash_saved("Cache cleared")

    # -------------------------------------------------------------------- sync

    def refresh(self) -> None:
        self._loading = True
        self.name.setText(str(self.window.config.get("user_name", "")))
        self.city.setText(str(self.window.config.get("city", "")))
        self.theme.blockSignals(True)
        index = self.theme.findData(
            normalise_theme(str(self.window.config.get("theme", "paper")))
        )
        self.theme.setCurrentIndex(index if index >= 0 else 0)
        self.theme.blockSignals(False)
        self.wake_toggle.blockSignals(True)
        self.wake_toggle.setChecked(bool(self.window.config.get("wake_enabled", True)))
        self.wake_toggle.blockSignals(False)
        self.speak_toggle.blockSignals(True)
        self.speak_toggle.setChecked(bool(self.window.config.get("speak_replies", True)))
        self.speak_toggle.blockSignals(False)
        self.wake_sensitivity.blockSignals(True)
        index = self.wake_sensitivity.findData(
            str(self.window.config.get("wake_sensitivity", "balanced"))
        )
        self.wake_sensitivity.setCurrentIndex(index if index >= 0 else 1)
        self.wake_sensitivity.blockSignals(False)
        for toggle, key, default in (
            (self.noise_toggle, "noise_suppression", True),
            (self.live_toggle, "live_transcription", True),
            (self.followup_toggle, "voice_followup", False),
        ):
            toggle.blockSignals(True)
            toggle.setChecked(bool(self.window.config.get(key, default)))
            toggle.blockSignals(False)
        self.close_toggle.blockSignals(True)
        self.close_toggle.setChecked(bool(self.window.config.get("allow_close_apps", False)))
        self.close_toggle.blockSignals(False)
        self.network_mode.blockSignals(True)
        index = self.network_mode.findData(effective_mode(self.window.config))
        self.network_mode.setCurrentIndex(index if index >= 0 else 0)
        self.network_mode.blockSignals(False)
        self._refresh_network_note()
        self.confirm_mode.blockSignals(True)
        index = self.confirm_mode.findData(
            str(self.window.config.get("confirm_actions", "sensitive"))
        )
        self.confirm_mode.setCurrentIndex(index if index >= 0 else 0)
        self.confirm_mode.blockSignals(False)
        self.depth.blockSignals(True)
        index = self.depth.findData(
            str(self.window.config.get("answer_depth", "detailed"))
        )
        self.depth.setCurrentIndex(index if index >= 0 else 0)
        self.depth.blockSignals(False)
        self.tray_toggle.blockSignals(True)
        self.tray_toggle.setChecked(bool(self.window.config.get("close_to_tray", True)))
        self.tray_toggle.blockSignals(False)
        self.autostart_toggle.blockSignals(True)
        self.autostart_toggle.setChecked(bool(self.window.config.get("autostart", False)))
        self.autostart_toggle.blockSignals(False)
        self.send_toggle.blockSignals(True)
        self.send_toggle.setChecked(bool(self.window.config.get("allow_send_email", False)))
        self.send_toggle.blockSignals(False)
        self.provider_pref.blockSignals(True)
        index = self.provider_pref.findData(
            str(self.window.config.get("llm_provider", "auto"))
        )
        self.provider_pref.setCurrentIndex(index if index >= 0 else 0)
        self.provider_pref.blockSignals(False)
        self.fallback_toggle.blockSignals(True)
        self.fallback_toggle.setChecked(
            bool(self.window.config.get("allow_provider_fallback", False))
        )
        self.fallback_toggle.blockSignals(False)
        self._load_provider_fields()
        self._refresh_key_status()
        self._refresh_activity()
        if hasattr(self, "memory_toggle"):
            self.memory_toggle.blockSignals(True)
            self.memory_toggle.setChecked(
                bool(self.window.config.get("memory_enabled", True))
            )
            self.memory_toggle.blockSignals(False)
            self.memory_cloud_toggle.blockSignals(True)
            self.memory_cloud_toggle.setChecked(
                bool(self.window.config.get("memory_cloud_enabled", True))
            )
            self.memory_cloud_toggle.blockSignals(False)
            self.memory_cloud_toggle.setEnabled(self.memory_toggle.isChecked())
            self._refresh_memory()
        self._loading = False
