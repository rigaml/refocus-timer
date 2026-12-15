"""The task list, the log of timed sessions, and the session being timed.

Both files are CSV beside the settings file, so each settings file keeps its own tasks and log.
They are written as UTF-8 with a byte order mark, which Excel needs to show accented text.
"""

import csv
from dataclasses import dataclass
from datetime import datetime
import json
from math import floor
import os
from pathlib import Path

TASKS_FILE = "tasks.csv"
SESSIONS_FILE = "sessions.csv"
# Records that could not be added to the log, usually because another program had it open.
UNSAVED_FILE = "sessions-unsaved.csv"
# The session being timed, kept up to date so a crash or shutdown does not lose it.
ACTIVE_FILE = "session-in-progress.json"
# Thoughts noted to deal with later, so they do not interrupt the task.
NOTES_FILE = "inbox.csv"
NOTE_COLUMNS = ("Time", "Note", "Task")

EMPTY_TASK = "<empty>"
BREAK_TASK = "BREAK"  # Recorded for breaks. Not offered in the task list.
DEFAULT_TASKS = ("JOBS", "WORK", "STUDY", "PROJECT", "SELF", "FAMILY")
TASK_HEADER = "Task"
COLUMNS = ("Start", "End", "Total", "Active", "Task", "Comment", "Pauses", "Estimate")
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
COMMENT_HISTORY = 30


def format_duration(seconds: int) -> str:
    hours, remainder = divmod(max(0, seconds), 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours}:{minutes:02}:{seconds:02}"


def parse_duration(text: str) -> int:
    hours, minutes, seconds = (int(part) for part in text.strip().split(":"))
    return hours * 3600 + minutes * 60 + seconds


def _read_rows(path: Path) -> list[list[str]]:
    try:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            return list(csv.reader(handle))
    except FileNotFoundError:
        return []


def _append_rows(path: Path, header: tuple[str, ...], rows: list[list[str]]) -> None:
    """Append rows, writing the byte order mark and header first if the file is new or empty."""
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.is_file() or path.stat().st_size == 0
    with path.open("a", encoding="utf-8-sig" if new else "utf-8", newline="") as handle:
        writer = csv.writer(handle)
        if new:
            writer.writerow(header)
        writer.writerows(rows)


class TaskList:
    """The user's tasks, read again whenever the file changes."""

    def __init__(self, path: Path):
        self.path = path
        self.tasks: tuple[str, ...] = DEFAULT_TASKS
        self._stamp = None

    def ensure_file(self) -> None:
        """Create the file with the default tasks so the user has something to edit."""
        if not self.path.exists():
            _append_rows(self.path, (TASK_HEADER,), [[task] for task in DEFAULT_TASKS])

    def load(self) -> tuple[str, ...]:
        try:
            self.ensure_file()
            stat = self.path.stat()
            stamp = (stat.st_mtime_ns, stat.st_size)
            if stamp != self._stamp:
                self.tasks = parse_tasks(_read_rows(self.path))
                self._stamp = stamp
        except (OSError, UnicodeError, csv.Error):
            pass  # Keep the tasks read last.
        return self.tasks


def parse_tasks(rows: list[list[str]]) -> tuple[str, ...]:
    tasks = {}
    for index, row in enumerate(rows):
        name = row[0].strip() if row else ""
        if not name or name in (EMPTY_TASK, BREAK_TASK) or (index == 0 and name.casefold() == TASK_HEADER.casefold()):
            continue
        tasks.setdefault(name.casefold(), name)
    return tuple(tasks.values())


@dataclass(frozen=True)
class Record:
    start: datetime
    end: datetime
    active: int  # Seconds the timer ran, without pauses
    task: str
    comment: str = ""
    pauses: int = 0
    estimate: str = ""  # Minutes the user expected the session to take

    @property
    def total(self) -> int:
        return max(0, floor((self.end - self.start).total_seconds()))

    def row(self) -> list[str]:
        return [
            self.start.strftime(TIME_FORMAT), self.end.strftime(TIME_FORMAT),
            format_duration(self.total), format_duration(self.active),
            self.task, self.comment, str(self.pauses), self.estimate,
        ]


