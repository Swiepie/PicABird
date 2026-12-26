"""Opens the real window while the app is still loading, and looks at the screen for the bird. Runs on GitHub."""
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

import webview
from PIL import ImageChops, ImageGrab
from waitress import create_server

from picabird import bird, desktop
from picabird.app import create_app
from picabird.opening import Opening

LOADING = 12  # seconds
problems = []


def check(what, good):
    print("ok:" if good else "ERROR:", what, flush=True)
    if not good:
        problems.append(what)


def finish():
    print("problems:", problems, flush=True)
    os._exit(1 if problems else 0)


def look(name):
    """The screen, and how much of the sky behind the bird is on it."""
    image = ImageGrab.grab().convert("RGB")
    image.save(f"opening-{name}.png")
    small = image.resize((image.width // 4, image.height // 4), 0)
    pixels = small.tobytes()
    sky = sum(abs(r - 135) < 25 and abs(g - 208) < 25 and b > 225
              for r, g, b in zip(pixels[::3], pixels[1::3], pixels[2::3]))
    print(name, "sky:", sky, flush=True)
    return image, sky


def await_bird():
    """On Windows it is there before the window."""
    while time.monotonic() - begin < LOADING:
        if look("first")[1] >= before + 300:
            print(f"the bird is there after {time.monotonic() - begin:.1f} seconds, window: {desktop.mode}", flush=True)
            return
    problems.append("no bird before the window")


def load(shown):
    time.sleep(LOADING)
    return create_app(data)


def use_window():
    try:
        one, there = look("one")
        while there < before + 300 and time.monotonic() - begin < LOADING - 3:
            time.sleep(0.5)
            one, there = look("one")
        check("the bird is there while the app loads", there >= before + 300)
        moved = False
        for _ in range(8):
            time.sleep(0.2)
            moved = moved or bool(ImageChops.difference(one, look("two")[0]).getbbox())
        check("it moves", moved)
        opening.shown.wait(40)
        time.sleep(2)
        window = webview.windows[0]
        check("then the app comes", "Species" in window.evaluate_js("document.title"))
        check("the bird has gone", look("app")[1] < before + 300 and not opening.bird)
    except Exception as error:
        problems.append(str(error))
    finish()


watchdog = threading.Timer(90, lambda: (problems.append("stuck"), finish()))
watchdog.daemon = True
watchdog.start()
data = Path(tempfile.mkdtemp())
before, begin = look("before")[1], time.monotonic()
opening = Opening(load, bird.start(data) if sys.platform == "win32" else None)
server = create_server(opening, host="127.0.0.1", port=0)
threading.Thread(target=server.run, daemon=True).start()
if sys.platform == "win32":
    await_bird()
start = webview.start
webview.start = lambda **options: start(use_window, **options)
desktop.show_window(f"http://127.0.0.1:{server.effective_port}/", data, opening.page_loaded)
finish()
