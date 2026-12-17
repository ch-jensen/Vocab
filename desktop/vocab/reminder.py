"""The daily review reminder.

At a time the user chooses, the operating system starts Vocab with ``--check-due``
(Windows: a task in Task Scheduler; macOS: a LaunchAgent). Vocab then counts the
words due for review, shows a notification if there are any, and quits. Nothing
runs in the background in between, and nothing needs administrator rights.
"""

from __future__ import annotations

import os
import plistlib
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from xml.sax.saxutils import escape

from . import decks
from .store import APP_ROOT, Store, default_user_db, parse_ts, ts

TASK_NAME = "Vocab review reminder"                       # Windows Task Scheduler
AGENT_LABEL = "io.github.ch-jensen.vocab.reminder"         # macOS LaunchAgent
META_TIME = "reminder_time"                                # "HH:MM", or absent when off
META_COMMAND = "reminder_command"                          # what was registered, to re-register
META_REPEAT = "reminder_repeat"                            # "1": check again every few hours
META_LAST_SHOWN = "reminder_last_shown"                    # when the last notification was shown
MIN_GAP = timedelta(minutes=55)                            # at most one notification an hour
# Raised when the registered task or agent changes, so the app registers it again
# after an update (2: wake, log-on and unlock triggers).
LAYOUT = 2
DEFAULT_TIME = "08:00"
REPEAT_HOURS = 3                                           # checks again every 3 hours ...
LAST_HOUR = 21                                             # ... the last one at 21:00 at the latest


# --- counting -------------------------------------------------------------
def deck_keys(store: Store) -> set[tuple[str, str]]:
    """The cards of all decks. Cards in no deck (e.g. from a deleted deck, or stems
    from a deck that no longer learns stems separately) are never shown, so they
    don't count."""
    keys: set[tuple[str, str]] = set()
    for deck in decks.list_decks(store):
        keys.update((k.lex_id, k.stem) for k in decks.deck_cards(store.con, deck.config))
    return keys


def due_words(store: Store, now: datetime | None = None) -> int:
    """Cards to review now: cards in a deck, learned or in learning, whose time has
    come (or whose deck's maximum interval has passed). A card in several decks
    counts once."""
    now = now or datetime.now(timezone.utc)
    keys = deck_keys(store)
    due = {(r[0], r[1]) for r in store.con.execute(
        "SELECT lex_id, stem FROM cards WHERE state IN (1, 2, 3) AND due <= ?", (ts(now),))}
    limits = decks.interval_limits(store)
    if limits:
        for lex_id, stem, last in store.con.execute(
                "SELECT lex_id, stem, last_review FROM cards "
                "WHERE state = 2 AND due > ? AND last_review IS NOT NULL", (ts(now),)):
            days = limits.get((lex_id, stem))
            if days is not None and decks.latest_due(parse_ts(last), days) <= now:
                due.add((lex_id, stem))
    return len(due & keys)


def message(n: int) -> str:
    return f"{n} {'word' if n == 1 else 'words'} to review now."


def count_in_file(user_db: Path, bhsa_db: Path | None = None) -> int:
    """Cards to review now in a user database; 0 if there is none yet."""
    if not user_db.exists():
        return 0
    try:
        with Store(user_db, bhsa_db) as store:
            return due_words(store)
    except (sqlite3.Error, OSError, RuntimeError):
        return 0


# --- the command the system runs -------------------------------------------
def app_command() -> list[str]:
    """How to start Vocab: the app itself when packaged, else Python with the module."""
    if getattr(sys, "frozen", False):
        return [sys.executable]
    python = Path(sys.executable)
    if sys.platform == "win32" and (python.parent / "pythonw.exe").exists():
        python = python.parent / "pythonw.exe"              # no console window
    return [str(python), "-m", "vocab.gui"]


def check_command(user_db: Path | None = None) -> list[str]:
    cmd = [*app_command(), "--check-due"]
    if user_db and Path(user_db).resolve() != default_user_db().resolve():
        cmd += ["--user-db", str(Path(user_db).resolve())]
    return cmd


def parse_time(text: str) -> tuple[int, int]:
    hour, minute = (int(part) for part in text.split(":"))
    if not (0 <= hour < 24 and 0 <= minute < 60):
        raise ValueError(f"Not a time: {text}")
    return hour, minute


def check_times(at: str, repeat: bool = True) -> list[tuple[int, int]]:
    """The day's checks: the chosen time and, with `repeat`, every REPEAT_HOURS after
    it up to LAST_HOUR:00. A check with nothing due shows nothing, so the reminders
    stop once the day's words are done."""
    hour, minute = parse_time(at)
    times = [(hour, minute)]
    while repeat:
        hour += REPEAT_HOURS
        if hour * 60 + minute > LAST_HOUR * 60:
            break
        times.append((hour, minute))
    return times


