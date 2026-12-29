"""Where a photo was taken: as the camera or phone stored it in the file, or as you chose it yourself.

What you choose is only in the app; the files never change.
"""
import os
import sqlite3
from pathlib import Path

from . import exif, history
from .db import set_setting, setting

SETTING = "photo_places"
# We look for a place once per file, and again if you edited the photo.
WAITING = "missing = 0 AND trashed IS NULL AND place_sha IS NOT sha AND location IS NULL"


def enabled(db: sqlite3.Connection) -> bool:
    return setting(db, SETTING, "1") == "1"


def switch(db: sqlite3.Connection, on: bool) -> None:
    """Off also forgets the places we read before, but not those you chose yourself."""
    set_setting(db, SETTING, "1" if on else "0")
    if not on:
        db.execute("UPDATE photos SET lat = NULL, lng = NULL, place_sha = NULL WHERE place_sha IS NOT NULL AND location IS NULL")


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
    # You can switch it off, or choose a place yourself, while we are reading.
    db.execute("UPDATE photos SET lat = ?, lng = ?, place_sha = ? WHERE id = ? AND location IS NULL "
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


# What you choose yourself

# The same file in a trip and among your birds: you choose the place once. The day comes first, because that has an index.
SAME = "a.day = b.day AND a.taken = b.taken AND a.size = b.size AND a.hash = b.hash"


def _with_twins(db: sqlite3.Connection, photos: list[int], in_trips: list[int]) -> tuple[list[int], list[int]]:
    def twins(numbers, table, other):
        return [row["id"] for number in numbers for row in db.execute(
            f"SELECT b.id FROM {table} a JOIN {other} b ON {SAME} WHERE a.id = ?", [number])]
    return (list(dict.fromkeys(photos + twins(in_trips, "trip_photos", "photos"))),
            list(dict.fromkeys(in_trips + twins(photos, "photos", "trip_photos"))))


def choose(db: sqlite3.Connection, photos: list[int], in_trips: list[int], place: tuple[str, float, float] | None,
           text: str) -> None:
    """The name and the point for all of these photos. None: again as the file says. `text` is for undo."""
    photos, in_trips = _with_twins(db, photos, in_trips)
    history.remember(db, photos, text, in_trips=in_trips, places=True)
    name, lat, lng = place or (None, None, None)
    db.executemany("UPDATE trip_photos SET location = ?, lat = ?, lng = ? WHERE id = ?",
                   [[name, lat, lng, number] for number in in_trips])
    db.executemany("UPDATE photos SET location = ?, lat = ?, lng = ?, place_sha = NULL WHERE id = ?",
                   [[name, lat, lng, number] for number in photos])
    if not place and enabled(db):
        for number in photos:
            read_one(db, db.execute("SELECT id, sha, path FROM photos WHERE id = ?", [number]).fetchone())


def from_trip(db: sqlite3.Connection, photo_id: int) -> None:
    """A new photo gets the place that you chose for it in a trip."""
    found = db.execute(f"SELECT b.location, b.lat, b.lng FROM photos a JOIN trip_photos b ON {SAME} "
                       "WHERE a.id = ? AND b.location IS NOT NULL", [photo_id]).fetchone()
    if found:
        db.execute("UPDATE photos SET location = ?, lat = ?, lng = ? WHERE id = ?", [*found, photo_id])


def is_point(lat, lng) -> bool:
    return (all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in (lat, lng))
            and -90 <= lat <= 90 and -180 <= lng <= 180)


def label(photo: sqlite3.Row) -> str:
    """The name you gave the place, otherwise the point itself. Empty if there is none."""
    if photo["location"]:
        return photo["location"]
    return f"{photo['lat']:.5f}, {photo['lng']:.5f}" if photo["lat"] is not None and photo["lng"] is not None else ""


def point_in_trip(db: sqlite3.Connection, photo: sqlite3.Row, path: str | Path) -> tuple[float, float] | None:
    """Of a photo in a trip we only look in the file at the moment you want to know."""
    if photo["location"] is not None:
        return photo["lat"], photo["lng"]
    return place_of(path) if enabled(db) else None


def of_trip_photo(db: sqlite3.Connection, photo: sqlite3.Row, path: str | Path) -> str:
    lat, lng = point_in_trip(db, photo, path) or (None, None)
    return label({"location": photo["location"], "lat": lat, "lng": lng})
