"""Lazarus-compatible INI settings and paths for installed and portable use."""

import configparser
import locale
import os
from dataclasses import dataclass
from enum import IntEnum
from fractions import Fraction
from functools import cached_property
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile

from .timer import MAX_DURATION

ASSETS = Path(__file__).resolve().parent / "assets"
APP_DIR = (
    Path(sys.executable).resolve().parent if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent.parent
)
INI_NAME = "refocus_timer.ini"
LEGACY_INI_NAME = "snaptimer.ini"  # Used before the app was renamed from SnapTimer
# Each automatic restart lasts this share of the previous run. 1 repeats the full duration.
RESTART_FRACTIONS = ("0.1", "0.2", "0.3", "0.4", "0.5", "0.6", "0.7", "0.8", "0.9", "1")
DIVISOR_FRACTIONS = ("1", "0.5", "0.3", "0.3", "0.2")  # The older RestartDivisor setting, 1 to 5
MAX_RED_AFTER_RESTARTS = 10
NO_COLOR = 0x1FFFFFFF  # Lazarus clNone. Colors outside 0–0xFFFFFF use the display default.


class Position(IntEnum):
    """Startup window position. The values are stored in the INI file."""

    CENTERED = 0
    REMEMBERED = 1
    TOP_LEFT = 2
    TOP_RIGHT = 3
    BOTTOM_LEFT = 4
    BOTTOM_RIGHT = 5


# Labels for the Options dialog, in Position order.
POSITIONS = ("Centered", "Remember position", "Top left", "Top right", "Bottom left", "Bottom right")


@dataclass(frozen=True)
class Settings:
    # Stored under the original "Minutes" key, but counts seconds when seconds_mode is on.
    duration: int = 15
    always_on_top: bool = True
    minimize_to_tray: bool = False
    auto_start: bool = False
    hide_seconds: bool = False
    show_elapsed: bool = True
    red_after_restarts: int = 3  # Automatic restarts before the count and elapsed time turn red
    show_time_bar: bool = True
    global_hotkeys: bool = True  # Ctrl+Alt+P starts or pauses and Ctrl+Alt+N writes a note from any program
    click_time: bool = True
    double_click_time: bool = True
    auto_restart: bool = True
    restart_fraction: str = "0.5"
    loop_audio: bool = True
    ticking: bool = False
    auto_save: bool = True
    seconds_mode: bool = False

    message: str = "Time's up"
    message_enabled: bool = False
    tray_message: str = "Countdown completed"
    tray_message_enabled: bool = False
    audio_file: str = r"sounds\alarm_03.wav"
    audio_file_enabled: bool = True
    music_enabled: bool = True
    music_volume: int = 100  # Percent of full volume. Alarms always play at full volume.
    pause_music_for_other_audio: bool = True
    run_app: str = ""
    run_app_enabled: bool = False

    show_tasks: bool = True
    compact_tasks: bool = True  # Keep the task line in compact mode as a reminder
    last_task: str = ""  # Selected again at startup. Empty is the <empty> task.
    min_record_minutes: int = 1  # Shorter sessions are not added to the log.

    width: int = 0
    height: int = 0
    x: int = 0
    y: int = 0
    position: int = int(Position.REMEMBERED)

    font_name: str = "Arial"
    # Charset and size are kept so INI files stay compatible with the original SnapTimer.
    # This port sizes the clock to fit the window instead.
    font_charset: int = 0
    font_size: int = 38
    font_style: int = 1
    font_color: int = 0x00FF00  # BGR, as in the original INI files
    background_color: int = 0x000000

    @property
    def unit_seconds(self) -> int:
        """Seconds in one unit of duration."""
        return 1 if self.seconds_mode else 60

    @cached_property
    def restart_ratio(self) -> Fraction:
        """The validated restart_fraction as a number. Raise ValueError if it is invalid."""
        return parse_restart_fraction(self.restart_fraction)


