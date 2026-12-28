"""Clicks and presses keys in the real window on Windows, and checks that the keys still arrive after a click."""
import ctypes
import os
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import webview
from waitress import create_server

from picabird import desktop
from picabird.app import create_app
from picabird.db import connect
from tests.helpers import load, read, save, scene

KEYS = {"left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "escape": 0x1B, "tab": 0x09, "alt": 0x12, "h": 0x48}
user32 = ctypes.windll.user32
problems = []


def check(what, good):
    print("ok:" if good else "ERROR:", what, flush=True)
    if not good:
        problems.append(what)


def finish():
    print("problems:", problems, flush=True)
    os._exit(1 if problems else 0)


def stuck():
    problems.append("stuck")
    finish()


def press(*names):
    """Presses these keys together, like a keyboard does."""
    arrow = {0x25, 0x26, 0x27, 0x28}
    codes = [KEYS[name] for name in names]
    for code, up in [(code, 0) for code in codes] + [(code, 2) for code in reversed(codes)]:
        user32.keybd_event(code, user32.MapVirtualKeyW(code, 0), up | (1 if code in arrow else 0), 0)
        time.sleep(0.05)
    time.sleep(0.6)


class _Focus(ctypes.Structure):
    """GUITHREADINFO."""
    _fields_ = [("size", ctypes.c_uint), ("flags", ctypes.c_uint), ("active", ctypes.c_void_p), ("focus", ctypes.c_void_p),
                ("rest", ctypes.c_void_p * 4), ("caret", ctypes.c_long * 4)]


def keys_go_to():
    """The kind of window that gets the keys now: Chrome_… is the page, WindowsForms… the window around it."""
    now, name = _Focus(ctypes.sizeof(_Focus)), ctypes.create_unicode_buffer(100)
    user32.GetGUIThreadInfo(user32.GetWindowThreadProcessId(desktop._handle(), None), ctypes.byref(now))
    user32.GetClassNameW(ctypes.c_void_p(now.focus), name, 100)
    return name.value


def wait_until_open(ask):
    """The first start on a computer takes longer. The page must get the keys by itself, without a click."""
    start = time.monotonic()
    while time.monotonic() - start < 40:
        photos, place = ask("document.querySelectorAll('.thumb').length"), keys_go_to()
        if photos and place.startswith("Chrome"):
            break
        time.sleep(0.5)
    check(f"open after {time.monotonic() - start:.0f} seconds, {photos} photos, the keys go to {place}",
          photos and place.startswith("Chrome"))


def use_window():
    window = webview.windows[0]
    ask = window.evaluate_js
    try:
        time.sleep(3)
        wait_until_open(ask)
        # The screen of the test computer is smaller than the window, and a click beside it goes to another program.
        user32.ShowWindow(desktop._handle(), 3)  # fills the screen
        time.sleep(3)

        def click(selector, number=0):
            """A real click with the mouse, in the middle of this element."""
            from System.Drawing import Point
            box = ask(f"""(() => {{
                const {{ left, top, width, height }} = document.querySelectorAll({selector!r})[{number}].getBoundingClientRect();
                return [(left + width / 2) * devicePixelRatio, (top + height / 2) * devicePixelRatio];
            }})()""")
            place = []
            from System import Action
            form = window.native
            form.Invoke(Action(lambda: place.append(form.webview.PointToScreen(Point(int(box[0]), int(box[1]))))))
            seen = ask(f"document.querySelectorAll({selector!r})[{number}].contains(document.elementFromPoint({box[0]} / devicePixelRatio, {box[1]} / devicePixelRatio))")
            if not seen:
                raise RuntimeError(f"{selector} is not in view: {box}")
            user32.SetCursorPos(place[0].X, place[0].Y)
            time.sleep(0.2)
            for button in (2, 4):  # down, up
                user32.mouse_event(button, 0, 0, 0, 0)
                time.sleep(0.05)
            time.sleep(0.8)

        def go(page):
            window.load_url(URL + page)
            time.sleep(3)

        def focus():
            return ask("document.activeElement.className || document.activeElement.tagName")

        def shown():
            return ask("document.querySelector('dialog.viewer .title')?.textContent ?? ''")

        def moves(what, key="right"):
            before = shown()
            press(key)
            check(f"{what}, {key}: from {before!r} to {shown()!r}", before != shown())

        press("right")
        check(f"a key right after opening the app: {focus()}, the keys go to {keys_go_to()}", focus() == "thumb")
        go("trips/1")
        press("right")
        check(f"a key right after another page: {focus()}", focus() == "thumb")

        click(".thumb")
        moves("trip, large photo")
        click("dialog .film button", 3)
        moves("trip, after a click on a small photo below it")
        moves("trip, good", "up")
        click("dialog .verdict [data-to=drop]")
        moves("trip, after a click on Bad")
        press("escape")
        time.sleep(2)
        check("trip, escape closes the large photo", not shown())

        go("trips/1?folder=open")  # the address it already has does not load again
        click("[data-flip-all]")
        press("right")
        check(f"trip, after a click on a button: {focus()}", focus() == "thumb")

        go("trips/1")  # in Photos there is only one, so nothing to browse
        click(".thumb")
        user32.ShowWindow(desktop._handle(), 6)  # to the taskbar
        time.sleep(1)
        desktop.bring_to_front()
        time.sleep(1)
        moves("back from the taskbar")
        other = subprocess.Popen(["notepad.exe"])
        ours = desktop._handle().value

        def in_front(wanted, patience=20):
            """Notepad can take a while on a busy computer, and Alt+Tab before that goes to another window."""
            end = time.monotonic() + patience
            while (user32.GetForegroundWindow() == ours) != wanted and time.monotonic() < end:
                time.sleep(0.1)
            time.sleep(1)
            return (user32.GetForegroundWindow() == ours) == wanted
        check("another program is in front", in_front(False))
        press("alt", "tab")
        check("ours is back", in_front(True))
        moves("back from another program")
        other.kill()
    except Exception as error:
        problems.append(repr(error))
    finish()


if __name__ == "__main__":
    watchdog = threading.Timer(200, stuck)
    watchdog.daemon = True
    watchdog.start()
    folder = Path(tempfile.mkdtemp())
    data, photos, trip = folder / "data", folder / "photos", folder / "trip"
    photos.mkdir()
    trip.mkdir()
    app = create_app(data)
    db = connect(data)
    client = app.test_client()
    load(client)
    for number in range(6):
        save(scene(number), photos / f"{number}.jpg", f"2025-03-02T09:16:0{number}")
        save(scene(20 + number), trip / f"{number}.jpg", f"2025-06-0{number + 1}T10:00:00")
    read(db, data, photos)
    client.post("/trips", data={"path": str(trip)})
    client.post("/tutorial/done")
    server = create_server(app, host="127.0.0.1", port=0)
    URL = f"http://127.0.0.1:{server.effective_port}/"
    threading.Thread(target=server.run, daemon=True).start()
    start = webview.start
    webview.start = lambda **options: start(use_window, **options)
    desktop.open_window(URL + "photos", data)
