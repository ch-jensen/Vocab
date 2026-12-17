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


def add_card(store, key, state, due):
    lex_id, stem = key
    store.con.execute("INSERT INTO cards (lex_id, stem, state, due, created_at) "
                      "VALUES (?, ?, ?, ?, ?)", (lex_id, stem, state, ts(due), ts(NOW)))
    store.con.commit()


def hebrew_keys(store, n):
    from vocab import decks
    from vocab.decks import DeckConfig
    return [tuple(k) for k in decks.deck_cards(store.con, DeckConfig(plan_id="hebrew-frequency"))[:n]]


def test_due_words_counts_cards_due_now_in_decks(store):
    from vocab import decks
    from vocab.decks import DeckConfig
    a, b, c, d, e, f = hebrew_keys(store, 6)
    decks.create_deck(store, "Frequency", DeckConfig(plan_id="hebrew-frequency"))
    decks.create_deck(store, "Also", DeckConfig(plan_id="hebrew-frequency"))   # same cards
    add_card(store, a, 2, NOW - timedelta(days=2))          # learned, overdue
    add_card(store, b, 2, NOW + timedelta(hours=3))         # learned, due later today: not now
    add_card(store, c, 2, NOW + timedelta(days=3))          # not yet
    add_card(store, d, 1, NOW - timedelta(minutes=5))       # learning, due
    add_card(store, e, 1, NOW + timedelta(minutes=10))      # learning, in 10 minutes
    add_card(store, f, 3, NOW - timedelta(days=1))          # relearning, left from yesterday
    add_card(store, (a[0], "qal"), 1, NOW - timedelta(hours=1))   # a stem card no deck has
    assert reminder.due_words(store, NOW) == 3                     # a, d, f: once each
    assert reminder.message(3) == "3 words to review now."
    assert reminder.message(1) == "1 word to review now."


def test_no_decks_nothing_due(store):
    (a,) = hebrew_keys(store, 1)
    add_card(store, a, 2, NOW - timedelta(days=2))           # a card, but no deck shows it
    assert reminder.due_words(store, NOW) == 0


def test_count_in_file(store, tmp_path):
    from vocab import decks
    from vocab.decks import DeckConfig
    assert reminder.count_in_file(tmp_path / "missing.sqlite") == 0
    decks.create_deck(store, "Frequency", DeckConfig(plan_id="hebrew-frequency"))
    add_card(store, hebrew_keys(store, 1)[0], 2, NOW - timedelta(days=400))
    assert reminder.count_in_file(store.user_db) == 1


def test_run_check_notifies_only_when_due(store, monkeypatch):
    from vocab import decks
    from vocab.decks import DeckConfig
    shown = []
    monkeypatch.setattr(reminder, "notify", lambda n, open_app: shown.append(n))
    decks.create_deck(store, "Frequency", DeckConfig(plan_id="hebrew-frequency"))
    store.set_meta(reminder.META_TIME, "08:00")          # the reminder is on
    nine = local(9, 0)
    assert reminder.run_check(store.user_db, now=nine) == 0
    assert shown == []                                   # nothing due: silent
    add_card(store, hebrew_keys(store, 1)[0], 2, NOW - timedelta(days=400))
    reminder.run_check(store.user_db, now=nine)
    assert shown == [1]
    reminder.run_check(store.user_db, now=nine + timedelta(minutes=20))   # unlocked again
    assert shown == [1]                                  # at most once an hour
    reminder.run_check(store.user_db, now=local(11, 0))  # the next scheduled check
    assert shown == [1, 1]


def local(hour, minute):
    """Today at hour:minute local time (the reminder hours are local)."""
    return datetime(2026, 12, 1, hour, minute).astimezone()


