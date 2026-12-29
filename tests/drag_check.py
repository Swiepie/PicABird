"""Drags photos out of the real window with the mouse, on Windows and Mac, and checks which files arrive."""
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

import webview
from waitress import create_server

from picabird import desktop
from picabird.app import create_app
from picabird.db import connect
from tests.helpers import load, photo, read, save, scene

WINDOWS = sys.platform == "win32"
problems = []
received = []  # the names of the files, for every time something was dropped
SIZE = 160  # of the window you drop them on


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


class OnWindows:
    def __init__(self, window):
        import ctypes

        from System import Action
        self.user32, self.form = ctypes.windll.user32, window.native
        self.user32.ShowWindow(desktop._handle(), 3)  # fills the screen
        self.form.Invoke(Action(self._target))

    def _target(self):
        from System.Drawing import Point, Size
        from System.Windows.Forms import DataFormats, DragDropEffects, Form, FormBorderStyle, FormStartPosition, Screen
        area = Screen.PrimaryScreen.WorkingArea
        self.place = area.Right - SIZE // 2, area.Bottom - SIZE // 2
        target = self.target = Form()
        target.FormBorderStyle, target.StartPosition = getattr(FormBorderStyle, "None"), FormStartPosition.Manual
        target.Size, target.Location = Size(SIZE, SIZE), Point(area.Right - SIZE, area.Bottom - SIZE)
        target.TopMost = target.AllowDrop = True

        def over(sender, args):
            only_copy = args.AllowedEffect == DragDropEffects.Copy
            args.Effect = DragDropEffects.Copy if only_copy and args.Data.GetDataPresent(DataFormats.FileDrop) else getattr(DragDropEffects, "None")

        def drop(sender, args):
            received.append(sorted(Path(str(path)).name for path in args.Data.GetData(DataFormats.FileDrop)))
        target.DragEnter += over
        target.DragOver += over
        target.DragDrop += drop
        target.Show(self.form)

    def on_screen(self, x, y, ratio):
        from System import Action
        from System.Drawing import Point
        place = []
        self.form.Invoke(Action(lambda: place.append(self.form.webview.PointToScreen(Point(int(x * ratio), int(y * ratio))))))
        return place[0].X, place[0].Y

    def state(self):
        return ""

    def move(self, x, y, pressed):
        self.user32.SetCursorPos(int(x), int(y))
        self.user32.mouse_event(1, 0, 0, 0, 0)

    def button(self, x, y, down):
        self.user32.mouse_event(2 if down else 4, 0, 0, 0, 0)


class OnMac:
    def __init__(self, window):
        import Quartz
        from PyObjCTools import AppHelper
        from webview.platforms.cocoa import BrowserView
        self.quartz, self.native = Quartz, BrowserView.instances[window.uid]
        ready = threading.Event()
        AppHelper.callAfter(lambda: (self._target(), ready.set()))
        ready.wait(10)

    def _target(self):
        import AppKit

        class Target(AppKit.NSView):
            def draggingEntered_(self, info):
                return info.draggingSourceOperationMask() & AppKit.NSDragOperationCopy

            def draggingUpdated_(self, info):
                return info.draggingSourceOperationMask() & AppKit.NSDragOperationCopy

            def performDragOperation_(self, info):
                urls = info.draggingPasteboard().readObjectsForClasses_options_([AppKit.NSURL], None)
                received.append(sorted(Path(url.path()).name for url in urls))
                return True
        screen = AppKit.NSScreen.screens()[0].frame().size
        self.height = screen.height
        self.place = screen.width - 20 - SIZE // 2, screen.height - 100 - SIZE // 2
        frame = ((screen.width - 20 - SIZE, 100), (SIZE, SIZE))
        self.target = AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(frame, 0, AppKit.NSBackingStoreBuffered, False)
        view = Target.alloc().initWithFrame_(((0, 0), (SIZE, SIZE)))
        view.registerForDraggedTypes_([AppKit.NSPasteboardTypeFileURL])
        self.target.setContentView_(view)
        self.target.setLevel_(AppKit.NSFloatingWindowLevel)
        self.target.orderFrontRegardless()
        desktop._raise(self.native.window, self.native.webview)

    def on_screen(self, x, y, ratio):
        frame = self.native.window.frame()
        return frame.origin.x + x, self.height - frame.origin.y - frame.size.height + y

    def state(self):
        """What a Mac makes of the mouse and the window, for when it goes wrong."""
        import AppKit
        frame = self.native.window
        shown = self.quartz.CGWindowListCopyWindowInfo(self.quartz.kCGWindowListOptionOnScreenOnly, 0)
        return {"windows": [(str(each["kCGWindowOwnerName"]), each["kCGWindowLayer"], *map(int, dict(each["kCGWindowBounds"]).values()))
                            for each in shown],
                "mouse": AppKit.NSEvent.mouseLocation(), "buttons": AppKit.NSEvent.pressedMouseButtons(),
                "window": frame.frame(), "screen": AppKit.NSScreen.screens()[0].frame(), "key": frame.isKeyWindow(),
                "active": AppKit.NSApplication.sharedApplication().isActive(), "may post": self.quartz.CGPreflightPostEventAccess()}

    def _send(self, kind, x, y):
        event = self.quartz.CGEventCreateMouseEvent(None, kind, (x, y), self.quartz.kCGMouseButtonLeft)
        self.quartz.CGEventSetIntegerValueField(event, self.quartz.kCGMouseEventClickState, 1)
        self.quartz.CGEventPost(self.quartz.kCGHIDEventTap, event)

    def move(self, x, y, pressed):
        self._send(self.quartz.kCGEventLeftMouseDragged if pressed else self.quartz.kCGEventMouseMoved, x, y)

    def button(self, x, y, down):
        self._send(self.quartz.kCGEventLeftMouseDown if down else self.quartz.kCGEventLeftMouseUp, x, y)


