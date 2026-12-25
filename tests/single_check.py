"""Opens the built app more than once: only one may be running. Runs on GitHub, on Windows and Mac.

Usage: python tests/single_check.py <app> <copy of the app>
"""
import os
import subprocess
import sys
import time

from pickabird import single

URL, PORT = "http://127.0.0.1:5050/", 5050
app, copy = map(os.path.abspath, sys.argv[1:])
problems = []


def wait_for(what, test, seconds=60):
    for _ in range(seconds * 2):
        if test():
            print("ok:", what, flush=True)
            return
        time.sleep(0.5)
    print("FAILED:", what, single._ask(URL), single._listeners(PORT), flush=True)
    problems.append(what)


def mode():
    return (single._ask(URL) or {}).get("mode")


def finished(processes):
    return [process.poll() for process in processes].count(None) == 1


def minimised(value=None):
    """Puts the window in the taskbar or the Dock, or checks whether it is there. Only visible from outside on Windows."""
    import ctypes
    handle = ctypes.windll.user32.FindWindowW(None, "PickABird")
    if value:
        ctypes.windll.user32.ShowWindow(handle, 6)
    return bool(ctypes.windll.user32.IsIconic(handle))


# 1. Opening three times at once gives one app.
three = [subprocess.Popen([app]) for _ in range(3)]
wait_for("the app has a window", lambda: mode() == "window")
wait_for("one of the three is left", lambda: finished(three))
# 2. Opening it again brings the window to the front.
if sys.platform == "win32":
    minimised(True)
    wait_for("window is in the taskbar", minimised)
    subprocess.Popen([app]).wait(60)
    wait_for("window is open again", lambda: not minimised())
else:
    print("opening again ends with", subprocess.Popen([app]).wait(60))
wait_for("still one", lambda: finished(three) and len(single._listeners(PORT)) == 1)
# 3. The same app from another folder, such as a new download, replaces it.
newer = subprocess.Popen([copy])
wait_for("the first has stopped", lambda: all(process.poll() is not None for process in three))
wait_for("the new download has a window", lambda: mode() == "window" and newer.poll() is None)
newer.kill()
sys.exit(bool(problems))
