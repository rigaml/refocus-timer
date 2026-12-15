"""Options dialog with an editable draft and a live font preview."""

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
import tkinter as tk
from tkinter import colorchooser, filedialog, font, messagebox, ttk

from .alerts import open_file
from .settings import (
    ASSETS, MAX_RED_AFTER_RESTARTS, POSITIONS, RESTART_FRACTIONS, Settings, SettingsStore, color_hex,
    color_value,
)
from .tasks import NOTES_FILE, TASKS_FILE, SessionLog, TaskList
from .timer import MAX_DURATION

DISPLAY_BACKGROUND = "#eaf0f7"
DISPLAY_FOREGROUND = "#16253d"
# Check boxes on the Timer and Window tabs, by group.
COUNTDOWN_OPTIONS = (
    ("seconds_mode", "Enter durations in seconds"),
    ("hide_seconds", "Hide seconds on the display"),
    ("auto_start", "Start the timer when Refocus Timer opens"),
    ("show_time_bar", "Show a bar under the time for the time left"),
)
MOUSE_OPTIONS = (
    ("click_time", "Click the time to start or pause"),
    ("double_click_time", "Double-click the time to reset"),
)
WINDOW_OPTIONS = (
    ("always_on_top", "Keep the window on top"),
    ("minimize_to_tray", "Minimize to the notification area"),
    ("auto_save", "Save settings automatically"),
)
ALARM_OPTIONS = (
    ("message", "Message box"),
    ("tray_message", "Windows notification"),
    ("audio_file", "Play a WAV file"),
    ("run_app", "Open a program or file"),
)
FONT_STYLES = ("Bold", "Italic", "Underline", "Strikeout")


def font_attributes(family: str, size: int, style: int) -> dict:
    return {
        "family": family,
        "size": size,
        "weight": "bold" if style & 1 else "normal",
        "slant": "italic" if style & 2 else "roman",
        "underline": bool(style & 4),
        "overstrike": bool(style & 8),
    }


