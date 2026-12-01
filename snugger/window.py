"""The main window: sidebar, pages, tray, voice and the permission dialog."""

from __future__ import annotations

import os
import re
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from . import __version__
from .assistant import Assistant
from .config import Config
from .hotkey import GlobalHotkey
from .localsearch import SearchEngine
from .logging_setup import get_logger
from .safety import SafetyGate
from .scheduler import Scheduler
from .startup import set_autostart as apply_autostart
from .store import Store
from .tools import ToolRegistry
from .ui import icons
from .ui.onboarding import Onboarding
from .ui.pages.calendar import CalendarPage
from .ui.pages.chat import ChatPage
from .ui.pages.files import FilesPage
from .ui.pages.home import HomePage
from .ui.pages.mail import MailPage
from .ui.pages.settings import SettingsPage
from .ui.pages.tasks import TasksPage
from .ui.search_palette import SearchPalette
from .ui.theme import PALETTE, apply_app_font, display_font, kicker_font, stylesheet
from .ui.widgets import ConfirmDialog, NavButton, PillButton, Toast
from .voice import Speaker, VoiceService

log = get_logger("snugger.window")

PAGES = (
    ("home", "Home", "home"),
    ("chat", "Conversation", "chat"),
    ("tasks", "Tasks", "tasks"),
    ("mail", "Inbox", "mail"),
    ("calendar", "Calendar", "calendar"),
    ("files", "Files and media", "folder"),
)


class Bridge(QObject):
    voice_state = Signal(str)
    speech_state = Signal(str)
    transcript = Signal(str)
    wake = Signal()
    voice_error = Signal(str)
    status = Signal(str)
    notify_message = Signal(str, str)
    refresh_requested = Signal(str)
    open_page_requested = Signal(str)
    confirm_requested = Signal(str, str, object)