INI_KEYS = {
    "Main": {
        "duration": "Minutes", "always_on_top": "AlwaysOnTop",
        "minimize_to_tray": "MinToTray", "auto_start": "AutoStart",
        "hide_seconds": "HideSeconds", "show_elapsed": "ShowElapsed",
        "red_after_restarts": "RedAfterRestarts", "show_time_bar": "ShowTimeBar",
        "global_hotkeys": "GlobalHotkeys", "click_time": "ClickTime",
        "double_click_time": "DoubleClickTime", "auto_restart": "AutoRestart",
        "restart_fraction": "RestartFraction",
        "loop_audio": "LoopAudio", "ticking": "TickingEnabled",
        "auto_save": "AutoSave", "seconds_mode": "SecondsMode",
    },
    "Alarms": {
        "message": "Message", "message_enabled": "MessageEnabled",
        "tray_message": "TrayMessage", "tray_message_enabled": "TrayMessageEnabled",
        "audio_file": "AudioFile", "audio_file_enabled": "AudioFileEnabled",
        "music_enabled": "MusicEnabled", "music_volume": "MusicVolume",
        "pause_music_for_other_audio": "PauseMusicForOtherAudio",
        "run_app": "RunApp", "run_app_enabled": "RunAppEnabled",
    },
    "Tasks": {
        "show_tasks": "ShowTasks", "compact_tasks": "CompactTasks", "last_task": "LastTask", "min_record_minutes": "MinRecordMinutes",
    },
    "Placement": {
        "width": "WinWidth", "height": "WinHeight", "x": "WinLeft",
        "y": "WinTop", "position": "WinPosition",
    },
    "Fonts": {
        "font_name": "Name", "font_charset": "Charset", "font_size": "Size",
        "font_style": "Style", "font_color": "Color", "background_color": "BgColor",
    },
}


