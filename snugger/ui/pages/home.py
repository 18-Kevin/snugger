"""Today: the first thing the person sees."""

from __future__ import annotations

from datetime import datetime

import psutil
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ...store import today_key
from ...timeparse import human_when
from .. import icons
from ..theme import PALETTE, display_font, kicker_font
from ..utils import clear_layout, scroll_page, time_label
from ..widgets import (
    ActionRow,
    Avatar,
    Card,
    Meter,
    PageHeader,
    PillButton,
    RoundCheck,
    StatCard,
    ToggleSwitch,
)


class HomePage(QWidget):
    def __init__(self, window) -> None:
        super().__init__(window)
        self.window = window
        self.voice_state = "idle"
        self.speech_state = "idle"
        self.partial_text = ""

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll, _content, layout = scroll_page()
        outer.addWidget(scroll)

        self.header = PageHeader(
            datetime.now().strftime("%A, %B %d"),
            self._greeting(),
            "Here is the shape of your day.",
        )
        ask = PillButton("Ask Snugger", "sparkle", "primary")
        ask.clicked.connect(lambda: self.window.show_page("chat"))
        self.header.add_action(ask)
        layout.addWidget(self.header)

        stats = QHBoxLayout()
        stats.setSpacing(14)
        self.tasks_card = StatCard("Tasks today", "0", "Nothing due", PALETTE["accent"])
        self.next_card = StatCard("Next up", "—", "No events ahead", PALETTE["sage"])
        self.mail_card = StatCard("Inbox", "—", "Not connected", PALETTE["gold"])
        for card in (self.tasks_card, self.next_card, self.mail_card):
            card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            stats.addWidget(card, 1)
        layout.addLayout(stats)

        middle = QHBoxLayout()
        middle.setSpacing(14)

        today = Card()
        today.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        title = QLabel("Today")
        title.setObjectName("CardTitle")
        plan = PillButton("Plan my day", variant="quiet")
        plan.clicked.connect(self._plan_day)
        head.addWidget(title)
        head.addStretch(1)
        head.addWidget(plan)
        today.body.addLayout(head)
        self.agenda = QVBoxLayout()
        self.agenda.setSpacing(2)
        today.body.addLayout(self.agenda)
        today.body.addStretch(1)
        middle.addWidget(today, 3)

        side = QVBoxLayout()
        side.setSpacing(14)

        quick = Card()
        quick_title = QLabel("Quick actions")
        quick_title.setObjectName("CardTitle")
        quick.body.addWidget(quick_title)
        actions = [
            ("plus", "New task", "Capture something before it slips", self._new_task),
            ("mail", "Check mail", "Read the inbox without opening it", self._check_mail),
            ("calendar", "New event", "Put a time on the calendar", self._new_event),
            ("sparkle", "Brief me", "A short read on the day ahead", self._brief_me),
        ]
        for icon_name, title_text, subtitle, handler in actions:
            row = ActionRow(icon_name, title_text, subtitle)
            row.clicked.connect(handler)
            quick.body.addWidget(row)
        side.addWidget(quick)

        status = Card()
        status_head = QHBoxLayout()
        status_head.setContentsMargins(0, 0, 0, 0)
        status_head.setSpacing(11)
        status_head.addWidget(Avatar("s", 42, accent=True))
        status_text = QVBoxLayout()
        status_text.setContentsMargins(0, 0, 0, 0)
        status_text.setSpacing(1)
        name = QLabel("Snugger")
        name.setStyleSheet("font-weight: 600; font-size: 14px;")
        self.status_line = QLabel("Listening for “Hey Snugger”")
        self.status_line.setObjectName("Muted")
        self.status_line.setWordWrap(True)
        status_text.addWidget(name)
        status_text.addWidget(self.status_line)
        status_head.addLayout(status_text, 1)
        self.wake_toggle = ToggleSwitch(bool(self.window.config.get("wake_enabled", True)))
        self.wake_toggle.toggled.connect(self.window.set_wake_enabled)
        status_head.addWidget(self.wake_toggle)
        status.body.addLayout(status_head)
        open_chat = PillButton("Open conversation", "chat", "ghost")
        open_chat.clicked.connect(lambda: self.window.show_page("chat"))
        status.body.addWidget(open_chat)
        side.addWidget(status)
        side.addStretch(1)
        middle.addLayout(side, 2)
        layout.addLayout(middle)

        laptop = Card()
        laptop_head = QHBoxLayout()
        laptop_head.setContentsMargins(0, 0, 0, 0)
        laptop_title = QLabel("This laptop")
        laptop_title.setObjectName("CardTitle")
        laptop_head.addWidget(laptop_title)
        laptop_head.addStretch(1)
        self.uptime = QLabel("")
        self.uptime.setObjectName("Tiny")
        laptop_head.addWidget(self.uptime)
        laptop.body.addLayout(laptop_head)
        meters = QHBoxLayout()
        meters.setSpacing(24)
        self.cpu = Meter("CPU")
        self.memory = Meter("Memory")
        self.disk = Meter("Disk")
        self.battery = Meter("Battery")
        for meter in (self.cpu, self.memory, self.disk, self.battery):
            meters.addWidget(meter, 1)
        laptop.body.addLayout(meters)
        layout.addWidget(laptop)
        layout.addStretch(1)

        self._timer = QTimer(self)
        self._timer.setInterval(4000)
        self._timer.timeout.connect(self._update_system)
        self._timer.start()
        self._update_system()
        self.refresh()

    # ---------------------------------------------------------------- refresh

    def refresh(self) -> None:
        now = datetime.now()
        self.header.kicker.setText(now.strftime("%A, %B %d").upper())
        self.header.set_title(self._greeting())
        stats = self.window.store.stats()
        tasks = stats["tasks_today"]
        self.tasks_card.set_value(
            str(tasks),
            f"{stats['done_today']} done today" if stats["done_today"] else "Nothing due",
        )
        upcoming = self.window.store.next_event()
        if upcoming:
            self.next_card.set_value(
                time_label(upcoming["starts_at"]), upcoming["title"]
            )
        else:
            self.next_card.set_value("—", "No events ahead")
        if self.window.config.get("email_address"):
            self.mail_card.set_value(str(stats["unread_mail"]), "unread in the local cache")
        else:
            self.mail_card.set_value("—", "Connect in Settings")
        self._refresh_agenda()
        self._refresh_status()

    def _greeting(self) -> str:
        hour = datetime.now().hour
        part = "morning" if hour < 12 else "afternoon" if hour < 18 else "evening"
        name = str(self.window.config.get("user_name", "")).strip()
        return f"Good {part}, {name}." if name else f"Good {part}."

    def _refresh_agenda(self) -> None:
        clear_layout(self.agenda)
        day = today_key()
        events = self.window.store.events_on(day)
        tasks = self.window.store.list_tasks("today")
        overdue = [
            task
            for task in self.window.store.list_tasks("overdue")
            if (task.get("due_at") or "")[:10] != day
        ]
        items: list[tuple[str, str, dict]] = []
        for event in events:
            items.append((event["starts_at"], "event", event))
        for task in overdue + tasks:
            items.append((task.get("due_at") or "9999", "task", task))
        items.sort(key=lambda item: item[0])

        if not items:
            empty = QFrame()
            empty_layout = QVBoxLayout(empty)
            empty_layout.setContentsMargins(0, 18, 0, 18)
            empty_layout.setSpacing(4)
            title = QLabel("A clear day.")
            title.setFont(display_font(18))
            title.setAlignment(Qt.AlignmentFlag.AlignCenter)
            body = QLabel("Nothing is scheduled. Add something, or leave it open.")
            body.setObjectName("Muted")
            body.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_layout.addWidget(title)
            empty_layout.addWidget(body)
            self.agenda.addWidget(empty)
            return

        for _sort, kind, item in items[:8]:
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 6, 0, 6)
            row_layout.setSpacing(10)
            when = QLabel(
                time_label(item.get("starts_at") if kind == "event" else item.get("due_at"))
            )
            when.setObjectName("Tiny")
            when.setFixedWidth(62)
            row_layout.addWidget(when)

            if kind == "task":
                check = RoundCheck(bool(item.get("done")))
                check.setAccessibleName(
                    f"Complete {item.get('title', 'task')}"
                )
                check.toggled.connect(
                    lambda checked, task_id=item["id"]: self._complete(task_id, checked)
                )
                row_layout.addWidget(check)
                dot = QLabel()
                color = PALETTE["accent"] if not item.get("due_at") or item["due_at"] >= datetime.now().isoformat() else PALETTE["danger"]
                dot.setPixmap(icons.pixmap("dot", color, 8))
                row_layout.addWidget(dot)
            else:
                dot = QLabel()
                dot.setPixmap(icons.pixmap("dot", PALETTE["sage"], 8))
                row_layout.addWidget(dot)

            text = QVBoxLayout()
            text.setContentsMargins(0, 0, 0, 0)
            text.setSpacing(0)
            title = QLabel(item["title"])
            title.setStyleSheet("font-weight: 500;")
            title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            text.addWidget(title)
            meta_bits = []
            if kind == "event" and item.get("location"):
                meta_bits.append(item["location"])
            if kind == "task" and item.get("due_at") and item["due_at"] < datetime.now().isoformat():
                meta_bits.append("Overdue")
            if meta_bits:
                meta = QLabel(" · ".join(meta_bits))
                meta.setObjectName("Tiny")
                text.addWidget(meta)
            row_layout.addLayout(text, 1)
            self.agenda.addWidget(row)

        if len(items) > 8:
            more = PillButton(f"View all {len(items)} items", variant="quiet")
            more.clicked.connect(lambda: self.window.show_page("tasks"))
            self.agenda.addWidget(more)

    def _complete(self, task_id: int, checked: bool) -> None:
        self.window.store.complete_task(task_id, checked)
        self.window.refresh("all")

    def _refresh_status(self) -> None:
        enabled = bool(self.window.config.get("wake_enabled", True))
        if self.speech_state == "speaking":
            self.status_line.setText("Speaking — tap the mic or use Chat to stop.")
            return
        if not enabled:
            self.status_line.setText("Wake word is off. Use the mic in Chat.")
            return
        if self.voice_state == "listening":
            if self.partial_text:
                self.status_line.setText(f"Listening… “{self.partial_text[-90:]}”")
            else:
                self.status_line.setText("Listening…")
        elif self.voice_state == "error":
            self.status_line.setText("Microphone unavailable — check Settings.")
        elif self.voice_state == "off":
            self.status_line.setText("Microphone unavailable")
        else:
            self.status_line.setText("Listening for “Hey Snugger”")

    def set_partial(self, text: str) -> None:
        self.partial_text = (text or "").strip()
        if self.voice_state == "listening":
            self._refresh_status()

    def set_speech_state(self, state: str) -> None:
        self.speech_state = state
        self._refresh_status()

    def set_voice_state(self, state: str) -> None:
        self.voice_state = state
        if state != "listening":
            self.partial_text = ""
        self._refresh_status()

    def set_wake_enabled(self, enabled: bool) -> None:
        self.wake_toggle.blockSignals(True)
        self.wake_toggle.setChecked(enabled)
        self.wake_toggle.blockSignals(False)
        self._refresh_status()

    # ---------------------------------------------------------------- actions

    def _plan_day(self) -> None:
        self.window.send_to_chat(
            "Look at my tasks and calendar for today, then give me a short, realistic "
            "plan. Put the most important thing first. Keep it to five bullets."
        )

    def _brief_me(self) -> None:
        self.window.send_to_chat(
            "Brief me on today: what is due, what is on the calendar, and anything "
            "in my inbox that needs attention. Be concise."
        )

    def _new_task(self) -> None:
        self.window.show_page("tasks")
        self.window.pages["tasks"].open_new_task()

    def _check_mail(self) -> None:
        self.window.show_page("mail")
        self.window.pages["mail"].refresh_inbox()

    def _new_event(self) -> None:
        self.window.show_page("calendar")
        self.window.pages["calendar"].open_new_event()

    # ----------------------------------------------------------------- system

    def _update_system(self) -> None:
        try:
            cpu = psutil.cpu_percent(interval=None)
            memory = psutil.virtual_memory()
            disk = psutil.disk_usage(str(self.window.home_anchor))
            self.cpu.set_value(cpu, f"{cpu:.0f}%")
            self.memory.set_value(
                memory.percent,
                f"{memory.used / (1024**3):.1f} / {memory.total / (1024**3):.1f} GB",
            )
            self.disk.set_value(
                disk.percent,
                f"{disk.free / (1024**3):.0f} GB free",
            )
            battery = psutil.sensors_battery()
            if battery:
                self.battery.set_value(
                    battery.percent,
                    f"{battery.percent:.0f}% {'plugged in' if battery.power_plugged else 'on battery'}",
                )
            else:
                self.battery.set_value(0, "No battery")
            uptime_seconds = int(
                datetime.now().timestamp() - psutil.boot_time()
            )
            hours, remainder = divmod(uptime_seconds, 3600)
            self.uptime.setText(f"up {hours}h {remainder // 60}m")
        except Exception:
            pass
