"""Refocus Timer desktop interface and coordination between the timer and Windows."""

from dataclasses import replace
from datetime import datetime
from functools import partial
from math import floor
from time import monotonic
import tkinter as tk
from tkinter import font, messagebox, ttk


from .alerts import open_file, open_target
from .audio_sessions import AudioHold, OtherAudio
from .music import numbered_tracks
from .options import DISPLAY_BACKGROUND, DISPLAY_FOREGROUND, Options, font_attributes
from .report import Report
from .settings import ASSETS, Position, Settings, SettingsStore, color_hex
from .soundtrack import SoundError, Soundtrack
from .tasks import BREAK_TASK, TASKS_FILE, Session, SessionLog, TaskList, add_note, worth_keeping
from .timer import MAX_DURATION, State, Timer, format_time
from .windows import (
    MOD_ALT, MOD_CONTROL, GetDoubleClickTime, HotKeys, SetForegroundWindow, Tray, cursor_position,
    disable_maximize_button, minimum_caption_width, move_window, pointer_over_window, resize_client, window_bounds,
    window_dpi, window_handle, window_monitor, work_area,
)

TITLE = "Refocus Timer"
IMAGES = ASSETS / "images"
TRAY_ICONS = {
    State.READY: IMAGES / "refocus_timer.ico",
    State.RUNNING: IMAGES / "refocus_timer_run.ico",
    State.PAUSED: IMAGES / "refocus_timer_pause.ico",
    State.FINISHED: IMAGES / "refocus_timer_done.ico",
}
WEBSITE = "https://github.com/rigaml/refocus-timer"
WINDOW_PADDING = 3
CLOCK_PADDING = 2
DEFAULT_CLOCK_POINTS = 38
MIN_CLOCK_PIXELS = 12
ELAPSED_WARNING_COLOR = "#ff0000"
BREAK_COLOR = "#4fc3f7"  # The clock while a break is timed
AUDIO_CHECK_SECONDS = 0.5  # How often to check whether other programs play sound
SNAPSHOT_SECONDS = 30  # How often a running session is saved for recovery after a crash
PLACEHOLDER = "First tiny step…"
TASK_PROMPT = "Select"  # Shown in grey while no task is selected
# Font size of the elapsed and since-stopped times, in fifths of the clock size. The two
# lines together are a little shorter than the clock.
SMALL_FIFTHS = 2
TIME_BAR_PIXELS = 4  # Height of the time-remaining bar at the starting DPI
PREVIOUS_DEFAULT_SIZE = (324, 212)