def use_window():
    window = webview.windows[0]
    ask = window.evaluate_js
    try:
        time.sleep(6)
        mouse = (OnWindows if WINDOWS else OnMac)(window)
        time.sleep(3)

        def go(page):
            window.load_url(URL + page)
            time.sleep(3)
            ask("""{
                window.seen = [];
                for (const type of ['pointerdown', 'pointermove', 'pointerup', 'pointercancel', 'dragstart', 'click', 'blur', 'mouseup'])
                    addEventListener(type, (event) => seen.push(`${type} ${Math.round(event.clientX)},${Math.round(event.clientY)} ${event.buttons}`), true);
            }""")

        def middle(selector, number=0):
            x, y, ratio, seen = ask(f"""(() => {{
                const element = document.querySelectorAll({selector!r})[{number}];
                const look = () => {{
                    const {{ left, top, width, height }} = element.getBoundingClientRect();
                    const [x, y] = [left + width / 2, top + height / 2];
                    return [x, y, devicePixelRatio, element.contains(document.elementFromPoint(x, y))];
                }};
                // In a small window the bar at the bottom can be above the photo: then scroll, as you would.
                if (!look()[3]) element.scrollIntoView({{ block: "center", behavior: "instant" }});
                return look();
            }})()""")
            if not seen:
                raise RuntimeError(f"{selector} is not in view: {x}, {y}")
            return mouse.on_screen(x, y, ratio)

        def click(selector, number=0):
            x, y = middle(selector, number)
            mouse.move(x, y, False)
            time.sleep(0.3)
            mouse.button(x, y, True)
            time.sleep(0.1)
            mouse.button(x, y, False)
            time.sleep(1.5)

        def drag(what, selector, number, *names):
            """From this photo to the other window; `names` are the files that must arrive there."""
            received.clear()
            x, y = middle(selector, number)
            to_x, to_y = mouse.place
            mouse.move(x, y, False)
            time.sleep(0.3)
            mouse.button(x, y, True)
            time.sleep(0.2)
            for step in range(1, 31):
                mouse.move(x + (to_x - x) * step / 30, y + (to_y - y) * step / 30, True)
                time.sleep(0.05)
            # A moment above it, as with a hand: the other window must first say that it wants the files.
            for by in (1, 0) * 4:
                mouse.move(to_x + by, to_y, True)
                time.sleep(0.15)
            mouse.button(to_x, to_y, False)
            time.sleep(1.5)
            check(f"{what}: {received}", received == [sorted(names)])
            if received != [sorted(names)]:
                print("from", x, y, "to", to_x, to_y, "the page saw", ask("[...seen.slice(0, 8), '…', ...seen.slice(-4)]"),
                      mouse.state(), flush=True)

        def large():
            return ask("!!document.querySelector('dialog.viewer')")

        go("trips/1")
        drag("a photo of a trip", ".thumb", 1, "21.jpg")
        check("that is not a click", not large())
        click(".thumb", 0)
        check("the next click still arrives", large())
        if not large():
            print("the page saw", ask("seen.slice(-12)"), mouse.state(), flush=True)
        drag("the large photo", "dialog .photo img", 0, "20.jpg")
        check("the large photo stays open, and does not zoom", large() and not ask("!!document.querySelector('.stage.zoomed')"))
        drag("a small photo below the large one", "dialog .film img", 2, "22.jpg")
        go("trips/1?folder=open")  # the address it already has does not load again
        ask("document.querySelectorAll('.photos .select').forEach((box, i) => box.checked !== i < 2 && box.click())")
        drag("two that are selected", ".thumb", 0, "20.jpg", "21.jpg")
        drag("one that is not selected", ".thumb", 2, "22.jpg")
        go(f"photo/{first}")
        drag("comparing with others", "[data-gallery] .thumb", 0, "0.jpg")
        go("review")
        drag("in Review", ".group .thumb", 0, "0.jpg")
    except Exception as error:
        problems.append(repr(error))
    finish()


if __name__ == "__main__":
    watchdog = threading.Timer(200, stuck)
    watchdog.daemon = True
    watchdog.start()
    folder = Path(tempfile.mkdtemp())
    data, photos, trip = folder / "data", folder / "photos é", folder / "trip"
    photos.mkdir()
    trip.mkdir()
    app = create_app(data)
    db = connect(data)
    client = app.test_client()
    load(client)
    for number in range(3):
        save(scene(number), photos / f"{number}.jpg", f"2025-03-02T09:16:0{number}")
        save(scene(20 + number), trip / f"{20 + number}.jpg", f"2025-06-0{number + 1}T10:00:00")
    read(db, data, photos)
    first = photo(db, "0.jpg")["id"]
    client.post("/trips", data={"path": str(trip)})
    client.post("/tutorial/done")
    server = create_server(app, host="127.0.0.1", port=0, threads=8)
    URL = f"http://127.0.0.1:{server.effective_port}/"
    threading.Thread(target=server.run, daemon=True).start()
    if WINDOWS:
        desktop._prepare_windows()
    start = webview.start
    webview.start = lambda **options: start(use_window, **options)
    desktop.open_window(URL, data)