class Session:
    """One timed session, from the first Start until Reset or Exit.

    Times come from the caller: wall-clock times for the record and monotonic seconds for
    the running time, which stays right when the system clock changes.
    """

    def __init__(self, started: datetime, now: float, planned: str = ""):
        self.started = started
        self.planned = planned  # The countdown minutes set when the session started
        self.pauses = 0
        self.stopped_at: datetime | None = None  # When the timer last stopped running
        self._active = 0.0
        self._running_since: float | None = now

    @property
    def running(self) -> bool:
        return self._running_since is not None

    def active(self, now: float) -> float:
        if self._running_since is None:
            return self._active
        return self._active + max(0.0, now - self._running_since)

    def stop(self, wall: datetime, now: float, *, pause: bool) -> None:
        if self._running_since is not None:
            self._active = self.active(now)
            self._running_since = None
            self.stopped_at = wall
            if pause:
                self.pauses += 1

    def resume(self, now: float) -> None:
        if self._running_since is None:
            self._running_since = now
            self.stopped_at = None

    def record(self, wall: datetime, now: float, task: str, comment: str, estimate: str = "") -> Record:
        """The record for ending the session now. A countdown that finished and was not
        started again ends when it finished, not when it is reset. The estimate is in minutes."""
        return Record(
            self.started, self.stopped_at or wall, floor(self.active(now)), task.strip(), comment.strip(), self.pauses,
            estimate.strip(),
        )

    def snapshot(self, wall: datetime, now: float, task: str, comment: str, estimate: str = "") -> dict:
        return {
            "start": self.started.strftime(TIME_FORMAT),
            "end": (self.stopped_at or wall).strftime(TIME_FORMAT),
            "active": floor(self.active(now)), "task": task.strip(), "comment": comment.strip(),
            "pauses": self.pauses, "estimate": estimate.strip(),
        }


def estimate_minutes(record: Record) -> int | None:
    """The record's estimate, or None if it has none."""
    text = record.estimate.strip()
    return int(text) if text.isascii() and text.isdecimal() and int(text) > 0 else None


def add_note(folder: Path, when: datetime, note: str, task: str) -> Path:
    """Append a note to the inbox. Raise OSError if it cannot be written."""
    path = folder / NOTES_FILE
    _append_rows(path, NOTE_COLUMNS, [[when.strftime(TIME_FORMAT), note.strip(), task]])
    return path


def worth_keeping(record: Record, minimum_minutes: int) -> bool:
    return bool(record.task) and record.task != EMPTY_TASK and record.active >= minimum_minutes * 60


class SessionLog:
    def __init__(self, folder: Path):
        self.path = folder / SESSIONS_FILE
        self.unsaved_path = folder / UNSAVED_FILE
        self.active_path = folder / ACTIVE_FILE

    def append(self, record: Record | None = None) -> None:
        """Add the record, after any that could not be added before.

        Raise OSError if the log cannot be written. The records are then kept in the
        unsaved file and added on the next successful write.
        """
        unsaved = [row for row in _read_rows(self.unsaved_path)[1:] if row]
        rows = unsaved + ([record.row()] if record else [])
        if not rows:
            return
        try:
            _append_rows(self.path, COLUMNS, rows)
        except OSError:
            if record:
                _append_rows(self.unsaved_path, COLUMNS, [record.row()])
            raise
        self.unsaved_path.unlink(missing_ok=True)

    def records(self) -> list[Record]:
        """Every readable record, oldest first, including those not yet added to the log."""
        records = []
        for row in _read_rows(self.path)[1:] + _read_rows(self.unsaved_path)[1:]:
            try:
                start, end, _total, active, task, comment, pauses, estimate = (row + [""] * 8)[:8]
                records.append(Record(
                    datetime.strptime(start, TIME_FORMAT), datetime.strptime(end, TIME_FORMAT),
                    parse_duration(active), task, comment, int(pauses or 0), estimate,
                ))
            except ValueError:
                continue
        return records

    def comments(self, limit: int = COMMENT_HISTORY) -> list[str]:
        """Distinct comments, newest first."""
        try:
            records = self.records()
        except (OSError, UnicodeError, csv.Error):
            return []
        comments = {}
        for record in reversed(records):
            if record.comment:
                comments.setdefault(record.comment, None)
            if len(comments) >= limit:
                break
        return list(comments)

    def save_active(self, snapshot: dict | None) -> None:
        try:
            if snapshot is None:
                self.active_path.unlink(missing_ok=True)
                return
            self.active_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.active_path.with_suffix(".tmp")
            temporary.write_text(json.dumps(snapshot), encoding="utf-8")
            os.replace(temporary, self.active_path)
        except OSError:
            pass  # Recovery is a safety net. Timing goes on without it.

    def recover(self, minimum_minutes: int) -> Record | None:
        """Turn a session left by a crash or shutdown into a record, ended when it was
        last seen. Return the record if it was worth keeping."""
        try:
            data = json.loads(self.active_path.read_text(encoding="utf-8"))
            record = Record(
                datetime.strptime(data["start"], TIME_FORMAT), datetime.strptime(data["end"], TIME_FORMAT),
                int(data["active"]), str(data["task"]), str(data.get("comment", "")), int(data.get("pauses", 0)),
                str(data.get("estimate", "")),
            )
        except FileNotFoundError:
            return None
        except (OSError, ValueError, KeyError, TypeError):
            record = None
        if record is not None and worth_keeping(record, minimum_minutes):
            try:
                self.append(record)
            except OSError:
                pass  # Kept in the unsaved file.
        else:
            record = None
        self.save_active(None)
        return record
