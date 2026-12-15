"""Opt-in integration checks with a real Windows desktop and Explorer."""

from dataclasses import replace
import os
from pathlib import Path
from shutil import copyfile
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import unittest
from unittest.mock import patch


@unittest.skipUnless(sys.platform == "win32" and os.environ.get("REFOCUS_TIMER_GUI_TESTS") == "1",
                     "set REFOCUS_TIMER_GUI_TESTS=1 on an interactive Windows desktop")
class DesktopTests(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        from refocus_timer.app import RefocusTimer
        from refocus_timer.settings import Settings, SettingsStore
        from refocus_timer.windows import enable_dpi_awareness

        enable_dpi_awareness()
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = SettingsStore(Path(folder.name) / "settings.ini")
        self.pointer = self.enterContext(patch("refocus_timer.app.pointer_over_window", return_value=False))
        self.root = tk.Tk()
        self.app = RefocusTimer(
            self.root,
            Settings(
                duration=1, seconds_mode=True, minimize_to_tray=True,
                show_elapsed=False, auto_restart=False, message_enabled=True,
                audio_file_enabled=False, music_enabled=False, loop_audio=False,
            ),
            self.store,
        )
        self.addCleanup(self.app.close)
        # Music must not depend on what else is playing on this computer.
        self.other_sound = False
        self.app.other_audio.playing = lambda: self.other_sound
        callback_errors = []
        self.root.report_callback_exception = lambda *args: callback_errors.append(args[1])
        self.addCleanup(lambda: self.assertEqual(callback_errors, []))

    def wait_for(self, condition, timeout=10.0):
        deadline = monotonic() + timeout
        while monotonic() < deadline:
            self.root.update()
            if condition():
                return
            sleep(0.015)
        self.fail("Expected desktop state was not reached")

    def test_small_window_keeps_the_clock_and_icon_controls_visible(self):
        from refocus_timer.timer import State

        self.root.geometry("1x1")
        self.root.update()
        self.assertLess(self.root.winfo_width(), 324)
        self.assertLess(self.root.winfo_height(), 212)
        display = self.app._display
        self.assertGreaterEqual(display.winfo_width(), display.winfo_reqwidth())
        self.assertGreaterEqual(display.winfo_height(), display.winfo_reqheight())
        since_break, entry, break_button, toggle, reset, menu = self.app._buttons.pack_slaves()
        self.assertIs(since_break, self.app._since_break)
        self.assertIs(entry, self.app.entry)
        self.assertIs(break_button, self.app._break_button)
        self.assertTrue(break_button.winfo_ismapped())
        self.assertIs(menu, self.app._menu_button)
        for button in (toggle, reset):
            self.assertEqual(str(button.cget("compound")), "none")
        for button in (toggle, reset, menu):
            self.assertTrue(button.winfo_ismapped())
        play_image = toggle.cget("image")
        toggle.invoke()
        self.assertEqual(self.app.timer.state, State.RUNNING)
        self.assertNotEqual(toggle.cget("image"), play_image)
        reset.invoke()
        self.assertEqual(self.app.timer.state, State.READY)
        self.assertEqual(toggle.cget("image"), play_image)

    def test_pointer_crossings_toggle_compact_mode_and_restore_right_aligned_controls(self):
        self.root.geometry("420x255")
        self.root.update()
        controls = self.app._controls
        full_size = (self.root.winfo_width(), self.root.winfo_height())
        clock_size = self.app._clock_font.cget("size")
        self.assertTrue(controls.winfo_ismapped())

        self.pointer.return_value = True
        self.wait_for(lambda: self.app._pointer_inside)
        self.pointer.return_value = False
        self.wait_for(lambda: not controls.winfo_ismapped())
        self.assertTrue(self.app.compact)
        self.assertLess(self.root.winfo_height(), full_size[1])
        self.assertEqual(self.app._clock_font.cget("size"), clock_size)
        self.assertEqual(str(self.root.cget("menu")), "")

        self.pointer.return_value = None
        self.app._update_compact_mode()
        self.assertTrue(self.app.compact)

        self.pointer.return_value = True
        self.wait_for(lambda: controls.winfo_ismapped())
        self.assertFalse(self.app.compact)
        self.assertEqual((self.root.winfo_width(), self.root.winfo_height()), full_size)
        self.assertEqual(self.app._clock_font.cget("size"), clock_size)
        self.assertEqual(str(self.root.cget("menu")), "")
        display = self.app._display
        buttons = self.app._buttons
        self.assertEqual(
            buttons.winfo_rootx() + buttons.winfo_width(), display.winfo_rootx() + display.winfo_width(),
        )

    def test_resizing_in_compact_mode_keeps_the_clock_size_when_the_controls_return(self):
        self.root.geometry("300x150")
        self.root.update()
        self.app.toggle_compact()
        self.root.update()
        self.root.geometry("700x260")  # The user drags the compact window larger
        self.root.update()
        clock_size = self.app._clock_font.cget("size")
        compact_height = self.root.winfo_height()

        self.app.save()
        saved = self.store.load()
        controls_height = self.app._controls.winfo_reqheight()
        self.assertEqual((saved.width, saved.height), (700, compact_height + controls_height))

        for compact in (False, True, False):
            self.app.toggle_compact()
            self.root.update()
            self.assertEqual(self.app.compact, compact)
            self.assertEqual(self.app._clock_font.cget("size"), clock_size)
            self.assertEqual(self.root.winfo_width(), 700)
            expected = compact_height if compact else compact_height + controls_height
            self.assertEqual(self.root.winfo_height(), expected)

    def test_clock_fits_both_dimensions_in_full_and_compact_modes(self):
        display = self.app._display
        clock_font = self.app._clock_font
        for compact in (False, True):
            with self.subTest(compact=compact):
                if compact:
                    self.app.toggle_compact()
                self.root.update()
                min_width, min_height = self.root.minsize()
                sizes = []
                for width, height in ((480, 220), (min_width, 220), (480, min_height)):
                    self.root.geometry(f"{width}x{height}")
                    self.root.update()
                    self.assertGreaterEqual(display.winfo_width(), display.winfo_reqwidth())
                    self.assertGreaterEqual(display.winfo_height(), display.winfo_reqheight())
                    sizes.append(abs(clock_font.cget("size")))
                large, narrow, short = sizes
                self.assertGreater(large, narrow)
                self.assertGreater(large, short)

    def test_elapsed_clock_is_smaller_and_tracks_time_while_paused(self):
        from refocus_timer.timer import State

        elapsed = self.app._elapsed_display
        self.assertFalse(elapsed.winfo_ismapped())
        self.app._entry_text.set("40")
        now = 0
        self.app.timer._clock = lambda: now
        self.app.toggle()
        now = 5
        self.app.toggle()
        now = 20
        self.app.show_options()
        self.app.options._values["show_elapsed"].set(True)
        self.app.options._accept()
        self.root.update()
        self.assertTrue(self.store.load().show_elapsed)
        self.assertEqual(self.app.timer.state, State.PAUSED)
        self.assertEqual(self.app._time_text.get(), "00:00:35")
        self.assertEqual(self.app._elapsed_text.get(), "00:00:20")

        for compact in (False, True):
            if compact:
                self.app.toggle_compact()
            self.root.geometry("1x1")
            self.root.update()
            display = self.app._display
            self.assertTrue(elapsed.winfo_ismapped())
            self.assertGreaterEqual(elapsed.winfo_rootx(), display.winfo_rootx() + display.winfo_width())
            self.assertLess(abs(self.app._elapsed_font.cget("size")), abs(self.app._clock_font.cget("size")))
            for clock in (display, elapsed):
                self.assertGreaterEqual(clock.winfo_width(), clock.winfo_reqwidth())
                self.assertGreaterEqual(clock.winfo_height(), clock.winfo_reqheight())

        now = 22
        self.wait_for(lambda: self.app._elapsed_text.get() == "00:00:22")
        self.assertEqual(self.app._time_text.get(), "00:00:35")
        self.app.reset()
        now = 100
        self.app._render()
        self.assertEqual(self.app._elapsed_text.get(), "00:00:22")
        self.assertEqual(self.app._time_text.get(), "00:00:40")
        self.app.toggle()
        self.assertEqual(self.app._elapsed_text.get(), "00:00:00")

    def test_elapsed_clock_turns_red_after_the_limit_and_counts_overruns(self):
        from refocus_timer.app import ELAPSED_WARNING_COLOR

        self.app.show_options()
        self.app.options._values["show_elapsed"].set(True)
        self.app.options._values["auto_restart"].set(True)
        self.app.options._values["message_enabled"].set(False)
        self.app.options._elapsed_limit.set("1")
        self.app.options._accept()
        self.assertEqual(self.store.load().elapsed_limit, 1)
        elapsed, overruns = self.app._elapsed_display, self.app._overrun_display
        self.root.update()
        self.assertGreaterEqual(overruns.winfo_rooty(), elapsed.winfo_rooty() + elapsed.winfo_height())
        self.assertLess(abs(self.app._overrun_font.cget("size")), abs(self.app._elapsed_font.cget("size")))
        normal = str(elapsed.cget("foreground"))
        self.assertNotEqual(normal, ELAPSED_WARNING_COLOR)

        now = 0
        self.app.timer._clock = lambda: now
        self.app.toggle()
        self.assertEqual(self.app._overrun_text.get(), "0")
        for now, count in ((1, "1"), (2, "2"), (60, "3")):
            self.wait_for(lambda count=count: self.app._overrun_text.get() == count)
        self.assertEqual(str(elapsed.cget("foreground")), normal)
        now = 61
        self.wait_for(lambda: str(elapsed.cget("foreground")) == ELAPSED_WARNING_COLOR)
        self.assertEqual(str(overruns.cget("foreground")), ELAPSED_WARNING_COLOR)
        self.assertEqual(self.app._overrun_text.get(), "4")

        self.app.reset()
        self.assertEqual(self.app._overrun_text.get(), "4")
        self.app.toggle()
        self.assertEqual(self.app._overrun_text.get(), "0")
        self.assertEqual(str(elapsed.cget("foreground")), normal)

    def test_minimum_width_keeps_a_draggable_caption_and_minimize_button(self):
        from ctypes import addressof, sizeof
        from refocus_timer.windows import SendMessage, TitleBarInfo, WM_GETTITLEBARINFOEX, window_bounds, window_handle

        for compact in (False, True):
            with self.subTest(compact=compact):
                if compact:
                    self.app.toggle_compact()
                self.root.geometry("1x1")
                self.root.update()
                window = window_handle(self.root.winfo_id())
                info = TitleBarInfo(size=sizeof(TitleBarInfo))
                SendMessage(window, WM_GETTITLEBARINFOEX, 0, addressof(info))
                button = info.buttons[2]
                bounds = window_bounds(self.root.winfo_id())
                self.assertGreater(button.left, info.bounds.left)
                self.assertLessEqual(button.right, bounds.right)
                y = (button.top + button.bottom) // 2
                hits = [
                    SendMessage(window, 0x0084, 0, (x & 0xFFFF) | ((y & 0xFFFF) << 16))
                    for x in range(info.bounds.left, info.bounds.right)
                ]
                self.assertGreaterEqual(hits.count(2), 8)  # HTCAPTION
                self.assertIn(8, hits)  # HTMINBUTTON
                self.assertTrue(info.states[3] & 0x1)  # The maximize button is unavailable.

    def test_command_menu_offers_every_window_command(self):
        from refocus_timer.timer import State

        menu = self.app.command_menu()
        self.addCleanup(menu.destroy)
        labels = [
            menu.entrycget(index, "label") for index in range(menu.index("end") + 1)
            if menu.type(index) == "command"
        ]
        self.assertEqual(
            labels, ["Start", "Reset", "Take a break", "Compact mode", "Time report…", "Options…", "Save settings", "About", "Exit"],
        )
        menu.invoke(0)
        self.assertEqual(self.app.timer.state, State.RUNNING)
        self.assertEqual(self.app.command_menu().entrycget(0, "label"), "Pause")
        menu.invoke(menu.index("Compact mode"))
        self.assertTrue(self.app.compact)
        self.assertEqual(self.app.command_menu().entrycget("Show controls", "label"), "Show controls")

    def test_moving_to_a_monitor_with_another_scale_rescales_fonts_and_window(self):
        from tkinter import font

        self.root.geometry("300x150")
        self.root.update()
        self.app._sync_dpi()
        dpi = self.app._dpi
        default = font.nametofont("TkDefaultFont")
        before = -int(default.actual("size")) if int(default.actual("size")) < 0 else None
        size = (self.root.winfo_width(), self.root.winfo_height())
        with patch("refocus_timer.app.window_dpi", return_value=round(dpi * 1.5)):
            self.app._sync_dpi()
            self.root.update()
        self.assertEqual(self.app._dpi, round(dpi * 1.5))
        pixels = -int(default.cget("size"))
        self.assertAlmostEqual(pixels, self.app._base_font_pixels["TkDefaultFont"] * 1.5 * self.app._base_dpi / dpi,
                               delta=1)
        if before is not None:
            self.assertGreater(pixels, before)
        self.assertAlmostEqual(self.root.winfo_width(), size[0] * 1.5, delta=2)
        self.assertAlmostEqual(self.root.winfo_height(), size[1] * 1.5, delta=2)
        self.app.save()
        saved = self.store.load()
        self.assertAlmostEqual(saved.width, size[0] * dpi / self.app._base_dpi, delta=2)
        self.assertAlmostEqual(saved.height, size[1] * dpi / self.app._base_dpi, delta=2)
        with patch("refocus_timer.app.window_dpi", return_value=dpi):
            self.app._sync_dpi()
            self.root.update()
        self.assertAlmostEqual(self.root.winfo_width(), size[0], delta=2)
        self.assertAlmostEqual(self.root.winfo_height(), size[1], delta=2)

    def test_countdown_options_alarm_and_automatic_restart(self):
        from refocus_timer.timer import State

        self.assertEqual(self.app._time_text.get(), "00:00:01")
        self.app.apply_settings(replace(self.app.settings, auto_restart=True))
        self.app.toggle()
        self.assertTrue(self.root.title().endswith(" - Refocus Timer"))
        self.app.show_options()
        self.assertIsNotNone(self.app.options)
        self.assertNotIn("font_size", self.app.options._values)
        self.wait_for(lambda: self.app.alarm is not None)
        self.assertEqual(self.app.timer.state, State.FINISHED)
        self.assertEqual(self.app._time_text.get(), "00:00:00")
        owner = self.app.options
        self.app._dismiss_alarm(owner)
        self.assertEqual(self.root.grab_current(), owner)
        self.assertEqual(self.app.timer.state, State.RUNNING)
        owner.close()
        self.app.toggle()
        self.assertEqual(self.app.timer.state, State.PAUSED)
        self.app.reset()
        self.assertEqual(self.app._time_text.get(), "00:00:01")
        self.assertTrue(self.store.load().auto_restart)

    def test_restart_fraction_option_shortens_after_the_alarm_and_reset_restores_the_preset(self):
        from refocus_timer.timer import State

        self.assertEqual(len(self.app._buttons.pack_slaves()), 6)
        self.app.show_options()
        options = self.app.options
        fraction = options._restart_fraction_box
        self.assertTrue(fraction.instate(("disabled",)))
        options._values["auto_restart"].set(True)
        options._values["seconds_mode"].set(False)
        self.assertFalse(fraction.instate(("disabled",)))
        self.assertEqual(tuple(fraction.cget("values")), ("None", "1/2", "1/3", "1/4", "1/5"))
        options._restart_fraction.set("1.5")
        with patch("refocus_timer.options.messagebox.showerror") as error:
            options._accept()
        error.assert_called_once()
        self.assertIs(self.app.options, options)
        options._restart_fraction.set(" 0.91 ")
        options._accept()
        self.assertIsNone(self.app.options)
        self.assertEqual(self.store.load().restart_fraction, "0.91")
        self.app.show_options()
        self.app.options._restart_fraction.set("1/2")
        self.app.options._accept()
        self.assertEqual(self.store.load().restart_fraction, "1/2")
        self.assertEqual(self.app.timer.state, State.READY)

        now = 0
        self.app._entry_text.set("16")
        self.app.timer._clock = lambda: now
        self.app.toggle()
        self.assertEqual(self.app._time_text.get(), "00:16:00")
        now = 960
        self.wait_for(lambda: self.app.alarm is not None)
        self.assertEqual(self.app.timer.state, State.FINISHED)
        self.app._dismiss_alarm(None)
        self.assertEqual(self.app._time_text.get(), "00:08:00")
        self.assertEqual(self.app.entry.get(), "16")

        self.app.toggle()
        self.assertEqual(self.app.timer.state, State.PAUSED)
        self.app.toggle()
        self.assertEqual(self.app._time_text.get(), "00:08:00")
        self.app.reset()
        self.assertEqual(self.app.timer.state, State.READY)
        self.assertEqual(self.app._time_text.get(), "00:16:00")

    def test_music_volume_previews_live_and_cancel_restores_it(self):
        self.app.apply_settings(replace(self.app.settings, music_volume=80))
        self.assertEqual(self.app.sound.music.volume, 80)
        self.app.show_options()
        self.app.options._values["music_volume"].set(25)
        self.assertEqual(self.app.sound.music.volume, 25)
        self.app.options.close()
        self.assertEqual(self.app.sound.music.volume, 80)
        self.app.show_options()
        self.app.options._values["music_volume"].set(30)
        self.app.options._accept()
        self.assertEqual(self.app.sound.music.volume, 30)
        self.assertEqual(self.store.load().music_volume, 30)

    def test_task_line_records_sessions_and_offers_earlier_comments(self):
        from datetime import datetime, timedelta
        from refocus_timer.tasks import EMPTY_TASK

        clock = {"wall": datetime(2026, 12, 13, 9, 0), "mono": 0.0}
        self.app._now = lambda: clock["wall"]
        self.app._monotonic = lambda: clock["mono"]

        def advance(seconds):
            clock["wall"] += timedelta(seconds=seconds)
            clock["mono"] += seconds

        self.app._entry_text.set("0")  # Stopwatch, so the timer does not finish on its own
        self.root.update()
        self.assertTrue(self.app._task_line.winfo_ismapped())
        self.assertEqual(self.app._task_text.get(), EMPTY_TASK)
        self.assertEqual(self.app._task.cget("values")[:3], (EMPTY_TASK, "JOBS", "WORK"))
        self.assertEqual(self.app._placeholder.winfo_manager(), "place")
        self.app._comment_text.set("x")
        self.assertEqual(self.app._placeholder.winfo_manager(), "")
        self.app._comment_text.set("")

        # A session without a task is not recorded.
        self.app.toggle()
        advance(120)
        self.app.reset()
        self.assertFalse(self.app.log.path.exists())

        self.app._task_text.set("WORK")
        self.app._task.event_generate("<<ComboboxSelected>>")
        self.assertEqual(self.app.settings.last_task, "WORK")
        self.app._comment_text.set("outline")
        self.app.toggle()
        advance(30)
        self.app.toggle()  # Pause
        advance(600)
        self.app._task_text.set("STUDY")  # Changing the task keeps one session under the new task
        self.app._task.event_generate("<<ComboboxSelected>>")
        self.app.toggle()
        advance(60)
        self.app.reset()
        (record,) = self.app.log.records()
        self.assertEqual(
            (record.start, record.total, record.active, record.task, record.comment, record.pauses),
            (datetime(2026, 12, 13, 9, 2), 690, 90, "STUDY", "outline", 1),
        )
        self.assertFalse(self.app.log.active_path.exists())
        self.assertEqual(self.app._comment.cget("values"), ("outline",))

        # Shorter than the minimum: not recorded.
        self.app.toggle()
        advance(59)
        self.app.reset()
        self.assertEqual(len(self.app.log.records()), 1)

        # A running session is saved for recovery and recorded on Exit.
        self.app._comment_text.set("review")
        self.app.toggle()
        advance(31)
        self.root.update()
        self.wait_for(lambda: self.app.log.active_path.exists())
        advance(60)
        self.app.close()
        self.assertEqual([r.comment for r in self.app.log.records()], ["outline", "review"])
        self.assertFalse(self.app.log.active_path.exists())
        self.assertEqual(self.store.load().last_task, "STUDY")

    def test_breaks_count_up_are_recorded_and_reset_the_time_since_the_last_break(self):
        from datetime import datetime, timedelta
        from refocus_timer.app import BREAK_COLOR
        from refocus_timer.tasks import BREAK_TASK
        from refocus_timer.timer import State

        clock = {"wall": datetime(2026, 12, 13, 9, 0), "mono": 0.0}
        self.app._now = lambda: clock["wall"]
        self.app._monotonic = lambda: clock["mono"]

        def advance(seconds):
            clock["wall"] += timedelta(seconds=seconds)
            clock["mono"] += seconds
            self.app._render()

        self.app._render()
        self.assertEqual(self.app._since_break_text.get(), "")
        self.app._entry_text.set("0")
        self.app._task_text.set("WORK")
        self.app._comment_text.set("report")
        self.app.toggle()
        advance(50 * 60)
        self.assertEqual(self.app._since_break_text.get(), "Since break 00:50")

        # A break ends the work session, then counts up in the break color.
        self.app.take_break()
        self.assertTrue(self.app.on_break)
        self.assertEqual(self.app.timer.state, State.READY)
        self.assertEqual(self.app._break_button.cget("text"), "End break")
        self.assertEqual(str(self.app._display.cget("foreground")), BREAK_COLOR)
        self.assertEqual(self.app._since_break_text.get(), "On break")
        advance(7 * 60 + 5)
        self.assertEqual(self.app._time_text.get(), "00:07:05")
        self.assertTrue(self.root.title().startswith("Break 00:07:05"))
        self.assertEqual([r.task for r in self.app.log.records()], ["WORK"])

        # Starting the timer ends the break and records it.
        self.app.toggle()
        self.assertFalse(self.app.on_break)
        self.assertEqual(self.app.timer.state, State.RUNNING)
        self.assertEqual(self.app._break_button.cget("text"), "Break")
        work, rest = self.app.log.records()
        self.assertEqual((rest.task, rest.comment, rest.active, rest.total), (BREAK_TASK, "", 425, 425))
        advance(20 * 60)
        self.assertEqual(self.app._since_break_text.get(), "Since break 00:20")

        # Ending a break with its button leaves the timer ready.
        self.app.take_break()
        advance(120)
        self.app.take_break()
        self.assertFalse(self.app.on_break)
        self.assertEqual(self.app.timer.state, State.READY)
        self.assertEqual(self.app._since_break_text.get(), "Since break 00:00")
        self.assertEqual([r.task for r in self.app.log.records()], ["WORK", BREAK_TASK, "WORK", BREAK_TASK])

        # Today's last break is found again at launch. Yesterday's breaks are not.
        self.assertEqual(self.app._todays_breaks(), (clock["wall"], datetime(2026, 12, 13, 9, 0)))
        clock["wall"] += timedelta(days=1)
        self.assertEqual(self.app._todays_breaks(), (None, None))
        self.app._render()
        self.assertEqual(self.app._since_break_text.get(), "")

    def test_report_shows_day_and_week_totals_and_moves_between_days(self):
        from datetime import datetime, timedelta
        from refocus_timer.tasks import BREAK_TASK, Record

        now = datetime(2026, 12, 13, 18, 0)
        self.app._now = lambda: now

        def session(day_offset, hour, minutes, task):
            start = datetime(2026, 12, 13, hour) + timedelta(days=day_offset)
            self.app.log.append(Record(start, start + timedelta(minutes=minutes), minutes * 60, task))

        session(0, 9, 90, "WORK")
        session(0, 11, 30, "STUDY")
        session(0, 12, 30, BREAK_TASK)
        session(-1, 10, 60, "WORK")
        session(-8, 10, 60, "SELF")  # Outside the seven days

        def texts(group):
            return [child.cget("text") for child in group.winfo_children() if isinstance(child, ttk.Label)]

        from tkinter import ttk
        self.app.show_report()
        report = self.app.report
        self.root.update()
        self.assertEqual(report._title.cget("text"), "Sunday 13 December 2026")
        self.assertEqual(str(report._span.cget("text")), "09:00 – 12:30 (3:30), 2:00 on tasks")
        self.assertEqual(texts(report._day_group), [
            "WORK", "1:30", "60%", "STUDY", "0:30", "20%", BREAK_TASK, "0:30", "20%", "Total", "2:30",
        ])
        self.assertEqual(texts(report._week_group)[:3], ["WORK", "2:30", "71%"])
        self.assertNotIn("SELF", texts(report._week_group))
        self.assertTrue(report._next.instate(("disabled",)))
        report.move(1)
        self.assertEqual(report.day, now.date())

        report.event_generate("<Left>")
        self.assertEqual(report._title.cget("text"), "Saturday 12 December 2026")
        self.assertEqual(texts(report._day_group), ["WORK", "1:00", "100%", "Total", "1:00"])
        self.assertFalse(report._today.instate(("disabled",)))
        for _ in range(3):
            report.move(-1)
        self.assertEqual(str(report._span.cget("text")), "Nothing recorded on this day.")
        self.assertEqual(texts(report._day_group), ["No sessions."])
        report.show_today()
        self.assertEqual(report.day, now.date())

        # A session recorded while the report is open appears in it.
        self.app._task_text.set("SELF")
        self.app._entry_text.set("0")
        clock = {"mono": 0.0}
        self.app._monotonic = lambda: clock["mono"]
        self.app.toggle()
        clock["mono"] = 120.0
        self.app.reset()
        self.assertIn("SELF", texts(report._day_group))

        self.app.show_report()
        self.assertIs(self.app.report, report)
        report.close()
        self.assertIsNone(self.app.report)

    def test_hiding_the_task_line_selects_empty_and_keeps_the_clock_size(self):
        from refocus_timer.tasks import EMPTY_TASK

        self.root.geometry("420x255")
        self.root.update()
        self.app._task_text.set("WORK")
        self.app._remember_task()
        clock_height = self.app._clock_area.winfo_height()
        height = self.root.winfo_height()
        self.app.apply_settings(replace(self.app.settings, show_tasks=False))
        self.root.update()
        self.assertFalse(self.app._task_line.winfo_ismapped())
        self.assertEqual(self.app._task_text.get(), EMPTY_TASK)
        self.assertEqual(self.app.current_task, "")
        self.assertEqual(self.app._clock_area.winfo_height(), clock_height)
        self.assertLess(self.root.winfo_height(), height)
        self.app.apply_settings(replace(self.app.settings, show_tasks=True))
        self.root.update()
        self.assertTrue(self.app._task_line.winfo_ismapped())
        self.assertEqual(self.root.winfo_height(), height)

    def test_tray_activation_and_compact_round_trip(self):
        from refocus_timer.timer import State
        from refocus_timer.windows import NIN_SELECT, WM_LBUTTONUP, WM_TRAY, PostMessage

        tray = self.app.tray
        self.assertIsNotNone(tray)
        self.wait_for(lambda: tray.available)
        self.app.toggle_compact()
        self.root.update()
        self.assertFalse(self.app._controls.winfo_ismapped())
        self.app.toggle_compact()
        self.root.update()
        self.assertTrue(self.app._controls.winfo_ismapped())
        self.root.iconify()
        self.wait_for(lambda: self.root.state() == "withdrawn")
        event = NIN_SELECT if tray._version4 else WM_LBUTTONUP
        self.assertTrue(PostMessage(tray._window, WM_TRAY, 0, event))
        self.wait_for(lambda: self.root.state() == "normal")
        self.assertTrue(PostMessage(tray._window, WM_TRAY, 0, event))
        self.wait_for(lambda: self.app.timer.state is State.RUNNING)
        self.assertTrue(tray.notify("Refocus Timer test", "Test notification"))

    def test_audio_and_settings_changes_keep_active_timer_running(self):
        from refocus_timer.soundtrack import TICKING_SOUND
        from refocus_timer.timer import State

        self.app._entry_text.set("59")
        self.app.toggle()
        self.app.apply_settings(replace(self.app.settings, ticking=True, seconds_mode=False, hide_seconds=True))
        self.assertEqual(self.app.sound.audio.current, (TICKING_SOUND, True))
        self.assertEqual(self.app.timer.state, State.RUNNING)
        self.assertLessEqual(self.app.timer.seconds, 59)
        self.assertEqual(self.app._time_text.get(), "00:00")
        self.app.reset()
        self.assertIsNone(self.app.sound.audio.current)
        self.assertEqual(self.app.timer.seconds, 59 * 60)

    def test_automatic_restart_lets_the_wav_finish_before_ticking_resumes(self):
        from refocus_timer.soundtrack import TICKING_SOUND
        from refocus_timer.settings import ASSETS
        from refocus_timer.timer import State

        wav = Path("sounds") / "alarm_03.wav"
        self.app.apply_settings(replace(
            self.app.settings, auto_restart=True, message_enabled=False, audio_file_enabled=True,
            audio_file=str(wav),
        ))
        now = 0
        self.app.timer._clock = lambda: now
        self.app.toggle()
        now = 1
        self.wait_for(lambda: self.app.sound.audio.current == (ASSETS / wav, False))
        self.assertEqual(self.app.timer.state, State.RUNNING)
        self.assertIsNone(self.app.alarm)
        self.app.apply_settings(replace(self.app.settings, ticking=True))
        self.assertEqual(self.app.sound.audio.current, (ASSETS / wav, False))
        self.assertTrue(self.app.sound.ticking_pending)
        self.wait_for(lambda: self.app.sound.audio.current == (TICKING_SOUND, True))
        self.assertFalse(self.app.sound.ticking_pending)

    def test_countdown_music_loops_and_follows_numbered_intervals(self):
        from refocus_timer.music import numbered_tracks
        from refocus_timer.settings import ASSETS
        from refocus_timer.timer import State

        folder = self.store.path.parent / "music"
        folder.mkdir()
        first, second = folder / "2-first.wav", folder / "10-second.wav"
        copyfile(ASSETS / "sounds" / "alarm_03.wav", second)
        copyfile(ASSETS / "sounds" / "siren.wav", first)
        copyfile(first, folder / "unnumbered.wav")
        self.app.sound.tracks = numbered_tracks(folder)
        self.assertEqual(self.app.sound.tracks, (first, second))

        self.app.apply_settings(replace(self.app.settings, auto_restart=True, message_enabled=False))
        self.app.show_options()
        self.app.options._values["music_enabled"].set(True)
        self.app.options._accept()
        self.assertTrue(self.store.load().music_enabled)
        now = 0
        self.app.timer._clock = lambda: now
        with patch.object(self.app.sound.music, "_command", wraps=self.app.sound.music._command) as command:
            self.app.toggle()
            self.assertEqual(self.app.sound.music.path, first)
            self.app.toggle()
            self.assertEqual(self.app.timer.state, State.PAUSED)
            self.assertEqual(self.app.sound.music.mode, "paused")
            self.app.toggle()
            self.assertEqual(self.app.sound.music.mode, "playing")
            self.wait_for(lambda: sum(call.args[0].startswith("play ") for call in command.call_args_list) == 2)
        self.assertEqual(self.app.sound.music.path, first)
        now = 1
        self.wait_for(lambda: self.app.sound.music.path == second)
        now = 2
        self.wait_for(lambda: self.app.sound.music.path == first)
        self.app.reset()
        self.assertIsNone(self.app.sound.music.path)
        self.app.toggle()
        self.assertEqual(self.app.sound.music.path, first)
        self.app.apply_settings(replace(self.app.settings, music_enabled=False))
        self.assertIsNone(self.app.sound.music.path)
        self.assertEqual(self.app.timer.state, State.RUNNING)

    def test_music_pauses_while_another_program_plays_sound(self):
        from refocus_timer.settings import ASSETS
        from refocus_timer.timer import State

        track = self.store.path.parent / "1-track.wav"
        copyfile(ASSETS / "sounds" / "siren.wav", track)
        self.app.sound.tracks = (track,)
        clock = {"mono": 0.0}
        self.app._monotonic = lambda: clock["mono"]

        def step(seconds, other_sound):
            self.other_sound = other_sound
            clock["mono"] += seconds
            self.app._follow_other_audio()

        self.app._entry_text.set("10")
        self.app.apply_settings(replace(self.app.settings, music_enabled=True, seconds_mode=False))
        self.app.toggle()
        self.assertEqual(self.app.sound.music.mode, "playing")
        step(0.5, True)
        self.assertEqual(self.app.sound.music.mode, "playing")  # A short sound changes nothing
        step(0.5, False)
        step(0.5, True)
        step(0.5, True)
        step(0.5, True)
        self.assertTrue(self.app.audio_hold.held)
        self.assertEqual(self.app.sound.music.mode, "paused")
        self.app._sync_music()  # As each tick does while the timer runs
        self.assertEqual(self.app.sound.music.mode, "paused")
        self.assertEqual(self.app.timer.state, State.RUNNING)
        for _ in range(10):
            step(0.5, False)
        self.assertEqual(self.app.sound.music.mode, "paused")  # Not yet quiet for five seconds
        step(0.5, False)
        self.assertEqual(self.app.sound.music.mode, "playing")

        step(0.5, True)
        step(1, True)
        self.assertEqual(self.app.sound.music.mode, "paused")
        self.app.apply_settings(replace(self.app.settings, pause_music_for_other_audio=False))
        self.app._follow_other_audio()
        self.app._sync_music()  # As the next tick does
        self.assertFalse(self.app.audio_hold.held)
        self.assertEqual(self.app.sound.music.mode, "playing")
        self.app.reset()

    def test_music_waits_for_the_full_wav_alarm_before_the_next_interval(self):
        from refocus_timer.settings import ASSETS
        from refocus_timer.timer import State

        first = ASSETS / "sounds" / "siren.wav"
        second = ASSETS / "sounds" / "teapot.wav"
        self.app.sound.tracks = (first, second)
        self.app.apply_settings(replace(
            self.app.settings, auto_restart=True, message_enabled=False, audio_file_enabled=True,
            audio_file=str(Path("sounds") / "alarm_03.wav"), loop_audio=True, music_enabled=True,
        ))
        now = 0
        self.app.timer._clock = lambda: now
        self.app.toggle()
        self.assertEqual(self.app.sound.music.path, first)
        now = 1
        self.wait_for(lambda: self.app.sound.interval_alarm.mode == "playing")
        self.assertIsNone(self.app.sound.music.path)
        self.assertEqual(self.app.timer.state, State.FINISHED)
        self.wait_for(lambda: self.app.sound.music.path == second)
        self.assertEqual(self.app.sound.interval_alarm.mode, "closed")
        self.assertEqual(self.app.timer.state, State.RUNNING)
        self.assertEqual(self.app.timer.seconds, 1)

