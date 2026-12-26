"""Opens the real window and uses it. Runs on GitHub, on Windows and Mac."""
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

import webview
from PIL import ImageGrab
from waitress import create_server

from picabird import desktop
from picabird.app import create_app
from tests.switching import white_moments

problems = []


def finish():
    print("problems:", problems, flush=True)
    os._exit(1 if problems else 0)


def stuck():
    problems.append("stuck")
    finish()


watchdog = threading.Timer(160, stuck)
watchdog.daemon = True
watchdog.start()


def wait_for(what, test, seconds=30):
    for _ in range(seconds * 2):
        try:
            if test():
                print("ok:", what, flush=True)
                return
        except Exception as error:
            print("waiting:", error, flush=True)
        time.sleep(0.5)
    problems.append(what)


def watch_detour():
    """Photos must not pass through Python in the window. Returns what did."""
    from webview.platforms.edgechromium import EdgeChrome
    passed = []
    for name in ("on_web_resource_request", "on_web_resource_response"):
        setattr(EdgeChrome, name, lambda self, sender, args: passed.append(str(args.Request.Uri)))
    return passed


def use_window():
    window = webview.windows[0]
    try:
        wait_for("page loaded", lambda: "Species" in window.evaluate_js("document.title"))
        if detour:
            problems.append(f"through Python: {detour[:3]}")
        old = window.evaluate_js("document.documentElement.dataset.theme")
        window.load_url(URL + "settings")
        time.sleep(4)
        new = "light" if old == "dark" else "dark"
        window.evaluate_js(f"document.querySelector('[data-theme-choice={new}]').click()")
        wait_for("dark mode", lambda: window.evaluate_js("document.documentElement.dataset.theme") != old)
        if sys.platform == "win32":
            time.sleep(1)
            form = window.native
            print("title bar:", ImageGrab.grab().getpixel((form.Left + form.Width // 2, form.Top + 12)), flush=True)
            window.evaluate_js("""{
                const input = document.querySelector('[data-group=dark][data-name=sidebar]');
                input.value = '#803020';
                input.dispatchEvent(new Event('input'));
            }""")
            time.sleep(2)
            bar = ImageGrab.grab().getpixel((form.Left + form.Width // 2, form.Top + 12))
            print("title bar after another colour:", bar, flush=True)
            if bar != (0x80, 0x30, 0x20):
                problems.append("title bar does not follow")
        if new == "dark":
            def middle():
                if sys.platform == "win32":
                    form = window.native
                    x, y = form.Left + form.Width * 2 // 3, form.Top + form.Height * 2 // 3
                else:
                    x, y = window.x + window.width * 2 // 3, window.y + window.height * 2 // 3
                return x, y, x + 20, y + 20
            if white_moments(window, middle):
                problems.append("white while changing pages")
        window.load_url(URL + "data")
        time.sleep(4)  # a script while changing pages never gets an answer
        wait_for("choose folder", lambda: window.evaluate_js("!!document.querySelector('[name=pick]')"))
        wait_for("remembered theme", lambda: window.evaluate_js("document.documentElement.dataset.theme") != old)
        # The file dialogs wait for a person: open one the way the page does, and take a picture.
        window.evaluate_js("document.querySelector('form[action$=download] button').click()")
        time.sleep(5)
        ImageGrab.grab().save("save.png")
    except Exception as error:
        problems.append(str(error))
    finish()


data = Path(tempfile.mkdtemp())
server = create_server(create_app(data), host="127.0.0.1", port=0)
URL = f"http://127.0.0.1:{server.effective_port}/"
threading.Thread(target=server.run, daemon=True).start()
detour = watch_detour() if sys.platform == "win32" else []
start = webview.start
webview.start = lambda **options: start(use_window, **options)
desktop.open_window(URL, data)
