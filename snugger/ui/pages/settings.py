"""Settings: the only screen where private things are typed in.

Every secret goes straight into the DPAPI store. The page never writes a key
or password to a log, and it never echoes one back in full.
"""

from __future__ import annotations

import os
import threading
from datetime import datetime

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ... import __version__
from ...llm import (
    DEFAULT_BASE_URLS,
    DEFAULT_MODELS,
    MODEL_PRESETS,
    PROVIDER_KEY_URLS,
    PROVIDER_LABELS,
    SECRET_NAMES,
    fetch_models,
)
from ...mailbox import test_connection
from ...voice.audio import input_devices, output_devices
from ...voice.tts import STYLE_PRESETS, VOICE_CHOICES, piper_available
from ..theme import PALETTE, display_font, kicker_font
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
    "warm": "Warm · softer edges, a little air",
    "natural": "Natural · closest to the raw model",
    "bright": "Bright · quicker, lighter",
    "deep": "Deep · slower, darker",
}

DEPTH_CHOICES = [
    ("detailed", "Detailed · complete answers, steps, examples and checks"),
    ("balanced", "Balanced · complete but skips side topics"),
    ("concise", "Concise · only the answer and the minimum explanation"),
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
    "ollama": "Local models run on this laptop. No key and no cloud request are needed.",
    "custom": "Any OpenAI-compatible server. Keep the base URL local if you want no cloud traffic.",
}

PROVIDER_ORDER = ("gemini", "openai", "anthropic", "openrouter", "ollama", "custom")
MODEL_SETTINGS = {
    "gemini": "llm_model",
    "openai": "openai_model",
    "anthropic": "anthropic_model",
    "openrouter": "openrouter_model",
    "ollama": "ollama_model",
    "custom": "custom_model",
}
BASE_SETTINGS = {
    "openai": "openai_base_url",
    "anthropic": "anthropic_base_url",
    "openrouter": "openrouter_base_url",
    "ollama": "ollama_base_url",
    "custom": "custom_base_url",
}
KEY_HINTS = {
    "gemini": "Paste a key from aistudio.google.com/apikey",
    "openai": "Paste a key from platform.openai.com/api-keys",
    "anthropic": "Paste a key from console.anthropic.com",
    "openrouter": "Paste a key from openrouter.ai/keys",
    "ollama": "Optional for a local server",
    "custom": "Optional if your endpoint needs no key",
}


