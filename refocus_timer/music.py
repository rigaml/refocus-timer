"""Numbered countdown tracks and native Windows audio playback."""

import ctypes as ct
from pathlib import Path
import re
from uuid import uuid4

from .windows import GetMediaError, SendMediaCommand


def numbered_tracks(folder: Path) -> tuple[Path, ...]:
    tracks = []
    for path in folder.glob("*"):
        match = re.match(r"[0-9]+", path.name)
        if match and path.suffix.lower() in (".mp3", ".wav") and path.is_file():
            tracks.append((int(match[0]), path.name.casefold(), path))
    return tuple(path for _, _, path in sorted(tracks))


class MediaPlayer:
    def __init__(self, *, adjustable: bool = False) -> None:
        """Create a player. An adjustable one opens every file with the DirectShow device,
        which is the one that supports volume, and plays at the volume set_volume gives."""
        self.path: Path | None = None
        self.volume = 100
        self._adjustable = adjustable
        self._alias = f"refocustimer{uuid4().hex}"

    @staticmethod
    def _command(command: str) -> str:
        result = ct.create_unicode_buffer(256)
        error = SendMediaCommand(command, result, len(result), None)
        if error:
            if not GetMediaError(error, result, len(result)):
                raise RuntimeError(f"Windows audio error {error}.")
            raise RuntimeError(result.value)
        return result.value

    @property
    def mode(self) -> str:
        return "closed" if self.path is None else self._command(f"status {self._alias} mode")

    def play(self, path: Path) -> None:
        if self.path != path:
            self.close()
            if not path.is_file():
                raise FileNotFoundError(path)
            wave = path.suffix.lower() in (".wav", ".wave")
            device = "waveaudio" if wave and not self._adjustable else "mpegvideo"
            self._command(f'open "{path.resolve()}" type {device} alias {self._alias}')
            self.path = path
            self._apply_volume()
        else:
            mode = self.mode
            if mode == "paused":
                self._command(f"resume {self._alias}")
                return
            if mode != "stopped":
                return
        self._command(f"play {self._alias} from 0")

    def set_volume(self, percent: int) -> None:
        self.volume = min(100, max(0, percent))
        self._apply_volume()

    def _apply_volume(self) -> None:
        if not self._adjustable or self.path is None:
            return
        try:
            self._command(f"setaudio {self._alias} volume to {self.volume * 10}")
        except RuntimeError:
            pass  # Play at the device's volume rather than not at all.

    def pause(self) -> None:
        if self.mode == "playing":
            self._command(f"pause {self._alias}")

    def close(self) -> None:
        if self.path is not None:
            try:
                self._command(f"close {self._alias}")
            except RuntimeError:
                pass
            finally:
                self.path = None
