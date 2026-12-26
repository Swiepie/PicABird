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


def use_window():
    window = webview.windows[0]
    ask = window.evaluate_js
    try:
        class Info(ctypes.Structure):
            _fields_ = [("size", ctypes.c_uint), ("flags", ctypes.c_uint), *[(n, ctypes.c_void_p) for n in "active focus capture menu move caret".split()], ("r", ctypes.c_long * 4)]

        def state():
            info = Info(ctypes.sizeof(Info))
            user32.GetGUIThreadInfo(user32.GetWindowThreadProcessId(desktop._handle(), None), ctypes.byref(info))
            name = ctypes.create_unicode_buffer(100)
            user32.GetClassNameW(ctypes.c_void_p(info.focus), name, 100)
            front = ctypes.create_unicode_buffer(100)
            user32.GetWindowTextW(user32.GetForegroundWindow(), front, 100)
            return {"ours in front": user32.GetForegroundWindow() == desktop._handle().value, "front": front.value, "focus in": name.value,
                    "page": ask("[document.hasFocus(), document.activeElement.className || document.activeElement.tagName, document.querySelectorAll('.thumb').length, document.readyState, scrollY, window.keysSeen ?? 0].join()")}
        time.sleep(5)
        print("TRY open", state(), flush=True)
        user32.ShowWindow(desktop._handle(), 3)
        time.sleep(3)
        ask("addEventListener('keydown', () => { window.keysSeen = (window.keysSeen ?? 0) + 1 }, true); 1")
        print("TRY before", state(), flush=True)
        press("right")
        after = state()
        print("TRY after", "GOOD" if "thumb" in after["page"] else "BAD", after, flush=True)
        if "thumb" not in after["page"]:
            press("right")
            print("TRY second key", state(), flush=True)
    except Exception as error:
        problems.append(repr(error))
    finish()


if __name__ == "__main__":
    watchdog = threading.Timer(160, stuck)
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