class SettingsPage(QWidget):
    mail_tested = Signal(bool, str)
    provider_tested = Signal(bool, str, list)

    def __init__(self, window) -> None:
        super().__init__(window)
        self.window = window
        self._loading = True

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

        layout.addWidget(self._build_you())
        layout.addWidget(self._build_voice())
        self.intelligence_card = self._build_intelligence()
        layout.addWidget(self.intelligence_card)
        layout.addWidget(self._build_mail())
        layout.addWidget(self._build_permissions())
        layout.addWidget(self._build_privacy())
        layout.addWidget(self._build_about())
        layout.addStretch(1)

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
        row.addWidget(switch, 0, Qt.AlignmentFlag.AlignTop)
        return host, switch

    def _flash_saved(self, message: str = "Saved") -> None:
        self.saved.setText(message)
        self._save_timer.start()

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
        voice_box.addWidget(self._label("Character"))
        self.voice = QComboBox()
        current_voice = str(self.window.config.get("voice", VOICE_CHOICES["Alba"]))
        for voice_id, note in VOICE_NOTES.items():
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
        current_style = str(self.window.config.get("voice_style", "warm"))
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

        self.voice.currentIndexChanged.connect(self._save_voice)
        self.style.currentIndexChanged.connect(self._save_voice)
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

        actions = QHBoxLayout()
        actions.setSpacing(8)
        preview = PillButton("Preview voice", "volume", "ghost")
        preview.clicked.connect(self._preview_voice)
        self.voice_status = QLabel("")
        self.voice_status.setObjectName("Tiny")
        if not piper_available():
            self.voice_status.setText(
                "Piper is not installed. The built-in Windows voice will be used."
            )
        actions.addWidget(preview)
        actions.addWidget(self.voice_status, 1)
        body.addLayout(actions)
        return card

    def _build_intelligence(self) -> Card:
        card, body = self._card(
            "Intelligence",
            "One conversation, several providers. Auto tries whatever you have "
            "connected, in order. Keys are encrypted for this Windows account.",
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

        cloud_row, self.cloud_toggle = self._toggle_row(
            "Allow cloud AI providers",
            "When off, Snugger refuses to send conversation text to Gemini, OpenAI, "
            "Claude or OpenRouter. Local Ollama or a local endpoint still works.",
            bool(self.window.config.get("cloud_enabled", True)),
        )
        self.cloud_toggle.toggled.connect(self._save_permissions)
        body.addWidget(cloud_row)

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
        actions.addWidget(open_data)
        actions.addWidget(clear_chat)
        actions.addWidget(clear_mail)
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
        return card

    # ------------------------------------------------------------------ helpers

    def _select_device(self, combo: QComboBox, value) -> None:
        index = combo.findData(value)
        if index < 0 and isinstance(value, str) and value.isdigit():
            index = combo.findData(int(value))
        combo.setCurrentIndex(index if index >= 0 else 0)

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
        self.window.config.update(
            {
                "voice": voice_id,
                "voice_label": self.voice.currentText().split("·")[0].strip(),
                "voice_style": style_id,
                "voice_rate": round(self.rate.value() / 100, 2),
                "speak_replies": self.speak_toggle.isChecked(),
                "input_device": input_device if input_device is not None else "",
                "output_device": output_device if output_device is not None else "",
            }
        )
        self.window.voice.set_enabled(bool(self.window.config.get("wake_enabled", True)))
        self._flash_saved()

    def _save_wake(self, enabled: bool) -> None:
        self.window.set_wake_enabled(bool(enabled))
        self._flash_saved()

    def _save_permissions(self) -> None:
        if self._loading:
            return
        self.window.config.update(
            {
                "allow_close_apps": self.close_toggle.isChecked(),
                "close_to_tray": self.tray_toggle.isChecked(),
                "confirm_actions": str(self.confirm_mode.currentData() or "sensitive"),
                "cloud_enabled": self.cloud_toggle.isChecked(),
            }
        )
        self.window.assistant.llm.reset()
        self.window.pages["chat"].refresh_connection()
        self._refresh_key_status()
        self._flash_saved()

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

    def _apply_model_preset(self, _index: int = -1) -> None:
        if self._loading:
            return
        value = str(self.model_preset.currentData() or "")
        if value:
            self.model_field.setText(value)

    def _save_depth(self) -> None:
        if self._loading:
            return
        self.window.config.set(
            "answer_depth", str(self.depth.currentData() or "detailed")
        )
        self._flash_saved("Answer depth saved")

    def _test_provider(self) -> None:
        provider = str(self.provider_edit.currentData() or "gemini")
        label = PROVIDER_LABELS.get(provider, provider)
        key = self.api_key.text().strip() or self.window.config.secret(
            SECRET_NAMES[provider]
        )
        base = self.base_url.text().strip() if BASE_SETTINGS.get(provider) else ""
        if provider in {"gemini", "openai", "anthropic", "openrouter"} and not key:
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
                models = fetch_models(provider, key, base)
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
            and provider in {"gemini", "openai", "anthropic", "openrouter"}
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
            self.key_status.setStyleSheet(
                f"color: {PALETTE['sage']}; font-size: 11px;"
            )
            self.key_status.setText(
                f"Available: {order}. Chat and tools will try them in order."
            )
        else:
            self.key_status.setStyleSheet(
                f"color: {PALETTE['danger']}; font-size: 11px;"
            )
            if not bool(self.window.config.get("cloud_enabled", True)):
                self.key_status.setText(
                    "Cloud AI is switched off. Turn it on in Permissions, or connect "
                    "a local model."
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
        self.voice_status.setText("Preparing the voice. The first preview downloads a model.")
        self.window.speaker.say(
            "Hello. This is how I sound. If this is too quick or too flat, change the "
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
            "Clear the conversation?",
            "Every stored message is removed from this laptop. Tasks, mail and "
            "calendar entries stay.",
            self.window,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.window.store.clear_messages()
            self.window.pages["chat"].new_chat()
            self.window.store.log_activity("privacy", "cleared chat history", "safe")
            self._refresh_activity()
            self._flash_saved("Chat cleared")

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
        self.wake_toggle.blockSignals(True)
        self.wake_toggle.setChecked(bool(self.window.config.get("wake_enabled", True)))
        self.wake_toggle.blockSignals(False)
        self.speak_toggle.blockSignals(True)
        self.speak_toggle.setChecked(bool(self.window.config.get("speak_replies", True)))
        self.speak_toggle.blockSignals(False)
        self.close_toggle.blockSignals(True)
        self.close_toggle.setChecked(bool(self.window.config.get("allow_close_apps", False)))
        self.close_toggle.blockSignals(False)
        self.cloud_toggle.blockSignals(True)
        self.cloud_toggle.setChecked(bool(self.window.config.get("cloud_enabled", True)))
        self.cloud_toggle.blockSignals(False)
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
        self._load_provider_fields()
        self._refresh_key_status()
        self._refresh_activity()
        self._loading = False