def describe(at: str, repeat: bool = True) -> str:
    """'08:00, 11:00, 14:00, 17:00 and 20:00'."""
    times = [f"{h:02d}:{m:02d}" for h, m in check_times(at, repeat)]
    return times[0] if len(times) == 1 else ", ".join(times[:-1]) + " and " + times[-1]


# --- Windows: Task Scheduler ----------------------------------------------
WAKE_QUERY = ("<QueryList><Query Id=\"0\" Path=\"System\"><Select Path=\"System\">"
              "*[System[Provider[@Name='Microsoft-Windows-Power-Troubleshooter'] and EventID=1]]"
              "</Select></Query></QueryList>")


def windows_user() -> str | None:
    """DOMAIN\\user of the current user, for the log-on and unlock triggers."""
    user, domain = os.environ.get("USERNAME"), os.environ.get("USERDOMAIN")
    return f"{domain}\\{user}" if user and domain else None


def task_xml(command: list[str], at: str, repeat: bool = True, user: str | None = None) -> str:
    """A daily task for the current user, with a trigger per check.

    Windows does not reliably run a missed check after sleep, even with
    StartWhenAvailable, so the task also runs a minute after the computer wakes up
    and, for `user`, after logging on and unlocking. Those extra runs notify only
    within the reminder hours and at most once an hour (see `should_notify`)."""
    args = subprocess.list2cmdline(command[1:])
    triggers = "".join(f"""
    <CalendarTrigger>
      <StartBoundary>2026-01-01T{h:02d}:{m:02d}:00</StartBoundary>
      <Enabled>true</Enabled>
      <ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay>
    </CalendarTrigger>""" for h, m in check_times(at, repeat))
    triggers += f"""
    <EventTrigger>
      <Enabled>true</Enabled>
      <Subscription>{escape(WAKE_QUERY)}</Subscription>
      <Delay>PT1M</Delay>
    </EventTrigger>"""
    if user:
        triggers += f"""
    <LogonTrigger>
      <Enabled>true</Enabled>
      <UserId>{escape(user)}</UserId>
      <Delay>PT1M</Delay>
    </LogonTrigger>
    <SessionStateChangeTrigger>
      <Enabled>true</Enabled>
      <StateChange>SessionUnlock</StateChange>
      <UserId>{escape(user)}</UserId>
      <Delay>PT1M</Delay>
    </SessionStateChangeTrigger>"""
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Shows a notification when Vocab has words for you to review.</Description></RegistrationInfo>
  <Triggers>{triggers}
  </Triggers>
  <Principals><Principal id="Author"><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <ExecutionTimeLimit>PT5M</ExecutionTimeLimit>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author">
    <Exec><Command>{escape(command[0])}</Command><Arguments>{escape(args)}</Arguments>
      <WorkingDirectory>{escape(str(APP_ROOT))}</WorkingDirectory></Exec>
  </Actions>
