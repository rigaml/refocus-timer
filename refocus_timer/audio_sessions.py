"""Whether another program is playing sound, from the Windows per-app audio meters.

Windows keeps an audio session for each program that plays sound on a device, with a
peak meter for it. The music pauses while another program's meter shows sound. This
process's own sessions, which carry the music and alarms, and the Windows system sounds
session are ignored. The COM interfaces are called through ctypes, so the app needs no
extra packages.
"""

import ctypes as ct
from ctypes import wintypes as wt
import os
from uuid import UUID

# A peak below this, about -46 dB, counts as silence, which ignores the near-silent output
# some programs keep up while paused.
PEAK_THRESHOLD = 0.005

CLSCTX_ALL = 0x17
COINIT_APARTMENTTHREADED = 0x2
RPC_E_CHANGED_MODE = -2147417850  # COM is already set up on this thread in the other mode
E_RENDER, E_MULTIMEDIA = 0, 1
S_OK = 0
AUDIO_SESSION_ACTIVE = 1

# Indices into each interface's table of methods, counting the IUnknown methods.
QUERY_INTERFACE, RELEASE = 0, 2
GET_DEFAULT_AUDIO_ENDPOINT = 4  # IMMDeviceEnumerator
ACTIVATE = 3  # IMMDevice
GET_SESSION_ENUMERATOR = 5  # IAudioSessionManager2
GET_COUNT, GET_SESSION = 3, 4  # IAudioSessionEnumerator
GET_STATE, GET_PROCESS_ID, IS_SYSTEM_SOUNDS_SESSION = 3, 14, 15  # IAudioSessionControl2
GET_PEAK_VALUE = 3  # IAudioMeterInformation


class GUID(ct.Structure):
    _fields_ = [("data", ct.c_ubyte * 16)]

    @classmethod
    def parse(cls, text: str) -> "GUID":
        guid = cls()
        ct.memmove(guid.data, UUID(text).bytes_le, 16)
        return guid


CLSID_MM_DEVICE_ENUMERATOR = GUID.parse("BCDE0395-E52F-467C-8E3D-C4579291692E")
IID_MM_DEVICE_ENUMERATOR = GUID.parse("A95664D2-9614-4F35-A746-DE8DB63617E6")
IID_AUDIO_SESSION_MANAGER2 = GUID.parse("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F")
IID_AUDIO_SESSION_CONTROL2 = GUID.parse("BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D")
IID_AUDIO_METER_INFORMATION = GUID.parse("C02216F6-8C67-4B5B-9D00-D008E73E0064")

ole32 = ct.WinDLL("ole32")
ole32.CoInitializeEx.restype = ct.HRESULT
ole32.CoInitializeEx.argtypes = (ct.c_void_p, wt.DWORD)
ole32.CoCreateInstance.restype = ct.HRESULT
ole32.CoCreateInstance.argtypes = (
    ct.POINTER(GUID), ct.c_void_p, wt.DWORD, ct.POINTER(GUID), ct.POINTER(ct.c_void_p),
)


def _call(pointer: ct.c_void_p, index: int, *arguments, argtypes=(), restype=ct.HRESULT):
    """Call a COM method by its index. An HRESULT failure raises OSError."""
    table = ct.cast(pointer, ct.POINTER(ct.POINTER(ct.c_void_p))).contents
    method = ct.WINFUNCTYPE(restype, ct.c_void_p, *argtypes)(table[index])
    return method(pointer, *arguments)


class _Interface:
    """A COM interface pointer released when the block ends."""

    def __init__(self) -> None:
        self.pointer = ct.c_void_p()

    def __enter__(self) -> ct.c_void_p:
        return self.pointer

    def __exit__(self, *_) -> None:
        if self.pointer:
            _call(self.pointer, RELEASE, restype=wt.ULONG)
            self.pointer = ct.c_void_p()


