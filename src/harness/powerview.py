"""Looks at PowerView from the outside, for the time in which it does not answer its Remote API.

A PowerView that is blocked by a message box or that has crashed cannot say so itself. Windows can: it knows
the open message boxes with their text, and how much processor time the program uses.
"""

import ctypes
import sys
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass

import psutil

PATIENCE = 10  # Seconds without an answer until the user is told.
LOOK_EVERY = 3
DIALOG_LIMIT = 120  # Seconds that a message box may block a command.
IDLE_LIMIT = 300  # Seconds without an answer in which PowerView also does no work.
IDLE = 0.01  # Share of one processor below which a program does no work.

MESSAGE_BOX = "#32770"  # The window class of every standard dialog of Windows.
OWNER, GET_TEXT, ABORT_IF_HUNG = 4, 0x000D, 0x0002


def processor_seconds(pids: Iterable[int]) -> float | None:
    """What these programs have used so far, or None when that cannot be read."""
    total, known = 0.0, False
    for pid in pids:
        try:
            used = psutil.Process(pid).cpu_times()
        except (psutil.Error, OSError):
            continue
        total, known = total + used.user + used.system, True
    return total if known else None


def message_boxes(pids: Iterable[int], windows=None) -> list[str]:
    """Title and text of every message box of these programs. Only Windows can tell.

    windows: gives the few calls of Windows that this needs. Only the tests pass it.
    """
    if windows is None:
        if sys.platform != "win32":
            return []
        windows = Windows()
    wanted, found = set(pids), []
    for window in windows.top_level():
        if windows.process(window) not in wanted or not windows.visible(window):
            continue
        # Whatever blocks a program disables the window that it belongs to. Its other dialogs do not.
        owner = windows.owner(window)
        blocks = not windows.enabled(owner) if owner else windows.kind(window) == MESSAGE_BOX
        if blocks:
            texts = [windows.title(window), *(windows.text(c) for c in windows.labels(window))]
            found.append(": ".join(" ".join(t.split()) for t in texts if t.strip()) or "without text")
    return found


class Windows:
    """The calls of user32 with their types, because ctypes would cut 64 bit handles without them."""

    def __init__(self):
        from ctypes import wintypes as w

        self._w, self._api = w, ctypes.WinDLL("user32")
        self._callback = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        for name, result, *arguments in (
            ("EnumWindows", w.BOOL, self._callback, w.LPARAM),
            ("EnumChildWindows", w.BOOL, w.HWND, self._callback, w.LPARAM),
            ("GetWindowThreadProcessId", w.DWORD, w.HWND, w.LPDWORD),
            ("IsWindowVisible", w.BOOL, w.HWND),
            ("IsWindowEnabled", w.BOOL, w.HWND),
            ("GetWindow", w.HWND, w.HWND, w.UINT),
            ("GetClassNameW", ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int),
            ("GetWindowTextW", ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int),
            (
                "SendMessageTimeoutW",
                ctypes.c_ssize_t,
                w.HWND,
                w.UINT,
                w.WPARAM,
                w.LPWSTR,
                w.UINT,
                w.UINT,
                ctypes.POINTER(ctypes.c_size_t),
            ),
        ):
            function = getattr(self._api, name)
            function.restype, function.argtypes = result, arguments

    def _list(self, call: Callable) -> list[int]:
        found: list[int] = []

        def add(window, _):
            found.append(window)
            return True

        call(self._callback(add), 0)
        return found

    def top_level(self) -> list[int]:
        return self._list(self._api.EnumWindows)

    def labels(self, window: int) -> list[int]:
        """The texts in a dialog, without its buttons."""
        children = self._list(lambda add, value: self._api.EnumChildWindows(window, add, value))
        return [c for c in children if self.kind(c) == "Static"]

    def process(self, window: int) -> int:
        pid = self._w.DWORD()
        self._api.GetWindowThreadProcessId(window, ctypes.byref(pid))
        return pid.value

    def visible(self, window: int) -> bool:
        return bool(self._api.IsWindowVisible(window))

    def enabled(self, window: int) -> bool:
        return bool(self._api.IsWindowEnabled(window))

    def owner(self, window: int) -> int | None:
        return self._api.GetWindow(window, OWNER)

    def kind(self, window: int) -> str:
        name = ctypes.create_unicode_buffer(256)
        self._api.GetClassNameW(window, name, 256)
        return name.value

    def title(self, window: int) -> str:
        """Windows keeps the titles itself, so this also works for a program that hangs."""
        text = ctypes.create_unicode_buffer(256)
        self._api.GetWindowTextW(window, text, 256)
        return text.value

    def text(self, control: int) -> str:
        """Asks the program, but does not wait for one that hangs."""
        text, size = ctypes.create_unicode_buffer(1024), ctypes.c_size_t()
        self._api.SendMessageTimeoutW(control, GET_TEXT, 1024, text, ABORT_IF_HUNG, 300, ctypes.byref(size))
        return text.value


@dataclass(frozen=True)
class View:
    """What was seen from the outside."""

    message: str = ""  # Text of the message boxes that are open.
    idle_seconds: float = 0  # How long the program has done no work, as far as this is known.


class Silence:
    """One time in which PowerView owes an answer."""

    def __init__(self, pids: Callable[[], list[int]]):
        self._pids = pids
        self.since = time.time()
        self._next = time.monotonic() + PATIENCE
        self._used: tuple[float, float] | None = None  # Moment and processor time of the last look.
        self._idle: float | None = None
        self._message_since: float | None = None

    def look(self) -> View | None:
        """None while it is not worth a look."""
        now = time.monotonic()
        if now < self._next:
            return None
        self._next = now + LOOK_EVERY
        pids = self._pids()
        used = processor_seconds(pids)
        if used is None or self._used is None or used - self._used[1] >= IDLE * (now - self._used[0]):
            self._idle = None
        elif self._idle is None:
            self._idle = self._used[0]
        self._used = None if used is None else (now, used)
        message = " / ".join(message_boxes(pids))
        self._message_since = (self._message_since or now) if message else None
        return View(message, now - self._idle if self._idle else 0)

    def hopeless(self, view: View) -> str:
        """Why waiting any longer makes no sense, or empty."""
        now = time.monotonic()
        if self._message_since and now - self._message_since >= DIALOG_LIMIT:
            return f"PowerView shows a message and waits for an answer: “{view.message}”"
        if view.idle_seconds >= IDLE_LIMIT:
            return (
                f"PowerView hangs. It has not answered and done no work for {view.idle_seconds / 60:.0f} min"
            )
        return ""