def test_should_notify_only_within_reminder_hours(store):
    assert not reminder.should_notify(store, local(9, 0))          # reminder off
    store.set_meta(reminder.META_TIME, "08:00")                    # 08:00 ... 20:00
    assert not reminder.should_notify(store, local(6, 30))         # woke up early: quiet
    assert reminder.should_notify(store, local(8, 0))
    assert reminder.should_notify(store, local(20, 59))            # an hour after the last check
    assert not reminder.should_notify(store, local(21, 0))
    assert not reminder.should_notify(store, local(23, 30))        # unlocked at night: quiet
    store.set_meta(reminder.META_REPEAT, "0")                      # 08:00 only
    assert reminder.should_notify(store, local(8, 45))
    assert not reminder.should_notify(store, local(9, 30))
    store.set_meta(reminder.META_REPEAT, "1")
    store.set_meta(reminder.META_LAST_SHOWN,
                   local(10, 0).astimezone(timezone.utc).isoformat())
    assert not reminder.should_notify(store, local(10, 30))        # shown half an hour ago
    assert reminder.should_notify(store, local(11, 0))


def test_check_command(tmp_path):
    cmd = reminder.check_command(tmp_path / "user.sqlite")
    assert cmd[-3:] == ["--check-due", "--user-db", str((tmp_path / "user.sqlite").resolve())]
    assert "-m" in cmd and "vocab.gui" in cmd           # not packaged: Python with the module


def test_check_times():
    assert reminder.check_times("08:00") == [(8, 0), (11, 0), (14, 0), (17, 0), (20, 0)]
    assert reminder.check_times("09:30") == [(9, 30), (12, 30), (15, 30), (18, 30)]
    assert reminder.check_times("18:00") == [(18, 0), (21, 0)]          # 21:00 is the last
    assert reminder.check_times("22:15") == [(22, 15)]
    assert reminder.check_times("08:00", repeat=False) == [(8, 0)]
    assert reminder.describe("15:00") == "15:00, 18:00 and 21:00"
    assert reminder.describe("15:00", repeat=False) == "15:00"


def test_task_xml():
    xml_text = reminder.task_xml([r"C:\Program Files\Vocab\Vocab.exe", "--check-due"], "07:05",
                                 repeat=False)
    doc = xml.dom.minidom.parseString(xml_text.split("\n", 1)[1])
    text = lambda tag: doc.getElementsByTagName(tag)[0].firstChild.data
    assert text("StartBoundary").endswith("T07:05:00")
    assert text("Command") == r"C:\Program Files\Vocab\Vocab.exe"
    assert text("Arguments") == "--check-due"
    assert text("StartWhenAvailable") == "true"
    assert text("WorkingDirectory") == str(reminder.APP_ROOT)      # -m vocab.gui from source
    repeated = xml.dom.minidom.parseString(
        reminder.task_xml(["x"], "08:00").split("\n", 1)[1])
    starts = [n.firstChild.data[-8:] for n in repeated.getElementsByTagName("StartBoundary")]
    assert starts == ["08:00:00", "11:00:00", "14:00:00", "17:00:00", "20:00:00"]
    with pytest.raises(ValueError):
        reminder.task_xml(["x"], "25:00")


def test_task_xml_wake_logon_unlock():
    doc = xml.dom.minidom.parseString(
        reminder.task_xml(["x"], "08:00", user="PC\\Ann").split("\n", 1)[1])
    tags = lambda tag: doc.getElementsByTagName(tag)
    assert len(tags("CalendarTrigger")) == 5
    wake = tags("EventTrigger")[0]
    query = wake.getElementsByTagName("Subscription")[0].firstChild.data
    assert "Power-Troubleshooter" in query and "EventID=1" in query
    assert tags("LogonTrigger")[0].getElementsByTagName("UserId")[0].firstChild.data == "PC\\Ann"
    unlock = tags("SessionStateChangeTrigger")[0]
    assert unlock.getElementsByTagName("StateChange")[0].firstChild.data == "SessionUnlock"
    assert all(t.getElementsByTagName("Delay")[0].firstChild.data == "PT1M"
               for t in (wake, tags("LogonTrigger")[0], unlock))
    no_user = reminder.task_xml(["x"], "08:00")                  # no user known: wake only
    assert "<EventTrigger>" in no_user and "LogonTrigger" not in no_user


