"""Reads in photo folders, and recognises photos that were moved or edited."""
import hashlib
import os
import sqlite3
from pathlib import Path

from .images import analyse, distance

SAME_PICTURE = 60         # of the 256 bits; generous, because editing changes the photo


def find_jpgs(folder: Path, skip: Path):
    for root, dirs, files in os.walk(folder):
        # Not in the bin of a disk either.
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d.upper() != "$RECYCLE.BIN"
                         and Path(root, d).resolve() != skip)
        for name in sorted(files):
            if name.lower().endswith((".jpg", ".jpeg")) and not name.startswith("."):
                yield Path(root, name)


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
    columns = list(info)
    if at_path and at_path["taken"] == info["taken"] and distance(at_path["hash"], info["hash"]) <= SAME_PICTURE:
        # The same photo, edited in the meantime: the bird stays.
        db.execute(f"UPDATE photos SET sha=?, mtime=?, size=?, missing=0, embedding=NULL, area=NULL, sharp=NULL, "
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
            work += find_jpgs(Path(folder), skip)
        else:
            # For example an unplugged disk: the photos simply stay known.
            result["offline"].append(folder)
    for index, path in enumerate(work, 1):
        progress(index, len(work))
        try:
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
