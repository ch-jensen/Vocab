"""File → Daily reminder…: turn the review reminder on or off and choose its time."""

from __future__ import annotations

import sys

from PySide6.QtCore import QTime
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel,
                               QMessageBox, QTimeEdit, QVBoxLayout)

from .. import reminder
from ..store import Store


class ReminderDialog(QDialog):
    def __init__(self, store: Store, parent=None):
        super().__init__(parent)
        self.store = store
        self.setWindowTitle("Daily reminder")
        at = reminder.current(store)

        self.enabled = QCheckBox("Remind me when I have words to review")
        self.enabled.setChecked(at is not None)
        self.time = QTimeEdit(QTime.fromString(at or reminder.DEFAULT_TIME, "HH:mm"))
        self.time.setDisplayFormat("HH:mm")
        self.repeat = QCheckBox(f"Remind me again every {reminder.REPEAT_HOURS} hours while "
                                f"words are waiting (until {reminder.LAST_HOUR}:00)")
        self.repeat.setChecked(reminder.repeats(store))
        self.schedule = QLabel()
        self.schedule.setObjectName("muted")
        for widget in (self.time, self.repeat, self.schedule):
            self.enabled.toggled.connect(widget.setEnabled)
            widget.setEnabled(self.enabled.isChecked())
        self.time.timeChanged.connect(self._update_schedule)
        self.repeat.toggled.connect(self._update_schedule)
        self._update_schedule()
        when = QHBoxLayout()
        when.addWidget(QLabel("Every day at"))
        when.addWidget(self.time)
        when.addStretch()

        system = ("Task Scheduler" if sys.platform == "win32" else
                  "a LaunchAgent" if sys.platform == "darwin" else "")
        note = QLabel(
            "Vocab doesn't need to be open: at these times it checks for words that are due "
            "and shows a notification if there are any, so the reminders stop once you have "
            "studied. If the computer is off or asleep, the check runs when it wakes up. The "
            f"reminder is kept in {system} for your user only."
            if reminder.supported() else
            "Reminders are only available on Windows and macOS.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        if not reminder.supported():
            for widget in (self.enabled, self.time, self.repeat, self.schedule):
                widget.setEnabled(False)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.enabled)
        layout.addLayout(when)
        layout.addWidget(self.repeat)
        layout.addWidget(self.schedule)
        layout.addWidget(note)
        layout.addWidget(buttons)
        self.setMinimumWidth(420)

    def _update_schedule(self) -> None:
        at = self.time.time().toString("HH:mm")
        self.schedule.setText("Checks at " + reminder.describe(at, self.repeat.isChecked()) + ".")

    def accept(self) -> None:
        try:
            if self.enabled.isChecked():
                reminder.enable(self.store, self.time.time().toString("HH:mm"),
                                self.repeat.isChecked())
            elif reminder.current(self.store) is not None:
                reminder.disable(self.store)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Daily reminder", f"The reminder could not be set up:\n{exc}")
            return
        super().accept()