class MainWindow(QMainWindow):
    def __init__(
        self,
        config: Config,
        store: Store,
        registry: ToolRegistry,
    ) -> None:
        super().__init__()
        self.config = config
        self.store = store
        self.registry = registry
        self.search = SearchEngine(store)
        self.home_anchor = Path.home()
        self.current_page = "home"
        self._quitting = False
        self._cleaned = False
        self._services_started = False
        self._tray_hint_shown = False
        self._voice_state = "idle"
        self._speech_state = "idle"
        self._onboarding: Onboarding | None = None

        apply_app_font()
        self.setWindowTitle("Snugger")
        self.setMinimumSize(1080, 700)
        self.resize(1240, 800)
        self.setWindowIcon(icons.app_icon())
        self.setStyleSheet(stylesheet())

        self.bridge = Bridge(self)
        self._connect_bridge()

        self.speaker = Speaker(
            config,
            on_state=self.bridge.speech_state.emit,
            on_status=self.bridge.status.emit,
        )
        self.gate = SafetyGate(config, store, confirmer=self.confirm)
        self.assistant = Assistant(config, store, registry, self.gate)
        self.voice = VoiceService(
            config,
            self.speaker,
            on_state=self.bridge.voice_state.emit,
            on_wake=self.bridge.wake.emit,
            on_transcript=self.bridge.transcript.emit,
            on_error=self.bridge.voice_error.emit,
            on_status=self.bridge.status.emit,
        )
        self.scheduler = Scheduler(
            store,
            config,
            notify=self.notify,
            speak=self.speak,
            refresh=self.refresh,
        )

        self._build_ui()
        self._build_tray()
        self._setup_hotkey()
        self._update_mic_display()

    # ------------------------------------------------------------------ build

    def _connect_bridge(self) -> None:
        self.bridge.voice_state.connect(self._on_voice_state)
        self.bridge.speech_state.connect(self._on_speech_state)
        self.bridge.transcript.connect(self._on_transcript)
        self.bridge.wake.connect(self._on_wake)
        self.bridge.voice_error.connect(self._on_voice_error)
        self.bridge.status.connect(self._on_status)
        self.bridge.notify_message.connect(self._show_notification)
        self.bridge.refresh_requested.connect(self._refresh_pages)
        self.bridge.open_page_requested.connect(self._show_page_now)
        self.bridge.confirm_requested.connect(self._show_confirm)

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("Root")
        shell = QHBoxLayout(root)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)

        shell.addWidget(self._build_sidebar())

        self.stack = QStackedWidget()
        self.pages = {
            "home": HomePage(self),
            "chat": ChatPage(self),
            "tasks": TasksPage(self),
            "mail": MailPage(self),
            "calendar": CalendarPage(self),
            "files": FilesPage(self),
            "settings": SettingsPage(self),
        }
        for page in self.pages.values():
            self.stack.addWidget(page)
        shell.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        self.toast = Toast(self)
        self.show_page("home")

    def _build_sidebar(self) -> QWidget:
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(236)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(18, 22, 18, 16)
        layout.setSpacing(4)

        brand = QHBoxLayout()
        brand.setContentsMargins(2, 0, 0, 0)
        brand.setSpacing(10)
        mark = QLabel("s")
        mark.setFixedSize(38, 38)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        mark.setStyleSheet(
            f"background: {PALETTE['accent']}; color: {PALETTE['card']}; "
            "font-family: Georgia; font-size: 25px; border-radius: 11px;"
        )
        brand.addWidget(mark)
        wordmark = QVBoxLayout()
        wordmark.setContentsMargins(0, 0, 0, 0)
        wordmark.setSpacing(0)
        title = QLabel("Snugger")
        title.setFont(display_font(21))
        tag = QLabel("DESKTOP ASSISTANT")
        tag.setObjectName("Tiny")
        tag.setFont(kicker_font())
        wordmark.addWidget(title)
        wordmark.addWidget(tag)
        brand.addLayout(wordmark, 1)
        layout.addLayout(brand)
        layout.addSpacing(14)

        search_button = PillButton("Search everything", "search", "ghost")
        search_button.setToolTip("Search pages, tasks, mail, notes, files and actions (Ctrl+K)")
        search_button.clicked.connect(self.open_search)
        layout.addWidget(search_button)
        layout.addSpacing(8)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav_buttons: dict[str, NavButton] = {}
        for key, label, icon_name in PAGES:
            button = NavButton(label, icon_name)
            button.clicked.connect(lambda _checked=False, k=key: self.show_page(k))
            self.nav_group.addButton(button)
            self.nav_buttons[key] = button
            layout.addWidget(button)
        layout.addStretch(1)

        settings_button = NavButton("Settings", "settings")
        settings_button.clicked.connect(lambda: self.show_page("settings"))
        self.nav_group.addButton(settings_button)
        self.nav_buttons["settings"] = settings_button
        layout.addWidget(settings_button)
        layout.addSpacing(10)

        talk = PillButton("Talk now", "mic", "primary")
        talk.setMinimumHeight(38)
        talk.clicked.connect(self.listen_now)
        layout.addWidget(talk)
        layout.addSpacing(10)

        mic_card = QFrame()
        mic_card.setObjectName("FlatCard")
        mic_layout = QVBoxLayout(mic_card)
        mic_layout.setContentsMargins(12, 10, 12, 10)
        mic_layout.setSpacing(3)
        mic_row = QHBoxLayout()
        mic_row.setContentsMargins(0, 0, 0, 0)
        mic_row.setSpacing(7)
        self.mic_dot = QLabel()
        self.mic_dot.setFixedSize(8, 8)
        mic_row.addWidget(self.mic_dot)
        self.mic_title = QLabel("Listening")
        self.mic_title.setStyleSheet("font-weight: 600; font-size: 12px;")
        mic_row.addWidget(self.mic_title)
        mic_row.addStretch(1)
        mic_layout.addLayout(mic_row)
        self.mic_hint = QLabel("Say “Hey Snugger”")
        self.mic_hint.setObjectName("Tiny")
        self.mic_hint.setWordWrap(True)
        mic_layout.addWidget(self.mic_hint)
        layout.addWidget(mic_card)

        version = QLabel(f"Snugger {__version__} · private")
        version.setObjectName("Tiny")
        version.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addSpacing(6)
        layout.addWidget(version)
        return sidebar

    def _build_tray(self) -> None:
        self.tray: QSystemTrayIcon | None = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(icons.app_icon(), self)
        self.tray.setToolTip("Snugger")

        menu = QMenu(self)
        open_action = QAction("Open Snugger", self)
        open_action.triggered.connect(self.bring_forward)
        menu.addAction(open_action)

        talk_action = QAction("Talk now", self)
        talk_action.triggered.connect(self.listen_now)
        menu.addAction(talk_action)

        search_action = QAction("Search everything…", self)
        search_action.setShortcut(QKeySequence("Ctrl+K"))
        search_action.triggered.connect(self.open_search)
        menu.addAction(search_action)

        menu.addSeparator()
        self.wake_action = QAction("Listen for “Hey Snugger”", self)
        self.wake_action.setCheckable(True)
        self.wake_action.setChecked(bool(self.config.get("wake_enabled", True)))
        self.wake_action.triggered.connect(self.set_wake_enabled)
        menu.addAction(self.wake_action)

        menu.addSeparator()
        quit_action = QAction("Quit Snugger", self)
        quit_action.triggered.connect(self.quit)
        menu.addAction(quit_action)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._tray_activated)
        self.tray.show()

    def _setup_hotkey(self) -> None:
        self.hotkey = GlobalHotkey(self.listen_now)
        self._search_shortcut = QShortcut(QKeySequence("Ctrl+K"), self)
        self._search_shortcut.activated.connect(self.open_search)
        if os.environ.get("SNUGGER_NO_HOTKEY") == "1":
            self._shortcut = QShortcut(QKeySequence("Ctrl+Space"), self)
            self._shortcut.activated.connect(self.listen_now)
            return
        if not self.hotkey.register():
            self._shortcut = QShortcut(QKeySequence("Ctrl+Space"), self)
            self._shortcut.activated.connect(self.listen_now)

    # ---------------------------------------------------------------- lifecycle

    def begin(self) -> None:
        if bool(self.config.get("onboarding_done", False)):
            self.start_services()
            return
        QTimer.singleShot(320, self._run_onboarding)

    def _run_onboarding(self) -> None:
        dialog = Onboarding(self)
        self._onboarding = dialog
        dialog.exec()
        self._onboarding = None
        self.pages["settings"].refresh()
        self.pages["chat"].refresh_connection()
        self._refresh_pages("all")
        self.start_services()
        name = str(self.config.get("user_name", "")).strip()
        self._show_notification(
            "Snugger is ready",
            f"Good to have you here, {name}." if name else "The laptop is yours.",
        )

    def start_services(self) -> None:
        if self._services_started:
            return
        self._services_started = True
        if bool(self.config.get("wake_enabled", True)):
            self.voice.set_enabled(True)
            self.voice.start()
            self.voice.preload()
        else:
            self.voice.set_enabled(False)
        self.scheduler.start()
        self._refresh_pages("all")

    def quit(self) -> None:
        if self._cleaned:
            return
        self._cleaned = True
        self._quitting = True
        try:
            self.voice.stop()
        except Exception:
            pass
        try:
            self.speaker.shutdown()
        except Exception:
            pass
        try:
            self.scheduler.stop()
        except Exception:
            pass
        try:
            self.hotkey.unregister()
        except Exception:
            pass
        if self.tray is not None:
            self.tray.hide()
        try:
            self.store.close()
        except Exception:
            pass
        QApplication.quit()

    def closeEvent(self, event) -> None:
        if self._quitting:
            event.accept()
            return
        if bool(self.config.get("close_to_tray", True)) and self.tray is not None:
            event.ignore()
            self.hide()
            if not self._tray_hint_shown:
                self._tray_hint_shown = True
                self.tray.showMessage(
                    "Snugger is still here",
                    "Reminders and the wake phrase keep working. Use the tray icon to quit.",
                    QSystemTrayIcon.MessageIcon.Information,
                    5000,
                )
            return
        self.quit()
        event.accept()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "toast"):
            self.toast.reposition()

    # ---------------------------------------------------------------- navigation

    def show_page(self, name: str) -> None:
        if QThread.currentThread() != self.thread():
            self.bridge.open_page_requested.emit(name)
            return
        self._show_page_now(name)

    def _show_page_now(self, name: str) -> None:
        page = self.pages.get(name)
        if page is None:
            return
        self.current_page = name
        self.stack.setCurrentWidget(page)
        button = self.nav_buttons.get(name)
        if button is not None:
            button.setChecked(True)
        try:
            if name == "chat":
                page.refresh_connection()
                page.focus_input()
            elif name == "settings":
                page.refresh()
            elif name == "mail":
                page.refresh()
            elif name == "tasks":
                page.refresh()
            elif name == "calendar":
                page.refresh()
            elif name == "files":
                page.refresh()
            elif name == "home":
                page.refresh()
        except Exception:
            log.exception("Could not refresh page %s", name)

    def send_to_chat(self, text: str) -> None:
        text = (text or "").strip()
        if not text:
            return
        self.show_page("chat")
        self.pages["chat"].submit_voice(text)

    def open_search(self) -> None:
        if getattr(self, "_search_open", False):
            return
        self._search_open = True
        try:
            SearchPalette(self).exec()
        finally:
            self._search_open = False

    def open_provider_settings(self) -> None:
        self.show_page("settings")
        QTimer.singleShot(0, self.pages["settings"].focus_providers)

    def bring_forward(self) -> None:
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()

    def _tray_activated(self, reason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.bring_forward()

    # ------------------------------------------------------------------- voice

    def listen_now(self) -> None:
        if self.speaker.speaking.is_set():
            self.speaker.stop_speaking()
        if not self.isVisible():
            self.bring_forward()
        if self.current_page != "chat":
            self.show_page("chat")
        self.voice.request_listen()
        if self.isVisible():
            self.toast.show_message("Listening", "Go ahead. I'm recording.", 2400)

    def _on_wake(self) -> None:
        self.bring_forward()
        if self.current_page != "chat":
            self.show_page("chat")
        self.toast.show_message("I'm here", "Listening for your request.", 2400)

    def _on_transcript(self, text: str) -> None:
        text = re.sub(
            r"^\s*(hey|hi|hello|ok|okay)\s+snugger\b[\s,.:;-]*",
            "",
            text or "",
            flags=re.IGNORECASE,
        ).strip()
        if not text:
            return
        self.send_to_chat(text)

    def _on_voice_error(self, message: str) -> None:
        log.warning("Voice error: %s", message)
        self._show_notification("Microphone", message)

    def _on_status(self, message: str) -> None:
        log.debug("Status: %s", message)
        pages = getattr(self, "pages", None)
        if pages and self.current_page == "settings":
            try:
                pages["settings"].voice_status.setText(message)
            except Exception:
                pass

    def _on_voice_state(self, state: str) -> None:
        self._voice_state = state
        self._update_mic_display()
        try:
            self.pages["home"].set_voice_state(state)
            self.pages["chat"].set_voice_state(state)
        except Exception:
            pass

    def _on_speech_state(self, state: str) -> None:
        self._speech_state = state
        self._update_mic_display()

    def _update_mic_display(self) -> None:
        enabled = bool(self.config.get("wake_enabled", True))
        if self._speech_state == "speaking":
            title, hint, color = "Speaking", "Tap the mic to interrupt.", PALETTE["accent"]
        elif self._voice_state == "listening":
            title, hint, color = "Listening now", "Go ahead — I'm recording.", PALETTE["sage"]
        elif self._voice_state == "off" or not enabled:
            title, hint, color = "Microphone off", "Ctrl+Space to talk.", PALETTE["muted"]
        else:
            title, hint, color = "Listening", "Say “Hey Snugger”", PALETTE["sage"]
        self.mic_title.setText(title)
        self.mic_hint.setText(hint)
        self.mic_dot.setStyleSheet(
            f"background: {color}; border-radius: 4px;"
        )

    def set_wake_enabled(self, enabled: bool) -> None:
        enabled = bool(enabled)
        self.config.set("wake_enabled", enabled)
        self.voice.set_enabled(enabled)
        if enabled and self._services_started:
            self.voice.start()
            self.voice.preload()
        if hasattr(self, "wake_action"):
            self.wake_action.blockSignals(True)
            self.wake_action.setChecked(enabled)
            self.wake_action.blockSignals(False)
        try:
            self.pages["home"].set_wake_enabled(enabled)
            self.pages["settings"].refresh()
        except Exception:
            pass
        self._update_mic_display()

    def speak(self, text: str) -> None:
        if bool(self.config.get("speak_replies", True)):
            self.speaker.say(text)

    def notify(self, title: str, body: str) -> None:
        if QThread.currentThread() != self.thread():
            self.bridge.notify_message.emit(title, body)
            return
        self._show_notification(title, body)

    def _show_notification(self, title: str, body: str) -> None:
        if self.tray is not None:
            self.tray.showMessage(
                title,
                body,
                QSystemTrayIcon.MessageIcon.Information,
                5000,
            )
        if self.isVisible():
            self.toast.show_message(title, body)

    def set_autostart(self, enabled: bool) -> tuple[bool, str]:
        ok, message = apply_autostart(enabled)
        if ok:
            self.config.set("autostart", bool(enabled))
        return ok, message

    # --------------------------------------------------------------- confirm

    def confirm(self, title: str, detail: str) -> bool:
        if QThread.currentThread() == self.thread():
            return self._confirm_dialog(title, detail)
        box: dict = {"event": threading.Event(), "result": False}
        self.bridge.confirm_requested.emit(title, detail, box)
        box["event"].wait(180)
        return bool(box["result"])

    def _show_confirm(self, title: str, detail: str, box: dict) -> None:
        try:
            self.bring_forward()
            box["result"] = self._confirm_dialog(title, detail)
        finally:
            box["event"].set()

    def _confirm_dialog(self, title: str, detail: str) -> bool:
        dialog = ConfirmDialog(title, detail, self)
        return dialog.exec() == QDialog.DialogCode.Accepted

    # ---------------------------------------------------------------- refresh

    def refresh(self, kind: str = "all") -> None:
        if QThread.currentThread() != self.thread():
            self.bridge.refresh_requested.emit(kind)
            return
        self._refresh_pages(kind)

    def _refresh_pages(self, kind: str) -> None:
        pages = self.pages if hasattr(self, "pages") else {}
        targets = []
        if kind in {"all", "home"}:
            targets.append(pages.get("home"))
        if kind in {"all", "tasks"}:
            targets.append(pages.get("tasks"))
        if kind in {"all", "calendar"}:
            targets.append(pages.get("calendar"))
        if kind in {"all", "mail"}:
            targets.append(pages.get("mail"))
        if kind in {"all", "settings"}:
            targets.append(pages.get("settings"))
        for page in targets:
            if page is None:
                continue
            try:
                page.refresh()
            except Exception:
                log.exception("Page refresh failed")
