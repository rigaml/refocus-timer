"""Time spent per task on a day and over the seven days ending on it."""

from collections.abc import Callable, Iterable, Sequence
from datetime import date, datetime, time, timedelta
from typing import NamedTuple
import tkinter as tk
from tkinter import ttk

from .tasks import BREAK_TASK, Record, SessionLog, estimate_minutes

WEEK_DAYS = 7
BAR_WIDTH = 180
BAR_HEIGHT = 12
WORK_COLOR = "#5b8def"
BREAK_COLOR = "#9fd3ea"
MUTED = "#555"


def day_range(day: date, days: int = 1) -> tuple[datetime, datetime]:
    """From midnight starting the first day to midnight ending `day`."""
    end = datetime.combine(day + timedelta(days=1), time())
    return end - timedelta(days=days), end


def seconds_within(record: Record, start: datetime, end: datetime) -> float:
    """The record's running time that falls between start and end.

    A session that crosses midnight is split in proportion to its time on each side,
    since the log keeps only its total running time, not when the pauses were.
    """
    if record.end <= record.start:
        return float(record.active) if start <= record.start < end else 0.0
    overlap = (min(end, record.end) - max(start, record.start)).total_seconds()
    if overlap <= 0:
        return 0.0
    return record.active * overlap / (record.end - record.start).total_seconds()


def task_totals(records: Iterable[Record], start: datetime, end: datetime) -> list[tuple[str, float]]:
    """Seconds per task, most first, with breaks last."""
    totals: dict[str, float] = {}
    for record in records:
        seconds = seconds_within(record, start, end)
        if seconds > 0:
            totals[record.task] = totals.get(record.task, 0.0) + seconds
    return sorted(totals.items(), key=lambda item: (item[0] == BREAK_TASK, -item[1], item[0].casefold()))


def task_pauses(records: Iterable[Record], start: datetime, end: datetime) -> dict[str, int]:
    """Pauses per task, for sessions that started between start and end."""
    pauses: dict[str, int] = {}
    for record in records:
        if start <= record.start < end:
            pauses[record.task] = pauses.get(record.task, 0) + record.pauses
    return pauses


def estimates(records: Iterable[Record], day: date) -> list[tuple[Record, int]]:
    """Sessions that started on the day with an estimate, and the estimate in seconds."""
    start, end = day_range(day)
    return [
        (record, minutes * 60) for record in records
        if start <= record.start < end and (minutes := estimate_minutes(record)) is not None
    ]


class EstimateAccuracy(NamedTuple):
    sessions: int
    expected: float  # Seconds
    actual: float  # Seconds
    accuracy: float  # 1 when every estimate was exact, 0 when they were off by the estimate or more

    @property
    def ratio(self) -> float:
        """The time taken as a share of the time expected. Above 1 means the estimates were too short."""
        return self.actual / self.expected


def estimate_accuracy(records: Iterable[Record], start: datetime, end: datetime) -> EstimateAccuracy | None:
    """How close the estimates of sessions that started between start and end were to the time taken.

    Each session's error is its difference from the estimate as a share of the estimate, so
    a 10-minute task that takes 20 counts as much as a 60-minute one that takes 120. The
    accuracy is one minus the average error. None if no session has an estimate.
    """
    rows = [
        (minutes * 60, record.active) for record in records
        if start <= record.start < end and (minutes := estimate_minutes(record)) is not None
    ]
    if not rows:
        return None
    error = sum(abs(actual - expected) / expected for expected, actual in rows) / len(rows)
    return EstimateAccuracy(
        len(rows), sum(expected for expected, _ in rows), sum(actual for _, actual in rows), max(0.0, 1 - error),
    )


def signed_hours_minutes(seconds: float) -> str:
    return ("+" if seconds >= 0 else "−") + hours_minutes(abs(seconds))