def parse_restart_fraction(value: str) -> Fraction:
    text = value.strip()
    if text.casefold() == "none":
        return Fraction(1)
    if re.fullmatch(r"1/[2-5]", text) or re.fullmatch(r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", text):
        fraction = Fraction(text)
        if 0 < fraction <= 1:
            return fraction
    raise ValueError("Choose a decimal greater than 0 and at most 1.")


def nearest_restart_fraction(value: str) -> str:
    """The choice in RESTART_FRACTIONS nearest to a saved value, such as 1/3 or None from older versions.
    Raise ValueError if the value is not a fraction."""
    tenths = min(10, max(1, int(parse_restart_fraction(value) * 10 + Fraction(1, 2))))  # Halves round up
    return RESTART_FRACTIONS[tenths - 1]


def color_hex(value: int, fallback: str) -> str:
    if not 0 <= value <= 0xFFFFFF:
        return fallback
    return f"#{value & 255:02x}{value >> 8 & 255:02x}{value >> 16 & 255:02x}"


def color_value(hex_color: str) -> int:
    return int.from_bytes(bytes.fromhex(hex_color[1:]), "little")


def settings_path(explicit: Path | None, portable: bool) -> Path:
    if explicit is not None:
        return explicit.expanduser().resolve()
    # An existing SnapTimer file stays in use where it is, so alarm paths relative to it keep working.
    sidecar = APP_DIR / INI_NAME
    legacy_sidecar = APP_DIR / LEGACY_INI_NAME
    if sidecar.is_file():
        return sidecar
    if legacy_sidecar.is_file():
        return legacy_sidecar
    if portable:
        return sidecar
    profile = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    current = profile / "RefocusTimer" / INI_NAME
    legacy = profile / "SnapTimer" / LEGACY_INI_NAME
    return legacy if legacy.is_file() and not current.is_file() else current


class SettingsStore:
    def __init__(self, path: Path):
        self.path = path

    def _read(self) -> configparser.ConfigParser:
        ini = configparser.ConfigParser(interpolation=None, strict=False)
        ini.optionxform = str
        try:
            data = self.path.read_bytes()
        except FileNotFoundError:
            return ini
        if data.startswith((b"\xff\xfe", b"\xfe\xff")):
            text = data.decode("utf-16")
        else:
            try:
                text = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = data.decode(locale.getpreferredencoding(False), errors="replace")
        ini.read_string(text, source=str(self.path))
        return ini

    def load(self) -> Settings:
        ini = self._read()
        defaults = Settings()
        sections = {name.casefold(): name for name in ini.sections()}
        values = {}
        for section, keys in INI_KEYS.items():
            source = sections.get(section.casefold())
            if source is None:
                continue
            options = {key.casefold(): value for key, value in ini.items(source)}
            if section == "Main" and "restartfraction" not in options and "restartdivisor" in options:
                try:
                    divisor = int(options.get("restartdivisor", "1"))
                except ValueError:
                    divisor = 1
                if 1 <= divisor <= len(DIVISOR_FRACTIONS):
                    values["restart_fraction"] = DIVISOR_FRACTIONS[divisor - 1]
            for field, key in keys.items():
                raw = options.get(key.casefold())
                if raw is None:
                    continue
                default = getattr(defaults, field)
                try:
                    if isinstance(default, bool):
                        values[field] = ini.BOOLEAN_STATES[raw.casefold()]
                    elif isinstance(default, int):
                        values[field] = int(raw)
                    else:
                        values[field] = raw.strip("\0")
                except (KeyError, ValueError):
                    continue

        limits = {
            "duration": (0, MAX_DURATION), "red_after_restarts": (1, MAX_RED_AFTER_RESTARTS), "position": (int(min(Position)), int(max(Position))),
            "width": (0, 32767), "height": (0, 32767), "font_size": (8, 96),
            "font_style": (0, 15), "x": (-32768, 32767), "y": (-32768, 32767),
            "music_volume": (0, 100), "min_record_minutes": (0, MAX_DURATION),
        }
        for field, (low, high) in limits.items():
            value = values.get(field, getattr(defaults, field))
            values[field] = min(high, max(low, value))
        if "restart_fraction" in values:
            try:
                values["restart_fraction"] = nearest_restart_fraction(values["restart_fraction"])
            except ValueError:
                values["restart_fraction"] = defaults.restart_fraction
        return Settings(**values)

    def save(self, settings: Settings) -> None:
        try:
            ini = self._read()
        except (configparser.Error, UnicodeError):
            ini = configparser.ConfigParser(interpolation=None)
            ini.optionxform = str
        sections = {name.casefold(): name for name in ini.sections()}
        for section, keys in INI_KEYS.items():
            target = sections.get(section.casefold(), section)
            if target not in ini:
                ini.add_section(target)
            existing_keys = {key.casefold(): key for key in ini[target]}
            for field, key in keys.items():
                old_key = existing_keys.get(key.casefold(), key)
                value = getattr(settings, field)
                ini[target][old_key] = str(int(value) if isinstance(value, bool) else value)

        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with NamedTemporaryFile(
                mode="w", encoding="utf-8", newline="\n", suffix=".tmp",
                dir=self.path.parent, delete=False,
            ) as handle:
                temporary = Path(handle.name)
                ini.write(handle, space_around_delimiters=False)
                handle.flush()
                os.fsync(handle.fileno())
            temporary.replace(self.path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def resolve_file(self, value: str) -> Path:
        path = Path(os.path.expandvars(value.strip().strip('"'))).expanduser()
        if path.is_absolute():
            return path
        locations = (self.path.parent, APP_DIR, ASSETS)
        return next(
            (base / path for base in locations if (base / path).is_file()),
            self.path.parent / path,
        )

    def store_file(self, path: Path) -> str:
        for base in (self.path.parent, ASSETS):
            if path.is_relative_to(base):
                return str(path.relative_to(base))
        return str(path)

