import sys
import unittest

from refocus_timer.audio_sessions import AudioHold


class AudioHoldTests(unittest.TestCase):
    def test_holds_after_lasting_sound_and_releases_after_quiet(self):
        hold = AudioHold(hold_after=1.0, release_after=5.0)
        self.assertFalse(hold.update(True, 0.0))
        self.assertFalse(hold.update(False, 0.5))  # A notification sound is ignored
        self.assertFalse(hold.update(True, 1.0))
        self.assertTrue(hold.update(True, 2.0))
        self.assertTrue(hold.update(False, 3.0))
        self.assertTrue(hold.update(True, 6.0))  # A gap in a video does not restart the music
        self.assertTrue(hold.update(False, 7.0))
        self.assertTrue(hold.update(False, 11.9))
        self.assertFalse(hold.update(False, 12.0))
        hold.update(True, 20.0)
        hold.update(True, 21.0)
        self.assertTrue(hold.held)
        hold.reset()
        self.assertFalse(hold.held)
        self.assertFalse(hold.update(True, 30.0))


@unittest.skipUnless(sys.platform == "win32", "Windows audio sessions")
class OtherAudioTests(unittest.TestCase):
    def test_reports_a_boolean_or_an_os_error(self):
        from refocus_timer.audio_sessions import OtherAudio

        try:
            result = OtherAudio().playing()
        except OSError:
            self.skipTest("No playback device")
        self.assertIsInstance(result, bool)


if __name__ == "__main__":
    unittest.main()
