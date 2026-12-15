"""Windows shell integration. Tk owns the message loop for both windows."""

import ctypes as ct
from ctypes import wintypes as wt
from collections import deque
from collections.abc import Callable, Hashable, Mapping, Sequence
from pathlib import Path
from time import monotonic
from uuid import uuid4

user32 = ct.WinDLL("user32", use_last_error=True)
shell32 = ct.WinDLL("shell32", use_last_error=True)
kernel32 = ct.WinDLL("kernel32", use_last_error=True)
winmm = ct.WinDLL("winmm")
shcore = ct.WinDLL("shcore")
LRESULT = ct.c_ssize_t
WNDPROC = ct.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)


class WindowClass(ct.Structure):
    _fields_ = [
        ("style", wt.UINT), ("procedure", WNDPROC),
        ("class_extra", ct.c_int), ("window_extra", ct.c_int),
        ("instance", wt.HINSTANCE), ("icon", wt.HICON), ("cursor", wt.HANDLE),
        ("background", wt.HBRUSH), ("menu_name", wt.LPCWSTR), ("name", wt.LPCWSTR),
    ]


class NotifyIconData(ct.Structure):
    _fields_ = [
        ("size", wt.DWORD), ("window", wt.HWND), ("icon_id", wt.UINT),
        ("flags", wt.UINT), ("callback_message", wt.UINT), ("icon", wt.HICON),
        ("tip", wt.WCHAR * 128), ("state", wt.DWORD), ("state_mask", wt.DWORD),
        ("info", wt.WCHAR * 256), ("version_or_timeout", wt.UINT),
        ("info_title", wt.WCHAR * 64), ("info_flags", wt.DWORD),
        ("guid", ct.c_ubyte * 16), ("balloon_icon", wt.HICON),
    ]


class MonitorInfo(ct.Structure):
    _fields_ = [
        ("size", wt.DWORD), ("monitor", wt.RECT), ("work", wt.RECT),
        ("flags", wt.DWORD),
    ]


class TitleBarInfo(ct.Structure):
    _fields_ = [
        ("size", wt.DWORD), ("bounds", wt.RECT),
        ("states", wt.DWORD * 6), ("buttons", wt.RECT * 6),
    ]


def _api(dll, name, result, *arguments):
    function = getattr(dll, name)
    function.restype = result
    function.argtypes = arguments
    return function