</Task>
"""


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(cmd, capture_output=True, text=True, creationflags=flags)


def _install_windows(command: list[str], at: str, repeat: bool) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "task.xml"
        path.write_text(task_xml(command, at, repeat, windows_user()), encoding="utf-16")
        r = _run(["schtasks", "/Create", "/TN", TASK_NAME, "/XML", str(path), "/F"])
    if r.returncode:
        raise OSError((r.stderr or r.stdout).strip() or "schtasks failed")


def _remove_windows() -> None:
    _run(["schtasks", "/Delete", "/TN", TASK_NAME, "/F"])     # fine if there is none


# --- macOS: LaunchAgent ----------------------------------------------------
def agent_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{AGENT_LABEL}.plist"


def agent_plist(command: list[str], at: str, repeat: bool = True) -> bytes:
    """A LaunchAgent that runs at each check every day (launchd runs a missed check
    when the Mac wakes up)."""
    times = [{"Hour": h, "Minute": m} for h, m in check_times(at, repeat)]
    return plistlib.dumps({"Label": AGENT_LABEL, "ProgramArguments": command,
                           "StartCalendarInterval": times,
                           "WorkingDirectory": str(APP_ROOT),
                           "ProcessType": "Background"})


def _install_mac(command: list[str], at: str, repeat: bool) -> None:
    path = agent_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    domain = f"gui/{os.getuid()}"
    _run(["launchctl", "bootout", domain, str(path)])         # an older version, if any
    path.write_bytes(agent_plist(command, at, repeat))
    r = _run(["launchctl", "bootstrap", domain, str(path)])
    if r.returncode:
        raise OSError((r.stderr or r.stdout).strip() or "launchctl failed")


def _remove_mac() -> None:
    path = agent_path()
    if path.exists():
        _run(["launchctl", "bootout", f"gui/{os.getuid()}", str(path)])
        path.unlink()


# --- the setting ----------------------------------------------------------
def supported() -> bool:
    return sys.platform in ("win32", "darwin")


def current(store: Store) -> str | None:
    """The reminder time ("HH:MM"), or None when the reminder is off."""
    return store.get_meta(META_TIME) or None


def repeats(store: Store) -> bool:
    """Whether the reminder checks again every REPEAT_HOURS (the default)."""
    return store.get_meta(META_REPEAT, "1") == "1"


def enable(store: Store, at: str, repeat: bool = True) -> None:
    """Remind every day at `at` ("HH:MM") and, with `repeat`, every REPEAT_HOURS
    after it while words are waiting. Raises OSError if the system refuses."""
    parse_time(at)
    command = check_command(store.user_db)
    if sys.platform == "win32":
        _install_windows(command, at, repeat)
    elif sys.platform == "darwin":
        _install_mac(command, at, repeat)
    else:
        raise OSError("Reminders are only available on Windows and macOS.")
    store.set_meta(META_TIME, at)
    store.set_meta(META_REPEAT, "1" if repeat else "0")
    store.set_meta(META_COMMAND, registration(command))


def disable(store: Store) -> None:
    if sys.platform == "win32":
        _remove_windows()
    elif sys.platform == "darwin":
        _remove_mac()
    store.con.execute("DELETE FROM meta WHERE key IN (?, ?, ?, ?)",
                      (META_TIME, META_COMMAND, META_REPEAT, META_LAST_SHOWN))
    store.con.commit()


def registration(command: list[str]) -> str:
    """What was registered: the command and the layout of the task."""
    return f"{subprocess.list2cmdline(command)} #layout {LAYOUT}"


def refresh(store: Store) -> None:
    """At start-up: register the reminder again if the app has moved (e.g. after an
    update to another folder) or the task has changed (LAYOUT), so the system never
    runs an old path or an old task."""
    at = current(store)
    if not at or not supported():
        return
    if store.get_meta(META_COMMAND) != registration(check_command(store.user_db)):
        try:
            enable(store, at, repeats(store))
        except OSError:
            pass


# --- the notification -----------------------------------------------------
def notify(n: int, open_app) -> None:
    """Show 'n words to review' with the system's notifications."""
    title, text = "Vocab", message(n)
    if sys.platform == "darwin":
        script = (f'display notification "{text}" with title "{title}" '
                  f'sound name "default"')
        _run(["osascript", "-e", script])
        return
    # Windows (and Linux): a tray icon's message, shown as a toast on Windows 10/11.
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QSystemTrayIcon
    app = QApplication.instance()
    tray = QSystemTrayIcon(app.windowIcon())
    tray.setToolTip("Vocab")
    tray.show()

    opened = []

    def clicked():                     # one click can emit both signals: open Vocab once
        if not opened:
            opened.append(True)
            open_app()
        app.quit()
    tray.messageClicked.connect(clicked)
    tray.activated.connect(lambda reason: clicked())
    tray.showMessage(title, text + " Click to open Vocab.", app.windowIcon(), 15000)
    QTimer.singleShot(20000, app.quit)            # leave the message up for a while
    app.exec()
    tray.hide()


def should_notify(store: Store, now: datetime) -> bool:
    """Whether a check at `now` may show a notification: the reminder is on, it is
    within the reminder hours (from the chosen time to an hour after the last
    check), and no notification was shown in the last hour. Scheduled checks are
    always within the hours; this keeps the wake, log-on and unlock checks quiet
    at night and when the screen is unlocked several times in a row."""
    at = current(store)
    if not at:
        return False                       # turned off (an old task may still exist)
    times = check_times(at, repeats(store))
    local = now.astimezone()
    minute = local.hour * 60 + local.minute
    first = times[0][0] * 60 + times[0][1]
    last = times[-1][0] * 60 + times[-1][1] + 59
    if not first <= minute <= last:
        return False
    shown = store.get_meta(META_LAST_SHOWN)
    if shown:
        try:
            if now - datetime.fromisoformat(shown) < MIN_GAP:
                return False
        except ValueError:
            pass
    return True


def run_check(user_db: Path | None = None, bhsa_db: Path | None = None,
              now: datetime | None = None) -> int:
    """``--check-due``: notify if words are due; exit quietly otherwise."""
    user_db = Path(user_db) if user_db else default_user_db()
    now = now or datetime.now(timezone.utc)
    if not user_db.exists():
        return 0
    try:
        with Store(user_db, Path(bhsa_db) if bhsa_db else None) as store:
            if not should_notify(store, now):
                return 0
            n = due_words(store, now)
            if n:
                store.set_meta(META_LAST_SHOWN, now.astimezone(timezone.utc).isoformat())
    except (sqlite3.Error, OSError, RuntimeError):
        return 0
    if n:
        extra = ["--user-db", str(user_db)] if user_db != default_user_db() else []
        notify(n, lambda: subprocess.Popen([*app_command(), *extra]))
    return 0
