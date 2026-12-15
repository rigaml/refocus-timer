from datetime import datetime, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from refocus_timer.tasks import (
    ACTIVE_FILE, DEFAULT_TASKS, NOTES_FILE, Record, Session, SessionLog, TaskList, add_note, estimate_minutes,
    format_duration, parse_duration, worth_keeping,
)

START = datetime(2026, 12, 13, 9, 0, 0)


class TaskListTests(unittest.TestCase):
    def test_default_file_is_created_and_edits_are_read_again(self):
        with TemporaryDirectory() as folder:
            tasks = TaskList(Path(folder) / "tasks.csv")
            self.assertEqual(tasks.load(), DEFAULT_TASKS)
            self.assertTrue(tasks.path.read_bytes().startswith(b"\xef\xbb\xbfTask\r\nJOBS"))
            tasks.path.write_text(
                "Task\n Reading \n\n<empty>\nBREAK\nreading\n\"Call, Mum\"\nÉcole\n", encoding="utf-8-sig",
            )
            self.assertEqual(tasks.load(), ("Reading", "Call, Mum", "École"))

    def test_unreadable_file_keeps_the_previous_tasks(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "tasks.csv"
            path.mkdir()
            self.assertEqual(TaskList(path).load(), DEFAULT_TASKS)


class SessionTests(unittest.TestCase):
    def test_active_time_excludes_pauses_and_counts_them(self):
        session = Session(START, 100.0)
        session.stop(START + timedelta(seconds=60), 160.0, pause=True)
        self.assertFalse(session.running)
        session.resume(400.0)
        session.stop(START + timedelta(seconds=400), 430.0, pause=True)
        session.resume(500.0)
        record = session.record(START + timedelta(seconds=520), 520.0, " WORK ", " draft intro ")
        self.assertEqual(record, Record(START, START + timedelta(seconds=520), 110, "WORK", "draft intro", 2))
        self.assertEqual(record.total, 520)
        self.assertEqual(record.row(), [
            "2026-12-13 09:00:00", "2026-12-13 09:08:40", "0:08:40", "0:01:50", "WORK", "draft intro", "2", "",
        ])

    def test_a_finished_countdown_ends_when_it_finished(self):
        session = Session(START, 0.0)
        finished = START + timedelta(minutes=25)
        session.stop(finished, 1500.0, pause=False)
        record = session.record(finished + timedelta(hours=2), 9000.0, "STUDY", "")
        self.assertEqual((record.end, record.active, record.pauses), (finished, 1500, 0))

    def test_only_sessions_with_a_task_and_enough_running_time_are_kept(self):
        record = Record(START, START + timedelta(minutes=5), 59, "WORK")
        self.assertFalse(worth_keeping(record, 1))
        self.assertTrue(worth_keeping(record, 0))
        self.assertTrue(worth_keeping(Record(START, START, 60, "WORK"), 1))
        for task in ("", "<empty>"):
            self.assertFalse(worth_keeping(Record(START, START, 600, task), 0))

    def test_estimates_are_kept_in_minutes(self):
        session = Session(START, 0.0)
        record = session.record(START + timedelta(minutes=40), 2400.0, "WORK", "outline", " 25 ")
        self.assertEqual(record.row()[-1], "25")
        self.assertEqual(estimate_minutes(record), 25)
        for text in ("", "0", "abc", "-5"):
            self.assertIsNone(estimate_minutes(Record(START, START, 60, "WORK", estimate=text)))
        with TemporaryDirectory() as folder:
            log = SessionLog(Path(folder))
            log.save_active(session.snapshot(START + timedelta(minutes=5), 300.0, "WORK", "", "15"))
            self.assertEqual(log.recover(1).estimate, "15")

    def test_notes_are_appended_to_the_inbox(self):
        with TemporaryDirectory() as folder:
            path = add_note(Path(folder), START, "  email Ana, about Friday ", "WORK")
            add_note(Path(folder), START + timedelta(minutes=3), "buy milk", "")
            self.assertEqual(path.name, NOTES_FILE)
            self.assertEqual(path.read_text(encoding="utf-8-sig").splitlines(), [
                "Time,Note,Task", '2026-12-13 09:00:00,"email Ana, about Friday",WORK', "2026-12-13 09:03:00,buy milk,",
            ])

    def test_durations_round_trip(self):
        for seconds in (0, 59, 3600, 3661, 100 * 3600):
            self.assertEqual(parse_duration(format_duration(seconds)), seconds)
        self.assertEqual(format_duration(3661), "1:01:01")


class SessionLogTests(unittest.TestCase):
    def test_records_and_newest_comments_first(self):
        with TemporaryDirectory() as folder:
            log = SessionLog(Path(folder))
            self.assertEqual(log.comments(), [])
            for minute, comment in enumerate(("outline", "", "email, Ana", "outline", "tests")):
                start = START + timedelta(minutes=minute)
                log.append(Record(start, start + timedelta(seconds=90), 90, "WORK", comment))
            self.assertTrue(log.path.read_bytes().startswith(b"\xef\xbb\xbfStart,End,Total,Active,Task,Comment"))
            self.assertEqual(log.comments(), ["tests", "outline", "email, Ana"])
            self.assertEqual(log.comments(limit=2), ["tests", "outline"])
            self.assertEqual(len(log.records()), 5)
            self.assertEqual(log.records()[2].comment, "email, Ana")

    def test_a_locked_log_keeps_records_until_the_next_write(self):
        with TemporaryDirectory() as folder:
            log = SessionLog(Path(folder))
            log.path.mkdir()  # Opening it for writing fails, as with a file open in Excel.
            first = Record(START, START + timedelta(minutes=2), 120, "WORK", "first")
            with self.assertRaises(OSError):
                log.append(first)
            self.assertTrue(log.unsaved_path.is_file())
            log.path.rmdir()
            self.assertEqual(log.comments(), ["first"])
            second = Record(START + timedelta(hours=1), START + timedelta(hours=1, minutes=2), 120, "SELF")
            log.append(second)
            self.assertFalse(log.unsaved_path.exists())
            self.assertEqual(log.records(), [first, second])

    def test_recovery_records_a_session_left_running(self):
        with TemporaryDirectory() as folder:
            log = SessionLog(Path(folder))
            self.assertIsNone(log.recover(1))
            session = Session(START, 0.0)
            log.save_active(session.snapshot(START + timedelta(minutes=10), 600.0, "WORK", "draft"))
            self.assertTrue((Path(folder) / ACTIVE_FILE).is_file())
            record = log.recover(1)
            self.assertEqual(record, Record(START, START + timedelta(minutes=10), 600, "WORK", "draft"))
            self.assertEqual(log.records(), [record])
            self.assertFalse(log.active_path.exists())

            log.save_active(session.snapshot(START, 30.0, "WORK", ""))
            self.assertIsNone(log.recover(1))  # Too short to keep
            log.active_path.write_text(json.dumps({"start": "garbage"}), encoding="utf-8")
            self.assertIsNone(log.recover(1))
            self.assertFalse(log.active_path.exists())
            self.assertEqual(len(log.records()), 1)


if __name__ == "__main__":
    unittest.main()
