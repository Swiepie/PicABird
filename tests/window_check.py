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


def use_bar(window):
    """The title bar on Windows 11 is our own (titlebar.py): do dragging, the edge and the buttons still work?"""
    import ctypes
    user32, handle, form = ctypes.windll.user32, desktop._handle(), window.native

    def place():
        return form.Left, form.Top, form.Width, form.Height

    def part(x, y):
        """What Windows says is there, in pixels from the corner of the window."""
        return user32.SendMessageW(handle, 0x84, 0, ((form.Top + y) & 0xFFFF) << 16 | (form.Left + x) & 0xFFFF)

    def click(x, y):
        user32.SetCursorPos(form.Left + x, form.Top + y)
        time.sleep(0.3)
        user32.mouse_event(2, 0, 0, 0, 0)
        user32.mouse_event(4, 0, 0, 0, 0)
    start, wide = place(), form.Width
    wait_for("drag, size and the three buttons", lambda: [part(wide // 2, 16), part(wide // 2, 2), *(
        part(wide - x, 14) for x in (122, 76, 30))] == [2, 12, 8, 9, 20])
    click(wide - 76, 14)
    wait_for("maximised", lambda: user32.IsZoomed(handle))
    time.sleep(1)
    click(form.Width - 84, 18)
    wait_for("back to the same size", lambda: not user32.IsZoomed(handle) and place() == start)
    window.evaluate_js("document.documentElement.scrollHeight > innerHeight && innerWidth === document.documentElement.clientWidth"
                       ) or problems.append("the scrollbar takes up space")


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

            def bar(x):
                return ImageGrab.grab().getpixel((form.Left + x, form.Top + 12))[:3]

            def matches(x, name):
                """The bar has the same colour as the part of the page below it."""
                colour = window.evaluate_js(f"getComputedStyle(document.documentElement).getPropertyValue('--{name}').trim()")
                print("title bar at", x, "is", bar(x), "and", name, "is", colour, flush=True)
                return bar(x) == tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))
            wait_for("title bar above the sidebar", lambda: matches(60, "sidebar"))
            wait_for("title bar above the page", lambda: matches(form.Width // 2, "background"))
            window.evaluate_js("""{
                const input = document.querySelector('[data-group=dark][data-name=sidebar]');
                input.value = '#803020';
                input.dispatchEvent(new Event('input'));
            }""")
            wait_for("title bar follows another colour", lambda: bar(60) == (0x80, 0x30, 0x20))
            use_bar(window)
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
if sys.platform == "win32":
    desktop._prepare_windows()
start = webview.start
webview.start = lambda **options: start(use_window, **options)
desktop.open_window(URL, data)