SetDllDirectory = _api(kernel32, "SetDllDirectoryW", wt.BOOL, wt.LPCWSTR)
SendMediaCommand = _api(winmm, "mciSendStringW", wt.DWORD, wt.LPCWSTR, wt.LPWSTR, wt.UINT, wt.HWND)
GetMediaError = _api(winmm, "mciGetErrorStringW", wt.BOOL, wt.DWORD, wt.LPWSTR, wt.UINT)
GetModuleHandle = _api(kernel32, "GetModuleHandleW", wt.HMODULE, wt.LPCWSTR)
RegisterClass = _api(user32, "RegisterClassW", wt.ATOM, ct.POINTER(WindowClass))
UnregisterClass = _api(user32, "UnregisterClassW", wt.BOOL, wt.LPCWSTR, wt.HINSTANCE)
CreateWindow = _api(
    user32, "CreateWindowExW", wt.HWND,
    wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
    ct.c_int, ct.c_int, ct.c_int, ct.c_int,
    wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID,
)
DefWindowProc = _api(user32, "DefWindowProcW", LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
DestroyWindow = _api(user32, "DestroyWindow", wt.BOOL, wt.HWND)
RegisterMessage = _api(user32, "RegisterWindowMessageW", wt.UINT, wt.LPCWSTR)
LoadImage = _api(user32, "LoadImageW", wt.HANDLE, wt.HINSTANCE, wt.LPCWSTR, wt.UINT, ct.c_int, ct.c_int, wt.UINT)
DestroyIcon = _api(user32, "DestroyIcon", wt.BOOL, wt.HICON)
NotifyIcon = _api(shell32, "Shell_NotifyIconW", wt.BOOL, wt.DWORD, ct.POINTER(NotifyIconData))
GetCursorPos = _api(user32, "GetCursorPos", wt.BOOL, ct.POINTER(wt.POINT))
CreatePopupMenu = _api(user32, "CreatePopupMenu", wt.HMENU)
AppendMenu = _api(user32, "AppendMenuW", wt.BOOL, wt.HMENU, wt.UINT, wt.WPARAM, wt.LPCWSTR)
TrackPopupMenu = _api(
    user32, "TrackPopupMenu", wt.UINT, wt.HMENU, wt.UINT, ct.c_int,
    ct.c_int, ct.c_int, wt.HWND, ct.POINTER(wt.RECT),
)
DestroyMenu = _api(user32, "DestroyMenu", wt.BOOL, wt.HMENU)
SetForegroundWindow = _api(user32, "SetForegroundWindow", wt.BOOL, wt.HWND)
PostMessage = _api(user32, "PostMessageW", wt.BOOL, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
SendMessage = _api(user32, "SendMessageW", LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)

GetAncestor = _api(user32, "GetAncestor", wt.HWND, wt.HWND, wt.UINT)
GetCapture = _api(user32, "GetCapture", wt.HWND)
GetClientRect = _api(user32, "GetClientRect", wt.BOOL, wt.HWND, ct.POINTER(wt.RECT))
GetSystemMetrics = _api(user32, "GetSystemMetrics", ct.c_int, ct.c_int)
GetWindowRect = _api(user32, "GetWindowRect", wt.BOOL, wt.HWND, ct.POINTER(wt.RECT))
IsWindowEnabled = _api(user32, "IsWindowEnabled", wt.BOOL, wt.HWND)
ScreenToClient = _api(user32, "ScreenToClient", wt.BOOL, wt.HWND, ct.POINTER(wt.POINT))
WindowFromPoint = _api(user32, "WindowFromPoint", wt.HWND, wt.POINT)
MonitorFromPoint = _api(user32, "MonitorFromPoint", wt.HMONITOR, wt.POINT, wt.DWORD)
MonitorFromWindow = _api(user32, "MonitorFromWindow", wt.HMONITOR, wt.HWND, wt.DWORD)
GetMonitorInfo = _api(user32, "GetMonitorInfoW", wt.BOOL, wt.HMONITOR, ct.POINTER(MonitorInfo))
SetWindowPos = _api(
    user32, "SetWindowPos", wt.BOOL, wt.HWND, wt.HWND,
    ct.c_int, ct.c_int, ct.c_int, ct.c_int, wt.UINT,
)
SetProcessDPIAware = _api(user32, "SetProcessDPIAware", wt.BOOL)
SetProcessDpiAwareness = _api(shcore, "SetProcessDpiAwareness", ct.c_long, ct.c_int)
PROCESS_PER_MONITOR_DPI_AWARE = 2
DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
GetWindowLong = _api(user32, "GetWindowLongW", ct.c_long, wt.HWND, ct.c_int)
SetWindowLong = _api(user32, "SetWindowLongW", ct.c_long, wt.HWND, ct.c_int, ct.c_long)


def _optional_api(dll, name, result, *arguments):
    """An API that older Windows 10 versions lack, or None."""
    try:
        return _api(dll, name, result, *arguments)
    except AttributeError:
        return None


SetProcessDpiAwarenessContext = _optional_api(user32, "SetProcessDpiAwarenessContext", wt.BOOL, wt.HANDLE)
GetDpiForWindow = _optional_api(user32, "GetDpiForWindow", wt.UINT, wt.HWND)

GetDoubleClickTime = _api(user32, 'GetDoubleClickTime', wt.UINT)
RegisterHotKey = _api(user32, "RegisterHotKey", wt.BOOL, wt.HWND, ct.c_int, wt.UINT, wt.UINT)
UnregisterHotKey = _api(user32, "UnregisterHotKey", wt.BOOL, wt.HWND, ct.c_int)

NIM_ADD, NIM_MODIFY, NIM_DELETE, NIM_SETFOCUS, NIM_SETVERSION = range(5)
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO, NIF_SHOWTIP = 1, 2, 4, 0x10, 0x80
NIIF_INFO = 1
NOTIFYICON_VERSION_4 = 4
WM_NULL = 0
WM_HOTKEY = 0x0312
MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x0001, 0x0002, 0x4000
HWND_MESSAGE = wt.HWND(-3)  # Parent of a window that only receives messages
WM_TRAY = 0x8001
WM_CONTEXTMENU = 0x007B
WM_GETTITLEBARINFOEX = 0x033F
SM_CXSIZE, SM_CXMINTRACK = 30, 34
WM_LBUTTONUP, WM_RBUTTONUP = 0x0202, 0x0205
NIN_SELECT, NIN_KEYSELECT = 0x0400, 0x0401
IMAGE_ICON = 1
LR_LOADFROMFILE, LR_DEFAULTSIZE = 0x10, 0x40
MF_STRING, MF_GRAYED, MF_DISABLED, MF_SEPARATOR = 0, 1, 2, 0x0800
TPM_RIGHTBUTTON, TPM_RETURNCMD = 0x0002, 0x0100
GA_ROOT = 2
MONITOR_DEFAULTTONEAREST = 2
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE, SWP_FRAMECHANGED = 0x0001, 0x0002, 0x0004, 0x0010, 0x0020
GWL_STYLE = -16
WS_MAXIMIZEBOX = 0x00010000
STATE_SYSTEM_INVISIBLE = 0x8000


class Tray:
    """A notification area icon with one icon per state, such as a timer state."""

    def __init__(
        self, activate: Callable, menu: Callable, icons: Mapping[Hashable, Path], tip: str,
    ):
        self._pending: deque[Callable] = deque()
        self._activate = activate
        self._menu = menu
        self._state = next(iter(icons))
        self._tip = tip
        self._icons = {}
        self._version4 = False
        self._next_registration = 0.0
        self.available = False
        self._instance = GetModuleHandle(None)
        self._name = f"RefocusTimer.Tray.{uuid4().hex}"
        self._taskbar_created = RegisterMessage("TaskbarCreated")
        self._procedure = WNDPROC(self._window_proc)
        window_class = WindowClass(
            instance=self._instance, name=self._name, procedure=self._procedure,
        )
        if not RegisterClass(ct.byref(window_class)):
            raise ct.WinError(ct.get_last_error())

        # A hidden top-level window receives the broadcast when Explorer restarts.
        self._window = CreateWindow(
            0, self._name, "", 0, 0, 0, 0, 0, None, None, self._instance, None,
        )
        if not self._window:
            error = ct.WinError(ct.get_last_error())
            UnregisterClass(self._name, self._instance)
            raise error

        try:
            for state, path in icons.items():
                image = LoadImage(None, str(path), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
                if not image:
                    raise ct.WinError(ct.get_last_error())
                self._icons[state] = image
            self._register_icon()
        except OSError:
            self.close()
            raise

    def _data(self, flags=0) -> NotifyIconData:
        return NotifyIconData(
            size=ct.sizeof(NotifyIconData), window=self._window, icon_id=1, flags=flags,
        )

    def _appearance(self) -> NotifyIconData:
        data = self._data(NIF_MESSAGE | NIF_ICON | NIF_TIP | NIF_SHOWTIP)
        data.callback_message = WM_TRAY
        data.icon = self._icons[self._state]
        data.tip = self._tip
        return data

    def _register_icon(self) -> None:
        self._next_registration = monotonic() + 2
        self.available = bool(NotifyIcon(NIM_ADD, ct.byref(self._appearance())))
        if self.available:
            data = self._data()
            data.version_or_timeout = NOTIFYICON_VERSION_4
            self._version4 = bool(NotifyIcon(NIM_SETVERSION, ct.byref(data)))

    def update(self, state: Hashable, tip: str) -> None:
        changed = (state, tip) != (self._state, self._tip)
        self._state, self._tip = state, tip
        if self.available and changed:
            self.available = bool(NotifyIcon(NIM_MODIFY, ct.byref(self._appearance())))
        if not self.available and monotonic() >= self._next_registration:
            self._register_icon()

    def notify(self, title: str, message: str) -> bool:
        data = self._data(NIF_INFO)
        # Native limits are expressed in UTF-16 code units.
        data.info_title = title.encode("utf-16-le")[:126].decode("utf-16-le", errors="ignore")
        data.info = message.encode("utf-16-le")[:510].decode("utf-16-le", errors="ignore")
        data.info_flags = NIIF_INFO
        return bool(self.available and NotifyIcon(NIM_MODIFY, ct.byref(data)))

    def _window_proc(self, window, message, wparam, lparam):
        if self._taskbar_created and message == self._taskbar_created:
            self._pending.append(self._register_icon)
            return 0
        if message == WM_TRAY:
            event = lparam & 0xFFFF
            if self._version4:
                if event in (NIN_SELECT, NIN_KEYSELECT):
                    self._pending.append(self._activate)
                elif event == WM_CONTEXTMENU:
                    self._pending.append(self._menu)
            elif event == WM_LBUTTONUP:
                self._pending.append(self._activate)
            elif event == WM_RBUTTONUP:
                self._pending.append(self._menu)
            return 0
        return DefWindowProc(window, message, wparam, lparam)

    def dispatch(self) -> None:
        # Tk can be inside Tcl_DoOneEvent when Windows calls the window procedure.
        # Enter Tk only after control has returned to the scheduled Python callback.
        while self._pending:
            self._pending.popleft()()

    def show_menu(self, time_text: str, items: Sequence[tuple[str, Callable] | None]) -> None:
        menu = CreatePopupMenu()
        if not menu:
            return
        selected = 0
        try:
            AppendMenu(menu, MF_GRAYED | MF_DISABLED, 0, time_text)
            AppendMenu(menu, MF_SEPARATOR, 0, None)
            for index, item in enumerate(items, 1):
                if item is None:
                    AppendMenu(menu, MF_SEPARATOR, 0, None)
                else:
                    AppendMenu(menu, MF_STRING, index, item[0])
            point = wt.POINT()
            GetCursorPos(ct.byref(point))
            SetForegroundWindow(self._window)
            selected = TrackPopupMenu(
                menu, TPM_RETURNCMD | TPM_RIGHTBUTTON, point.x, point.y, 0, self._window, None,
            )
            # Let the menu close if the user clicks elsewhere (see TrackPopupMenu remarks).
            PostMessage(self._window, WM_NULL, 0, 0)
            NotifyIcon(NIM_SETFOCUS, ct.byref(self._data()))
        finally:
            DestroyMenu(menu)
        if selected:
            item = items[selected - 1]
            if item is not None:
                item[1]()

    def close(self) -> None:
        self._pending.clear()
        if self.available:
            NotifyIcon(NIM_DELETE, ct.byref(self._data()))
            self.available = False
        DestroyWindow(self._window)
        UnregisterClass(self._name, self._instance)
        for icon in self._icons.values():
            DestroyIcon(icon)


class HotKeys:
    """Shortcuts that work from any program. A press queues its action, which dispatch
    runs on the Tk thread."""

    def __init__(self) -> None:
        self._pending: deque[Callable] = deque()
        self._actions: dict[int, Callable] = {}
        self._instance = GetModuleHandle(None)
        self._name = f"RefocusTimer.HotKeys.{uuid4().hex}"
        self._procedure = WNDPROC(self._window_proc)
        window_class = WindowClass(instance=self._instance, name=self._name, procedure=self._procedure)
        if not RegisterClass(ct.byref(window_class)):
            raise ct.WinError(ct.get_last_error())
        self._window = CreateWindow(0, self._name, "", 0, 0, 0, 0, 0, HWND_MESSAGE, None, self._instance, None)
        if not self._window:
            error = ct.WinError(ct.get_last_error())
            UnregisterClass(self._name, self._instance)
            raise error

    def register(self, modifiers: int, key: int, action: Callable) -> bool:
        """Return false if another program already uses the shortcut."""
        identifier = len(self._actions) + 1
        if not RegisterHotKey(self._window, identifier, modifiers | MOD_NOREPEAT, key):
            return False
        self._actions[identifier] = action
        return True

    def _window_proc(self, window, message, wparam, lparam):
        if message == WM_HOTKEY and wparam in self._actions:
            self._pending.append(self._actions[wparam])
            return 0
        return DefWindowProc(window, message, wparam, lparam)

    def dispatch(self) -> None:
        while self._pending:
            self._pending.popleft()()

    def close(self) -> None:
        for identifier in self._actions:
            UnregisterHotKey(self._window, identifier)
        self._actions.clear()
        if self._window:
            DestroyWindow(self._window)
            self._window = None
            UnregisterClass(self._name, self._instance)


def enable_dpi_awareness() -> None:
    # With system DPI awareness only, Windows stretches the window on a monitor with another
    # scale factor but draws the frame natively, so the content overlaps the frame's right edge.
    # Per-monitor version 2 draws the frame at each monitor's scale. Tk keeps the scale it
    # started with, so the app rescales its fonts and size when the window's DPI changes.
    if SetProcessDpiAwarenessContext is not None and SetProcessDpiAwarenessContext(
        ct.c_void_p(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2),
    ):
        return
    if SetProcessDpiAwareness(PROCESS_PER_MONITOR_DPI_AWARE) != 0:
        SetProcessDPIAware()


def window_dpi(widget_id: int) -> int | None:
    """The DPI of the monitor a window is on, or None if Windows cannot tell."""
    if GetDpiForWindow is None:
        return None
    return GetDpiForWindow(window_handle(widget_id)) or None


def resize_client(widget_id: int, width: int, height: int) -> bool:
    """Give a top-level window this client size, measuring its actual frame."""
    # Tk computes the frame for the scale it started with, which is wrong on other monitors.
    window = window_handle(widget_id)
    outer, client = wt.RECT(), wt.RECT()
    if not GetWindowRect(window, ct.byref(outer)) or not GetClientRect(window, ct.byref(client)):
        return False
    return bool(SetWindowPos(
        window, None, 0, 0,
        width + outer.right - outer.left - client.right, height + outer.bottom - outer.top - client.bottom,
        SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE,
    ))


def disable_maximize_button(widget_id: int) -> None:
    """Grey out maximize. Windows still draws it while the minimize button is shown."""
    window = window_handle(widget_id)
    style = GetWindowLong(window, GWL_STYLE)
    if style & WS_MAXIMIZEBOX:
        SetWindowLong(window, GWL_STYLE, style & ~WS_MAXIMIZEBOX)
        SetWindowPos(
            window, None, 0, 0, 0, 0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
        )


def window_handle(widget_id: int) -> int:
    return GetAncestor(widget_id, GA_ROOT)


def window_bounds(widget_id: int) -> wt.RECT:
    rect = wt.RECT()
    GetWindowRect(window_handle(widget_id), ct.byref(rect))
    return rect


def window_monitor(widget_id: int) -> int:
    return MonitorFromWindow(window_handle(widget_id), MONITOR_DEFAULTTONEAREST)


def minimum_caption_width(widget_id: int) -> int:
    window = window_handle(widget_id)
    info = TitleBarInfo(size=ct.sizeof(TitleBarInfo))
    SendMessage(window, WM_GETTITLEBARINFOEX, 0, ct.addressof(info))
    minimize, maximize, close = 2, 3, 5  # Indexes into the button rectangles and states
    shown = [index for index in (minimize, maximize, close) if not info.states[index] & STATE_SYSTEM_INVISIBLE]
    # Windows can clip the minimize button at narrow widths. Use the others to size the row.
    button_width = max(
        (info.buttons[index].right - info.buttons[index].left for index in shown if index != minimize),
        default=0,
    )
    if button_width <= 0:
        return GetSystemMetrics(SM_CXMINTRACK) + GetSystemMetrics(SM_CXSIZE)
    client = wt.RECT()
    GetClientRect(window, ct.byref(client))
    # Leave a caption drag area about half as wide as a button, in addition to the icon and buttons.
    return (
        client.right - (info.buttons[close].right - info.bounds.left)
        + len(shown) * button_width + button_width // 2
    )


def pointer_over_window(widget_id: int) -> bool | None:
    window = window_handle(widget_id)
    point = wt.POINT()
    # Wait for mouse drags, native menus and modal dialogs to release the window.
    if GetCapture() or not IsWindowEnabled(window) or not GetCursorPos(ct.byref(point)):
        return None
    hovered = WindowFromPoint(point)
    if not hovered or window_handle(hovered) != window:
        return False
    client = wt.RECT()
    if not GetClientRect(window, ct.byref(client)) or not ScreenToClient(window, ct.byref(point)):
        return None
    if 0 <= point.x < client.right and 0 <= point.y < client.bottom:
        return True
    # Keep the current layout while the pointer uses the caption, menu, or resize border.
    return None


def cursor_position() -> tuple[int, int]:
    point = wt.POINT()
    GetCursorPos(ct.byref(point))
    return point.x, point.y


def work_area(x: int, y: int) -> wt.RECT | None:
    """The work area of the monitor nearest to a screen point, excluding the taskbar."""
    monitor = MonitorFromPoint(wt.POINT(x, y), MONITOR_DEFAULTTONEAREST)
    info = MonitorInfo(size=ct.sizeof(MonitorInfo))
    return info.work if GetMonitorInfo(monitor, ct.byref(info)) else None


def move_window(widget_id: int, x: int, y: int) -> None:
    SetWindowPos(window_handle(widget_id), None, x, y, 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE)