def test_agent_plist():
    data = plistlib.loads(reminder.agent_plist(["/Applications/Vocab.app/Contents/MacOS/Vocab",
                                                "--check-due"], "18:30"))
    assert data["Label"] == reminder.AGENT_LABEL
    assert data["StartCalendarInterval"] == [{"Hour": 18, "Minute": 30}]   # 21:30 is too late
    data = plistlib.loads(reminder.agent_plist(["/x", "--check-due"], "14:00"))
    assert data["StartCalendarInterval"] == [{"Hour": h, "Minute": 0} for h in (14, 17, 20)]
    assert data["ProgramArguments"][-1] == "--check-due"


def test_enable_disable_refresh(store, monkeypatch):
    calls = []
    monkeypatch.setattr(reminder.sys, "platform", "win32")
    monkeypatch.setattr(reminder, "_install_windows",
                        lambda cmd, at, repeat: calls.append(("on", at, repeat)))
    monkeypatch.setattr(reminder, "_remove_windows", lambda: calls.append(("off",)))
    assert reminder.current(store) is None
    assert reminder.repeats(store)                       # on by default
    reminder.enable(store, "08:15", repeat=False)
    assert reminder.current(store) == "08:15" and calls == [("on", "08:15", False)]
    assert not reminder.repeats(store)
    reminder.refresh(store)                              # same app: nothing to do
    assert len(calls) == 1
    store.set_meta(reminder.META_COMMAND, "old path")    # the app has moved
    reminder.refresh(store)
    assert calls[-1] == ("on", "08:15", False)             # keeps the repeat setting
    registered = store.get_meta(reminder.META_COMMAND)
    store.set_meta(reminder.META_COMMAND, registered.replace(f"#layout {reminder.LAYOUT}",
                                                             "#layout 1"))
    n = len(calls)
    reminder.refresh(store)                              # registered by an older version
    assert len(calls) == n + 1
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
                        lambda s, at, repeat: (seen.append((at, repeat)),
                                               s.set_meta(reminder.META_TIME, at)))
    monkeypatch.setattr(reminder, "disable", lambda s: seen.append("off"))
    dialog = ReminderDialog(store)
    assert not dialog.enabled.isChecked() and not dialog.time.isEnabled()
    dialog.enabled.setChecked(True)
    dialog.time.setTime(QTime(7, 30))
    assert dialog.repeat.isChecked() and dialog.repeat.isEnabled()
    assert dialog.schedule.text() == "Checks at 07:30, 10:30, 13:30, 16:30 and 19:30."
    dialog.repeat.setChecked(False)
    assert dialog.schedule.text() == "Checks at 07:30."
    dialog.repeat.setChecked(True)
    dialog.accept()
    assert seen == [("07:30", True)]
    dialog = ReminderDialog(store)                       # opens with the saved time
    assert dialog.enabled.isChecked() and dialog.time.time() == QTime(7, 30)
    dialog.enabled.setChecked(False)
    dialog.accept()
    assert seen[-1] == "off"


def test_maximum_interval_counts_in_reminder_and_forecast(store):
    from vocab import decks, stats
    from vocab.decks import DeckConfig
    a, b = hebrew_keys(store, 2)
    for key, days_ago in ((a, 31), (b, 27)):
        add_card(store, key, 2, NOW + timedelta(days=200))
        store.con.execute("UPDATE cards SET last_review = ? WHERE lex_id = ?",
                          (ts(NOW - timedelta(days=days_ago)), key[0]))
    decks.create_deck(store, "Free", DeckConfig(plan_id="hebrew-frequency"))
    assert reminder.due_words(store, NOW) == 0
    assert sum(n for _, n in stats.forecast(store, 30, NOW)) == 0
    decks.create_deck(store, "Sixty", DeckConfig(plan_id="hebrew-frequency", max_interval=60))
    assert reminder.due_words(store, NOW) == 0
    decks.create_deck(store, "Thirty", DeckConfig(plan_id="hebrew-frequency", max_interval=30))
    assert reminder.due_words(store, NOW) == 1                     # the shortest maximum counts
    fc = [n for _, n in stats.forecast(store, 30, NOW)]
    assert fc[0] == 1 and fc[3] == 1 and sum(fc) == 2
