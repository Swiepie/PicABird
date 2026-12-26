"""Presses keys in the real window on a Mac, and checks that it does not beep. A Mac beeps at a key nobody uses."""
import os
import tempfile
import threading
import time
from pathlib import Path

import objc
import webview
from AppKit import NSApplication, NSEvent, NSEventTypeKeyDown, NSEventTypeKeyUp
from PyObjCTools import AppHelper
from waitress import create_server
from webview.platforms.cocoa import BrowserView

from picabird import desktop
from picabird.app import create_app
from picabird.db import connect
from tests.helpers import load, photo, read, save, scene

ARROW = 0x200000 | 0x800000  # what a Mac adds to the arrow keys itself
KEYS = {"right": ("\uf703", 124, ARROW), "left": ("\uf702", 123, ARROW), "escape": ("\x1b", 53, 0),
        "i": ("i", 34, 0), "h": ("h", 4, 0), "g": ("g", 5, 0), "n": ("n", 45, 0), "s": ("s", 1, 0), "y": ("y", 16, 0)}
problems = []
beeps = []


def noResponderFor_(self, selector):
    """The window comes here right before it beeps."""
    beeps.append(selector)


objc.classAddMethods(BrowserView.WindowHost, [noResponderFor_])


def check(what, good):
    print("ok:" if good else "ERROR:", what, flush=True)
    if not good:
        problems.append(what)


def press(frame, name, held=False):
    """Presses a key and gives how often it beeped."""
    text, code, flags = KEYS[name]
    beeps.clear()

    def send(kind, repeat):
        event = NSEvent.keyEventWithType_location_modifierFlags_timestamp_windowNumber_context_characters_charactersIgnoringModifiers_isARepeat_keyCode_(
            kind, (0, 0), flags, time.monotonic(), frame.windowNumber(), None, text, text, repeat, code)
        NSApplication.sharedApplication().postEvent_atStart_(event, False)
    for repeat in [False] + [True] * (3 if held else 0):
        AppHelper.callAfter(send, NSEventTypeKeyDown, repeat)
        time.sleep(0.1)
    AppHelper.callAfter(send, NSEventTypeKeyUp, False)
    time.sleep(0.6)
    return len(beeps)


def use_window():
    window = webview.windows[0]
    try:
        time.sleep(6)
        native = BrowserView.instances[window.uid]
        frame = native.window

        def go(page):
            window.load_url(URL + page)
            time.sleep(3)
            AppHelper.callAfter(frame.makeFirstResponder_, native.webview)
            time.sleep(0.3)

        def shown():
            return window.evaluate_js("document.querySelector('dialog.viewer .title')?.textContent ?? ''")
        # Without this the rest says nothing.
        go("hearts")
        for name in ("right", "y"):
            check(f"{name} beeps where it does nothing", press(frame, name) > 0)

        go("photos")
        window.evaluate_js("document.querySelector('.thumb').click()")
        time.sleep(1.5)
        for name in ("right", "left"):
            before = shown()
            count = press(frame, name)
            check(f"large photo, {name}: {count} beeps, from {before} to {shown()}", count == 0 and before != shown())
        for name in ("right", "i", "h", "g"):
            count = press(frame, name, held=True)
            check(f"large photo, {name} held down: {count} beeps", count == 0)
        press(frame, "right")  # the first one is only online, and that has no other bird
        press(frame, "s")
        time.sleep(0.5)
        asking = "!!document.querySelector('dialog.bird')"
        check("s asks for another bird", window.evaluate_js(asking))
        count = press(frame, "escape")
        check(f"another bird, escape: {count} beeps", count == 0 and not window.evaluate_js(asking) and shown())
        count = press(frame, "escape")
        check(f"large photo, escape: {count} beeps", count == 0 and not shown())

        go("review")
        for name in ("right", "left", "n"):
            count = press(frame, name, held=True)
            check(f"review, {name} held down: {count} beeps", count == 0)
        window.evaluate_js("document.querySelector('.group [name=species]').focus()")
        count = press(frame, "escape")
        check(f"review, escape in the field: {count} beeps",
              count == 0 and window.evaluate_js("document.activeElement === document.body"))
    except Exception as error:
        problems.append(repr(error))
    print("problems:", problems, flush=True)
    os._exit(1 if problems else 0)


if __name__ == "__main__":
    folder = Path(tempfile.mkdtemp())
    data, photos = folder / "data", folder / "photos"
    photos.mkdir()
    app = create_app(data)
    db = connect(data)
    client = app.test_client()
    load(client)
    # Three with a bird, and two series to review.
    for number, taken in enumerate(("2025-03-02T09:16:00", "2025-03-02T09:16:01", "2025-03-02T09:16:02",
                                    "2025-03-02T11:01:00", "2025-05-01T10:00:00")):
        save(scene(number), photos / f"{number}.jpg", taken)
    read(db, data, photos)
    client.post("/review", data={"photo": [photo(db, f"{number}.jpg")["id"] for number in range(3)], "species": "Merel"})
    server = create_server(app, host="127.0.0.1", port=0)
    URL = f"http://127.0.0.1:{server.effective_port}/"
    threading.Thread(target=server.run, daemon=True).start()
    start = webview.start
    webview.start = lambda **options: start(use_window, **options)
    desktop.open_window(URL, data)
