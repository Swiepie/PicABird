"""Puts the places you chose in the files: the photo and the RAW file that belongs to it. See geotag.py for how."""
import os
import sqlite3
from pathlib import Path

from . import companions, geotag, places, trips
from .language import tr


def _one(path: Path, row: sqlite3.Row) -> str:
    """What went wrong, or nothing."""
    try:
        if row["location"] is None:
            geotag.restore(path)
        else:
            geotag.write(path, row["lat"], row["lng"])
    except geotag.NotPossible:
        return tr("{file}: not possible in this file", file=path.name)
    except FileNotFoundError:
        return tr("{file}: file not found", file=path.name) if row["location"] is not None else ""
    except OSError as error:
        return f"{path.name}: {error.strerror or error}"
    return ""


def _stat(path: Path) -> tuple[float, int] | None:
    try:
        stat = os.stat(path)
    except OSError:
        return None
    return stat.st_mtime, stat.st_size


def _in_trip(db: sqlite3.Connection, number: int, known: dict[int, trips.Contents]) -> list[str]:
    # Nothing may move while we write.
    with trips.lock:
        row = db.execute("SELECT p.*, t.path AS root FROM trip_photos p JOIN trips t ON t.id = p.trip_id WHERE p.id = ?", [number]).fetchone()
        if not row:
            return []
        root = Path(row["root"])
        if row["trip_id"] not in known:
            known[row["trip_id"]] = trips.contents(root)
        path = trips.full(root, row["place"], row["name"])
        problems = [_one(path, row)]
        if stat := _stat(path):
            db.execute("UPDATE trip_photos SET mtime = ?, size = ? WHERE id = ?", [*stat, number])
            db.commit()
        # Also the RAW file that you removed from the album: it is still that photo.
        problems += [_one(trips.full(root, *raw), row) for raw in known[row["trip_id"]].raws.get((row["place"], row["name"]), [])]
    return problems


def _own(db: sqlite3.Connection, number: int, folders: companions.Folders) -> list[str]:
    row = db.execute("SELECT * FROM photos WHERE id = ?", [number]).fetchone()
    if not row or row["trashed"]:
        return []
    if not row["path"]:
        return [tr("{file}: file not found", file=tr("photo"))] if row["location"] is not None else []
    path = Path(row["path"])
    raws = companions.raws(db, row, folders) if path.is_file() else companions.Raws()
    problems = [_one(path, row)]
    if stat := _stat(path):
        db.execute("UPDATE photos SET mtime = ?, size = ? WHERE id = ?", [*stat, number])
        db.commit()
    for raw in raws.sure:
        problems.append(_one(raw, row))
        if stat := _stat(raw):
            db.execute("UPDATE raw_files SET mtime = ?, size = ? WHERE path = ?", [*stat, str(raw)])
            db.commit()
    if row["location"] is not None:
        problems += [tr("{file}: maybe of another photo", file=raw.name) for raw in raws.likely + raws.doubt]
    # Only now, because the place of the camera is in the file again.
    if row["location"] is None and row["place_sha"] is None and places.enabled(db):
        places.read_one(db, row)
        db.commit()
    return problems


def update(db: sqlite3.Connection, photos: list[int], in_trips: list[int]) -> list[str]:
    """Makes the files the same as what the app knows about these photos. Returns what did not work."""
    db.commit()
    known: dict[int, trips.Contents] = {}
    folders = companions.Folders()
    problems = [each for number in in_trips for each in _in_trip(db, number, known)]
    problems += [each for number in photos for each in _own(db, number, folders)]
    return list(dict.fromkeys(filter(None, problems)))
