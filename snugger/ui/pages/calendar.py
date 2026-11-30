"""A local month calendar with a day agenda."""

from __future__ import annotations

import calendar as pycal
from datetime import date, datetime, time, timedelta

from PyQt6.QtCore import QDate, QTime, Qt, pyqtSignal
from PyQt6.QtWidgets import (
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

        layout.addWidget(self._label("What is it?"))
        self.title = QLineEdit()
        self.title.setPlaceholderText("Dentist, focus block, call with Sam…")
        self.title.setText((event or {}).get("title", ""))
        layout.addWidget(self.title)

        row = QHBoxLayout()
        row.setSpacing(10)
        date_box = QVBoxLayout()
        date_box.setSpacing(4)
        date_box.addWidget(self._label("Date"))
        self.date_edit = QDateEdit()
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
        self.start_time.setDisplayFormat("h:mm AP")
        self.start_time.setTime(QTime(start_time.hour, start_time.minute))
        start_box.addWidget(self.start_time)
        row.addLayout(start_box)

        end_box = QVBoxLayout()
        end_box.setSpacing(4)
        end_box.addWidget(self._label("Ends"))
        self.end_time = QTimeEdit()
        self.end_time.setDisplayFormat("h:mm AP")
        self.end_time.setTime(QTime(end_time.hour, end_time.minute))
        end_box.addWidget(self.end_time)
        row.addLayout(end_box)
        layout.addLayout(row)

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

        self.error = QLabel("")
        self.error.setObjectName("Error")
        self.error.hide()
        layout.addWidget(self.error)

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
        self.title.setFocus()

    @staticmethod
    def _label(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("SectionLabel")
        return label

    def _save(self) -> None:
        title = self.title.text().strip()
        if not title:
            self.error.setText("An event needs a title.")
            self.error.show()
            return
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
        self.values = {
            "title": title,
            "starts_at": start.replace(second=0, microsecond=0).isoformat(),
            "ends_at": end.replace(second=0, microsecond=0).isoformat(),
            "location": self.location.text().strip(),
            "notes": self.notes.toPlainText().strip(),
        }
        self.accept()


class DayCell(QFrame):
    clicked = pyqtSignal(object)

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
                f"QFrame#DayCell {{ background: #FFF8F2; border: 1px solid {PALETTE['accent']}; border-radius: 9px; }}"
            )
        elif is_today:
            self.setStyleSheet(
                f"QFrame#DayCell {{ background: {PALETTE['accent_soft']}; border: 1px solid #E4C6B6; border-radius: 9px; }}"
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
        month_bar.addSpacing(8)
        month_bar.addWidget(today_button)
        month_bar.addStretch(1)
        layout.addLayout(month_bar)

        body = QHBoxLayout()
        body.setSpacing(14)

        calendar_card = Card()
        calendar_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        weekdays = QHBoxLayout()
        weekdays.setSpacing(4)
        for name in ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"):
            label = QLabel(name)
            label.setObjectName("Tiny")
            label.setFont(kicker_font())
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            weekdays.addWidget(label, 1)
        calendar_card.body.addLayout(weekdays)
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
        self.agenda_card.body.addWidget(self.agenda_title)
        self.agenda_card.body.addWidget(self.agenda_sub)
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

        self.refresh()

    # ---------------------------------------------------------------- refresh

    def refresh(self) -> None:
        self.month_label.setText(
            f"{pycal.month_name[self.view_month]} {self.view_year}"
        )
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

    def _build_agenda(self) -> None:
        clear_layout(self.agenda_layout)
        self.agenda_title.setText(self.selected_date.strftime("%A"))
        self.agenda_sub.setText(self.selected_date.strftime("%B %d, %Y"))
        events = self.window.store.events_on(self.selected_date.isoformat())
        if not events:
            empty = QLabel("Nothing scheduled. A clear day.")
            empty.setObjectName("Muted")
            empty.setWordWrap(True)
            empty.setContentsMargins(0, 12, 0, 12)
            self.agenda_layout.addWidget(empty)
            return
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
            delete = IconButton("trash", "Delete event", 28)
            delete.clicked.connect(
                lambda _checked=False, event_id=int(event["id"]): self._delete(event_id)
            )
            row_layout.addWidget(delete)
            self.agenda_layout.addWidget(row)

    # --------------------------------------------------------------- actions

    def _shift_month(self, delta: int) -> None:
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
            self.window.store.add_event(
                values["title"],
                values["starts_at"],
                values["ends_at"],
                values["location"],
                values["notes"],
            )
            self.window.store.log_activity("calendar", f"added: {values['title']}", "safe")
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
