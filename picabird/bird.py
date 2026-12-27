"""The bird of the opening screen on Windows, on its own above everything else until the window has its first page.

There the browser in the window needs a while before it can show anything: a second, and much longer the first time.
This is a small program next to the app, so it keeps moving smoothly however busy the app is with loading.
"""
import ctypes
import json
import subprocess
import sys
import threading
import time
from ctypes import byref, wintypes
from pathlib import Path

ARGUMENT = "--bird"
FOLDER = Path(__file__).parent / "screen"  # made by tools/make_opening.js
SIZE = 208       # as in screen/page.html
LONGEST = 90     # seconds
SHORTEST = 0.5   # as in screen/page.html
NAME = "PicABird opening"  # of its window, which nobody sees
LOOK = 0x80000 | 0x20 | 0x8 | 0x80 | 0x8000000  # see-through, also for the mouse; on top, not in the taskbar, never active


class Flying:
    """The small program, as the app sees it."""

    def __init__(self, program: subprocess.Popen) -> None:
        self.program = program
        self.enough = threading.Event()  # it was on screen for long enough
        threading.Thread(target=self._watch, daemon=True).start()

    def _watch(self) -> None:
        user32 = ctypes.WinDLL("user32")
        user32.FindWindowW.restype = wintypes.HWND
        while self.program.poll() is None:
            window = user32.FindWindowW("Static", NAME)
            if window and user32.IsWindowVisible(wintypes.HWND(window)):
                time.sleep(SHORTEST)
                break
            time.sleep(0.01)
        self.enough.set()

    def kill(self) -> None:
        self.program.kill()


def start(data: Path) -> Flying | None:
    """In the app. Stop it with kill(); it also stops when the app does."""
    import os
    command = [sys.executable] if hasattr(sys, "_MEIPASS") else [sys.executable, str(Path(__file__).parent.parent / "run.py")]
    try:
        return Flying(subprocess.Popen([*command, ARGUMENT, str(os.getpid()), str(data / "window.json")],
                                       creationflags=subprocess.CREATE_NO_WINDOW))
    except OSError:
        return None


class _Header(ctypes.Structure):
    """BITMAPINFOHEADER"""
    _fields_ = [("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG),
                ("planes", wintypes.WORD), ("bits", wintypes.WORD), ("rest", wintypes.DWORD * 6)]


class _Screen(ctypes.Structure):
    """MONITORINFO"""
    _fields_ = [("size", wintypes.DWORD), ("all", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]


def _middle(user32, file: Path) -> tuple[int, int, float]:
    """The middle of where the window will come, and the scale of that screen."""
    try:
        place = json.loads(file.read_text("utf-8"))
        x, y, width, height = (int(place[key]) for key in ("x", "y", "width", "height"))
        filled = bool(place["maximized"])
        screen = user32.MonitorFromRect(byref(wintypes.RECT(x, y, x + width, y + 40)), 0)  # nothing if it is gone
    except (OSError, ValueError, KeyError, TypeError):
        screen = None
    known = bool(screen)
    screen = screen or user32.MonitorFromPoint(wintypes.POINT(0, 0), 1)
    if not known or filled:
        info = _Screen(ctypes.sizeof(_Screen))
        user32.GetMonitorInfoW(screen, byref(info))
        x, y = info.work.left, info.work.top
        width, height = info.work.right - x, info.work.bottom - y
    dpi = wintypes.UINT(96)
    ctypes.WinDLL("shcore").GetDpiForMonitor(wintypes.HANDLE(screen), 0, byref(dpi), byref(wintypes.UINT()))
    return x + width // 2, y + height // 2, dpi.value / 96


def _pictures(side: int):
    """(second, pixels) of every picture: it lands, and then sits there for as long as needed."""
    from PIL import Image, WebPImagePlugin  # noqa: F401  Without this one Pillow first loads every other kind of picture
    begin, name = 0.0, "landing"
    while True:
        with Image.open(FOLDER / f"{name}.webp") as film:
            for number in range(film.n_frames):
                film.seek(number)
                small = film.convert("RGBA").resize((side, side), Image.Resampling.BILINEAR)
                yield begin + film.info["timestamp"] / 1000, small.convert("RGBa").tobytes("raw", "BGRa")
            begin += (film.info["timestamp"] + film.info["duration"]) / 1000
        name = "sitting"


def show(app: int, place: Path) -> None:
    """The small program itself."""
    user32, gdi32, kernel32 = (ctypes.WinDLL(name) for name in ("user32", "gdi32", "kernel32"))
    for function in (user32.MonitorFromRect, user32.MonitorFromPoint, user32.CreateWindowExW, user32.GetDC,
                     gdi32.CreateCompatibleDC, gdi32.CreateDIBSection, kernel32.OpenProcess):
        function.restype = wintypes.HANDLE
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    running = wintypes.HANDLE(kernel32.OpenProcess(0x100000, False, app))
    x, y, scale = _middle(user32, place)
    side = round(SIZE * scale)
    corner = wintypes.POINT(x - side // 2, y - side // 2)
    window = wintypes.HWND(user32.CreateWindowExW(LOOK, "Static", NAME, 0x80000000, corner.x, corner.y, side, side,
                                                 None, None, None, None))
    canvas, pixels = wintypes.HDC(gdi32.CreateCompatibleDC(None)), ctypes.c_void_p()
    header = _Header(ctypes.sizeof(_Header), side, -side, 1, 32)
    picture = wintypes.HANDLE(gdi32.CreateDIBSection(None, byref(header), 0, byref(pixels), None, 0))
    gdi32.SelectObject(canvas, picture)
    blend = (ctypes.c_ubyte * 4)(0, 0, 255, 1)  # with the transparency of every pixel
    message, begin = wintypes.MSG(), None
    still = not _animations(user32)
    for moment, content in _pictures(side):
        begin = begin or time.perf_counter()
        late = time.perf_counter() - begin - moment
        if late > 0.05 and not still:
            continue
        if still and moment < 1:  # Windows is set to show no animations: then only the bird as it sits
            continue
        time.sleep(max(0, -late))
        ctypes.memmove(pixels, content, len(content))
        user32.UpdateLayeredWindow(window, None, byref(corner), byref(wintypes.SIZE(side, side)), canvas,
                                   byref(wintypes.POINT(0, 0)), 0, blend, 2)
        user32.ShowWindow(window, 4)  # without becoming active
        while True:
            while user32.PeekMessageW(byref(message), None, 0, 0, 1):
                user32.DispatchMessageW(byref(message))
            if kernel32.WaitForSingleObject(running, 0) != 0x102 or time.perf_counter() - begin > LONGEST:
                return  # the app has gone, or something is wrong with it
            if not still:
                break
            time.sleep(0.1)


def _animations(user32) -> bool:
    wanted = wintypes.BOOL(True)
    user32.SystemParametersInfoW(0x1042, 0, byref(wanted), 0)
    return bool(wanted)
