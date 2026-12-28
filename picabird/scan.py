"""Reads in photo folders, and recognises photos that were moved or edited.

A camera often saves a RAW file next to the JPG. That is one photo, so the RAW file is not added separately.
"""
import hashlib
import os
import sqlite3
import unicodedata
from pathlib import Path

from . import formats, legacy
from .images import analyse, distance

SAME_PICTURE = 60         # of the 256 bits; generous, because editing changes the photo


# The folders the app itself puts photos in.
OWN = {name for new in ("birds", "skipped", "set aside") for name in (new, legacy.OLD[new])}


def in_own_folder(path: Path) -> bool:
    return path.parent.name.lower() in OWN


def find_photos(folder: Path, skip: Path):
    for root, dirs, files in os.walk(folder):
        # Not in the bin of a disk either.
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d.upper() != "$RECYCLE.BIN"
                         and not d.lower().endswith(formats.PACKAGES)
                         and Path(root, d).resolve() != skip)
        for name in sorted(files):
            path = Path(root, name)
            if name.startswith(".") or not name.lower().endswith(formats.READABLE):
                continue
            if not name.lower().endswith(formats.BY_HAND) or in_own_folder(path):
                yield path


def _without_kind(path) -> str:
    """The same for a JPG and its RAW file."""
    return unicodedata.normalize("NFC", os.path.splitext(str(path))[0]).lower()


# The file of a photo is there, or you deleted the photo.
KNOWN = "(missing = 0 OR trashed IS NOT NULL)"


def _pictures(db: sqlite3.Connection, work: list[Path]) -> set[str]:
    """Where the photos are and were that a RAW file can belong to."""
    found = {_without_kind(path) for path in work if not formats.is_raw(path)}
    for row in db.execute(f"SELECT path, orig_path, trashed FROM photos WHERE {KNOWN}"):
        found.update(_without_kind(path) for path in row if path and not formats.is_raw(path))
    return found


def _belongs(db: sqlite3.Connection, path: Path, pictures: set[str]) -> bool:
    """Does this RAW file belong to a photo we already have?"""
    if db.execute("SELECT 1 FROM photos WHERE path = ?", [str(path)]).fetchone():
        return False  # a photo of its own
    beside = _without_kind(path) in pictures
    if beside and not in_own_folder(path):
        return True
    stat = path.stat()
    seen = db.execute(f"SELECT photo_id, photo_id IN (SELECT id FROM photos WHERE {KNOWN}) AS there FROM raw_files "
                      "WHERE path = ? AND mtime = ? AND size = ?", [str(path), stat.st_mtime, stat.st_size]).fetchone()
    if seen and (seen["there"] or beside and seen["photo_id"] is None):
        return True
    # In our own folders a RAW file can be another photo of the same bird and day.
    if not beside or db.execute("SELECT 1 FROM photos WHERE sha = ?", [file_sha(path)]).fetchone():
        return False
    _remember_raw(db, path, stat, None)
    return True


def _remember_raw(db: sqlite3.Connection, path: Path, stat: os.stat_result, photo_id: int | None) -> None:
    # If we knew it already, for example before you edited it, we keep knowing which photo it belongs to.
    db.execute("INSERT INTO raw_files (path, mtime, size, photo_id) VALUES (?, ?, ?, ?) ON CONFLICT (path) DO UPDATE SET "
               "mtime = excluded.mtime, size = excluded.size, photo_id = COALESCE(excluded.photo_id, photo_id)",
               [str(path), stat.st_mtime, stat.st_size, photo_id])


def _same_moment(db: sqlite3.Connection, info: dict) -> int | None:
    """The photo that this RAW file is the original of, also if it has another name or place by now."""
    rows = db.execute(f"SELECT id, hash, path, trashed FROM photos WHERE taken = ? AND {KNOWN}", [info["taken"]]).fetchall()
    near = [(distance(row["hash"], info["hash"]), row["id"]) for row in rows
            if not formats.is_raw(row["trashed"] or row["path"])]
    return min(near)[1] if near and min(near)[0] <= SAME_PICTURE else None


def file_sha(path: Path) -> str:
    with open(path, "rb") as handle:
        return hashlib.file_digest(handle, "sha1").hexdigest()


def bring_back(db: sqlite3.Connection, photo_id: int) -> None:
    """A photo that is back from the bin is where it was again, with its bird."""
    db.execute("UPDATE online_photos SET removed = 0 WHERE id = (SELECT online_id FROM photos WHERE id = ?)", [photo_id])
    db.execute("UPDATE photos SET trashed = NULL WHERE id = ?", [photo_id])


