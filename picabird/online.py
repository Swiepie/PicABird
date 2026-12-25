"""Downloads your own photos from the sightings website, gently in the background.

The photo itself goes into `online-photos`, a small image into `online`.
"""
import io
import os
import sqlite3
import ssl
import threading
import traceback
import urllib.error
import urllib.request
from functools import cache
from pathlib import Path
from urllib.parse import urlsplit

import certifi
from PIL import UnidentifiedImageError

from . import legacy, match, organise
from .db import connect, set_setting, setting
from .images import analyse
from .jobs import Job, Stopped
from .language import tr, trn

PAUSE = 1.0              # seconds between two photos, so as not to burden the site
MAX_BYTES = 40_000_000
BATCH = 25               # after that we check again what comes first
FOLDER = "online-photos"


def folder(data: Path) -> Path:
    return legacy.inside(data, FOLDER)


def image_url(link: str, photo_id: int) -> str:
    return f"https://{urlsplit(link).hostname}/media/photo/{photo_id}.jpg"


@cache
def trusted() -> ssl.SSLContext:
    """The certificates of the computer, supplemented with those of certifi.

    Otherwise the app finds none on a Mac, and then trusts no site at all.
    """
    context = ssl.create_default_context()
    context.load_verify_locations(certifi.where())
    return context


def explain(error: Exception) -> str:
    """What went wrong, including the real error so that you can pass it on."""
    cause = getattr(error, "reason", None) if isinstance(error, urllib.error.URLError) else error
    if isinstance(error, urllib.error.HTTPError):
        return tr("The site answers with error {code}.", code=error.code)
    if isinstance(error, UnidentifiedImageError):
        return tr("The site sends back something other than a photo.")
    if isinstance(cause, ssl.SSLError):
        return tr("The secure connection to the site fails ({cause}).", cause=cause)
    return tr("The site cannot be reached ({cause}).", cause=cause)


def download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "picabird/1.0"})
    with urllib.request.urlopen(request, timeout=30, context=trusted()) as response:
        return response.read(MAX_BYTES)


def pending(db: sqlite3.Connection, data: Path) -> list[sqlite3.Row]:
    """What we do not have yet. First the days with photos on the computer."""
    here = {path.stem for path in folder(data).glob("*.jpg")}
    rows = db.execute(
        "SELECT o.id, o.link, s.day IN (SELECT day FROM photos WHERE day IS NOT NULL) AS near "
        "FROM online_photos o JOIN sightings s ON s.id = o.sighting_id "
        "WHERE o.removed = 0 ORDER BY near DESC, s.day DESC, o.id").fetchall()
    return [row for row in rows if str(row["id"]) not in here]


def store(db: sqlite3.Connection, data: Path, photo_id: int, raw: bytes) -> None:
    info = analyse(io.BytesIO(raw), data / "online" / f"{photo_id}.jpg")
    # The real name only at the end, so there is never half a photo.
    half = folder(data) / f"{photo_id}.part"
    half.write_bytes(raw)
    os.replace(half, folder(data) / f"{photo_id}.jpg")
    db.execute("UPDATE online_photos SET hash=?, look=? WHERE id=?", [info["hash"], info["look"], photo_id])
    db.commit()


class Downloader:
    """Runs alongside the ordinary tasks, so you can use the app in the meantime."""

    def __init__(self, folder: Path, job: Job, allowed: bool, get=download, pause: float = PAUSE):
        self.folder, self.job, self.allowed = folder, job, allowed
        self.get, self.pause = get, pause
        self.lock = threading.Lock()
        self.stopping = threading.Event()
        self.thread: threading.Thread | None = None
        self.problem = ""

    @property
    def running(self) -> bool:
        return self.thread is not None and self.thread.is_alive() and not self.stopping.is_set()

    def start(self, db: sqlite3.Connection) -> None:
        """Does nothing if a download is already running, or if you paused it."""
        if not self.allowed or setting(db, "download", "1") != "1":
            return
        with self.lock:
            if self.running:
                return
            if self.thread:
                self.thread.join()
            self.stopping.clear()
            self.problem = ""
            self.thread = threading.Thread(target=self._run, daemon=True)
            self.thread.start()

    def switch(self, db: sqlite3.Connection, on: bool) -> None:
        set_setting(db, "download", "1" if on else "0")
        db.commit()
        if on:
            self.start(db)
        else:
            self.stopping.set()

    def _run(self) -> None:
        db = connect(self.folder)
        try:
            self._everything(db)
        except Stopped as stop:
            self.problem = str(stop)
        except Exception as error:
            traceback.print_exc()
            self.problem = tr("Something went wrong: {problem}", problem=f"{type(error).__name__}: {error}")
        finally:
            db.close()

    def _everything(self, db: sqlite3.Connection) -> None:
        failed: set[int] = set()
        in_a_row, reason = 0, ""
        compare = False
        try:
            while rows := [row for row in pending(db, self.folder) if row["id"] not in failed][:BATCH]:
                if compare and not rows[0]["near"]:
                    self._compare()  # everything from the days with photos is in
                    compare = False
                for row in rows:
                    if self.stopping.is_set():
                        return
                    try:
                        store(db, self.folder, row["id"], self.get(image_url(row["link"], row["id"])))
                        in_a_row = 0
                        compare = True
                    except (OSError, ValueError) as error:
                        code = getattr(error, "code", None)
                        if code in (403, 429):
                            raise Stopped(tr("The site refuses for now ({code}). Try again later.", code=code)) from error
                        failed.add(row["id"])
                        reason = explain(error)
                        # A photo that was deleted online says nothing about the next one.
                        in_a_row = 0 if code in (404, 410) else in_a_row + 1
                        if in_a_row == 5:
                            raise Stopped(f"{tr('Five photos in a row failed.')} {explain(error)}") from error
                    self.stopping.wait(self.pause)
        finally:
            # Even after an interruption we use what is already in.
            if compare:
                self._compare()
        if failed:
            self.problem = f"{trn(len(failed), '{count} photo failed.', '{count} photos failed.')} {reason}"

    def _compare(self) -> None:
        """Looks for the originals on the computer, as soon as no other task is running."""
        def work(db, progress):
            linked = match.link_online(db)
            db.commit()
            moved = organise.tidy(db, self.folder, progress=progress).text()
            found = trn(linked, "{count} online photo found on your computer.",
                        "{count} online photos found on your computer.")
            return f"{found} {moved}".strip()
        while not self.job.start(tr("Comparing online photos"), work):
            if self.stopping.wait(1):
                return
