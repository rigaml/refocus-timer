"""Sound for a countdown series: ticking, looping music, and the alarm between intervals."""

from collections.abc import Sequence
from pathlib import Path

from .alerts import Audio
from .music import MediaPlayer
from .settings import ASSETS, Settings
from .timer import State

TICKING_SOUND = ASSETS / "sounds" / "ticking" / "ticking.wav"


class SoundError(RuntimeError):
    """A sound failed to play. The message names the file for the user."""


class Soundtrack:
    """Owns the three audio channels and decides what plays at each point of a series.

    The WAV channel is shared by ticking and alarms. Music plays one looping track per
    interval. The interval alarm plays once to its end when an automatic restart has to
    wait for it before moving to the next track.
    """

    def __init__(
        self, tracks: Sequence[Path], *, audio: Audio | None = None,
        music: MediaPlayer | None = None, interval_alarm: MediaPlayer | None = None,
    ):
        self.tracks = tuple(tracks)
        self.audio = audio or Audio()
        self.music = music or MediaPlayer(adjustable=True)
        self.interval_alarm = interval_alarm or MediaPlayer()
        self.ticking_pending = False
        self._track_index = 0

    @property
    def track(self) -> Path | None:
        return self.tracks[self._track_index % len(self.tracks)] if self.tracks else None

    def first_track(self) -> None:
        self._track_index = 0

    def next_track(self) -> None:
        self._track_index += 1

    def stop_sound(self, path: Path | None = None) -> None:
        """Stop the WAV channel, or only the given sound if it is the one playing."""
        self.ticking_pending = False
        try:
            self.audio.stop(path)
        except RuntimeError:
            pass

    def stop_all(self) -> None:
        self.stop_sound()
        self.music.close()
        self.interval_alarm.close()

    def set_music_volume(self, percent: int) -> None:
        self.music.set_volume(percent)

    def sync_ticking(self, running: bool, enabled: bool) -> None:
        """Start or stop ticking. Raise OSError or RuntimeError if it cannot play."""
        self.ticking_pending = False
        if not running:
            return
        if not enabled:
            self.stop_sound(TICKING_SOUND)
        elif not self.audio.looping:
            # Leave a one-shot alarm playing and try again on a later tick.
            self.ticking_pending = not self.audio.play(TICKING_SOUND, loop=True, interrupt=False)

    def sync_music(self, state: State, stopwatch: bool, enabled: bool, *, held: bool = False) -> None:
        """Play, resume, or pause the current track to follow the timer.

        A held track stays paused while the timer runs, as when another program plays sound.
        """
        track = self.track
        if not enabled or track is None or stopwatch:
            self.music.close()
            return
        try:
            if state is State.RUNNING and not held:
                self.music.play(track)  # Also restarts a track that reached its end.
            elif state in (State.RUNNING, State.PAUSED):
                self.music.pause()
        except (OSError, RuntimeError) as error:
            self.music.close()
            raise SoundError(f"{track.name}\n\n{error}") from error

    def alarm_delays_restart(self, settings: Settings, countdown: bool) -> bool:
        """Whether an automatic restart waits for one full play of the alarm WAV.

        The next music track starts only after the alarm ends. A looping alarm with a
        message box is excluded: dismissing the box is what ends that alarm.
        """
        return (
            countdown and settings.auto_restart and settings.music_enabled and bool(self.tracks)
            and not (settings.loop_audio and settings.message_enabled)
        )

    def play_alarm(self, path: Path, settings: Settings, *, countdown: bool) -> None:
        if self.alarm_delays_restart(settings, countdown):
            self.interval_alarm.play(path)
        else:
            self.audio.play(path, loop=settings.loop_audio)

    def preview(self, path: Path) -> None:
        self.audio.play(path)

    @property
    def waiting_for_alarm(self) -> bool:
        return self.interval_alarm.path is not None

    def interval_alarm_playing(self) -> bool:
        """Return true while the interval alarm plays. Close it once it has finished.

        Raise RuntimeError, after closing it, if Windows cannot report its state.
        """
        if self.interval_alarm.path is None:
            return False
        try:
            playing = self.interval_alarm.mode == "playing"
        except RuntimeError:
            self.interval_alarm.close()
            raise
        if not playing:
            self.interval_alarm.close()
        return playing