def add_file(db: sqlite3.Connection, data: Path, path: Path, chosen: bool = False) -> tuple[int, bool]:
    """Takes in one photo. Returns the id and whether the photo is new.

    `chosen`: you add it yourself, so a photo you deleted before comes back too.
    """
    stat = path.stat()
    at_path = db.execute("SELECT * FROM photos WHERE path = ?", [str(path)]).fetchone()
    if at_path and (at_path["mtime"], at_path["size"]) == (stat.st_mtime, stat.st_size):
        db.execute("UPDATE photos SET missing = 0 WHERE id = ?", [at_path["id"]])
        return at_path["id"], False

    sha = file_sha(path)
    place = [str(path), stat.st_mtime, stat.st_size]
    same = db.execute("SELECT * FROM photos WHERE sha = ?", [sha]).fetchone()
    if same and same["trashed"] is not None:
        if not chosen and same["trashed"] != str(path):
            return same["id"], False  # a copy of what you deleted
        bring_back(db, same["id"])
    if same:
        # Moved: follow the photo. We leave a second copy alone.
        if same["path"] == str(path) or not os.path.exists(same["path"]):
            db.execute("UPDATE photos SET path=?, mtime=?, size=?, missing=0 WHERE id=?", [*place, same["id"]])
        if not (data / "thumbs" / f"{sha}.jpg").exists():  # known from another computer
            analyse(path, data / "thumbs" / f"{sha}.jpg")
        return same["id"], False

    info = analyse(path, data / "thumbs" / f"{sha}.jpg")
    twin = _same_moment(db, info) if formats.is_raw(path) and not chosen and not at_path else None
    if twin:
        _remember_raw(db, path, stat, twin)
        (data / "thumbs" / f"{sha}.jpg").unlink(missing_ok=True)
        return twin, False
    columns = list(info)
    if at_path and at_path["taken"] == info["taken"] and distance(at_path["hash"], info["hash"]) <= SAME_PICTURE:
        # The same photo, edited in the meantime: the bird stays.
        db.execute(f"UPDATE photos SET sha=?, mtime=?, size=?, missing=0, embedding=NULL, area=NULL, bird=NULL, sharp=NULL, "
                   f"{', '.join(c + '=?' for c in columns)} WHERE id=?", [sha, *place[1:], *info.values(), at_path["id"]])
        return at_path["id"], False
    if at_path:
        db.execute("UPDATE photos SET path = '', missing = 1 WHERE id = ?", [at_path["id"]])
    cursor = db.execute(
        f"INSERT INTO photos (sha, path, mtime, size, {', '.join(columns)}) VALUES (?,?,?,?{',?' * len(columns)})",
        [sha, *place, *info.values()])
    return cursor.lastrowid, True


def scan(db: sqlite3.Connection, data: Path, folders: list[str], progress) -> dict:
    result = {"new": 0, "total": 0, "failed": [], "offline": []}
    skip = data.resolve()
    work: list[Path] = []
    scanned = []
    for folder in folders:
        if os.path.isdir(folder):
            scanned.append(folder)
            work += find_photos(Path(folder), skip)
        else:
            # For example an unplugged disk: the photos simply stay known.
            result["offline"].append(folder)
    # Photos from an album stay in the folder of their trip. We only look at the ones we already have.
    trips = [row["path"] for row in db.execute("SELECT path FROM trips") if os.path.isdir(row["path"])]
    here = set(work)
    for row in db.execute("SELECT path FROM photos WHERE missing = 0 AND path != ''"):
        path = Path(row["path"])
        if path not in here and any(path.is_relative_to(trip) for trip in trips) and path.is_file():
            work.append(path)
    scanned += trips
    work.sort(key=formats.is_raw)  # the RAW files last, because then we know which photo they belong to
    pictures = None
    for index, path in enumerate(work, 1):
        progress(index, len(work))
        try:
            if formats.is_raw(path):
                pictures = _pictures(db, work) if pictures is None else pictures
                if _belongs(db, path, pictures):
                    continue
            result["new"] += add_file(db, data, path)[1]
            result["total"] += 1
        except Exception as error:  # one broken photo must not hold up the rest
            result["failed"].append(f"{path.name}: {error}")
        db.commit()
    # Put back from the bin, also outside the folders we read.
    for row in db.execute("SELECT trashed FROM photos WHERE trashed IS NOT NULL").fetchall():
        if os.path.isfile(row["trashed"]):
            try:
                add_file(db, data, Path(row["trashed"]))
            except Exception as error:
                result["failed"].append(f"{Path(row['trashed']).name}: {error}")
    for row in db.execute("SELECT id, path FROM photos WHERE missing = 0").fetchall():
        inside = any(Path(row["path"]).is_relative_to(folder) for folder in scanned)
        if inside and not os.path.exists(row["path"]):
            db.execute("UPDATE photos SET missing = 1 WHERE id = ?", [row["id"]])
    db.commit()
    return result