def place_window(widget_id: int, position: int, saved_x: int, saved_y: int) -> None:
    """Move a window to a startup position inside the work area of its monitor."""
    position = Position(position)
    target = (saved_x, saved_y) if position is Position.REMEMBERED else cursor_position()
    work = work_area(*target)
    if work is None:
        return
    bounds = window_bounds(widget_id)
    right = max(work.left, work.right - (bounds.right - bounds.left))
    bottom = max(work.top, work.bottom - (bounds.bottom - bounds.top))
    x, y = {
        Position.CENTERED: ((work.left + right) // 2, (work.top + bottom) // 2),
        Position.REMEMBERED: (min(right, max(work.left, saved_x)), min(bottom, max(work.top, saved_y))),
        Position.TOP_LEFT: (work.left, work.top),
        Position.TOP_RIGHT: (right, work.top),
        Position.BOTTOM_LEFT: (work.left, bottom),
        Position.BOTTOM_RIGHT: (right, bottom),
    }[position]
    move_window(widget_id, x, y)


class RefocusTimer:
    def __init__(
        self, root: tk.Tk, settings: Settings, store: SettingsStore, *,
        start_immediately: bool = False,
    ):
        self.root = root
        self.settings = settings
        self.store = store
        self.timer = Timer(settings.duration * settings.unit_seconds)
        self.sound = Soundtrack(numbered_tracks(ASSETS / "music"))
        self.sound.set_music_volume(settings.music_volume)
        self.other_audio = OtherAudio()
        self.audio_hold = AudioHold()
        self._audio_checked = float("-inf")
        self.options = None
        self.report = None
        self.note = None
        self.hotkeys = None
        self.alarm = None
        self.tray = None
        self.compact = False
        self._closing = False
        self._click_job = None
        self._poll_job = None
        self._last_display = None
        self._duration = settings.duration
        self._window_position = (settings.x, settings.y)
        self._full_size = None
        self._full_focus = None
        self._caption_monitor = None
        self._caption_width = 0
        self._clock_measurements: dict[tuple[int, str], tuple[int, int]] = {}
        self._time_text = tk.StringVar(root)
        self._elapsed_text = tk.StringVar(root)
        self._overrun_text = tk.StringVar(root, " 0")  # A space keeps it apart from the clock digits
        self._stopped_text = tk.StringVar(root)
        self._stopped_since: float | None = None  # When the timer last stopped running
        self._tracked_sessions = 0
        self._bar_length = None
        self._elapsed_warning = False
        self._entry_text = tk.StringVar(root, str(settings.duration))
        self.tasks = TaskList(store.path.parent / TASKS_FILE)
        self.log = SessionLog(store.path.parent)
        self.session: Session | None = None
        self._tracked_state = None
        self._snapshot_time = 0.0
        self._now = datetime.now
        self._monotonic = monotonic
        last_task = settings.last_task if settings.last_task != "<empty>" else ""  # Older settings files
        self._task_text = tk.StringVar(root, last_task if settings.show_tasks and last_task else TASK_PROMPT)
        self._comment_text = tk.StringVar(root)
        self._since_break_text = tk.StringVar(root)
        self.on_break = False
        self._task_before_break: str | None = None  # The selection BREAK replaces in the dropdown
        self._break_color_shown = False
        self.log.recover(settings.min_record_minutes)
        try:
            self.log.append()  # Add records an earlier write could not.
        except OSError:
            pass
        self._last_break_end, self._day_start = self._todays_breaks()
        # Tk sizes everything for the DPI it starts with. Sizes are saved in those units and
        # scaled to the DPI of the monitor the window is on. Tk can report a fractional DPI,
        # such as 120.12 for 120, which would rescale everything slightly on startup, so use
        # the whole-number DPI that Windows reports.
        self._base_dpi = self._dpi = round(root.winfo_fpixels("1i"))
        root.tk.call("tk", "scaling", self._base_dpi / 72)
        self._base_font_pixels = {name: self._font_pixels(name) for name in font.names(root)}

        root.withdraw()
        root.title(TITLE)
        root.iconbitmap(default=str(IMAGES / "refocus_timer.ico"))
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._build_window()
        self._render()
        self._apply_appearance()
        saved_size = (settings.width, settings.height)
        if saved_size == PREVIOUS_DEFAULT_SIZE:
            saved_size = (0, 0)
        default_width, default_height = self._default_clock_area()
        self._restore_size((
            saved_size[0] or default_width,
            saved_size[1] or default_height + self._controls.winfo_reqheight(),
        ))
        self._apply_window_bindings()
        root.deiconify()
        disable_maximize_button(root.winfo_id())
        root.update_idletasks()
        self._base_size = (root.winfo_width(), root.winfo_height())
        place_window(root.winfo_id(), settings.position, settings.x, settings.y)
        self._sync_dpi()
        self._remember_position()
        self._pointer_inside = pointer_over_window(root.winfo_id())

        try:
            self.tray = Tray(self._tray_activated, self._tray_menu, TRAY_ICONS, TITLE)
        except OSError:
            # The main window remains usable if Explorer has no notification area.
            pass
        self._sync_hotkeys()
        self._render(force=True)
        self.entry.focus_set()
        self.entry.selection_range(0, "end")
        self._entry_text.trace_add("write", self._entry_changed)
        if start_immediately or settings.auto_start:
            self.toggle()
        self._poll_job = root.after(75, self._tick)

    def _build_window(self) -> None:
        frame = ttk.Frame(self.root, padding=WINDOW_PADDING)
        frame.pack(fill="both", expand=True)
        self._clock_font = font.Font(self.root)
        self._elapsed_font = font.Font(self.root)
        self._measure_font = font.Font(self.root)
        self._clock_area = ttk.Frame(frame)
        self._clock_area.pack_propagate(False)
        self._clock_area.pack(fill="both", expand=True)
        self._display = tk.Label(
            self._clock_area, textvariable=self._time_text, font=self._clock_font,
            borderwidth=0, highlightthickness=0, padx=CLOCK_PADDING, pady=CLOCK_PADDING,
        )
        # A thin bar beneath the clock shrinks as the countdown runs.
        self._time_bar = tk.Canvas(self._clock_area, height=TIME_BAR_PIXELS, borderwidth=0, highlightthickness=0)
        self._time_bar.bind("<Configure>", lambda event: self._draw_time_bar(force=True))
        # Right of the clock: the number of automatic restarts at the clock's size, then the
        # elapsed session time with the time since the timer stopped beneath it.
        self._elapsed_column = tk.Frame(self._clock_area, borderwidth=0, highlightthickness=0)
        self._elapsed_display = tk.Label(
            self._elapsed_column, textvariable=self._elapsed_text, font=self._elapsed_font,
            borderwidth=0, highlightthickness=0, padx=CLOCK_PADDING, pady=0,
        )
        self._stopped_display = tk.Label(
            self._elapsed_column, textvariable=self._stopped_text, font=self._elapsed_font,
            borderwidth=0, highlightthickness=0, padx=CLOCK_PADDING, pady=0,
        )
        # Wide enough for two digits, so the layout does not shift when the count reaches 10.
        self._overrun_display = tk.Label(
            self._clock_area, textvariable=self._overrun_text, font=self._clock_font, width=3, anchor="center",
            borderwidth=0, highlightthickness=0, padx=0, pady=CLOCK_PADDING,
        )
        # Equal extra space above and below keeps the pair centered beside the clock.
        self._elapsed_display.pack(side="top", expand=True, anchor="s", pady=(CLOCK_PADDING, 0))
        self._stopped_display.pack(side="top", expand=True, anchor="n", pady=(0, CLOCK_PADDING))

        self._controls = ttk.Frame(frame, padding=(0, 3, 0, 0))
        self._controls.pack(fill="x")
        self._build_task_line()
        self._buttons = ttk.Frame(self._controls)
        self._buttons.pack(fill="x")
        self._sync_task_line()
        # Left-aligned at the edge of the row while the controls stay at the right.
        self._since_break = ttk.Label(self._buttons, textvariable=self._since_break_text, anchor="w")
        self._since_break.pack(side="left", fill="x", expand=True, padx=(0, 4))
        validation = (self.root.register(self._valid_keystroke), "%P")
        self.entry = ttk.Spinbox(
            self._buttons, from_=0, to=MAX_DURATION, increment=5, width=5,
            textvariable=self._entry_text, validate="key", validatecommand=validation,
        )
        self.entry.pack(side="left", padx=(0, 3))
        self._control_images = {
            name: tk.PhotoImage(master=self.root, file=IMAGES / f"control_{icon}.png")
            for name, icon in (("Start", "play"), ("Pause", "pause"), ("Reset", "stop"), ("Break", "break"))
        }
        self._toggle_button = ttk.Button(
            self._buttons, text="Start", image=self._control_images["Start"],
            compound="none", style="Toolbutton", command=self.toggle,
        )
        self._toggle_button.pack(side="left")
        ttk.Button(
            self._buttons, text="Reset", image=self._control_images["Reset"],
            compound="none", style="Toolbutton", command=self.reset,
        ).pack(side="left")
        # The break icon sits right of Reset.
        self._break_button = ttk.Button(
            self._buttons, text="Break", image=self._control_images["Break"],
            compound="none", style="Toolbutton", command=self.take_break,
        )
        self._break_button.pack(side="left")
        # The commands live in this menu instead of a menu bar, which keeps the window short.
        self._menu_button = ttk.Button(
            self._buttons, text="⋯", width=2, style="Toolbutton", command=self._show_menu_below_button,
        )
        self._menu_button.pack(side="left")

        self._display.pack(side="left", fill="both", expand=True)
        for display in (
            self._display, self._elapsed_column, self._elapsed_display, self._stopped_display,
            self._overrun_display, self._time_bar,
        ):
            display.bind("<Button-1>", self._schedule_click)
            display.bind("<Double-Button-1>", self._double_click)
            display.bind("<Button-3>", self._display_menu)
        self._clock_area.bind("<Configure>", self._fit_clock)

    def _build_task_line(self) -> None:
        """The task dropdown and the comment field under the time."""
        line = self._task_line = ttk.Frame(self._controls)
        self._task = ttk.Combobox(
            line, textvariable=self._task_text, state="readonly", width=9, postcommand=self._load_tasks,
        )
        self._task.pack(side="left", padx=(0, 3))
        self._task.bind("<<ComboboxSelected>>", self._task_selected)
        # The prompt is grey, like the hint in an empty field.
        style = ttk.Style(self.root)
        style.map("Prompt.TCombobox", foreground=[("readonly", "SystemGrayText")])
        self._task_text.trace_add("write", self._sync_task_prompt)
        self._sync_task_prompt()
        self._comment = ttk.Combobox(line, textvariable=self._comment_text, width=8)
        self._comment.pack(side="left", fill="x", expand=True)
        self._placeholder = self._add_placeholder(self._comment, self._comment_text, PLACEHOLDER)
        self._load_tasks()
        self._refresh_comments()

    def _add_placeholder(self, field, variable: tk.StringVar, text: str) -> tk.Label:
        """Grey text in an empty field that does not have the focus.

        Enter in the field leaves it and starts or pauses the timer. Escape only leaves it.
        """
        for key in ("<Return>", "<KP_Enter>"):
            field.bind(key, lambda event: self.root.focus_set())
        field.bind("<Escape>", lambda event: (self.root.focus_set(), "break")[1])
        label = tk.Label(
            field, text=text, background="SystemWindow", foreground="SystemGrayText",
            borderwidth=0, padx=0, pady=0,
        )
        label.bind("<Button-1>", lambda event: field.focus_set())

        def sync(*_):
            if variable.get() or self.root.tk.call("focus") == str(field):
                label.place_forget()
            else:
                label.place(x=4, rely=0.5, anchor="w")

        for event in ("<FocusIn>", "<FocusOut>"):
            field.bind(event, sync, add=True)
        variable.trace_add("write", sync)
        sync()
        return label

    def _load_tasks(self) -> None:
        """Read the task list again when the dropdown opens, in case the file was edited.
        The blank first entry clears the task."""
        self._task.configure(values=("",) + self.tasks.load())

    def _sync_task_prompt(self, *_) -> None:
        if not self._task_text.get():
            self._task_text.set(TASK_PROMPT)  # Calls this again
            return
        self._task.configure(style="Prompt.TCombobox" if self._task_text.get() == TASK_PROMPT else "TCombobox")

    def _refresh_comments(self) -> None:
        self._comment.configure(values=self.log.comments())

    def _sync_task_line(self) -> None:
        if self.settings.show_tasks:
            place = {"before": self._buttons} if self._buttons.winfo_manager() else {}
            self._task_line.pack(fill="x", pady=(0, 3), **place)
        else:
            self._task_line.pack_forget()
            if self._task_before_break is None:
                self._task_text.set(TASK_PROMPT)
            else:
                self._task_before_break = TASK_PROMPT
            self._remember_task()

    def _task_selected(self, _event) -> None:
        self._task.selection_clear()
        self._remember_task()
        self._save_snapshot()

    def _remember_task(self) -> None:
        self.settings = replace(self.settings, last_task=self.current_task)

    @property
    def current_task(self) -> str:
        """The selected task, or an empty string when none is selected or the task line is hidden."""
        task = self._task_text.get() if self._task_before_break is None else self._task_before_break
        return "" if task == TASK_PROMPT or not self.settings.show_tasks else task

    @property
    def _session_task(self) -> str:
        return BREAK_TASK if self.on_break else self.current_task

    def _todays_breaks(self) -> tuple[datetime | None, datetime | None]:
        """When today's last recorded break ended and today's first session started."""
        today = self._now().date()
        try:
            records = [record for record in self.log.records() if record.end.date() == today]
        except (OSError, UnicodeError, ValueError):
            return None, None
        breaks = [record.end for record in records if record.task == BREAK_TASK]
        starts = [record.start for record in records if record.task != BREAK_TASK]
        return max(breaks, default=None), min(starts, default=None)

    def take_break(self) -> None:
        """Start a break, ending the session being timed, or end the break."""
        if self.options or self.alarm or self._closing:
            return
        if self.on_break:
            self._end_break()
        else:
            self.sound.stop_all()
            self.timer.reset()
            self._render()  # Ends and records the work session.
            self.on_break = True
            self.session = Session(self._now(), self._monotonic())
            self._save_snapshot()
        self._render(force=True)

    def _end_break(self) -> None:
        if self.on_break:
            self._end_session()
            self.on_break = False
            self._last_break_end = self._now()

    def _since_break_label(self) -> str:
        """The time since today's last break, or since today's first session, at the left of the controls."""
        today = self._now().date()
        since = next(
            (moment for moment in (self._last_break_end, self._day_start) if moment and moment.date() == today),
            None,
        )
        seconds = 0 if since is None or self.on_break else max(0, int((self._now() - since).total_seconds()))
        return f"{format_time(seconds, hide_seconds=True)} since break"

    def _follow_session(self) -> None:
        """Start, pause, resume, or end the timed session to follow the timer."""
        state = self.timer.state
        previous, self._tracked_state = self._tracked_state, state
        if state is previous:
            return
        if state in (State.READY, State.FINISHED) and previous in (State.RUNNING, State.PAUSED):
            self._stopped_since = self._monotonic()
        elif state is State.RUNNING:
            self._stopped_since = None
        if state is State.READY:
            self._end_session()
            return
        if state is State.RUNNING and self.timer.sessions != self._tracked_sessions:
            # A Start after a finished countdown begins a new session, like one after a reset.
            self._tracked_sessions = self.timer.sessions
            self._end_session()
        if state is State.RUNNING:
            if self.session is None:
                # The countdown's set duration is the estimate the report compares with the time taken.
                planned = "" if self.timer.stopwatch else str(max(1, round(self.timer.preset / 60)))
                self.session = Session(self._now(), self._monotonic(), planned)
                if self._day_start is None or self._day_start.date() != self._now().date():
                    self._day_start = self._now()
            else:
                self.session.resume(self._monotonic())
        elif self.session is not None:
            self.session.stop(self._now(), self._monotonic(), pause=state is State.PAUSED)
        self._save_snapshot()

    def _save_snapshot(self) -> None:
        if self.session is not None:
            self._snapshot_time = self._monotonic()
            self.log.save_active(self.session.snapshot(
                self._now(), self._snapshot_time, self._session_task,
                *(("", "") if self.on_break else (self._comment_text.get(), self.session.planned)),
            ))

    def _end_session(self) -> None:
        """Add the session to the log if it has a task and ran long enough."""
        session, self.session = self.session, None
        if session is None:
            return
        record = session.record(
            self._now(), self._monotonic(), self._session_task,
            *(("", "") if self.on_break else (self._comment_text.get(), session.planned)),
        )
        self.log.save_active(None)
        if not worth_keeping(record, self.settings.min_record_minutes):
            return
        try:
            self.log.append(record)
        except OSError as error:
            messagebox.showwarning(
                "Refocus Timer Sessions",
                f"Could not add the session to {self.log.path}\n\n{error}\n\n"
                "Close the file in other programs. The session is kept and will be added next time.",
                parent=self.root,
            )
        self._refresh_comments()
        if self.report:
            self.report.refresh()

    def _apply_window_bindings(self) -> None:
        for shortcut, action in (
            ("<Return>", self.toggle), ("<KP_Enter>", self.toggle),
            ("<Control-Return>", self.toggle), ("<Control-r>", self.reset),
            ("<Control-q>", self.close), ("<Control-s>", self.save),
            ("<Control-t>", self.show_options), ("<Control-m>", self.toggle_compact),
            ("<Control-b>", self.take_break), ("<Control-d>", self.show_report),
            ("<Control-n>", self.show_note),
            ("<Escape>", self.close),
        ):
            self.root.bind(shortcut, partial(self._key_action, action))
        for key, increment in (("<Up>", 5), ("<Down>", -5)):
            self.entry.bind(key, partial(self._step_entry, increment))
        self.root.bind("<Unmap>", self._window_unmapped)
        self.root.bind("<Configure>", self._window_configured)

    def _key_action(self, action, _event) -> str:
        action()
        return "break"

    @staticmethod
    def _valid_keystroke(text: str) -> bool:
        return not text or (len(text) <= 4 and text.isascii() and text.isdecimal())

    def _parse_entry(self) -> int:
        text = self._entry_text.get()
        if not text or not self._valid_keystroke(text) or int(text) > MAX_DURATION:
            raise ValueError(f"Enter a whole number from 0 to {MAX_DURATION}.")
        return int(text)

    def _step_entry(self, increment: int, _event) -> str:
        try:
            value = self._parse_entry()
        except ValueError:
            value = self._duration
        self._entry_text.set(str(min(MAX_DURATION, max(0, value + increment))))
        return "break"

    def _entry_changed(self, *_):
        try:
            value = self._parse_entry()
        except ValueError:
            self.entry.state(("invalid",))
            return
        self.entry.state(("!invalid",))
        if value != self._duration:
            self._set_preset(value)

    def _set_preset(self, duration: int) -> None:
        self._duration = duration
        self.timer.preset = duration * self.settings.unit_seconds
        if self.timer.state is not State.RUNNING:
            self.timer.reset()
            self.sound.stop_all()
            self._render()

    def _accept_entry(self) -> bool:
        try:
            value = self._parse_entry()
        except ValueError as error:
            self.show_window()
            messagebox.showerror(TITLE, str(error), parent=self.root)
            if not self.compact:
                self.entry.focus_set()
                self.entry.selection_range(0, "end")
            return False
        if value != self._duration:
            self._set_preset(value)
        return True

    def toggle(self) -> None:
        if self.options or self.alarm or self._closing:
            return
        if self.timer.state is State.RUNNING:
            if self.timer.advance():
                self._finish()
                return
            self.timer.pause()
            self.sound.stop_sound()
            self._sync_music()
        elif self._accept_entry():
            self._end_break()  # Starting a task ends the break.
            self._start()
        self._render()

    def _start(self, *, after_alarm=False) -> None:
        if after_alarm:
            self.timer.restart_after_alarm(self.settings.restart_ratio)
            self.sound.next_track()
        else:
            self.sound.stop_sound()
            self.sound.interval_alarm.close()
            if self.timer.state is not State.PAUSED:
                self.sound.first_track()
            self.timer.start()
        self._sync_ticking()
        self._sync_music()

    def reset(self) -> None:
        if self.options or self.alarm or not self._accept_entry():
            return
        self._end_break()
        self.sound.stop_all()
        self.timer.reset()
        self._render(force=True)

    def _tick(self) -> None:
        # Tk has no events for these, so poll: tray clicks queued by the native window,
        # countdown expiry, the end of a WAV or music track, and the pointer leaving the window.
        if self.tray:
            self.tray.dispatch()
        if self.hotkeys:
            self.hotkeys.dispatch()
        if self._closing:
            return
        if self.timer.advance():
            self._finish()
        elif self.sound.waiting_for_alarm:
            self._after_alarm()
        elif self.sound.ticking_pending:
            self._sync_ticking()
        self._follow_other_audio()
        if self.timer.state is State.RUNNING and self.sound.music.path is not None:
            self._sync_music()  # Loops the track when it reaches its end.
        if self.session is not None and self.session.running and (
            self._monotonic() - self._snapshot_time >= SNAPSHOT_SECONDS
        ):
            self._save_snapshot()
        if self.root.state() == "normal":
            self._sync_dpi()  # The window moved to a monitor with another scale, or the scale changed.
        self._render()
        self._update_compact_mode()
        self._poll_job = self.root.after(75, self._tick)

    def _render(self, *, force=False) -> None:
        self._follow_session()
        state = self.timer.state
        seconds = int(self.session.active(self._monotonic())) if self.on_break else self.timer.seconds
        time_text = format_time(seconds, self.settings.hide_seconds)
        since_break = self._since_break_label()
        if since_break != self._since_break_text.get():
            self._since_break_text.set(since_break)
        if force or self.on_break != self._break_color_shown:
            self._show_break(self.on_break)
        clock_width_changed = len(time_text) != len(self._time_text.get())
        if self.settings.show_elapsed:
            session_seconds = self.timer.session_seconds
            stopped = 0 if self._stopped_since is None else floor(self._monotonic() - self._stopped_since)
            for variable, text in (
                (self._elapsed_text, format_time(session_seconds, self.settings.hide_seconds)),
                (self._stopped_text, format_time(stopped, self.settings.hide_seconds)),
                (self._overrun_text, f" {self.timer.overruns}"),
            ):
                previous = variable.get()
                if text != previous:
                    variable.set(text)
                    clock_width_changed |= len(text) != len(previous)
            self._show_elapsed_warning(self.timer.overruns >= self.settings.red_after_restarts)
        if state is State.RUNNING:
            caption = f"{time_text} - {TITLE}"
        elif self.on_break:
            caption = f"Break {time_text} - {TITLE}"
        else:
            caption = TITLE
        appearance = (state, time_text, self.on_break)
        if force or appearance != self._last_display:
            self._last_display = appearance
            button = "Pause" if state is State.RUNNING else "Start"
            self._time_text.set(time_text)
            self._toggle_button.configure(text=button, image=self._control_images[button])
            self.root.title(caption)
        if clock_width_changed:
            self._fit_clock()
        self._draw_time_bar()
        if self.tray:
            self.tray.update(state, caption.removesuffix(f" - {TITLE}"))

    def _draw_time_bar(self, *, force: bool = False) -> None:
        """Draw the part of the countdown that is left, in the clock color."""
        bar = self._time_bar
        width = bar.winfo_width()
        timer = self.timer
        if not self.settings.show_time_bar or self.on_break or timer.stopwatch or timer.state is State.READY:
            length = 0
        else:
            length = round(width * timer.seconds / max(1, timer.duration))
        if length == self._bar_length and not force:
            return
        self._bar_length = length
        bar.delete("all")
        if length:
            bar.create_rectangle(
                0, 0, length, bar.winfo_height(), width=0,
                fill=color_hex(self.settings.font_color, DISPLAY_FOREGROUND),
            )

    def _show_break(self, on_break: bool) -> None:
        """Color the clock and show BREAK in the task dropdown while a break is timed."""
        self._break_color_shown = on_break
        if on_break and self._task_before_break is None:
            self._task_before_break = self._task_text.get()
            self._task_text.set(BREAK_TASK)
            self._task.configure(state="disabled")
        elif not on_break and self._task_before_break is not None:
            self._task_text.set(self._task_before_break)
            self._task_before_break = None
            self._task.configure(state="readonly")
        color = BREAK_COLOR if on_break else color_hex(self.settings.font_color, DISPLAY_FOREGROUND)
        self._display.configure(foreground=color)

    def _finish(self) -> None:
        self.sound.stop_sound()
        self.sound.music.close()
        self._render()
        for key in ("audio_file", "run_app", "tray_message", "message"):
            if getattr(self.settings, f"{key}_enabled"):
                self._alert(key, self.settings, self.options or self.root)
        self._after_alarm()

    def _after_alarm(self) -> None:
        if self.alarm is not None or self._closing:
            return
        try:
            if self.sound.interval_alarm_playing():
                return
        except RuntimeError as error:
            messagebox.showerror("Refocus Timer Alarm", str(error), parent=self.options or self.root)
        if self.settings.auto_restart and self.timer.state is State.FINISHED:
            self._start(after_alarm=True)
            self._render()

    def _alert(self, key: str, settings: Settings, parent, *, preview=False) -> None:
        value = getattr(settings, key)
        try:
            if key == "audio_file":
                path = self.store.resolve_file(value)
                if preview:
                    self.sound.preview(path)
                else:
                    self.sound.play_alarm(path, settings, countdown=self.timer.preset > 0)
            elif key == "run_app":
                open_file(self.store.resolve_file(value))
            elif key == "tray_message":
                if self.tray is None or not self.tray.notify(TITLE, value):
                    raise RuntimeError("The Windows notification area is unavailable.")
            elif preview:
                messagebox.showinfo("Done", value, parent=parent)
            else:
                self._show_alarm(value)
        except (OSError, RuntimeError, ValueError) as error:
            messagebox.showerror("Refocus Timer Alarm", str(error), parent=parent)

    def _show_alarm(self, text: str) -> None:
        owner = self.options or self.root
        try:
            previous_grab = owner.grab_current()
        except KeyError:
            # Tk closes its combobox popup when the alarm takes focus.
            previous_grab = self.options
        dialog = tk.Toplevel(self.root)
        self.alarm = dialog
        dialog.withdraw()
        dialog.title("Refocus Timer — Done")
        dialog.attributes("-topmost", True)
        dialog.resizable(False, False)
        if owner.winfo_viewable() and self.root.state() == "normal":
            dialog.transient(owner)
        body = ttk.Frame(dialog, padding=18)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=text, wraplength=340, justify="left").pack(fill="x")
        button = ttk.Button(body, text="OK", width=10, command=partial(self._dismiss_alarm, previous_grab))
        button.pack(anchor="e", pady=(16, 0))
        dialog.protocol("WM_DELETE_WINDOW", button.invoke)
        dialog.bind("<Return>", lambda event: button.invoke())
        dialog.bind("<Escape>", lambda event: button.invoke())
        dialog.deiconify()
        dialog.update_idletasks()
        place_window(dialog.winfo_id(), Position.CENTERED, 0, 0)
        dialog.grab_set()
        dialog.lift()
        SetForegroundWindow(window_handle(dialog.winfo_id()))
        button.focus_force()

    def _dismiss_alarm(self, previous_grab) -> None:
        self.alarm.destroy()
        self.alarm = None
        if previous_grab is not None and previous_grab.winfo_exists():
            previous_grab.grab_set()
        self.sound.stop_sound()
        self._after_alarm()

    def _sync_ticking(self) -> None:
        try:
            self.sound.sync_ticking(self.timer.state is State.RUNNING, self.settings.ticking)
        except (OSError, RuntimeError):
            self.root.bell()

    def _follow_other_audio(self) -> None:
        """Hold the music while another program plays sound, such as a video."""
        state = self.timer.state
        settings = self.settings
        if not (settings.music_enabled and settings.pause_music_for_other_audio and self.sound.tracks) or (
            state in (State.READY, State.FINISHED)
        ):
            self.audio_hold.reset()
            return
        now = self._monotonic()
        if state is not State.RUNNING or self.timer.stopwatch or now - self._audio_checked < AUDIO_CHECK_SECONDS:
            return
        self._audio_checked = now
        try:
            other_sound = self.other_audio.playing()
        except OSError:
            other_sound = False  # Play the music if Windows cannot tell.
        held = self.audio_hold.held
        if self.audio_hold.update(other_sound, now) != held:
            self._sync_music()

    def _sync_music(self) -> None:
        try:
            self.sound.sync_music(
                self.timer.state, self.timer.stopwatch, self.settings.music_enabled, held=self.audio_hold.held,
            )
        except SoundError as error:
            messagebox.showerror("Refocus Timer Music", str(error), parent=self.options or self.root)

    def _schedule_click(self, _event) -> str:
        if self.settings.click_time:
            if self.settings.double_click_time:
                self._click_job = self.root.after(GetDoubleClickTime(), self._single_click)
            else:
                self.toggle()
        return "break"

    def _single_click(self) -> None:
        self._click_job = None
        self.toggle()

    def _double_click(self, _event) -> str:
        if self._click_job is not None:
            self.root.after_cancel(self._click_job)
            self._click_job = None
        if self.settings.double_click_time:
            self.reset()
        elif self.settings.click_time:
            self.toggle()
        return "break"

    def command_menu(self) -> tk.Menu:
        """Every window command, for the ⋯ button and right-clicking the time."""
        menu = tk.Menu(self.root, tearoff=False)
        for item in (
            (self._toggle_button.cget("text"), self.toggle, "Enter"),
            ("Reset", self.reset, "Ctrl+R"),
            ("End break" if self.on_break else "Take a break", self.take_break, "Ctrl+B"),
            None,
            ("Options…", self.show_options, "Ctrl+T"),
            ("Note a thought…", self.show_note, "Ctrl+N"),
            ("Time report…", self.show_report, "Ctrl+D"),
            ("Save settings", self.save, "Ctrl+S"),
            None,
            ("About", self.show_about, ""),
            ("Exit", self.close, "Esc"),
        ):
            if item is None:
                menu.add_separator()
            else:
                label, command, accelerator = item
                menu.add_command(label=label, command=command, accelerator=accelerator)
        return menu

    def _show_menu(self, x: int, y: int) -> None:
        menu = self.command_menu()
        try:
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()
            self.root.after_idle(menu.destroy)

    def _show_menu_below_button(self) -> None:
        button = self._menu_button
        self._show_menu(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())

    def _display_menu(self, event) -> None:
        self._show_menu(event.x_root, event.y_root)

    def _tray_activated(self) -> None:
        if self.root.state() == "withdrawn":
            self.show_window()
        else:
            self.toggle()

    def _tray_menu(self) -> None:
        self.tray.show_menu(
            self._time_text.get(),
            (
                ("Show Refocus Timer", self.show_window),
                (self._toggle_button.cget("text"), self.toggle), ("Reset", self.reset),
                ("End break" if self.on_break else "Take a break", self.take_break),
                ("Note a thought…", self.show_note), ("Time report…", self.show_report),
                ("Options…", self.show_options), None,
                ("About", self.show_about), ("Exit", self.close),
            ),
        )

    def show_window(self) -> None:
        self.root.deiconify()
        self.root.lift()
        SetForegroundWindow(window_handle(self.root.winfo_id()))

    def _window_unmapped(self, event) -> None:
        if event.widget is self.root and self.settings.minimize_to_tray:
            self.root.after_idle(self._minimize_to_tray)

    def _minimize_to_tray(self) -> None:
        if self.root.state() == "iconic" and self.tray and self.tray.available:
            self.root.withdraw()

    def _window_configured(self, event) -> None:
        if event.widget is self.root:
            self._remember_position()
            if self.root.state() == "normal":
                self._update_minimum_size()

    def _remember_position(self) -> None:
        if self.root.state() == "normal":
            bounds = window_bounds(self.root.winfo_id())
            self._window_position = (bounds.left, bounds.top)
            self._full_size = (self.root.winfo_width(), self.root.winfo_height())
            if self.compact:
                # The size the window has with its controls, around the clock as it is now.
                self._full_size = (
                    self._full_size[0],
                    self._full_size[1] - self._visible_controls_height() + self._full_controls_height(),
                )

    def _restore_size(self, size: tuple[int, int]) -> None:
        min_width, min_height = self.root.minsize()
        width = min(max(size[0], min_width), self.root.winfo_screenwidth())
        height = min(max(size[1], min_height), self.root.winfo_screenheight())
        if not self.root.winfo_viewable() or not resize_client(self.root.winfo_id(), width, height):
            self.root.geometry(f"{width}x{height}")

    def _font_pixels(self, name: str) -> int:
        size = int(font.nametofont(name, self.root).actual("size"))
        return -size if size < 0 else round(size * self._base_dpi / 72)

    def _sync_dpi(self) -> None:
        """Scale Tk's fonts and the window to the DPI of the monitor the window is on."""
        dpi = window_dpi(self.root.winfo_id()) if self.root.winfo_viewable() else None
        if not dpi:
            return
        if dpi == self._dpi:
            # Windows keeps the outer size when the window changes monitors, so the client size
            # changes with the frame. Keep the size from before that, in Tk's starting units.
            self._base_size = tuple(
                value * self._base_dpi / dpi for value in (self.root.winfo_width(), self.root.winfo_height())
            )
            return
        width, height = self._base_size
        self._dpi = dpi
        self.root.tk.call("tk", "scaling", dpi / 72)
        for name, pixels in self._base_font_pixels.items():
            font.nametofont(name, self.root).configure(size=-max(1, round(pixels * dpi / self._base_dpi)))
        self._caption_width = 0
        self.root.update_idletasks()
        self._update_minimum_size()
        scale = dpi / self._base_dpi
        self._restore_size((round(width * scale), round(height * scale)))

    def _apply_appearance(self) -> None:
        settings = self.settings
        self.root.attributes("-topmost", settings.always_on_top)
        for clock_font in (self._clock_font, self._elapsed_font):
            clock_font.configure(**font_attributes(settings.font_name, clock_font.cget("size"), settings.font_style))
        self._measure_font.configure(**font_attributes(settings.font_name, -MIN_CLOCK_PIXELS, settings.font_style))
        self._clock_measurements.clear()
        bg = color_hex(settings.background_color, DISPLAY_BACKGROUND)
        fg = color_hex(settings.font_color, DISPLAY_FOREGROUND)
        self._display.configure(background=bg, foreground=BREAK_COLOR if self.on_break else fg)
        for widget in (
            self._elapsed_column, self._elapsed_display, self._stopped_display, self._overrun_display, self._time_bar,
        ):
            widget.configure(background=bg)
        self._stopped_display.configure(foreground=fg)
        self._show_elapsed_warning(self._elapsed_warning, force=True)
        if settings.show_time_bar:
            self._time_bar.pack(side="bottom", fill="x", before=self._display)
        else:
            self._time_bar.pack_forget()
        self._elapsed_column.pack_forget()
        self._overrun_display.pack_forget()
        self._display.pack_forget()
        if settings.show_elapsed:
            # The clock stays at the left and the small times at the right edge. Any spare width
            # goes to the count, which is centered between them.
            self._elapsed_column.pack(side="right", fill="y")
            self._display.configure(anchor="w")
            self._display.pack(side="left", fill="both")
            self._overrun_display.pack(side="left", fill="both", expand=True)
        else:
            self._display.configure(anchor="center")
            self._display.pack(fill="both", expand=True)
        self._draw_time_bar(force=True)
        width, height = self._clock_size(-MIN_CLOCK_PIXELS)
        self._clock_area.configure(width=width, height=height)
        self.root.update_idletasks()
        self._update_minimum_size()
        self._fit_clock()

    def _measure_clock(self, size: int, text: str) -> tuple[int, int]:
        pattern = "".join("0" if char.isdecimal() else char for char in text)
        key = (size, pattern)
        if key not in self._clock_measurements:
            self._measure_font.configure(size=size)
            widest_digit = max("0123456789", key=self._measure_font.measure)
            self._clock_measurements[key] = (
                self._measure_font.measure(pattern.replace("0", widest_digit)), self._measure_font.metrics("linespace"),
            )
        return self._clock_measurements[key]

    def _show_elapsed_warning(self, warning: bool, *, force: bool = False) -> None:
        """Color the elapsed time and restart count red once the session passes the limit."""
        if warning == self._elapsed_warning and not force:
            return
        self._elapsed_warning = warning
        color = (
            ELAPSED_WARNING_COLOR if warning
            else color_hex(self.settings.font_color, DISPLAY_FOREGROUND)
        )
        for label in (self._elapsed_display, self._overrun_display):
            label.configure(foreground=color)

    @staticmethod
    def _scaled_size(size: int, fifths: int) -> int:
        smaller = max(1, abs(size) * fifths // 5)
        return -smaller if size < 0 else smaller

    def _clock_size(self, size: int) -> tuple[int, int]:
        width, height = self._measure_clock(size, self._time_text.get())
        padding = 2 * CLOCK_PADDING
        if self.settings.show_elapsed:
            small = self._scaled_size(size, SMALL_FIFTHS)
            elapsed_width, elapsed_height = self._measure_clock(small, self._elapsed_text.get())
            stopped_width, stopped_height = self._measure_clock(small, self._stopped_text.get())
            overrun_width, _ = self._measure_clock(size, "000")
            width += overrun_width + padding + max(elapsed_width, stopped_width) + padding
            height = max(height, elapsed_height + stopped_height)
        bar = TIME_BAR_PIXELS if self.settings.show_time_bar else 0
        return width + padding, height + padding + bar

    def _default_clock_area(self) -> tuple[int, int]:
        width, height = self._clock_size(DEFAULT_CLOCK_POINTS)
        padding = 2 * WINDOW_PADDING
        return width + padding, height + padding

    def _fit_clock(self, _event=None) -> None:
        width = self._clock_area.winfo_width()
        height = self._clock_area.winfo_height()
        if width <= 2 * CLOCK_PADDING or height <= 2 * CLOCK_PADDING:
            return
        # Use the widest digits so the clock stays the same size as it counts.
        low, high = 1, height
        while low <= high:
            size = (low + high) // 2
            text_width, text_height = self._clock_size(-size)
            if text_width <= width and text_height <= height:
                low = size + 1
            else:
                high = size - 1
        size = -max(1, high)
        if size != self._clock_font.cget("size"):
            self._clock_font.configure(size=size)
        if self.settings.show_elapsed and self._scaled_size(size, SMALL_FIFTHS) != self._elapsed_font.cget("size"):
            self._elapsed_font.configure(size=self._scaled_size(size, SMALL_FIFTHS))

    def _update_minimum_size(self) -> None:
        widget_id = self.root.winfo_id()
        monitor = window_monitor(widget_id) if self.root.winfo_viewable() else None
        if monitor != self._caption_monitor or not self._caption_width:
            self._caption_monitor = monitor
            self._caption_width = minimum_caption_width(widget_id)
        width = max(self.root.winfo_reqwidth(), self._caption_width)
        minimum = (
            min(width, self.root.winfo_screenwidth()), self.root.winfo_reqheight(),
        )
        if minimum != self.root.minsize():
            self.root.minsize(*minimum)

    def _update_compact_mode(self) -> None:
        if self.root.state() != "normal" or self.options or self.alarm:
            return
        # The combobox popup is a Tcl window with no corresponding Tkinter widget.
        if self.root.tk.call("grab", "current", self.root):
            return
        # Keep the controls while a field is being typed in. Enter or Escape leaves it.
        if not self.compact and self.root.tk.call("focus") == str(self._comment):
            return
        inside = pointer_over_window(self.root.winfo_id())
        if inside is None:
            return
        was_inside = self._pointer_inside
        self._pointer_inside = inside
        if was_inside is not None and inside != was_inside:
            self._set_compact(not inside)

    def toggle_compact(self) -> None:
        self._set_compact(not self.compact)

    def _set_compact(self, compact: bool) -> None:
        if compact == self.compact:
            return
        self._remember_position()
        # Keep the clock area at its current size, so the clock text keeps the size the user
        # gave it by resizing the window in either mode. Only the controls come and go.
        width = self.root.winfo_width()
        clock_height = self._clock_area.winfo_height() + 2 * WINDOW_PADDING
        self.compact = compact
        if compact:
            self._full_focus = self.root.focus_lastfor()
        self._layout_controls()
        if compact:
            self.root.focus_set()
        self.root.update_idletasks()
        self._update_minimum_size()
        self._restore_size((width, clock_height + self._visible_controls_height()))
        if not compact and self._full_focus is not None:
            self._full_focus.focus_set()

    def _keep_task_line(self) -> bool:
        """Whether compact mode keeps the task line, as a reminder of the task."""
        return self.settings.show_tasks and self.settings.compact_tasks

    def _layout_controls(self) -> None:
        """Show the controls in full mode. Compact mode keeps only the task line, if anything."""
        if self.compact and not self._keep_task_line():
            self._controls.pack_forget()
        elif not self._controls.winfo_manager():
            self._controls.pack(fill="x")
        if self.compact and self._keep_task_line():
            self._buttons.pack_forget()
        elif not self._buttons.winfo_manager():
            self._buttons.pack(fill="x")

    def _full_controls_height(self) -> int:
        height = self._controls.winfo_reqheight()
        if not self._buttons.winfo_manager():
            height += self._buttons.winfo_reqheight()
        return height

    def _visible_controls_height(self) -> int:
        return self._controls.winfo_reqheight() if self._controls.winfo_manager() else 0

    def _resize_controls(self, change) -> None:
        """Make a change to the controls, growing or shrinking the window so the clock keeps its size."""
        clock_height = self._clock_area.winfo_height() + 2 * WINDOW_PADDING
        change()
        self._layout_controls()
        if self.root.state() != "normal":
            return
        self.root.update_idletasks()
        self._update_minimum_size()
        self._restore_size((self.root.winfo_width(), clock_height + self._visible_controls_height()))

    def _sync_hotkeys(self) -> None:
        """Register Ctrl+Alt+P and Ctrl+Alt+N for every program, or release them."""
        if self.hotkeys:
            self.hotkeys.close()
            self.hotkeys = None
        self.hotkey_conflicts = []
        if not self.settings.global_hotkeys:
            return
        try:
            self.hotkeys = HotKeys()
        except OSError:
            return
        for name, key, action in (("Ctrl+Alt+P", 0x50, self.toggle), ("Ctrl+Alt+N", 0x4E, self.show_note)):
            if not self.hotkeys.register(MOD_CONTROL | MOD_ALT, key, action):
                self.hotkey_conflicts.append(name)

    def show_note(self) -> None:
        """A small box to write down a stray thought and get back to the task."""
        if self.note:
            self._bring_forward(self.note)
            return
        box = self.note = tk.Toplevel(self.root)
        box.withdraw()
        box.title("Note a thought")
        box.resizable(False, False)
        box.attributes("-topmost", True)
        body = ttk.Frame(box, padding=12)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Write it down now and get back to your task.").pack(anchor="w")
        text = tk.StringVar(box)
        entry = ttk.Entry(body, textvariable=text, width=48)
        entry.pack(fill="x", pady=8)
        buttons = ttk.Frame(body)
        buttons.pack(fill="x")

        def close(*_):
            self.note = None
            box.destroy()

        def save(*_):
            note = text.get().strip()
            if note:
                try:
                    add_note(self.store.path.parent, self._now(), note, self.current_task)
                except OSError as error:
                    messagebox.showerror("Refocus Timer Notes", str(error), parent=box)
                    return
            close()

        ttk.Button(buttons, text="Cancel", command=close).pack(side="right")
        ttk.Button(buttons, text="Save", command=save).pack(side="right", padx=8)
        box.protocol("WM_DELETE_WINDOW", close)
        for key in ("<Return>", "<KP_Enter>"):
            box.bind(key, save)
        box.bind("<Escape>", close)
        box.update_idletasks()
        x, y = cursor_position()
        box.geometry(f"+{max(0, x - box.winfo_reqwidth() // 2)}+{max(0, y - box.winfo_reqheight() // 2)}")
        self._bring_forward(box)
        entry.focus_force()

    def _bring_forward(self, window: tk.Toplevel) -> None:
        window.deiconify()
        window.lift()
        SetForegroundWindow(window_handle(window.winfo_id()))

    def show_report(self) -> None:
        if self.alarm:
            self.alarm.lift()
        elif self.report:
            self.report.deiconify()
            self.report.lift()
            self.report.focus_set()
        else:
            self.show_window()
            self.report = Report(self.root, self.log, lambda: self._now(), self._report_closed)
            self.report.withdraw()
            self.report.attributes("-topmost", self.settings.always_on_top)
            self._place_beside_timer(self.report)
            self.report.deiconify()
            self.report.focus_set()

    def _place_beside_timer(self, window: tk.Toplevel) -> None:
        """Open a window next to the timer, on the timer's monitor: right of it if it fits,
        otherwise left of it, kept inside the work area."""
        window.update_idletasks()
        width, height = window.winfo_reqwidth(), window.winfo_reqheight()
        timer = window_bounds(self.root.winfo_id())
        area = work_area((timer.left + timer.right) // 2, (timer.top + timer.bottom) // 2)
        if area is None:
            return
        gap = 8
        # Leave room for the frame and caption the window manager adds around the content.
        frame_width, frame_height = width + 16, height + 40
        if timer.right + gap + frame_width <= area.right:
            x = timer.right + gap
        elif timer.left - gap - frame_width >= area.left:
            x = timer.left - gap - frame_width
        else:
            x = area.right - frame_width
        y = min(max(timer.top, area.top), area.bottom - frame_height)
        window.geometry(f"+{max(x, area.left)}+{max(y, area.top)}")

    def _report_closed(self) -> None:
        self.report = None

    def show_options(self) -> None:
        if self.alarm:
            self.alarm.lift()
        elif self.options:
            self.options.lift()
        else:
            self.show_window()
            self.options = Options(
                self.root, self.settings, self.store, self.apply_settings,
                self._preview, self._options_closed, self.sound.set_music_volume,
            )
            self._place_beside_timer(self.options)
            self.options.show()

    def _preview(self, key: str, settings: Settings, parent) -> None:
        self._alert(key, settings, parent, preview=True)

    def _options_closed(self) -> None:
        self.options = None
        self._sync_ticking()

    def apply_settings(self, settings: Settings) -> None:
        changed_units = settings.seconds_mode != self.settings.seconds_mode
        changed_tasks = (settings.show_tasks, settings.compact_tasks) != (
            self.settings.show_tasks, self.settings.compact_tasks,
        )
        self.settings = replace(settings, last_task=self.settings.last_task)
        self.sound.set_music_volume(settings.music_volume)
        if changed_tasks:
            self._resize_controls(self._sync_task_line)
        if settings.global_hotkeys != bool(self.hotkeys):
            self._sync_hotkeys()
        if changed_units:
            self._set_preset(self._duration)
        self._render(force=True)
        self._apply_appearance()
        self._sync_ticking()
        self._sync_music()
        if settings.auto_save:
            self.save()

    def show_about(self) -> None:
        if self.alarm or self.options:
            return
        self.show_window()
        visit = messagebox.askyesno(
            "About Refocus Timer",
            "Refocus Timer for Windows\nPython port of SnapTimer 0.2 by Dan Hersam.\n\nOpen the project?",
            parent=self.root,
        )
        if visit:
            try:
                open_target(WEBSITE)
            except OSError as error:
                messagebox.showerror("About Refocus Timer", str(error), parent=self.root)

    def save(self) -> None:
        self._remember_position()
        x, y = self._window_position
        width, height = self.settings.width, self.settings.height
        if self._full_size is not None:
            # Save the size in the units Tk starts with, so it suits whichever monitor comes next.
            width, height = (round(value * self._base_dpi / self._dpi) for value in self._full_size)
        try:
            self.store.save(replace(self.settings, duration=self._duration, x=x, y=y, width=width, height=height))
        except (OSError, ValueError) as error:
            self.show_window()
            messagebox.showerror("Save Settings", f"Could not save {self.store.path}\n\n{error}", parent=self.root)

    def close(self) -> None:
        if self._closing:
            return
        self._closing = True
        for job in (self._poll_job, self._click_job):
            if job is not None:
                self.root.after_cancel(job)
        self.sound.stop_all()
        self._end_session()
        if self.settings.auto_save:
            self.save()
        if self.tray:
            self.tray.close()
        if self.hotkeys:
            self.hotkeys.close()
        self.root.destroy()
