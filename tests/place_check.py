"""Opens the window, moves and closes it, and checks that it comes back in the same place. Runs on GitHub."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path


def once(data: Path, step: str) -> None:
    import webview

    from pickabird import desktop

    def read():
        return (desktop._place_from_windows if sys.platform == "win32" else desktop._place_from_mac)(window().native)

    def window():
        return webview.windows[0]

    def on_screen(action):
        """From the window itself, because nothing else may touch it."""
        if sys.platform == "win32":
            from System import Action
            window().native.Invoke(Action(action))
        else:
            from PyObjCTools import AppHelper
            AppHelper.callAfter(action)
        time.sleep(1.5)

    def use():
        time.sleep(4)
        found = []
        on_screen(lambda: found.append(read()))
        if step == "move":
            window().resize(700, 560)
            window().move(60, 90)
            time.sleep(1)
            found.clear()
            on_screen(lambda: found.append(read()))
        if step == "maximize":
            window().maximize()
        (data / f"{step}.json").write_text(json.dumps(found[0]))
        time.sleep(1)
        window().destroy() if sys.platform == "win32" else on_screen(lambda: window().native.performClose_(None))

    threading.Timer(60, lambda: os._exit(3)).start()
    start = webview.start
    webview.start = lambda **options: start(use, **options)
    (data / "empty.html").write_text("<title>PickABird</title>")
    desktop.open_window((data / "empty.html").as_uri(), data)
    os._exit(0)


def main() -> None:
    data = Path(tempfile.mkdtemp())
    seen = {}
    for step in ("first", "move", "again", "maximize", "full"):
        subprocess.run([sys.executable, "-m", "tests.place_check", str(data), step], check=True)
        seen[step] = json.loads((data / f"{step}.json").read_text())
        print(step, seen[step], "saved:", (data / "window.json").read_text(), flush=True)
    assert seen["again"] == seen["move"] != seen["first"], "not in the same place"
    if sys.platform == "win32":
        assert seen["full"] == {**seen["move"], "maximized": True}, "not maximised"
    # A screen that is no longer there: then simply in the middle of this screen.
    (data / "window.json").write_text(json.dumps({**seen["move"], "x": 90000, "y": 90000, "maximized": False}))
    subprocess.run([sys.executable, "-m", "tests.place_check", str(data), "gone"], check=True)
    gone = json.loads((data / "gone.json").read_text())
    print("gone", gone)
    assert gone["width"] == seen["first"]["width"] and gone["x"] < 5000 and gone["y"] < 5000, "out of view"


if __name__ == "__main__":
    once(Path(sys.argv[1]), sys.argv[2]) if len(sys.argv) > 1 else main()
