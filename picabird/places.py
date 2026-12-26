"""Where a photo was taken, if the camera or phone stored that in the file. For the map."""
import os
import sqlite3
from pathlib import Path

from . import exif
from .db import set_setting, setting

SETTING = "photo_places"
# We look for a place once per file, and again if you edited the photo.
WAITING = "missing = 0 AND trashed IS NULL AND place_sha IS NOT sha"


def enabled(db: sqlite3.Connection) -> bool:
    return setting(db, SETTING, "1") == "1"


def switch(db: sqlite3.Connection, on: bool) -> None:
    """Off also forgets the places we read before."""
    set_setting(db, SETTING, "1" if on else "0")
    if not on:
        db.execute("UPDATE photos SET lat = NULL, lng = NULL, place_sha = NULL WHERE place_sha IS NOT NULL")


def waiting(db: sqlite3.Connection) -> bool:
    return enabled(db) and db.execute(f"SELECT 1 FROM photos WHERE {WAITING} LIMIT 1").fetchone() is not None


def run(db: sqlite3.Connection, progress=lambda done, total: None) -> int:
    """Reads the places that we have not looked for yet. Returns how many photos have one."""
    found = 0
    if not enabled(db):
        return found
    rows = db.execute(f"SELECT id, sha, path FROM photos WHERE {WAITING}").fetchall()
    for index, row in enumerate(rows, 1):
        progress(index, len(rows))
        found += read_one(db, row)
        db.commit()
    return found


def read_one(db: sqlite3.Connection, photo: sqlite3.Row) -> bool:
    if not os.path.isfile(photo["path"]):
        return False  # for example an unplugged disk: next time
    lat, lng = place_of(photo["path"]) or (None, None)
    # You can switch it off while we are reading.
    db.execute("UPDATE photos SET lat = ?, lng = ?, place_sha = ? WHERE id = ? "
               "AND NOT EXISTS (SELECT 1 FROM settings WHERE key = ? AND value = '0')",
               [lat, lng, photo["sha"], photo["id"], SETTING])
    return lat is not None


def place_of(path: str | Path) -> tuple[float, float] | None:
    """Latitude and longitude. Only reads the data in the file, not the photo itself."""
    try:
        return _decimal(*exif.read(path, exif.GPS))
    except Exception:  # every library has its own errors, and a photo without a place is fine too
        return None


def _decimal(tags) -> tuple[float, float] | None:
    if str(tags.get(9, "A")).strip("\0 ") == "V":  # the camera itself says it did not know
        return None
    result = []
    for name, value, plus, minus, most in ((1, 2, "N", "S", 90), (3, 4, "E", "W", 180)):
        side = str(tags.get(name, "")).strip("\0 ").upper()
        degrees = sum(float(part) / 60 ** power for power, part in enumerate(tags[value]))
        if side not in (plus, minus) or not 0 <= degrees <= most:  # also if it is not a number
            return None
        result.append(round(-degrees if side == minus else degrees, 6))
    return (result[0], result[1]) if any(result) else None  # 0, 0 is a camera without reception
