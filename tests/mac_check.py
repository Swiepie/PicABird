"""Scrolls through every page with a simulated trackpad, in the real window on a Mac."""
import os
import tempfile
import threading
import time
from pathlib import Path

import Quartz
import webview
from AppKit import NSEvent, NSScreen
from PIL import ImageGrab
from PyObjCTools import AppHelper
from waitress import create_server
from webview.platforms.cocoa import BrowserView

from picabird import desktop
from picabird.app import create_app
from picabird.db import connect
from tests.switching import white_moments

PAGES = ["", "species/1", "species/table", "locations", "photos", "hearts", "overview", "review", "add",
         "data", "settings"]
problems = []


def swipe(view, amount, steps=12):
    """One swipe with two fingers, in the middle of the window. More than zero is further down."""
    size = view.bounds().size
    screen = NSScreen.screens()[0].frame().size.height

    def send(phase, delta):
        event = Quartz.CGEventCreateScrollWheelEvent(None, 0, 2, delta, 0)
        Quartz.CGEventSetIntegerValueField(event, Quartz.kCGScrollWheelEventIsContinuous, 1)
        Quartz.CGEventSetIntegerValueField(event, 99, phase)  # start, middle or end of the swipe
        Quartz.CGEventSetLocation(event, (700, screen - size.height / 2))
        view.scrollWheel_(NSEvent.eventWithCGEvent_(event))
    for step in range(steps):
        phase = 1 if step == 0 else 4 if step == steps - 1 else 2
        AppHelper.callAfter(send, phase, 0 if phase == 4 else -amount // steps)
        time.sleep(0.03)
    time.sleep(0.5)


def check(what, good):
    print("ok:" if good else "ERROR:", what, flush=True)
    if not good:
        problems.append(what)


def on_main_thread(action):
    result, done = [], threading.Event()
    AppHelper.callAfter(lambda: (result.append(action()), done.set()))
    done.wait(10)
    return result[0]


def look(frame, name):
    """Takes a picture of the screen, and compares the colour of the title bar with that of the page below it."""
    image = ImageGrab.grab().convert("RGB")
    image.save(name)
    screen, place = NSScreen.screens()[0].frame().size, frame.frame()
    scale = image.width / screen.width
    left, top = place.origin.x, screen.height - place.origin.y - place.size.height

    def colour(x, y):
        return image.getpixel((round((left + x) * scale), round((top + y) * scale)))
    for part, x in (("sidebar", 150), ("page", 600)):
        bar, below = colour(x, 8), colour(x, 34)
        check(f"title bar above the {part} is {bar}, below it {below}", max(abs(a - b) for a, b in zip(bar, below)) < 6)


def use_window():
    window = webview.windows[0]
    try:
        time.sleep(6)
        native = BrowserView.instances[window.uid]
        view = native.webview
        around = view.superview()
        height = around.bounds().size.height

        def under(x, y):
            return on_main_thread(lambda: around.hitTest_((x, height - y)).className())
        check("at the top you drag the window: " + under(500, 10), "DragStrip" in under(500, 10))
        check("the close button still works: " + under(20, 14), "DragStrip" not in under(20, 14))
        check("the page starts below that: " + under(500, 60), "DragStrip" not in under(500, 60))
        look(native.window, "mac-light.png")
        for page in PAGES:
            window.load_url(URL + page)
            time.sleep(2.5)
            window.evaluate_js("""
                document.querySelector('main').insertAdjacentHTML('beforeend', '<div style="height: 2000px"></div>');
                window.laagste = 0;
                addEventListener('scroll', () => { window.laagste = Math.min(window.laagste, scrollY); });
            """)
            time.sleep(0.3)
            swipe(view, 400)
            down = window.evaluate_js("scrollY")
            swipe(view, -1500)
            lowest = window.evaluate_js("window.laagste")
            check(f"/{page}: {down} down, back to {lowest}", down > 300 and lowest == 0)
        window.load_url(URL + "settings")
        time.sleep(4)
        window.evaluate_js("document.querySelector('[data-theme-choice=dark]').click()")
        time.sleep(1)
        look(native.window, "mac-dark.png")

        def middle():
            scale = ImageGrab.grab().width / NSScreen.screens()[0].frame().size.width
            frame = native.window.frame()
            x = (frame.origin.x + frame.size.width * 2 / 3) * scale
            y = (NSScreen.screens()[0].frame().size.height - frame.origin.y - frame.size.height / 3) * scale
            return tuple(round(value) for value in (x, y, x + 20, y + 20))
        place = middle()
        check("nothing white while changing pages", not white_moments(window, lambda: place))
    except Exception as error:
        problems.append(repr(error))
    print("problems:", problems, flush=True)
    os._exit(1 if problems else 0)


if __name__ == "__main__":
    data = Path(tempfile.mkdtemp())
    app = create_app(data)
    db = connect(data)
    for number, name in enumerate(["Merel", "Koolmees", "IJsvogel", "Aalscholver", "Roodborst"] * 6, 1):
        db.execute("INSERT INTO species (key, name, source) VALUES (?, ?, 'hand')", [f"Avis {number}", name])
        db.execute("INSERT INTO sightings (species_id, day) VALUES (?, '2025-01-01')", [number])
    db.commit()
    server = create_server(app, host="127.0.0.1", port=0)
    URL = f"http://127.0.0.1:{server.effective_port}/"
    threading.Thread(target=server.run, daemon=True).start()
    start = webview.start
    webview.start = lambda **options: start(use_window, **options)
    desktop.open_window(URL, data)