def day_span(records: Iterable[Record], day: date) -> tuple[datetime, datetime] | None:
    """The first start and last end on the day, clipped to the day."""
    start, end = day_range(day)
    inside = [
        (max(start, record.start), min(end, record.end)) for record in records
        if record.start < end and record.end >= start
    ]
    if not inside:
        return None
    return min(first for first, _ in inside), max(last for _, last in inside)


def estimate_summary(accuracy: EstimateAccuracy) -> str:
    """A line such as "Estimates: 82% accurate over 5 sessions, took 112% of the time expected"."""
    sessions = f"{accuracy.sessions} session{'s' if accuracy.sessions != 1 else ''}"
    return (
        f"Estimates: {round(100 * accuracy.accuracy)}% accurate over {sessions}, "
        f"took {round(100 * accuracy.ratio)}% of the time expected"
    )


def hours_minutes(seconds: float) -> str:
    minutes = round(seconds / 60)
    return f"{minutes // 60}:{minutes % 60:02}"


class Report(tk.Toplevel):
    """A window that shows one day at a time. Left and Right change the day."""

    def __init__(self, parent: tk.Tk, log: SessionLog, now: Callable[[], datetime], close: Callable[[], None]):
        super().__init__(parent)
        self.title("Refocus Timer Report")
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self._log = log
        self._now = now
        self._on_close = close
        self.day = now().date()

        body = ttk.Frame(self, padding=14)
        body.pack(fill="both", expand=True)
        navigation = ttk.Frame(body)
        navigation.pack(fill="x")
        self._previous = ttk.Button(navigation, text="◀", width=3, command=lambda: self.move(-1))
        self._previous.pack(side="left")
        self._title = ttk.Label(navigation, anchor="center", font=("Segoe UI", 11, "bold"))
        self._title.pack(side="left", fill="x", expand=True, padx=8)
        self._today = ttk.Button(navigation, text="Today", command=self.show_today)
        self._today.pack(side="right")
        self._next = ttk.Button(navigation, text="▶", width=3, command=lambda: self.move(1))
        self._next.pack(side="right", padx=(0, 6))
        self._span = ttk.Label(body, foreground=MUTED)
        self._span.pack(fill="x", pady=(8, 10))
        self._day_group = ttk.LabelFrame(body, padding=(10, 6))
        self._day_group.pack(fill="x")
        self._week_group = ttk.LabelFrame(body, padding=(10, 6))
        self._week_group.pack(fill="x", pady=(10, 0))
        self._estimate_group = ttk.LabelFrame(body, text="Estimates on this day", padding=(10, 6))

        for key, action in (
            ("<Left>", lambda: self.move(-1)), ("<Right>", lambda: self.move(1)),
            ("<Home>", self.show_today), ("<Escape>", self.close),
        ):
            self.bind(key, lambda event, action=action: action())
        self.bind("<FocusIn>", lambda event: event.widget is self and self.refresh())
        self.refresh()

    def move(self, days: int) -> None:
        day = self.day + timedelta(days=days)
        if day <= self._now().date():
            self.day = day
            self.refresh()

    def show_today(self) -> None:
        self.day = self._now().date()
        self.refresh()

    def refresh(self) -> None:
        try:
            records = self._log.records()
        except (OSError, UnicodeError, ValueError):
            records = []
        day = self.day
        today = self._now().date()
        self._title.configure(text=f"{day:%A} {day.day} {day:%B %Y}")
        self._next.state(("disabled",) if day >= today else ("!disabled",))
        self._today.state(("disabled",) if day == today else ("!disabled",))

        span = day_span(records, day)
        if span is None:
            self._span.configure(text="Nothing recorded on this day.")
        else:
            first, last = span
            day_totals = task_totals(records, *day_range(day))
            tracked = sum(seconds for task, seconds in day_totals if task != BREAK_TASK)
            self._span.configure(
                text=f"{first:%H:%M} – {last:%H:%M} ({hours_minutes((last - first).total_seconds())}), "
                f"{hours_minutes(tracked)} on tasks",
            )

        week_start = day - timedelta(days=WEEK_DAYS - 1)
        self._day_group.configure(text="This day")
        self._week_group.configure(text=f"Last 7 days, {week_start.day} {week_start:%b} – {day.day} {day:%b}")
        for group, days in ((self._day_group, 1), (self._week_group, WEEK_DAYS)):
            bounds = day_range(day, days)
            self._fill(
                group, task_totals(records, *bounds), task_pauses(records, *bounds),
                estimate_accuracy(records, *bounds),
            )
        self._fill_estimates(estimates(records, day))

    def _fill_estimates(self, rows: Sequence[tuple[Record, int]]) -> None:
        """Each session with an estimate: what was expected, what it took, and the difference."""
        group = self._estimate_group
        for child in group.winfo_children():
            child.destroy()
        if not rows:
            group.pack_forget()
            return
        group.pack(fill="x", pady=(10, 0))
        for row, (record, expected) in enumerate(rows):
            name = record.task + (f" · {record.comment}" if record.comment else "")
            if len(name) > 30:
                name = name[:29] + "…"
            ttk.Label(group, text=name).grid(row=row, column=0, sticky="w", padx=(0, 10), pady=1)
            ttk.Label(group, text=f"expected {hours_minutes(expected)}", foreground=MUTED).grid(row=row, column=1, sticky="e")
            ttk.Label(group, text=f"took {hours_minutes(record.active)}").grid(row=row, column=2, sticky="e", padx=(10, 0))
            ttk.Label(group, text=signed_hours_minutes(record.active - expected), foreground=MUTED, width=7, anchor="e").grid(
                row=row, column=3, sticky="e",
            )

    def _fill(
        self, group: ttk.LabelFrame, totals: Sequence[tuple[str, float]], pauses: dict[str, int],
        accuracy: EstimateAccuracy | None,
    ) -> None:
        for child in group.winfo_children():
            child.destroy()
        if not totals:
            ttk.Label(group, text="No sessions.", foreground=MUTED).grid(sticky="w")
            return
        # Breaks are listed, but only work counts toward the total and the shares.
        total = sum(seconds for task, seconds in totals if task != BREAK_TASK)
        widest = max(seconds for _, seconds in totals)
        for row, (task, seconds) in enumerate(totals):
            ttk.Label(group, text=task).grid(row=row, column=0, sticky="w", padx=(0, 10), pady=1)
            bar = tk.Canvas(group, width=BAR_WIDTH, height=BAR_HEIGHT, highlightthickness=0, borderwidth=0)
            bar.grid(row=row, column=1, sticky="w")
            length = max(2, round(BAR_WIDTH * seconds / widest))
            bar.create_rectangle(0, 0, length, BAR_HEIGHT, width=0, fill=BREAK_COLOR if task == BREAK_TASK else WORK_COLOR)
            ttk.Label(group, text=hours_minutes(seconds), anchor="e", width=6).grid(row=row, column=2, sticky="e", padx=(10, 0))
            if task != BREAK_TASK:
                ttk.Label(group, text=f"{round(100 * seconds / total)}%", anchor="e", width=5).grid(row=row, column=3, sticky="e")
            if count := pauses.get(task, 0):
                ttk.Label(group, text=f"{count} pause{'s' if count != 1 else ''}", foreground=MUTED).grid(
                    row=row, column=4, sticky="w", padx=(10, 0),
                )
        ttk.Separator(group).grid(row=len(totals), column=0, columnspan=5, sticky="ew", pady=4)
        last = len(totals) + 1
        ttk.Label(group, text="Total work").grid(row=last, column=0, sticky="w")
        ttk.Label(group, text=hours_minutes(total), anchor="e", width=6).grid(row=last, column=2, sticky="e", padx=(10, 0))
        if accuracy:
            ttk.Label(group, text=estimate_summary(accuracy), foreground=MUTED).grid(
                row=last + 1, column=0, columnspan=5, sticky="w", pady=(4, 0),
            )

    def close(self) -> None:
        self.destroy()
        self._on_close()
