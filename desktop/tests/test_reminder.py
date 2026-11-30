"""The daily review reminder: counting due words, the system registration, the dialog."""

import os
import plistlib
import sys
import xml.dom.minidom
from datetime import datetime, timedelta, timezone

import pytest

from vocab import reminder
from vocab.store import Store, ts

NOW = datetime(2026, 11, 30, 9, 0, tzinfo=timezone.utc)


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "user.sqlite") as s:
        yield s


def add_card(store, lex_id, state, due):
    store.con.execute("INSERT INTO cards (lex_id, stem, state, due, created_at) "
                      "VALUES (?, '*', ?, ?, ?)", (lex_id, state, ts(due), ts(NOW)))
    store.con.commit()


def test_due_words_counts_due_and_learning(store):
    tz = timezone.utc                                   # the day starts at 04:00 UTC here
    add_card(store, "hbo:A", 2, NOW - timedelta(days=2))         # overdue review
    add_card(store, "hbo:B", 2, NOW + timedelta(hours=10))       # due later today (before 04:00)
    add_card(store, "hbo:C", 2, NOW + timedelta(days=3))         # not yet
    add_card(store, "hbo:D", 1, NOW - timedelta(minutes=5))      # learning, due
    add_card(store, "hbo:E", 1, NOW + timedelta(minutes=10))     # learning, later
    add_card(store, "hbo:F", 3, NOW - timedelta(days=1))         # relearning, left from yesterday
    assert reminder.due_words(store.con, NOW, tz) == 4
    assert reminder.message(4) == "4 words to review today."
    assert reminder.message(1) == "1 word to review today."


def test_count_in_file(store, tmp_path):
    assert reminder.count_in_file(tmp_path / "missing.sqlite") == 0
    add_card(store, "hbo:A", 2, NOW - timedelta(days=400))
    assert reminder.count_in_file(store.user_db) == 1


def test_run_check_notifies_only_when_due(store, monkeypatch):
    shown = []
    monkeypatch.setattr(reminder, "notify", lambda n, open_app: shown.append(n))
    assert reminder.run_check(store.user_db) == 0
    assert shown == []                                   # nothing due: silent
    add_card(store, "hbo:A", 2, NOW - timedelta(days=400))
    reminder.run_check(store.user_db)
    assert shown == [1]


def test_check_command(tmp_path):
    cmd = reminder.check_command(tmp_path / "user.sqlite")
    assert cmd[-3:] == ["--check-due", "--user-db", str((tmp_path / "user.sqlite").resolve())]
    assert "-m" in cmd and "vocab.gui" in cmd           # not packaged: Python with the module


def test_task_xml():
    xml_text = reminder.task_xml([r"C:\Program Files\Vocab\Vocab.exe", "--check-due"], "07:05")
    doc = xml.dom.minidom.parseString(xml_text.split("\n", 1)[1])
    text = lambda tag: doc.getElementsByTagName(tag)[0].firstChild.data
    assert text("StartBoundary").endswith("T07:05:00")
    assert text("Command") == r"C:\Program Files\Vocab\Vocab.exe"
    assert text("Arguments") == "--check-due"
    assert text("StartWhenAvailable") == "true"
    assert text("WorkingDirectory") == str(reminder.APP_ROOT)      # -m vocab.gui from source
    with pytest.raises(ValueError):
        reminder.task_xml(["x"], "25:00")


def test_agent_plist():
    data = plistlib.loads(reminder.agent_plist(["/Applications/Vocab.app/Contents/MacOS/Vocab",
                                                "--check-due"], "20:30"))
    assert data["Label"] == reminder.AGENT_LABEL
    assert data["StartCalendarInterval"] == {"Hour": 20, "Minute": 30}
    assert data["ProgramArguments"][-1] == "--check-due"


def test_enable_disable_refresh(store, monkeypatch):
    calls = []
    monkeypatch.setattr(reminder.sys, "platform", "win32")
    monkeypatch.setattr(reminder, "_install_windows", lambda cmd, at: calls.append(("on", at)))
    monkeypatch.setattr(reminder, "_remove_windows", lambda: calls.append(("off",)))
    assert reminder.current(store) is None
    reminder.enable(store, "08:15")
    assert reminder.current(store) == "08:15" and calls == [("on", "08:15")]
    reminder.refresh(store)                              # same app: nothing to do
    assert len(calls) == 1
    store.set_meta(reminder.META_COMMAND, "old path")    # the app has moved
    reminder.refresh(store)
    assert calls[-1] == ("on", "08:15")
    reminder.disable(store)
    assert reminder.current(store) is None and calls[-1] == ("off",)


def test_reminder_dialog(store, monkeypatch):
    pytest.importorskip("PySide6.QtWidgets")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QTime
    from PySide6.QtWidgets import QApplication
    from vocab.gui.app import VocabApplication
    from vocab.gui.reminder_dialog import ReminderDialog
    QApplication.instance() or VocabApplication([])
    seen = []
    monkeypatch.setattr(reminder, "supported", lambda: True)
    monkeypatch.setattr(reminder, "enable",
                        lambda s, at: (seen.append(at), s.set_meta(reminder.META_TIME, at)))
    monkeypatch.setattr(reminder, "disable", lambda s: seen.append("off"))
    dialog = ReminderDialog(store)
    assert not dialog.enabled.isChecked() and not dialog.time.isEnabled()
    dialog.enabled.setChecked(True)
    dialog.time.setTime(QTime(7, 30))
    dialog.accept()
    assert seen == ["07:30"]
    dialog = ReminderDialog(store)                       # opens with the saved time
    assert dialog.enabled.isChecked() and dialog.time.time() == QTime(7, 30)
    dialog.enabled.setChecked(False)
    dialog.accept()
    assert seen[-1] == "off"
