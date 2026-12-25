"""Reads in a photo through the running app, and checks that recognition works too. Runs on GitHub."""
import json
import os
import shutil
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from contextlib import closing
from pathlib import Path

from helpers import CSV, KML, save, save_raw, scene

from picabird.db import connect, data_dir

URL = "http://127.0.0.1:5050/data"


def post(page: str, **fields) -> None:
    urllib.request.urlopen(URL + page, urllib.parse.urlencode(fields).encode()).close()


folder = tempfile.mkdtemp()
save(scene(2), f"{folder}/away.jpg", "2025-03-03T09:16:00")
save(scene(1), f"{folder}/photo.jpg", "2025-03-02T09:16:00")
shutil.copy(Path(__file__).parent / "phone.heic", folder)
save_raw(scene(3), f"{folder}/camera.dng", "2025-03-05T09:16:00")
post("/folder", path=folder)
post("/scan")
for _ in range(60):
    state = json.load(urllib.request.urlopen(URL + "/task"))
    if not state["running"]:
        break
    time.sleep(1)
print(state["message"])
recognised = "recognition looked at 4 photos" in state["message"]

# Can the built app read HEIC and RAW files?
with closing(connect(data_dir())) as db:
    others = db.execute("SELECT id, path FROM photos WHERE path LIKE '%.heic' OR path LIKE '%.dng'").fetchall()
shown = len(others) == 2
for photo in others:
    with urllib.request.urlopen(URL.replace("data", f"image/{photo['id']}?large=1")) as answer:
        shown = shown and answer.headers["Content-Type"] == "image/jpeg" and len(answer.read()) > 10_000
print("HEIC and RAW:", shown)

# Can the built app move a photo to the bin?
with closing(connect(data_dir())) as db:
    away = db.execute("SELECT id, path FROM photos WHERE day = '2025-03-03' AND missing = 0").fetchone()
urllib.request.urlopen(URL.replace("data", "photos/delete"), f"photo={away['id']}".encode()).close()
with closing(connect(data_dir())) as db:
    trashed = db.execute("SELECT trashed FROM photos WHERE id = ?", [away["id"]]).fetchone()[0]
print("bin:", trashed)
deleted = trashed == away["path"] and not os.path.exists(trashed)


def upload(name: str, text: str) -> bytes:
    return (f'--border\r\nContent-Disposition: form-data; name="{name}"; filename="{name}"\r\n\r\n{text}\r\n').encode()


# Can the built app reach a secure site? GitHub does not know the photo, so the answer is 404.
post("/online", action="off")
body = b"".join(upload(name, text) for name, text in (("csv", CSV), ("kml", KML))) + b"--border--\r\n"
urllib.request.urlopen(urllib.request.Request(
    URL + "/export", body, {"Content-Type": "multipart/form-data; boundary=border"})).close()
with closing(connect(data_dir())) as db:
    db.execute("UPDATE online_photos SET link = 'https://github.com/photos/501/'")
    db.commit()
post("/online", action="on")
for _ in range(60):
    state = json.load(urllib.request.urlopen(URL + "/online"))
    if state["problem"]:
        break
    time.sleep(1)
print(state)
sys.exit(not recognised or not shown or not deleted or not any(code in state["problem"] for code in ("403", "404")))
