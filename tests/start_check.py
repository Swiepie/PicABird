"""Films how the app opens, twice, after dark was chosen. Nothing may be white then, and the bird must be there for
at least half a second. Runs on GitHub, on a computer set to light."""
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageGrab

ROOT = Path(__file__).parent.parent
SECONDS = 9
PORT = "5077"
problems = []


def check(what: str, good: bool) -> None:
    print("ok:" if good else "ERROR:", what, flush=True)
    if not good:
        problems.append(what)


def choose_dark() -> None:
    """The app itself, where someone chooses dark and closes the window."""
    sys.path.insert(0, str(ROOT))
    import webview

    import run
    from picabird import desktop

    def use():
        time.sleep(8)
        window = webview.windows[0]
        window.load_url(run.URL + "settings")
        time.sleep(4)
        for _ in range(20):  # a busy computer sometimes needs longer
            if window.evaluate_js("Boolean(document.querySelector('[data-theme-choice=dark]'))"):
                break
            time.sleep(1)
        window.evaluate_js("document.querySelector('[data-theme-choice=dark]').click()")
        time.sleep(2)
        print("chosen:", window.evaluate_js("localStorage.getItem('theme') + ' ' + localStorage.getItem('opening-dark')"), flush=True)
        desktop.close()
    threading.Timer(60, lambda: os._exit(3)).start()
    start = webview.start
    webview.start = lambda **options: start(use, **options)
    run.main()
    os._exit(0)


def grab() -> Image.Image:
    if sys.platform != "darwin":
        return ImageGrab.grab().convert("RGB")
    import Quartz  # ImageGrab starts a program for every picture, which is too slow here
    shot = Quartz.CGDisplayCreateImage(Quartz.CGMainDisplayID())
    size = Quartz.CGImageGetWidth(shot), Quartz.CGImageGetHeight(shot)
    data = Quartz.CGDataProviderCopyData(Quartz.CGImageGetDataProvider(shot))
    return Image.frombuffer("RGB", size, bytes(data), "raw", "BGRX", Quartz.CGImageGetBytesPerRow(shot), 1)


def film(app: list[str], env: dict, name: str) -> list:
    """(second, second of the picture before it, picture) for every change, from just before the start."""
    frames, last, before = [], None, 0.0
    grab()
    begin = time.monotonic()
    running = subprocess.Popen(app, env=env, cwd=ROOT)
    while (now := time.monotonic() - begin) < SECONDS:
        picture = grab()
        picture = picture.resize((640, 640 * picture.height // picture.width), Image.Resampling.NEAREST)
        frames.append((now, picture))
        time.sleep(0.005)
    running.kill()
    running.wait()
    # Every picture that differs from the one before, on one sheet.
    different = []
    for now, picture in frames:
        if last is None or last.tobytes() != picture.tobytes():
            different.append((now, before, picture))
            last = picture
        before = now
    print(name, len(frames), "pictures,", len(different), "different", flush=True)
    shown = different[:60]
    sheet = Image.new("RGB", (6 * 330, (len(shown) + 5) // 6 * (330 * shown[0][2].height // 640)))
    pen = ImageDraw.Draw(sheet)
    for number, (now, _, picture) in enumerate(shown):
        small = picture.resize((325, 325 * picture.height // 640))
        x, y = number % 6 * 330, number // 6 * (330 * picture.height // 640)
        sheet.paste(small, (x, y))
        pen.text((x + 4, y + 4), f"{now:.2f}", fill="red")
    sheet.save(f"start-{name}.png")
    return different


def parts(picture: Image.Image) -> tuple[float, float]:
    """How much of the screen is the sky behind the bird, and how much is white."""
    picture = picture.resize((160, 160 * picture.height // picture.width), Image.Resampling.NEAREST)
    pixels = list(zip(*[iter(picture.tobytes())] * 3))
    sky = sum(abs(r - 135) < 25 and abs(g - 208) < 25 and b > 225 for r, g, b in pixels) / len(pixels)
    white = sum(min(pixel) > 225 for pixel in pixels) / len(pixels)
    return sky, white


def cover_screen():
    """Something black over whatever is open there. Behind something white you would not see the window turn white."""
    return cover_mac() if sys.platform == "darwin" else cover_windows()


def cover_mac():
    import AppKit
    AppKit.NSApplication.sharedApplication().setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)
    cover = AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        AppKit.NSScreen.screens()[0].frame(), AppKit.NSWindowStyleMaskBorderless, AppKit.NSBackingStoreBuffered, False)
    cover.setBackgroundColor_(AppKit.NSColor.blackColor())

    def to_front():
        cover.orderFrontRegardless()
        AppKit.NSRunLoop.currentRunLoop().runUntilDate_(AppKit.NSDate.dateWithTimeIntervalSinceNow_(1))
    return to_front


def cover_windows():
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32")
    user32.CreateWindowExW.restype = wintypes.HWND
    width, height = ImageGrab.grab().size
    # A black rectangle that never becomes active.
    cover = wintypes.HWND(user32.CreateWindowExW(0x8000080, "Static", None, 0x90000004, 0, 0, width, height,
                                                 None, None, None, None))

    def to_front():
        for layer in (-1, -2):  # above everything, and then an ordinary window again
            user32.SetWindowPos(cover, wintypes.HWND(layer), 0, 0, 0, 0, 0x53)
        message = wintypes.MSG()
        end = time.monotonic() + 1
        while time.monotonic() < end:
            while user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
                user32.DispatchMessageW(ctypes.byref(message))
            time.sleep(0.02)
    return to_front


def main() -> None:
    env = {**os.environ, "PICABIRD_DATA": tempfile.mkdtemp(), "PICABIRD_PORT": PORT}
    print("dark:", subprocess.run([sys.executable, "-m", "tests.start_check", "dark"], env=env, cwd=ROOT).returncode)
    print((Path(env["PICABIRD_DATA"]) / "window.json").read_text(), flush=True)
    cover = cover_screen()
    for name in ("one", "two"):
        time.sleep(2)
        cover()  # again, because closing the app brings another one to the front
        changes = film([sys.executable, "run.py"], env, name)
        seen = [(now, *parts(picture)) for now, _, picture in changes]
        for now, sky, white in seen:
            print(f"{now:6.2f}  sky {sky:.3f} white {white:.3f}", flush=True)
        no_sky = seen[0][1]
        usual = max(seen[0][2], seen[-1][2])  # the screen before, or with the app; the taskbar can come and go
        check(f"{name}: a white window would stand out", usual < 0.2)
        check(f"{name}: nothing white", max(white for _, _, white in seen) < usual + 0.03)
        with_bird = [now for now, sky, _ in seen if sky > no_sky + 0.005]
        if sys.platform == "darwin":  # Windows on GitHub is set to show no animations
            check(f"{name}: it moves", len(with_bird) > 1)
        gone = [now for now, sky, _ in seen if with_bird and now > with_bird[-1]]
        # The bird can come right after the picture before the first one that shows it, so count from there. There are only
        # about twenty pictures a second, and from the first one that shows it, half a second can look a little shorter.
        came = next((before for now, before, _ in changes if with_bird and now == with_bird[0]), 0)
        print(f"{name}: the bird came after {came:.3f}, was seen from {with_bird[:1]} and was gone at {gone[:1]}", flush=True)
        check(f"{name}: the bird is there for at least half a second", bool(gone) and gone[0] - came >= 0.5)
    print("problems:", problems, flush=True)
    sys.exit(bool(problems))


if __name__ == "__main__":
    choose_dark() if sys.argv[1:] else main()
