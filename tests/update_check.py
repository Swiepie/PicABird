"""Updates the built app with the button, with a fake GitHub. Runs on GitHub, on Windows and Mac.

Usage: python tests/update_check.py <app> (PickABird.exe or PickABird.app)
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from functools import partial
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

from pickabird import single, update
from pickabird.db import data_dir

URL, PORT = "http://127.0.0.1:5050/", 5050
MAC = sys.platform == "darwin"
built = Path(sys.argv[1]).resolve()
work = Path(tempfile.mkdtemp()).resolve()


def wait_for(what, test, seconds=120):
    for _ in range(seconds * 2):
        if test():
            print("ok:", what, flush=True)
            return
        time.sleep(0.5)
    print("FAILED:", what, single._ask(URL), programs(), flush=True)
    for name in (update.RESULT, "window-error.txt"):
        if (data_dir() / name).exists():
            print(name, (data_dir() / name).read_text("utf-8"), flush=True)
    sys.exit(1)


def programs():
    """Where the app runs from."""
    if MAC:
        return [subprocess.run(["ps", "-o", "comm=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
                for pid in single._listeners(PORT)]
    return [subprocess.run(["powershell", "-c", f"[Console]::OutputEncoding=[Text.Encoding]::UTF8; (Get-Process -Id {pid}).Path"],
                           capture_output=True, encoding="utf-8").stdout.strip() for pid in single._listeners(PORT)]


def open_window():
    return (single._ask(URL) or {}).get("mode") == "window"


def ask(page, body=None):
    with urllib.request.urlopen(URL + page, body, timeout=60) as answer:
        return answer.read().decode()


# 1. A newer version, on a fake GitHub.
source = built if MAC else built.parent
new = work / "build" / source.name
new.parent.mkdir()
shutil.copytree(source, new, symlinks=True)
marker, = {path.resolve() for path in new.rglob("version.json")}
marker.write_text(json.dumps({"number": 999999, "day": "2030-01-01"}), "utf-8")
site = work / "site"
site.mkdir()
name = update.FILES[sys.platform]
if MAC:
    subprocess.run(["ditto", "-c", "-k", "--keepParent", str(new), str(site / name)], check=True)
else:
    shutil.make_archive(str(site / name.removesuffix(".zip")), "zip", new.parent, new.name)
server = HTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(site)))
address = f"http://127.0.0.1:{server.server_port}/"
threading.Thread(target=server.serve_forever, daemon=True).start()
(site / "latest").write_text(json.dumps({"tag_name": "v999999", "body": "A test", "assets": [{
    "name": name, "url": address + name, "size": (site / name).stat().st_size,
    "digest": "sha256:" + hashlib.sha256((site / name).read_bytes()).hexdigest()}]}))

# 2. The app of now, in a folder with a file of your own next to it.
home = work / "my apps é"
home.mkdir()
if MAC:
    app = home / "PickABird.app"
    shutil.copytree(built, app, symlinks=True)
    # As after downloading and "Open Anyway": macOS then runs it from a temporary copy.
    subprocess.run(["xattr", "-w", "com.apple.quarantine", "00c3;00000000;Safari;", str(app)], check=True)
    own = home / "foto.jpg"
    command = ["open", "-n", "--env", f"PICKABIRD_UPDATE={address}latest", str(app)]
else:
    shutil.copytree(built.parent, home / "PickABird")
    app = home / "PickABird" / "PickABird.exe"
    own = app.with_name("foto.jpg")
    command = [str(app)]
own.write_text("mine")
subprocess.Popen(command, env={**os.environ, "PICKABIRD_UPDATE": address + "latest"})
wait_for("the app has a window", open_window)
print("runs from", programs(), flush=True)
if MAC:
    wait_for("macOS runs a temporary copy", lambda: "/AppTranslocation/" in programs()[0], 1)
time.sleep(5)

# 3. The button.
print(ask("settings/version/check", b""), flush=True)
begin = time.monotonic()
print(ask("settings/version", b""), flush=True)


def updated():
    try:
        return "999999" in ask("settings")
    except OSError:
        return False


def message():
    try:
        return json.loads(ask("data/task"))
    except (OSError, ValueError):
        return "closed"


for _ in range(20):
    print(message(), flush=True)
    if message() == "closed":
        break
    time.sleep(1)
wait_for("the new version is running", updated)
print(f"after {time.monotonic() - begin:.0f} seconds", flush=True)
wait_for("with a window", open_window)
where = [Path(path) for path in programs()]
print("runs from", where, flush=True)
wait_for("in the place of the old one", lambda: any(app.samefile(folder) for path in where for folder in (path, *path.parents)), 1)
wait_for("everything is cleaned up", lambda: not (data_dir() / update.FOLDER).exists() and not list(home.rglob("*.old")))
wait_for("your own file is still there", lambda: own.read_text() == "mine", 1)
if MAC:
    quarantined = subprocess.run(["xattr", str(app)], capture_output=True, text=True).stdout
    wait_for("macOS does not block the new one", lambda: "quarantine" not in quarantined, 1)
for pid in single._listeners(PORT):
    os.kill(pid, 15)