class Options(tk.Toplevel):
    def __init__(
        self, parent: tk.Tk, settings: Settings, store: SettingsStore,
        apply: Callable, preview: Callable, close: Callable, music_volume: Callable[[int], None],
    ):
        super().__init__(parent)
        self.withdraw()
        self.title("Refocus Timer Options")
        self.transient(parent)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.resizable(False, False)
        self._original = settings
        self._store = store
        self._apply = apply
        self._preview = preview
        self._on_close = close
        self._set_music_volume = music_volume
        self._values = {}
        self._foreground = settings.font_color
        self._background = settings.background_color
        self._style_flags = [
            tk.BooleanVar(self, bool(settings.font_style & (1 << index)))
            for index in range(len(FONT_STYLES))
        ]

        body = ttk.Frame(self, padding=12)
        body.pack(fill="both", expand=True)
        tabs = ttk.Notebook(body)
        tabs.pack(fill="both", expand=True)
        self._pages = {}
        for title, build in (
            ("Timer", self._timer), ("Tasks", self._tasks), ("Sound", self._sound),
            ("Window", self._window), ("Appearance", self._appearance),
        ):
            page = ttk.Frame(tabs, padding=15)
            build(page)
            tabs.add(page, text=title)
            self._pages[title] = page
        tabs.enable_traversal()

        buttons = ttk.Frame(body, padding=(0, 12, 0, 0))
        buttons.pack(fill="x")
        ttk.Button(buttons, text="Cancel", command=self.close).pack(side="right")
        ttk.Button(buttons, text="OK", command=self._accept).pack(side="right", padx=8)
        self.bind("<Escape>", lambda event: self.close())
        self.bind("<Return>", lambda event: self._accept())
        self.bind("<KP_Enter>", lambda event: self._accept())
        self._tabs = tabs

    def show(self) -> None:
        self.deiconify()
        self.update_idletasks()
        self.grab_set()
        self._tabs.focus_set()

    def _variable(self, key: str, variable_type=tk.StringVar):
        variable = variable_type(self, getattr(self._original, key))
        self._values[key] = variable
        return variable

    def _group(self, page: ttk.Frame, title: str) -> ttk.LabelFrame:
        group = ttk.LabelFrame(page, text=title, padding=(10, 4, 10, 8))
        group.pack(fill="x", pady=(0, 10))
        return group

    def _checks(self, group: ttk.Frame, options) -> None:
        for key, title in options:
            ttk.Checkbutton(group, text=title, variable=self._variable(key, tk.BooleanVar)).grid(
                column=0, columnspan=2, sticky="w", pady=2,
            )

    def _timer(self, page: ttk.Frame) -> None:
        countdown = self._group(page, "Countdown")
        self._checks(countdown, COUNTDOWN_OPTIONS)
        restart = self._variable("auto_restart", tk.BooleanVar)
        row = len(COUNTDOWN_OPTIONS)
        ttk.Checkbutton(countdown, text="Restart the countdown after the alarm", variable=restart).grid(
            row=row, column=0, columnspan=2, sticky="w", pady=2,
        )
        ttk.Label(countdown, text="Each restart lasts").grid(row=row + 1, column=0, sticky="w", padx=(22, 0))
        self._restart_fraction = self._variable("restart_fraction")
        fraction = ttk.Combobox(
            countdown, values=RESTART_FRACTIONS, width=5, state="readonly", textvariable=self._restart_fraction,
        )
        fraction.grid(row=row + 1, column=1, sticky="w", padx=(6, 0), pady=2)
        ttk.Label(
            countdown, text="of the previous one. 0.5 is half as long; 1 repeats the full duration.", foreground="#555",
        ).grid(row=row + 2, column=0, columnspan=2, sticky="w", padx=(22, 0))
        self._restart_fraction_box = fraction

        def sync(*_):
            fraction.state(("readonly", "!disabled") if restart.get() else ("disabled",))

        restart.trace_add("write", sync)
        sync()

        elapsed = self._group(page, "Elapsed time")
        enabled = self._variable("show_elapsed", tk.BooleanVar)
        ttk.Checkbutton(elapsed, text="Show elapsed time", variable=enabled).grid(row=0, column=0, sticky="w", pady=2)
        self._elapsed_limit_controls(elapsed, 0, enabled)
        ttk.Label(
            elapsed, text="Also shows the restart count and the time since the timer stopped.", foreground="#555",
        ).grid(row=1, column=0, columnspan=2, sticky="w", padx=(22, 0))

        self._checks(self._group(page, "Mouse"), MOUSE_OPTIONS)

    def _tasks(self, page: ttk.Frame) -> None:
        line = self._group(page, "Task line")
        shown = self._variable("show_tasks", tk.BooleanVar)
        ttk.Checkbutton(line, text="Show the task and comment under the time", variable=shown).grid(
            row=0, column=0, sticky="w", pady=2,
        )
        compact = ttk.Checkbutton(
            line, text="Keep it in compact mode, as a reminder of the task",
            variable=self._variable("compact_tasks", tk.BooleanVar),
        )
        compact.grid(row=1, column=0, sticky="w", padx=(22, 0), pady=2)
        ttk.Label(
            line, text="Leave the task unselected to time without recording a session.", foreground="#555",
        ).grid(row=2, column=0, sticky="w", padx=(22, 0))

        def sync(*_):
            compact.state(("!disabled",) if shown.get() else ("disabled",))

        shown.trace_add("write", sync)
        sync()

        log = self._group(page, "Session log")
        minimum = ttk.Frame(log)
        minimum.grid(row=0, column=0, sticky="w", pady=2)
        ttk.Label(minimum, text="Don't record sessions shorter than").pack(side="left")
        self._min_record = tk.StringVar(self, str(self._original.min_record_minutes))
        ttk.Spinbox(
            minimum, from_=0, to=MAX_DURATION, width=5, textvariable=self._min_record,
            validate="key", validatecommand=self._minutes_validation(),
        ).pack(side="left", padx=4)
        ttk.Label(minimum, text="minutes").pack(side="left")
        ttk.Label(
            log, text="Only the time the timer ran counts, not pauses.", foreground="#555",
        ).grid(row=1, column=0, sticky="w")

        files = ttk.Frame(page)
        files.pack(fill="x")
        ttk.Button(files, text="Edit task list…", command=self._edit_tasks).pack(side="left")
        ttk.Button(files, text="Open session log", command=self._open_log).pack(side="left", padx=8)
        ttk.Button(files, text="Open notes", command=self._open_notes).pack(side="left")

    def _minutes_validation(self):
        return (
            self.register(lambda text: not text or (len(text) <= 4 and text.isascii() and text.isdecimal())),
            "%P",
        )

    def _edit_tasks(self) -> None:
        tasks = TaskList(self._store.path.parent / TASKS_FILE)
        try:
            tasks.ensure_file()
            open_file(tasks.path)
        except OSError as error:
            messagebox.showerror("Refocus Timer Tasks", str(error), parent=self)

    def _open_log(self) -> None:
        path = SessionLog(self._store.path.parent).path
        if not path.is_file():
            messagebox.showinfo("Refocus Timer Sessions", "No sessions have been recorded yet.", parent=self)
            return
        try:
            open_file(path)
        except OSError as error:
            messagebox.showerror("Refocus Timer Sessions", str(error), parent=self)

    def _open_notes(self) -> None:
        path = self._store.path.parent / NOTES_FILE
        if not path.is_file():
            messagebox.showinfo(
                "Refocus Timer Notes", "No notes yet. Press Ctrl+N or Ctrl+Alt+N to note a thought.", parent=self,
            )
            return
        try:
            open_file(path)
        except OSError as error:
            messagebox.showerror("Refocus Timer Notes", str(error), parent=self)

    def _window(self, page: ttk.Frame) -> None:
        window = self._group(page, "Window")
        self._checks(window, WINDOW_OPTIONS[:2])
        self._position = tk.StringVar(self, POSITIONS[self._original.position])
        ttk.Label(window, text="Startup position").grid(row=2, column=0, sticky="w", pady=(8, 2))
        ttk.Combobox(
            window, values=POSITIONS, textvariable=self._position, state="readonly", width=19,
        ).grid(row=2, column=1, sticky="w", padx=(10, 0), pady=(8, 2))
        keyboard = self._group(page, "Keyboard")
        ttk.Checkbutton(
            keyboard, text="Use shortcuts from any program", variable=self._variable("global_hotkeys", tk.BooleanVar),
        ).grid(row=0, column=0, sticky="w", pady=2)
        ttk.Label(
            keyboard, text="Ctrl+Alt+P starts or pauses the timer. Ctrl+Alt+N notes a thought.", foreground="#555",
        ).grid(row=1, column=0, sticky="w", padx=(22, 0))
        self._checks(self._group(page, "Settings"), WINDOW_OPTIONS[2:])

    def _elapsed_limit_controls(self, page: ttk.Frame, row: int, enabled: tk.BooleanVar) -> None:
        self._red_after = tk.StringVar(self, str(self._original.red_after_restarts))
        limit = ttk.Frame(page)
        limit.grid(row=row, column=1, sticky="w", padx=(10, 0))
        ttk.Label(limit, text="Red after").pack(side="left")
        spinbox = ttk.Spinbox(
            limit, from_=1, to=MAX_RED_AFTER_RESTARTS, increment=1, width=3, textvariable=self._red_after,
            validate="key", validatecommand=self._minutes_validation(),
        )
        spinbox.pack(side="left", padx=4)
        ttk.Label(limit, text="restarts").pack(side="left")

        def sync(*_):
            spinbox.state(("!disabled",) if enabled.get() else ("disabled",))

        enabled.trace_add("write", sync)
        sync()

    def _minutes(self, variable: tk.StringVar, key: str, low: int) -> int:
        """The entered minutes, kept within range. An empty or invalid entry keeps the old value."""
        text = variable.get()
        if not (text.isascii() and text.isdecimal()):
            return getattr(self._original, key)
        return min(MAX_DURATION, max(low, int(text)))

    def _sound(self, page: ttk.Frame) -> None:
        alarms = self._group(page, "When time is up")
        self._alarms(alarms)
        running = self._group(page, "While the countdown runs")
        ttk.Checkbutton(
            running, text="Play a ticking sound", variable=self._variable("ticking", tk.BooleanVar),
        ).grid(row=0, column=0, columnspan=3, sticky="w", pady=2)
        music = self._variable("music_enabled", tk.BooleanVar)
        ttk.Checkbutton(running, text="Play music", variable=music).grid(
            row=1, column=0, columnspan=3, sticky="w", pady=2,
        )
        ttk.Label(running, text="Music volume").grid(row=2, column=0, sticky="w", padx=(22, 0))
        volume = self._variable("music_volume", tk.IntVar)
        percent = ttk.Label(running, width=5, anchor="e")
        scale = ttk.Scale(
            running, from_=0, to=100, length=200,
            command=lambda value: volume.set(round(float(value))),
        )
        scale.set(volume.get())
        scale.grid(row=2, column=1, sticky="ew", padx=(8, 0))
        percent.grid(row=2, column=2, sticky="w")
        ttk.Label(
            running, text="Alarms always play at full volume.", foreground="#555",
        ).grid(row=3, column=0, columnspan=3, sticky="w", padx=(22, 0))
        other_audio = ttk.Checkbutton(
            running, text="Pause music while other programs play sound",
            variable=self._variable("pause_music_for_other_audio", tk.BooleanVar),
        )
        other_audio.grid(row=4, column=0, columnspan=3, sticky="w", padx=(22, 0), pady=(6, 0))

        def volume_changed(*_):
            percent.configure(text=f"{volume.get()}%")
            self._set_music_volume(volume.get())  # Heard at once if music is playing.

        def sync(*_):
            for control in (scale, other_audio):
                control.state(("!disabled",) if music.get() else ("disabled",))

        volume.trace_add("write", volume_changed)
        music.trace_add("write", sync)
        percent.configure(text=f"{volume.get()}%")
        sync()

    def _alarms(self, page: ttk.Frame) -> None:
        page.columnconfigure(0, weight=1)
        for row, (key, title) in enumerate(ALARM_OPTIONS):
            enabled = self._variable(f"{key}_enabled", tk.BooleanVar)
            value = self._variable(key)
            check = ttk.Checkbutton(page, text=title, variable=enabled)
            check.grid(row=row * 2, column=0, columnspan=3, sticky="w", pady=(7, 1))

            if key == "audio_file":
                sounds = sorted((ASSETS / "sounds").glob("*.wav"))
                entry = ttk.Combobox(
                    page, textvariable=value, width=38,
                    values=[str(sound.relative_to(ASSETS)) for sound in sounds],
                )
            else:
                entry = ttk.Entry(page, textvariable=value, width=40)
            entry.grid(row=row * 2 + 1, column=0, sticky="ew", pady=(0, 4))
            controls = [entry]
            if key in ("audio_file", "run_app"):
                browse = ttk.Button(
                    page, text="Browse…", command=lambda key=key: self._browse(key),
                )
                browse.grid(row=row * 2 + 1, column=1, padx=6)
                controls.append(browse)
            test = ttk.Button(
                page, text="Test", command=lambda key=key: self._preview(key, self._draft(), self),
            )
            test.grid(row=row * 2 + 1, column=2, sticky="e", padx=(6, 0))
            controls.append(test)

            def sync_controls(*_, enabled=enabled, controls=controls):
                for control in controls:
                    control.state(("!disabled",) if enabled.get() else ("disabled",))

            enabled.trace_add("write", sync_controls)
            sync_controls()

        ttk.Checkbutton(
            page, text="Loop alarm audio", variable=self._variable("loop_audio", tk.BooleanVar),
        ).grid(row=len(ALARM_OPTIONS) * 2, column=0, sticky="w", pady=(8, 0))

    def _browse(self, key: str) -> None:
        existing = self._store.resolve_file(self._values[key].get())
        audio = key == "audio_file"
        folder = existing.parent if existing.is_file() else self._store.path.parent
        if audio and not existing.is_file():
            folder = ASSETS / "sounds"
        if not folder.is_dir():
            folder = Path.home()
        filetypes = [("Wave audio", "*.wav")] if audio else [("Programs", "*.exe"), ("All files", "*.*")]
        chosen = filedialog.askopenfilename(parent=self, initialdir=folder, filetypes=filetypes)
        if chosen:
            self._values[key].set(self._store.store_file(Path(chosen)))

    def _appearance(self, page: ttk.Frame) -> None:
        page.columnconfigure(1, weight=1)
        self._font_name = self._variable("font_name")
        self._sample_font = font.Font(self, size=23)
        self._sample = tk.Label(page, text="00:15:00", font=self._sample_font, pady=8)
        self._sample.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 12))
        families = sorted({name for name in font.families(self) if not name.startswith("@")}, key=str.casefold)

        ttk.Label(page, text="Font family").grid(row=1, column=0, sticky="w")
        ttk.Combobox(page, textvariable=self._font_name, values=families).grid(
            row=1, column=1, sticky="ew", pady=3,
        )
        flags = ttk.Frame(page)
        flags.grid(row=2, column=0, columnspan=2, sticky="w", pady=9)
        for title, value in zip(FONT_STYLES, self._style_flags):
            ttk.Checkbutton(flags, text=title, variable=value, command=self._update_sample).pack(
                side="left", padx=(0, 9),
            )

        colors = ttk.Frame(page)
        colors.grid(row=3, column=0, columnspan=2, sticky="w")
        ttk.Button(colors, text="Text color…", command=lambda: self._choose_color(False)).pack(side="left")
        ttk.Button(colors, text="Background…", command=lambda: self._choose_color(True)).pack(side="left", padx=8)
        ttk.Button(colors, text="Restore appearance defaults", command=self._reset_appearance).pack(side="left")
        self._font_name.trace_add("write", self._update_sample)
        self._update_sample()

    def _style(self) -> int:
        return sum(1 << index for index, flag in enumerate(self._style_flags) if flag.get())

    def _update_sample(self, *_) -> None:
        family = self._font_name.get().strip() or Settings.font_name
        self._sample_font.configure(**font_attributes(family, 23, self._style()))
        self._sample.configure(
            foreground=color_hex(self._foreground, DISPLAY_FOREGROUND),
            background=color_hex(self._background, DISPLAY_BACKGROUND),
        )

    def _choose_color(self, background: bool) -> None:
        initial = (
            color_hex(self._background, DISPLAY_BACKGROUND) if background
            else color_hex(self._foreground, DISPLAY_FOREGROUND)
        )
        _, chosen = colorchooser.askcolor(initial, parent=self, title="Choose timer color")
        if chosen:
            if background:
                self._background = color_value(chosen)
            else:
                self._foreground = color_value(chosen)
            self._update_sample()

    def _reset_appearance(self) -> None:
        self._foreground = Settings.font_color
        self._background = Settings.background_color
        self._font_name.set(Settings.font_name)
        for index, flag in enumerate(self._style_flags):
            flag.set(bool(Settings.font_style & (1 << index)))
        self._update_sample()

    def _draft(self) -> Settings:
        values = {key: variable.get() for key, variable in self._values.items()}
        return replace(
            self._original, **(values | {
                "position": POSITIONS.index(self._position.get()),
                "red_after_restarts": min(MAX_RED_AFTER_RESTARTS, self._minutes(self._red_after, "red_after_restarts", 1)),
                "min_record_minutes": self._minutes(self._min_record, "min_record_minutes", 0),
                "font_name": values["font_name"].strip() or Settings.font_name,
                "font_color": self._foreground,
                "background_color": self._background,
                "font_style": self._style(),
            }),
        )

    def _accept(self) -> None:
        self.close(apply=self._draft())

    def close(self, *, apply: Settings | None = None) -> None:
        if apply is None:
            self._set_music_volume(self._original.music_volume)  # Undo the live preview.
        self.destroy()
        self._on_close()
        if apply is not None:
            self._apply(apply)


