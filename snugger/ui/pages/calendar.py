"""A local month calendar with a day agenda."""

from __future__ import annotations

import calendar as pycal
from datetime import date, datetime, time, timedelta

from PySide6.QtCore import QDate, QTime, Qt, Signal
from PySide6.QtWidgets import (
    QDateEdit,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSizePolicy,
    QTextEdit,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from ...timeparse import human_when
from .. import icons
from ..theme import PALETTE, display_font, kicker_font
from ..utils import clear_layout, scroll_page, time_label
from ..widgets import (
    Card,
    ConfirmDialog,
    EmptyState,
    IconButton,
    PageHeader,
    PillButton,
)


class EventFields(QWidget):
    """Editable fields shared by the calendar and an inline chat draft."""

    def __init__(
        self, initial_date: date | None = None, event: dict | None = None,
        *, compact: bool = False,
    ) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6 if compact else 10)

        layout.addWidget(self._label("What is it?"))
        self.title = QLineEdit()
        self.title.setAccessibleName("Event title")
        self.title.setPlaceholderText("Dentist, focus block, call with Sam…")
        self.title.setText((event or {}).get("title", ""))
        layout.addWidget(self.title)

        row = QHBoxLayout()
        row.setSpacing(10)
        date_box = QVBoxLayout()
        date_box.setSpacing(4)
        date_box.addWidget(self._label("Date"))
        self.date_edit = QDateEdit()
        self.date_edit.setAccessibleName("Event date")
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("ddd, MMM d, yyyy")
        if event:
            start = datetime.fromisoformat(event["starts_at"])
            self.date_edit.setDate(QDate(start.year, start.month, start.day))
            start_time = start.time()
            end = datetime.fromisoformat(event["ends_at"]) if event.get("ends_at") else start + timedelta(hours=1)
            end_time = end.time()
        else:
            base = initial_date or date.today()
            self.date_edit.setDate(QDate(base.year, base.month, base.day))
            now = datetime.now()
            start_time = time((now.hour + 1) % 24, 0)
            end_time = time((now.hour + 2) % 24, 0)
        date_box.addWidget(self.date_edit)
        row.addLayout(date_box, 1)

        start_box = QVBoxLayout()
        start_box.setSpacing(4)
        start_box.addWidget(self._label("Starts"))
        self.start_time = QTimeEdit()
        self.start_time.setAccessibleName("Start time")
        self.start_time.setDisplayFormat("h:mm AP")
        self.start_time.setTime(QTime(start_time.hour, start_time.minute))
        start_box.addWidget(self.start_time)
        row.addLayout(start_box)

        end_box = QVBoxLayout()
        end_box.setSpacing(4)
        end_box.addWidget(self._label("Ends"))
        self.end_time = QTimeEdit()
        self.end_time.setAccessibleName("End time")
        self.end_time.setDisplayFormat("h:mm AP")
        self.end_time.setTime(QTime(end_time.hour, end_time.minute))
        end_box.addWidget(self.end_time)
        row.addLayout(end_box)
        layout.addLayout(row)

        if not compact:
            layout.addWidget(self._label("Location"))
            self.location = QLineEdit()
            self.location.setPlaceholderText("Optional")
            self.location.setText((event or {}).get("location", ""))
            layout.addWidget(self.location)

            layout.addWidget(self._label("Notes"))
            self.notes = QTextEdit()
            self.notes.setFixedHeight(78)
            self.notes.setPlaceholderText("Optional")
            self.notes.setPlainText((event or {}).get("notes", ""))
            layout.addWidget(self.notes)

        else:
            self.location = None
            self.notes = None

        self.error = QLabel("")
        self.error.setObjectName("Error")
        self.error.hide()
        layout.addWidget(self.error)

    @staticmethod
    def _label(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("SectionLabel")
        return label

    def read(self) -> dict | None:
        title = self.title.text().strip()
        if not title:
            self.error.setText("An event needs a title.")
            self.error.show()
            self.title.setFocus()
            return None
        qdate = self.date_edit.date()
        start_q = self.start_time.time()
        end_q = self.end_time.time()
        start = datetime(
            qdate.year(), qdate.month(), qdate.day(), start_q.hour(), start_q.minute()
        )
        end = datetime(
            qdate.year(), qdate.month(), qdate.day(), end_q.hour(), end_q.minute()
        )
        if end <= start:
            end = start + timedelta(hours=1)
        self.error.hide()
        return {
            "title": title,
            "starts_at": start.replace(second=0, microsecond=0).isoformat(),
            "ends_at": end.replace(second=0, microsecond=0).isoformat(),
            "location": self.location.text().strip() if self.location else "",
            "notes": self.notes.toPlainText().strip() if self.notes else "",
        }


class EventDialog(QDialog):
    def __init__(
        self,
        parent: QWidget | None = None,
        initial_date: date | None = None,
        event: dict | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit event" if event else "New event")
        self.setModal(True)
        self.setFixedWidth(520)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self.values: dict | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(10)

        heading = QLabel("Edit event" if event else "New event")
        heading.setFont(display_font(21))
        layout.addWidget(heading)
        self.fields = EventFields(initial_date, event)
        layout.addWidget(self.fields)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = PillButton("Cancel", variant="ghost")
        save = PillButton("Save event", variant="primary")
        cancel.clicked.connect(self.reject)
        save.clicked.connect(self._save)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        layout.addSpacing(2)
        layout.addLayout(buttons)
        self.fields.title.setFocus()

    def _save(self) -> None:
        self.values = self.fields.read()
        if self.values is not None:
            self.accept()


class DayCell(QFrame):
    clicked = Signal(object)

    def __init__(
        self,
        day: date,
        events: list[dict],
        selected: bool,
        is_today: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.day = day
        self.events = events
        self.setObjectName("DayCell")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(78)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(7, 5, 7, 5)
        layout.setSpacing(2)

        number = QLabel(str(day.day))
        number.setStyleSheet(
            f"font-weight: {'700' if is_today else '500'}; "
            f"color: {PALETTE['accent_dark'] if is_today else PALETTE['ink_soft']};"
        )
        layout.addWidget(number)

        for event in events[:2]:
            line = QHBoxLayout()
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(3)
            dot = QLabel()
            dot.setPixmap(icons.pixmap("dot", PALETTE["sage"], 6))
            line.addWidget(dot)
            label = QLabel(str(event["title"]))
            label.setStyleSheet(f"font-size: 9px; color: {PALETTE['ink_soft']};")
            label.setWordWrap(False)
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            line.addWidget(label, 1)
            layout.addLayout(line)
        if len(events) > 2:
            more = QLabel(f"+{len(events) - 2} more")
            more.setStyleSheet(f"font-size: 9px; color: {PALETTE['muted']};")
            layout.addWidget(more)
        layout.addStretch(1)
        self._apply_style(selected, is_today)
        if events:
            self.setToolTip("\n".join(event["title"] for event in events))

    def _apply_style(self, selected: bool, is_today: bool) -> None:
        if selected:
            self.setStyleSheet(
                f"QFrame#DayCell {{ background: {PALETTE['card']}; border: 1px solid {PALETTE['accent']}; border-radius: 9px; }}"
            )
        elif is_today:
            self.setStyleSheet(
                f"QFrame#DayCell {{ background: {PALETTE['accent_soft']}; border: 1px solid {PALETTE['bubble_border']}; border-radius: 9px; }}"
            )
        else:
            self.setStyleSheet(
                "QFrame#DayCell { background: transparent; border: 1px solid transparent; border-radius: 9px; }"
                f"QFrame#DayCell:hover {{ background: {PALETTE['card_alt']}; }}"
            )

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.day)
        super().mousePressEvent(event)


class CalendarPage(QWidget):
    def __init__(self, window) -> None:
        super().__init__(window)
        self.window = window
        today = date.today()
        self.view_year = today.year
        self.view_month = today.month
        self.selected_date = today

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll, _content, layout = scroll_page()
        outer.addWidget(scroll)

        self.header = PageHeader(
            "Calendar",
            "Calendar",
            "Stored on this laptop. No account, no sync, no surprises.",
        )
        new_event = PillButton("New event", "plus", "primary")
        new_event.clicked.connect(self.open_new_event)
        self.header.add_action(new_event)
        layout.addWidget(self.header)

        month_bar = QHBoxLayout()
        month_bar.setSpacing(8)
        previous = IconButton("chevron-left", "Previous month", 34)
        previous.clicked.connect(lambda: self._shift_month(-1))
        self.month_label = QLabel("")
        self.month_label.setFont(display_font(22))
        following = IconButton("chevron-right", "Next month", 34)
        following.clicked.connect(lambda: self._shift_month(1))
        today_button = PillButton("Today", variant="chip")
        today_button.clicked.connect(self._go_today)
        month_bar.addWidget(previous)
        month_bar.addWidget(self.month_label)
        month_bar.addWidget(following)
        month_bar.addSpacing(12)
        self.view_buttons: dict[str, PillButton] = {}
        for key, label in (("month", "Month"), ("week", "Week"), ("agenda", "Agenda")):
            button = PillButton(label, variant="chip")
            button.setCheckable(True)
            button.clicked.connect(lambda _checked=False, name=key: self.set_view(name))
            self.view_buttons[key] = button
            month_bar.addWidget(button)
        month_bar.addSpacing(4)
        month_bar.addWidget(today_button)
        month_bar.addStretch(1)
        layout.addLayout(month_bar)

        body = QHBoxLayout()
        body.setSpacing(14)

        calendar_card = Card()
        calendar_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.weekdays = QWidget()
        weekdays = QHBoxLayout(self.weekdays)
        weekdays.setContentsMargins(0, 0, 0, 0)
        weekdays.setSpacing(4)
        for name in ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"):
            label = QLabel(name)
            label.setObjectName("Tiny")
            label.setFont(kicker_font())
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            weekdays.addWidget(label, 1)
        calendar_card.body.addWidget(self.weekdays)
        self.grid = QGridLayout()
        self.grid.setSpacing(4)
        for column in range(7):
            self.grid.setColumnStretch(column, 1)
        calendar_card.body.addLayout(self.grid, 1)
        body.addWidget(calendar_card, 3)

        self.agenda_card = Card()
        self.agenda_card.setFixedWidth(310)
        self.agenda_title = QLabel("")
        self.agenda_title.setFont(display_font(20))
        self.agenda_sub = QLabel("")
        self.agenda_sub.setObjectName("Muted")
        self.schedule_summary = QLabel("")
        self.schedule_summary.setObjectName("Tiny")
        self.schedule_summary.setWordWrap(True)
        self.agenda_card.body.addWidget(self.agenda_title)
        self.agenda_card.body.addWidget(self.agenda_sub)
        self.agenda_card.body.addWidget(self.schedule_summary)
        self.agenda_layout = QVBoxLayout()
        self.agenda_layout.setSpacing(6)
        self.agenda_card.body.addLayout(self.agenda_layout)
        self.agenda_card.body.addStretch(1)
        add = PillButton("Add event", "plus", "ghost")
        add.clicked.connect(self.open_new_event)
        self.agenda_card.body.addWidget(add)
        body.addWidget(self.agenda_card, 2)
        layout.addLayout(body)
        layout.addStretch(1)

        self.view = "month"
        self.view_buttons["month"].setChecked(True)
        self.refresh()

    # ---------------------------------------------------------------- refresh

    def set_view(self, view: str) -> None:
        self.view = view
        for key, button in self.view_buttons.items():
            button.blockSignals(True)
            button.setChecked(key == view)
            button.blockSignals(False)
        self.refresh()

    def refresh(self) -> None:
        if self.view == "week":
            monday = self.selected_date - timedelta(days=self.selected_date.weekday())
            sunday = monday + timedelta(days=6)
            if monday.month == sunday.month:
                label = f"{pycal.month_name[monday.month]} {monday.day}–{sunday.day}, {monday.year}"
            else:
                label = (
                    f"{monday.strftime('%b')} {monday.day} – "
                    f"{sunday.strftime('%b')} {sunday.day}, {sunday.year}"
                )
            self.month_label.setText(label)
        elif self.view == "agenda":
            self.month_label.setText("What is ahead")
        else:
            self.month_label.setText(
                f"{pycal.month_name[self.view_month]} {self.view_year}"
            )
        self.weekdays.setVisible(self.view != "agenda")
        self._build_grid()
        self._build_agenda()

    def _month_bounds(self) -> tuple[str, str]:
        first = date(self.view_year, self.view_month, 1)
        if self.view_month == 12:
            following = date(self.view_year + 1, 1, 1)
        else:
            following = date(self.view_year, self.view_month + 1, 1)
        return (
            datetime.combine(first, time.min).isoformat(),
            datetime.combine(following, time.min).isoformat(),
        )

    def _build_grid(self) -> None:
        clear_layout(self.grid)
        if self.view == "agenda":
            self._build_agenda_grid()
            return
        if self.view == "week":
            monday = self.selected_date - timedelta(days=self.selected_date.weekday())
            start = datetime.combine(monday, time.min)
            end = start + timedelta(days=7)
            events = self.window.store.list_events(start.isoformat(), end.isoformat())
            by_day: dict[str, list[dict]] = {}
            for event in events:
                by_day.setdefault(event["starts_at"][:10], []).append(event)
            for index in range(7):
                day = monday + timedelta(days=index)
                cell = DayCell(
                    day,
                    by_day.get(day.isoformat(), []),
                    day == self.selected_date,
                    day == date.today(),
                )
                cell.setMinimumHeight(150)
                cell.clicked.connect(self._select_day)
                self.grid.addWidget(cell, 0, index)
            return

        events = self.window.store.list_events(*self._month_bounds())
        by_day: dict[str, list[dict]] = {}
        for event in events:
            by_day.setdefault(event["starts_at"][:10], []).append(event)

        first = date(self.view_year, self.view_month, 1)
        offset = first.weekday()
        days_in_month = pycal.monthrange(self.view_year, self.view_month)[1]
        today = date.today()
        for index in range(42):
            day_number = index - offset + 1
            if 1 <= day_number <= days_in_month:
                day = date(self.view_year, self.view_month, day_number)
                cell = DayCell(
                    day,
                    by_day.get(day.isoformat(), []),
                    day == self.selected_date,
                    day == today,
                )
                cell.clicked.connect(self._select_day)
                self.grid.addWidget(cell, index // 7, index % 7)
            else:
                spacer = QWidget()
                spacer.setMinimumHeight(78)
                self.grid.addWidget(spacer, index // 7, index % 7)

    def _build_agenda_grid(self) -> None:
        host = QWidget()
        layout = QVBoxLayout(host)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(8)
        start = datetime.combine(self.selected_date, time.min)
        end = start + timedelta(days=14)
        events = self.window.store.list_events(start.isoformat(), end.isoformat())
        tasks = self.window.store.list_tasks("today")
        tasks += self.window.store.list_tasks("upcoming", 200)
        tasks += self.window.store.list_tasks("overdue", 100)
        seen_tasks: set[int] = set()
        unique_tasks: list[dict] = []
        for task in tasks:
            task_id = int(task.get("id", 0) or 0)
            if task_id in seen_tasks:
                continue
            seen_tasks.add(task_id)
            unique_tasks.append(task)
        tasks = unique_tasks
        by_day: dict[str, list[tuple[datetime, str, str]]] = {}
        for event in events:
            try:
                moment = datetime.fromisoformat(event["starts_at"])
            except ValueError:
                continue
            when = moment.strftime("%I:%M %p").lstrip("0")
            detail = str(event.get("location") or "")
            by_day.setdefault(moment.date().isoformat(), []).append(
                (moment, when, f"{event['title']} · {detail}".strip(" ·"))
            )
        for task in tasks:
            if not task.get("due_at"):
                continue
            try:
                moment = datetime.fromisoformat(str(task["due_at"]))
            except ValueError:
                continue
            if not (start.date() <= moment.date() < end.date()):
                continue
            when = moment.strftime("%I:%M %p").lstrip("0")
            by_day.setdefault(moment.date().isoformat(), []).append(
                (moment, when, f"Task · {task['title']}")
            )
        if not by_day:
            empty = EmptyState(
                "calendar",
                "Nothing ahead",
                "The next two weeks are clear. Add an event or keep the space.",
            )
            layout.addWidget(empty)
        for day_key in sorted(by_day):
            try:
                day = date.fromisoformat(day_key)
            except ValueError:
                continue
            heading = QLabel(day.strftime("%A, %B %d"))
            heading.setStyleSheet("font-weight: 600;")
            layout.addWidget(heading)
            for _moment, when, text in sorted(by_day[day_key]):
                row = QFrame()
                row.setObjectName("FlatCard")
                row_layout = QHBoxLayout(row)
                row_layout.setContentsMargins(10, 7, 10, 7)
                row_layout.setSpacing(10)
                time_label_widget = QLabel(when)
                time_label_widget.setObjectName("Tiny")
                time_label_widget.setFixedWidth(62)
                row_layout.addWidget(time_label_widget)
                label = QLabel(text)
                label.setWordWrap(True)
                row_layout.addWidget(label, 1)
                layout.addWidget(row)
        layout.addStretch(1)
        self.grid.addWidget(host, 0, 0, 1, 7)

    def _build_agenda(self) -> None:
        clear_layout(self.agenda_layout)
        self.agenda_title.setText(self.selected_date.strftime("%A"))
        self.agenda_sub.setText(self.selected_date.strftime("%B %d, %Y"))
        today = date.today()
        horizon = today + timedelta(days=7)
        upcoming = self.window.store.upcoming_events(100)
        next_week = []
        for event in upcoming:
            try:
                start = datetime.fromisoformat(event["starts_at"])
            except ValueError:
                continue
            if today <= start.date() < horizon:
                next_week.append((start, event))
        if next_week:
            busiest_day = max(
                {start.date() for start, _event in next_week},
                key=lambda day: sum(
                    1 for start, _event in next_week if start.date() == day
                ),
            )
            count = len(next_week)
            self.schedule_summary.setText(
                f"Next 7 days: {count} event{'s' if count != 1 else ''}. "
                f"Busiest: {busiest_day.strftime('%A')}."
            )
        else:
            self.schedule_summary.setText("Next 7 days: no events yet.")
        events = self.window.store.events_on(self.selected_date.isoformat())
        tasks = [
            task
            for task in self.window.store.list_tasks("all", 500)
            if str(task.get("due_at") or "").startswith(self.selected_date.isoformat())
        ]
        if not events and not tasks:
            empty = QLabel("Nothing scheduled. A clear day.")
            empty.setObjectName("Muted")
            empty.setWordWrap(True)
            empty.setContentsMargins(0, 12, 0, 12)
            self.agenda_layout.addWidget(empty)
            return
        overlaps = self._overlaps(events)
        if overlaps:
            note = QLabel("Overlap: " + ", ".join(overlaps[:3]))
            note.setObjectName("Tiny")
            note.setStyleSheet(f"color: {PALETTE['danger']};")
            note.setWordWrap(True)
            self.agenda_layout.addWidget(note)
        for event in events:
            row = QFrame()
            row.setObjectName("FlatCard")
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(10, 8, 6, 8)
            row_layout.setSpacing(8)
            when = QLabel(time_label(event["starts_at"]))
            when.setObjectName("Tiny")
            when.setFixedWidth(56)
            row_layout.addWidget(when)
            text = QVBoxLayout()
            text.setContentsMargins(0, 0, 0, 0)
            text.setSpacing(1)
            title = QLabel(event["title"])
            title.setWordWrap(True)
            title.setStyleSheet("font-weight: 600;")
            text.addWidget(title)
            if event.get("location"):
                place = QLabel(event["location"])
                place.setObjectName("Tiny")
                text.addWidget(place)
            row_layout.addLayout(text, 1)
            edit = IconButton("edit", "Edit event", 28)
            edit.clicked.connect(
                lambda _checked=False, event_id=int(event["id"]): self._edit(event_id)
            )
            row_layout.addWidget(edit)
            delete = IconButton("trash", "Delete event", 28)
            delete.clicked.connect(
                lambda _checked=False, event_id=int(event["id"]): self._delete(event_id)
            )
            row_layout.addWidget(delete)
            self.agenda_layout.addWidget(row)
        for task in tasks:
            row = QFrame()
            row.setObjectName("FlatCard")
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(10, 8, 6, 8)
            row_layout.setSpacing(8)
            when = QLabel(time_label(task.get("due_at")))
            when.setObjectName("Tiny")
            when.setFixedWidth(56)
            row_layout.addWidget(when)
            label = QLabel(f"Task · {task['title']}")
            label.setWordWrap(True)
            row_layout.addWidget(label, 1)
            open_task = IconButton("arrow-up-right", "Open task", 28)
            open_task.clicked.connect(
                lambda _checked=False, task_id=int(task["id"]): self._open_task(task_id)
            )
            row_layout.addWidget(open_task)
            self.agenda_layout.addWidget(row)

    def _overlaps(self, events: list[dict]) -> list[str]:
        found: list[str] = []
        for index, event in enumerate(events):
            try:
                start = datetime.fromisoformat(event["starts_at"])
                end = datetime.fromisoformat(
                    str(event.get("ends_at") or event["starts_at"])
                )
            except ValueError:
                continue
            for other in events[index + 1:]:
                try:
                    other_start = datetime.fromisoformat(other["starts_at"])
                    other_end = datetime.fromisoformat(
                        str(other.get("ends_at") or other["starts_at"])
                    )
                except ValueError:
                    continue
                if start < other_end and other_start < end:
                    found.append(f"{event['title']} and {other['title']}")
        return found

    def _open_task(self, task_id: int) -> None:
        self.window.show_page("tasks")
        self.window.pages["tasks"].open_task(task_id)

    def open_event(self, event_id: int) -> None:
        """Open an event by id, from the command palette or another screen."""
        event = next(
            (
                item
                for item in self.window.store.list_events(
                    "0000-01-01", "9999-12-31"
                )
                if int(item["id"]) == int(event_id)
            ),
            None,
        )
        if event is None:
            return
        try:
            self.selected_date = datetime.fromisoformat(event["starts_at"]).date()
            self.view_year = self.selected_date.year
            self.view_month = self.selected_date.month
        except ValueError:
            pass
        self.refresh()
        self._edit(int(event_id))

    # --------------------------------------------------------------- actions

    def _shift_month(self, delta: int) -> None:
        if self.view == "week":
            self.selected_date = self.selected_date + timedelta(days=7 * delta)
            self.view_year = self.selected_date.year
            self.view_month = self.selected_date.month
            self.refresh()
            return
        if self.view == "agenda":
            self.selected_date = self.selected_date + timedelta(days=14 * delta)
            self.view_year = self.selected_date.year
            self.view_month = self.selected_date.month
            self.refresh()
            return
        month = self.view_month + delta
        year = self.view_year
        if month < 1:
            month = 12
            year -= 1
        elif month > 12:
            month = 1
            year += 1
        self.view_year = year
        self.view_month = month
        self.refresh()

    def _go_today(self) -> None:
        today = date.today()
        self.view_year = today.year
        self.view_month = today.month
        self.selected_date = today
        self.refresh()

    def _select_day(self, day: date) -> None:
        self.selected_date = day
        self.view_year = day.year
        self.view_month = day.month
        self.refresh()

    def open_new_event(self) -> None:
        dialog = EventDialog(self.window, self.selected_date)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.values:
            values = dialog.values
            event_id = self.window.store.add_event(
                values["title"],
                values["starts_at"],
                values["ends_at"],
                values["location"],
                values["notes"],
            )
            overlaps = self.window.store.overlapping_events(
                values["starts_at"], values["ends_at"], event_id
            )
            self.window.store.log_activity("calendar", f"added: {values['title']}", "safe")
            self.selected_date = datetime.fromisoformat(values["starts_at"]).date()
            self.refresh()
            self.window.refresh("home")
            if overlaps:
                self.window.notify(
                    "Event added — it overlaps",
                    ", ".join(str(item["title"]) for item in overlaps[:3]),
                )

    def _edit(self, event_id: int) -> None:
        events = self.window.store.list_events("0000-01-01", "9999-12-31")
        event = next((item for item in events if int(item["id"]) == event_id), None)
        if not event:
            return
        dialog = EventDialog(self.window, event=event)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.values:
            values = dialog.values
            self.window.store.update_event(
                event_id,
                title=values["title"],
                starts_at=values["starts_at"],
                ends_at=values["ends_at"],
                location=values["location"],
                notes=values["notes"],
                notified=0,
            )
            self.window.store.log_activity("calendar", f"edited: {values['title']}", "safe")
            self.selected_date = datetime.fromisoformat(values["starts_at"]).date()
            self.refresh()
            self.window.refresh("home")

    def _delete(self, event_id: int) -> None:
        events = self.window.store.events_on(self.selected_date.isoformat())
        event = next((item for item in events if int(item["id"]) == event_id), None)
        if not event:
            return
        dialog = ConfirmDialog(
            "Delete this event?",
            f"“{event['title']}” on {self.selected_date.strftime('%B %d')} will be removed.",
            self.window,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.window.store.delete_event(event_id)
            self.window.store.log_activity("calendar", f"deleted: {event['title']}", "safe")
            self.refresh()
            self.window.refresh("home")
