from dataclasses import replace
from pathlib import Path
import unittest

from refocus_timer.settings import Settings
from refocus_timer.soundtrack import TICKING_SOUND, SoundError, Soundtrack
from refocus_timer.timer import State


class FakeAudio:
    def __init__(self, busy=False):
        self.current = None
        self.busy = busy

    @property
    def looping(self):
        return self.current is not None and self.current[1]

    def play(self, path, *, loop=False, restart=True, interrupt=True):
        if not interrupt and self.busy:
            return False
        self.current = (path, loop)
        return True

    def stop(self, path=None):
        if path is None or (self.current and self.current[0] == path):
            self.current = None


class FakePlayer:
    def __init__(self, fail=False):
        self.path = None
        self.mode = "closed"
        self.fail = fail
        self.volume = 100

    def set_volume(self, percent):
        self.volume = percent

    def play(self, path):
        if self.fail:
            raise RuntimeError("device busy")
        self.path, self.mode = path, "playing"

    def pause(self):
        if self.mode == "playing":
            self.mode = "paused"

    def close(self):
        self.path, self.mode = None, "closed"


TRACKS = (Path("1-a.mp3"), Path("2-b.mp3"))


def soundtrack(tracks=TRACKS, **players):
    return Soundtrack(
        tracks, audio=players.get("audio", FakeAudio()),
        music=players.get("music", FakePlayer()), interval_alarm=players.get("interval_alarm", FakePlayer()),
    )


class SoundtrackTests(unittest.TestCase):
    def test_tracks_advance_per_interval_and_wrap(self):
        sound = soundtrack()
        played = []
        for _ in range(3):
            sound.sync_music(State.RUNNING, stopwatch=False, enabled=True)
            played.append(sound.music.path)
            sound.next_track()
        self.assertEqual(played, [TRACKS[0], TRACKS[1], TRACKS[0]])
        sound.first_track()
        self.assertEqual(sound.track, TRACKS[0])

    def test_music_pauses_and_closes_when_not_wanted(self):
        sound = soundtrack()
        sound.sync_music(State.RUNNING, stopwatch=False, enabled=True)
        sound.sync_music(State.PAUSED, stopwatch=False, enabled=True)
        self.assertEqual(sound.music.mode, "paused")
        for stopwatch, enabled in ((True, True), (False, False)):
            sound.sync_music(State.RUNNING, stopwatch=False, enabled=True)
            sound.sync_music(State.RUNNING, stopwatch=stopwatch, enabled=enabled)
            self.assertIsNone(sound.music.path)
        empty = soundtrack(tracks=())
        empty.sync_music(State.RUNNING, stopwatch=False, enabled=True)
        self.assertIsNone(empty.music.path)

    def test_held_music_stays_paused_while_the_timer_runs(self):
        sound = soundtrack()
        sound.sync_music(State.RUNNING, stopwatch=False, enabled=True, held=True)
        self.assertEqual(sound.music.mode, "closed")  # Not started while held
        sound.sync_music(State.RUNNING, stopwatch=False, enabled=True)
        sound.sync_music(State.RUNNING, stopwatch=False, enabled=True, held=True)
        self.assertEqual(sound.music.mode, "paused")
        sound.sync_music(State.RUNNING, stopwatch=False, enabled=True)
        self.assertEqual(sound.music.mode, "playing")

    def test_music_failure_names_the_track_and_closes_the_player(self):
        sound = soundtrack(music=FakePlayer(fail=True))
        with self.assertRaisesRegex(SoundError, "1-a.mp3"):
            sound.sync_music(State.RUNNING, stopwatch=False, enabled=True)
        self.assertEqual(sound.music.mode, "closed")

    def test_ticking_waits_for_a_one_shot_alarm(self):
        sound = soundtrack(audio=FakeAudio(busy=True))
        sound.sync_ticking(running=True, enabled=True)
        self.assertTrue(sound.ticking_pending)
        sound.audio.busy = False
        sound.sync_ticking(running=True, enabled=True)
        self.assertFalse(sound.ticking_pending)
        self.assertEqual(sound.audio.current, (TICKING_SOUND, True))
        sound.sync_ticking(running=True, enabled=False)
        self.assertIsNone(sound.audio.current)

    def test_restart_waits_for_the_alarm_only_when_music_moves_to_the_next_track(self):
        sound = soundtrack()
        base = Settings(auto_restart=True, music_enabled=True, message_enabled=False)
        self.assertTrue(sound.alarm_delays_restart(base, countdown=True))
        self.assertFalse(sound.alarm_delays_restart(base, countdown=False))
        for change in ({"auto_restart": False}, {"music_enabled": False}):
            with self.subTest(change=change):
                self.assertFalse(sound.alarm_delays_restart(replace(base, **change), countdown=True))
        self.assertTrue(sound.alarm_delays_restart(replace(base, message_enabled=True), countdown=True))
        self.assertFalse(soundtrack(tracks=()).alarm_delays_restart(base, countdown=True))

    def test_alarm_uses_the_interval_player_and_reports_when_it_ends(self):
        sound = soundtrack()
        alarm = Path("alarm.wav")
        settings = Settings(auto_restart=True, music_enabled=True, message_enabled=False)
        sound.play_alarm(alarm, settings, countdown=True)
        self.assertTrue(sound.waiting_for_alarm)
        self.assertIsNone(sound.audio.current)
        self.assertTrue(sound.interval_alarm_playing())
        sound.interval_alarm.mode = "stopped"
        self.assertFalse(sound.interval_alarm_playing())
        self.assertFalse(sound.waiting_for_alarm)

        # Without the interval player, the alarm still plays once, never in a loop.
        for change in ({"auto_restart": False}, {"music_enabled": False}, {"message_enabled": True}):
            with self.subTest(change=change):
                sound.play_alarm(alarm, replace(settings, **change), countdown=True)
                self.assertEqual(sound.audio.current, (alarm, False))
        sound.preview(alarm)
        self.assertEqual(sound.audio.current, (alarm, False))

    def test_stop_all_silences_every_channel(self):
        sound = soundtrack()
        sound.sync_music(State.RUNNING, stopwatch=False, enabled=True)
        sound.interval_alarm.play(Path("alarm.wav"))
        sound.audio.play(TICKING_SOUND, loop=True)
        sound.stop_all()
        self.assertEqual((sound.audio.current, sound.music.path, sound.interval_alarm.path), (None, None, None))
