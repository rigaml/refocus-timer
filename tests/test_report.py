from datetime import date, datetime, timedelta
import unittest

from refocus_timer.report import (
    day_range, day_span, estimate_accuracy, estimate_summary, estimates, hours_minutes, seconds_within,
    signed_hours_minutes, task_pauses, task_totals,
)
from refocus_timer.tasks import BREAK_TASK, Record

DAY = date(2026, 12, 13)


def record(start: str, minutes: int, task: str, active: int | None = None, day: date = DAY) -> Record:
    begin = datetime.combine(day, datetime.strptime(start, "%H:%M").time())
    return Record(begin, begin + timedelta(minutes=minutes), (minutes if active is None else active) * 60, task)


class ReportTests(unittest.TestCase):
    def test_day_and_week_ranges(self):
        self.assertEqual(day_range(DAY), (datetime(2026, 12, 13), datetime(2026, 12, 14)))
        self.assertEqual(day_range(DAY, 7), (datetime(2026, 12, 7), datetime(2026, 12, 14)))

    def test_totals_use_running_time_and_put_breaks_last(self):
        records = [
            record("09:00", 60, "WORK", active=50),
            record("10:00", 15, BREAK_TASK),
            record("10:15", 30, "STUDY"),
            record("11:00", 30, "WORK"),
            record("09:00", 600, "WORK", day=DAY - timedelta(days=1)),
        ]
        self.assertEqual(
            task_totals(records, *day_range(DAY)),
            [("WORK", 80 * 60), ("STUDY", 30 * 60), (BREAK_TASK, 15 * 60)],
        )
        self.assertEqual(task_totals(records, *day_range(DAY, 7))[0], ("WORK", 680 * 60))
        self.assertEqual(task_totals(records, *day_range(DAY + timedelta(days=1))), [])

    def test_a_session_across_midnight_is_split_between_the_days(self):
        late = record("23:00", 120, "PROJECT", active=60)  # Ends at 01:00 the next day
        self.assertEqual(seconds_within(late, *day_range(DAY)), 30 * 60)
        self.assertEqual(seconds_within(late, *day_range(DAY + timedelta(days=1))), 30 * 60)
        self.assertEqual(day_span([late], DAY), (datetime(2026, 12, 13, 23), datetime(2026, 12, 14)))
        self.assertEqual(
            day_span([late], DAY + timedelta(days=1)), (datetime(2026, 12, 14), datetime(2026, 12, 14, 1)),
        )
        instant = Record(datetime(2026, 12, 13, 8), datetime(2026, 12, 13, 8), 0, "WORK")
        self.assertEqual(seconds_within(instant, *day_range(DAY)), 0)

    def test_day_span_covers_first_start_to_last_end(self):
        records = [record("13:00", 30, "WORK"), record("08:45", 20, BREAK_TASK), record("16:10", 50, "SELF")]
        self.assertEqual(day_span(records, DAY), (datetime(2026, 12, 13, 8, 45), datetime(2026, 12, 13, 17)))
        self.assertIsNone(day_span(records, DAY - timedelta(days=1)))

    def test_pauses_and_estimates_for_sessions_started_in_the_range(self):
        base = record("09:00", 60, "WORK", active=50)
        records = [
            Record(base.start, base.end, base.active, "WORK", "outline", 2, "45"),
            Record(base.start + timedelta(hours=2), base.end + timedelta(hours=2), 1200, "WORK", "", 1, ""),
            Record(base.start - timedelta(days=1), base.end - timedelta(days=1), 600, "STUDY", "", 4, "10"),
        ]
        self.assertEqual(task_pauses(records, *day_range(DAY)), {"WORK": 3})
        self.assertEqual(task_pauses(records, *day_range(DAY, 7)), {"WORK": 3, "STUDY": 4})
        self.assertEqual(estimates(records, DAY), [(records[0], 45 * 60)])
        self.assertEqual(signed_hours_minutes(300), "+0:05")
        self.assertEqual(signed_hours_minutes(-3900), "−1:05")

    def test_estimate_accuracy_averages_each_sessions_error_against_its_estimate(self):
        def estimated(start: str, minutes: int, estimate: str, day: date = DAY) -> Record:
            base = record(start, minutes, "WORK", day=day)
            return Record(base.start, base.end, base.active, "WORK", "", 0, estimate)

        records = [
            estimated("09:00", 20, "10"),  # Took twice as long: 100% off
            estimated("10:00", 45, "60"),  # 25% off
            estimated("12:00", 30, ""),  # No estimate
            record("13:00", 15, BREAK_TASK),
            estimated("09:00", 30, "30", day=DAY - timedelta(days=2)),  # Exactly right, earlier in the week
        ]
        today = estimate_accuracy(records, *day_range(DAY))
        self.assertEqual((today.sessions, today.expected, today.actual), (2, 70 * 60, 65 * 60))
        self.assertAlmostEqual(today.accuracy, 0.375)
        self.assertAlmostEqual(today.ratio, 65 / 70)
        week = estimate_accuracy(records, *day_range(DAY, 7))
        self.assertEqual(week.sessions, 3)
        self.assertAlmostEqual(week.accuracy, 1 - (1 + 0.25 + 0) / 3)
        self.assertIsNone(estimate_accuracy(records, *day_range(DAY + timedelta(days=1))))
        # Accuracy does not go below zero, however far off an estimate was.
        self.assertEqual(estimate_accuracy([estimated("09:00", 50, "10")], *day_range(DAY)).accuracy, 0)
        self.assertEqual(
            estimate_summary(today), "Estimates: 38% accurate over 2 sessions, took 93% of the time expected",
        )

    def test_hours_and_minutes(self):
        self.assertEqual(hours_minutes(0), "0:00")
        self.assertEqual(hours_minutes(89), "0:01")
        self.assertEqual(hours_minutes(3600 * 25 + 60 * 7), "25:07")


if __name__ == "__main__":
    unittest.main()