class OtherAudio:
    """Checks the default playback device for sound from other programs."""

    def __init__(self) -> None:
        self._pid = os.getpid()
        self._com_ready = False

    def _start_com(self) -> None:
        if not self._com_ready:
            try:
                ole32.CoInitializeEx(None, COINIT_APARTMENTTHREADED)
            except OSError as error:
                if error.winerror != RPC_E_CHANGED_MODE:
                    raise
            self._com_ready = True

    def playing(self) -> bool:
        """Return true if another program's audio meter shows sound. Raise OSError if
        Windows cannot report it, for example with no playback device."""
        self._start_com()
        with _Interface() as enumerator, _Interface() as device, _Interface() as manager, \
                _Interface() as sessions:
            ole32.CoCreateInstance(
                ct.byref(CLSID_MM_DEVICE_ENUMERATOR), None, CLSCTX_ALL,
                ct.byref(IID_MM_DEVICE_ENUMERATOR), ct.byref(enumerator),
            )
            _call(
                enumerator, GET_DEFAULT_AUDIO_ENDPOINT, E_RENDER, E_MULTIMEDIA, ct.byref(device),
                argtypes=(ct.c_int, ct.c_int, ct.POINTER(ct.c_void_p)),
            )
            _call(
                device, ACTIVATE, ct.byref(IID_AUDIO_SESSION_MANAGER2), CLSCTX_ALL, None, ct.byref(manager),
                argtypes=(ct.POINTER(GUID), wt.DWORD, ct.c_void_p, ct.POINTER(ct.c_void_p)),
            )
            _call(manager, GET_SESSION_ENUMERATOR, ct.byref(sessions), argtypes=(ct.POINTER(ct.c_void_p),))
            count = ct.c_int()
            _call(sessions, GET_COUNT, ct.byref(count), argtypes=(ct.POINTER(ct.c_int),))
            return any(self._session_playing(sessions, index) for index in range(count.value))

    def _session_playing(self, sessions: ct.c_void_p, index: int) -> bool:
        with _Interface() as control, _Interface() as session, _Interface() as meter:
            _call(sessions, GET_SESSION, index, ct.byref(control), argtypes=(ct.c_int, ct.POINTER(ct.c_void_p)))
            query = (ct.POINTER(GUID), ct.POINTER(ct.c_void_p))
            _call(control, QUERY_INTERFACE, ct.byref(IID_AUDIO_SESSION_CONTROL2), ct.byref(session), argtypes=query)
            state = ct.c_int()
            _call(session, GET_STATE, ct.byref(state), argtypes=(ct.POINTER(ct.c_int),))
            if state.value != AUDIO_SESSION_ACTIVE:
                return False
            # Returns S_OK for the system sounds session and S_FALSE for the others.
            if _call(session, IS_SYSTEM_SOUNDS_SESSION) == S_OK:
                return False
            pid = wt.DWORD()
            try:
                _call(session, GET_PROCESS_ID, ct.byref(pid), argtypes=(ct.POINTER(wt.DWORD),))
            except OSError:
                return False  # A session shared by several processes.
            if pid.value == self._pid:
                return False
            _call(control, QUERY_INTERFACE, ct.byref(IID_AUDIO_METER_INFORMATION), ct.byref(meter), argtypes=query)
            peak = ct.c_float()
            _call(meter, GET_PEAK_VALUE, ct.byref(peak), argtypes=(ct.POINTER(ct.c_float),))
            return peak.value > PEAK_THRESHOLD


class AudioHold:
    """Decides when to hold the music, so a short sound or a short gap changes nothing.

    The music is held once other sound has lasted `hold_after` seconds, and let go once
    it has been quiet for `release_after` seconds.
    """

    def __init__(self, hold_after: float = 1.0, release_after: float = 5.0):
        self.hold_after = hold_after
        self.release_after = release_after
        self.held = False
        self._changing_since: float | None = None

    def update(self, other_sound: bool, now: float) -> bool:
        if other_sound == self.held:
            self._changing_since = None
        elif self._changing_since is None:
            self._changing_since = now
        if self._changing_since is not None and (
            now - self._changing_since >= (self.hold_after if other_sound else self.release_after)
        ):
            self.held = other_sound
            self._changing_since = None
        return self.held

    def reset(self) -> None:
        self.held = False
        self._changing_since = None
